"""AuVicProvider — Service Victoria Fair Fuel Open Data API (Australia VIC).

Source: Victorian Government Service Victoria Fair Fuel scheme.
Endpoint: GET https://api.fuel.service.vic.gov.au/open-data/v1/fuel/prices
          GET .../open-data/v1/fuel/reference-data/brands (brandId → name)
Licence: CC BY 4.0 (© State of Victoria, accessed via Service Victoria Platform).

Authentication
--------------
The API requires two custom headers on every request:

  x-consumer-id:   The "API Consumer ID" Service Victoria issues after a
                   manually reviewed application (free; up to ~14 days):
                   https://www.service.vic.gov.au/find-services/transport-and-driving/servo-saver/help-centre/servo-saver-public-api
                   (NOT developer.vic.gov.au — that portal has no fuel API).
                   Any unregistered UUID receives HTTP 403 (ERR_UNAUTHORIZED).

  x-transactionid: A fresh UUID generated per-request for idempotency
                   tracing. Any valid UUID string is accepted.

The consumer-id field is therefore an API key under a different name.
REQUIRES_API_KEY is set True; the config flow's API key field collects the
consumer UUID from the user, who must first have been issued it by Service
Victoria (see the README "Servo Saver VIC API key" section).

Response structure (confirmed against the live API, Dec 2026)
-------------------------------------------------------------
The endpoint returns every Victorian station (~1 800) in one JSON object:

  {
    "fuelPriceDetails": [
      {
        "fuelStation": {
          "id": "SKUDcEvVHIUU3QCwiae1gy0vvwX1OOZppLteIwIqmEU=",
          "name": "SHELL FUEL STATION DRYSDALE",
          "address": "110-112 High Street, DRYSDALE, 3222",
          "brandId": "a03Ol00000NiMxdIAF",
          "contactPhone": "0359230204",
          "location": {"latitude": -38.178, "longitude": 144.561},
          "openingHours": {
            "mon": {"from": "06:30", "to": "19:30", "state": "openPartialDay"},
            ...
          }
        },
        "fuelPrices": [
          {"fuelType": "U91", "price": 185.9, "isAvailable": true,
           "updatedAt": "2026-12-07T19:28:09Z"},
          ...
        ],
        "updatedAt": "2026-12-07T19:28:09Z"
      },
      ...
    ]
  }

``address`` is a single pre-formatted string (no separate suburb/state/postcode).

Fuel type mapping
-----------------
  U91 → unleaded, DSL → diesel, PDSL → premium_diesel, E10 → e10,
  P95 → premium_unleaded, P98 → premium_unleaded_98, LPG → lpg, E85 → e85.
  B20, LNG, CNG are skipped (no StationData key).

Price unit: cents/litre (e.g. 185.9); converted to AUD/litre (1.859).

Data lag and poll interval
--------------------------
Price data is delayed ~24 hours from retailer submission, so the provider
polls daily (POLL_INTERVAL_SECONDS = 86400). The API rate-limits to
10 requests / 60 s.
"""

from __future__ import annotations

import logging
import math
import uuid
from typing import Any, ClassVar

from aiohttp import ClientSession, ClientTimeout

from ..const import API_TIMEOUT, UA_HEADER
from ._geo import filter_within_radius
from ._hours import compress_week
from .base import BaseProvider, ProviderError, StationData

_LOGGER = logging.getLogger(__name__)

_API_URL = "https://api.fuel.service.vic.gov.au/open-data/v1/fuel/prices"
# brandId → name; every live station's brandId resolves here (Dec 2026).
_BRANDS_URL = (
    "https://api.fuel.service.vic.gov.au/open-data/v1/fuel/reference-data/brands"
)

# Large payload (~1 800 stations); allow 6× the default timeout.
_TIMEOUT = ClientTimeout(total=API_TIMEOUT * 6)

# Live API fuelType strings → StationData keys.
# B20 (biodiesel blend), LNG, CNG are intentionally excluded — no StationData key.
_FUELTYPE_MAP: dict[str, str] = {
    "U91": "unleaded",
    "DSL": "diesel",
    "PDSL": "premium_diesel",
    "E10": "e10",
    "P95": "premium_unleaded",
    "P98": "premium_unleaded_98",
    "LPG": "lpg",
    "E85": "e85",
}

# Default search radius used when no radius_km kwarg is supplied.
_DEFAULT_RADIUS_KM = 10.0


class AuVicProvider(BaseProvider):
    """Fetch Victorian fuel prices from the Service Victoria Fair Fuel API.

    All stations across Victoria are returned in a single API call.
    The user identifies their station by UUID via the location-search picker
    in the config flow.

    Station ID is the ``id`` field on the ``fuelStation`` object.
    """

    COUNTRY = "AU"
    TIMEZONE: ClassVar[str | None] = "Australia/Melbourne"
    PROVIDER_KEY = "au_vic"
    LABEL = "Servo Saver VIC (Australia)"
    CONFIG_MODE = "station_id"
    STATION_LOOKUP_MODE = "location_search"

    # Data is delayed ~24h from retailer submission; poll once daily.
    POLL_INTERVAL_SECONDS = 86400
    CURRENCY: ClassVar[str] = "A$"

    # Consumer ID is a registered UUID — equivalent to an API key.
    REQUIRES_API_KEY = True
    API_KEY_REGISTRATION_URL = (
        "https://www.service.vic.gov.au/find-services/transport-and-driving/"
        "servo-saver/help-centre/servo-saver-public-api/"
        "apply-for-servo-saver-public-api"
    )
    STATION_PAGE_URL: ClassVar[str] = "https://www.service.vic.gov.au"

    CAPABILITIES: ClassVar[frozenset[str]] = frozenset(
        {
            # Fuel prices
            "unleaded",
            "diesel",
            "premium_diesel",
            "e10",
            "premium_unleaded",
            "premium_unleaded_98",
            "lpg",
            "e85",
            # Station identity
            "brand",
            "name",
            "address",
            "county",
            "latitude",
            "longitude",
            "phone",
            "opening_hours",
            # Timing
            "lastupdated",
        }
    )

    STATION_ID_HINT = (
        "Enter the Service Victoria fuel station UUID.  "
        "Use the location search to browse stations near your address.  "
        "You need an API Consumer ID issued by Service Victoria (apply via the "
        "Servo Saver Public API page on service.vic.gov.au)."
    )

    def __init__(
        self,
        station_id: str,
        county: str | None = None,
        latitude: float | None = None,
        longitude: float | None = None,
        radius_km: float | None = None,
        api_key: str | None = None,
    ) -> None:
        """Initialise the provider.

        Args:
            station_id:  Service Victoria fuel station UUID (``fuelStation.id``).
            county:      Unused for this provider (no county-based filtering);
                         stored for interface compatibility.
            latitude:    User's reference latitude for location-based searches.
            longitude:   User's reference longitude for location-based searches.
            radius_km:   Search radius in kilometres.
            api_key:     Registered consumer UUID.  Required for the API to
                         respond.  If absent, all requests return HTTP 403.
        """
        self._station_id = station_id
        self._county = county
        self._latitude = latitude
        self._longitude = longitude
        self._radius_km = radius_km if radius_km is not None else _DEFAULT_RADIUS_KM
        self._api_key = api_key or ""
        # ponytail: cached for the instance's life (new brand shows after reload);
        # a failed lookup retries next poll, i.e. daily. Module-level cache if
        # many VIC entries ever hit the 10 req/60 s limit at startup.
        self._brands: dict[str, str] | None = None

    # ── Public interface ──────────────────────────────────────────────────────

    async def async_fetch(
        self,
        session: ClientSession,
        station_id: str,
    ) -> StationData:
        """Fetch and return normalised station data for the given station UUID.

        Fetches the full Victorian fuel price dataset and extracts the station
        identified by ``station_id``.

        Args:
            session:    aiohttp ClientSession provided by the coordinator.
            station_id: Service Victoria fuel station UUID.

        Returns:
            StationData dict with all CAPABILITIES keys populated (may be
            None when the source has no data for a field).

        Raises:
            ProviderError: Station UUID not found in the API response, or the
                           response lacks the expected ``fuelPriceDetails`` key.
            ClientResponseError: Propagated from aiohttp on HTTP errors
                                 (e.g. 403 on invalid/unregistered consumer-id).
        """
        # Brands first: tests and callers inspect the last GET (the prices call).
        brands = await self._brand_names(session)
        raw = await self._fetch_raw(session)
        station_map = _build_station_map(raw)

        entry = station_map.get(station_id)
        if entry is None:
            _LOGGER.debug(
                "Station UUID '%s' not in the dataset of %d stations",
                station_id,
                len(station_map),
            )
            raise ProviderError(
                f"Station UUID '{station_id}' not found in the Service Victoria "
                "fuel price dataset.  Verify the UUID is correct by using the "
                "location search in the configuration flow."
            )

        return _build_station_data(entry, brands)

    async def async_fetch_station_name(
        self,
        session: ClientSession,
        station_id: str,
    ) -> str | None:
        """Return the station display name for the config flow, or None.

        Args:
            session:    aiohttp ClientSession.
            station_id: Service Victoria fuel station UUID.

        Returns:
            Station name string, or None on any failure.
        """
        try:
            raw = await self._fetch_raw(session)
            station_map = _build_station_map(raw)
            entry = station_map.get(station_id)
            if entry:
                return entry.get("fuelStation", {}).get("name") or None
        except Exception as err:
            _LOGGER.debug("Failed to fetch station name for %s: %s", station_id, err)
        return None

    async def async_list_stations(
        self,
        session: ClientSession,
        **kwargs: Any,
    ) -> list[tuple[str, str]]:
        """Return (station_uuid, display_label) pairs for stations near a location.

        Fetches the full dataset, filters stations within ``radius_km`` of
        (``lat``, ``lng``), and returns them sorted by the cheapest available
        fuel price.

        Args:
            session:   aiohttp ClientSession.
            lat:       Centre latitude for the search (float).
            lng:       Centre longitude for the search (float).
            radius_km: Search radius in kilometres (float, default 10.0).

        Returns:
            List of (station_uuid, "Brand/Name, Address (#uuid[:8])")
            tuples ordered alphabetically by label.  Returns empty list on any failure.
        """
        lat: float | None = (
            kwargs["lat"] if kwargs.get("lat") is not None else self._latitude
        )  # type: ignore[assignment]
        lng: float | None = (
            kwargs["lng"] if kwargs.get("lng") is not None else self._longitude
        )  # type: ignore[assignment]
        radius_km: float = (
            float(kwargs["radius_km"])
            if kwargs.get("radius_km") is not None
            else float(self._radius_km)
        )

        if lat is None or lng is None:
            _LOGGER.debug("async_list_stations called without lat/lng — returning []")
            return []

        try:
            raw = await self._fetch_raw(session)
        except Exception as err:
            _LOGGER.debug("async_list_stations failed: %s", err)
            return []

        station_map = _build_station_map(raw)

        result: list[tuple[str, str]] = []
        filtered = filter_within_radius(
            station_map.items(),
            lat,
            lng,
            radius_km,
            get_coords=lambda e: (
                ((e.get("fuelStation") or {}).get("location") or {}).get("latitude"),
                ((e.get("fuelStation") or {}).get("location") or {}).get("longitude"),
            ),
        )
        for sid, entry in filtered:
            fs = entry.get("fuelStation") or {}
            label = _build_display_label(fs, sid)
            result.append((sid, label))

        result.sort(key=lambda x: x[1].lower())
        return result

    # ── Internal helpers ──────────────────────────────────────────────────────

    def _headers(self) -> dict[str, str]:
        """Return the auth headers every Service Victoria request needs."""
        return {
            "x-consumer-id": self._api_key,
            "x-transactionid": str(uuid.uuid4()),
            "Accept": "application/json",
            "User-Agent": UA_HEADER,
        }

    async def _brand_names(self, session: ClientSession) -> dict[str, str]:
        """Return the cached brandId → brand name map, fetching it once.

        Brand is cosmetic: any failure logs at debug and returns {} (not
        cached, so the next poll retries) instead of failing the price update.
        """
        if self._brands is not None:
            return self._brands
        try:
            async with session.get(
                _BRANDS_URL, headers=self._headers(), timeout=_TIMEOUT
            ) as resp:
                resp.raise_for_status()
                payload = await resp.json(content_type=None)
            self._brands = {
                b["id"]: b["name"]
                for b in payload.get("brands") or []
                if b.get("id") and b.get("name")
            }
        except Exception as err:
            _LOGGER.debug("Service Victoria brands lookup failed: %s", err)
            return {}
        return self._brands

    async def _fetch_raw(self, session: ClientSession) -> dict[str, Any]:
        """Fetch the full Service Victoria fuel price dataset.

        Returns:
            Parsed JSON response dict with ``fuelPriceDetails`` key.

        Raises:
            ClientResponseError: On HTTP errors (including 403 for invalid
                                 consumer-id).
            ProviderError: When the response lacks the expected structure.
        """
        _LOGGER.debug("Fetching Service Victoria fuel prices")
        async with session.get(
            _API_URL,
            headers=self._headers(),
            timeout=_TIMEOUT,
        ) as resp:
            if resp.status == 403:
                _LOGGER.warning(
                    "Service Victoria API returned HTTP 403: the API Consumer ID "
                    "is not authorised (not yet approved, mistyped, or revoked). "
                    "If Service Victoria issued it and it still fails, contact "
                    "fuel.program@service.vic.gov.au. Apply for one at: %s",
                    self.API_KEY_REGISTRATION_URL,
                )
            resp.raise_for_status()
            payload: dict[str, Any] = await resp.json(content_type=None)

        if "fuelPriceDetails" not in payload:
            raise ProviderError(
                "Service Victoria fuel API returned an unexpected response "
                f"structure.  Top-level keys: {list(payload.keys())}"
            )

        details = payload.get("fuelPriceDetails") or []
        _LOGGER.debug(
            "Service Victoria fuel API returned %d fuelPriceDetails entries",
            len(details),
        )
        return payload


# ── Module-level helpers ──────────────────────────────────────────────────────


def _build_station_map(raw: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Index the raw API response by station UUID.

    Args:
        raw: Parsed JSON response with ``fuelPriceDetails`` list.

    Returns:
        Dict mapping station UUID → fuelPriceDetails entry dict.
        Entries with missing or empty station IDs are silently skipped.
    """
    details: list[dict] = raw.get("fuelPriceDetails") or []
    station_map: dict[str, dict[str, Any]] = {}
    for entry in details:
        fs = entry.get("fuelStation") or {}
        sid = fs.get("id")
        if sid:
            station_map[str(sid)] = entry
    skipped = len(details) - len(station_map)
    if skipped:
        _LOGGER.debug(
            "Indexed %d of %d Service Victoria stations (%d skipped for missing id)",
            len(station_map),
            len(details),
            skipped,
        )
    return station_map


def _extract_prices(fuel_prices: list[dict]) -> dict[str, float]:
    """Extract fuel prices from a fuelPrices list, in AUD/litre.

    The API reports cents/litre (e.g. 185.9, confirmed by tester logs in
    discussion #112); values are divided by 100 with no >10 guard.
    Entries that are unmapped (B20, LNG, CNG), unavailable, missing or
    non-positive are skipped. If a StationData key is reported more than
    once for a station, the lower price is kept.
    """
    prices: dict[str, float] = {}
    for entry in fuel_prices:
        data_key = _FUELTYPE_MAP.get(entry.get("fuelType", ""))
        if data_key is None or not entry.get("isAvailable", True):
            continue
        try:
            price = float(entry.get("price") or 0)
        except (ValueError, TypeError):
            continue
        if not math.isfinite(price) or price <= 0:
            continue
        price = round(price / 100, 4)
        existing = prices.get(data_key)
        if existing is None or price < existing:
            prices[data_key] = price
    return prices


_API_DAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")


def _day_window(day: Any) -> str | None:
    """Return one day's OSM window ("06:30-19:30", "00:00-24:00", "closed") or None."""
    if not isinstance(day, dict):
        return None
    # Live states (Dec 2026): openPartialDay, openAllDay (from/to both
    # "00:00"), closedAllDay. Unknown states fall through to the from/to times.
    state = str(day.get("state") or "").lower()
    if "closed" in state:
        return "closed"
    if "allday" in state:
        return "00:00-24:00"
    open_t, close_t = day.get("from"), day.get("to")
    if open_t and close_t:
        return f"{open_t}-{close_t}"
    return None


def _build_opening_hours(hours: Any) -> str | None:
    """Build an OSM opening_hours string from the API's per-day openingHours dict."""
    if not isinstance(hours, dict):
        return None
    return compress_week([_day_window(hours.get(day)) for day in _API_DAYS])


def _to_float(value: Any) -> float | None:
    """Return value as float, or None when missing or non-numeric."""
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _build_station_data(
    entry: dict[str, Any], brands: dict[str, str] | None = None
) -> StationData:
    """Assemble a StationData dict from a single fuelPriceDetails entry."""
    fs: dict[str, Any] = entry.get("fuelStation") or {}
    loc: dict[str, Any] = fs.get("location") or {}
    prices = _extract_prices(entry.get("fuelPrices") or [])

    return {
        "unleaded": prices.get("unleaded"),
        "diesel": prices.get("diesel"),
        "premium_diesel": prices.get("premium_diesel"),
        "e10": prices.get("e10"),
        "premium_unleaded": prices.get("premium_unleaded"),
        "premium_unleaded_98": prices.get("premium_unleaded_98"),
        "lpg": prices.get("lpg"),
        "e85": prices.get("e85"),
        "brand": (brands or {}).get(fs.get("brandId") or "") or None,
        "name": fs.get("name") or None,
        "address": fs.get("address") or None,
        # The API covers Victoria only and has no state field.
        "county": "VIC",
        "latitude": _to_float(loc.get("latitude")),
        "longitude": _to_float(loc.get("longitude")),
        "phone": fs.get("contactPhone") or None,
        "opening_hours": _build_opening_hours(fs.get("openingHours")),
        "lastupdated": entry.get("updatedAt") or None,
        "source_station_id": fs.get("id") or None,
    }


def _build_display_label(fs: dict[str, Any], station_id: str) -> str:
    """Build the station-picker label: "Name, Address (#uuid[:8])".

    No price information is included so the label stays stable between polls.
    """
    name: str = fs.get("name") or "Unknown"
    address: str = fs.get("address") or ""
    suffix = f"(#{station_id[:8]})"
    return f"{name}, {address} {suffix}" if address else f"{name} {suffix}"
