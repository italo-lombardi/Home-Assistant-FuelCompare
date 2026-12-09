"""AuSaProvider — South Australian fuel prices via the SAFPIS API.

Source: South Australian Fuel Pricing Information Scheme (SAFPIS).
API:    https://fppdirectapi-prod.safuelpricinginformation.com.au

Authentication
--------------
Every request carries an ``Authorization: FPDAPI SubscriberToken={token}``
header. The subscriber token is obtained by registering as a SAFPIS Data
Publisher subscriber at
https://www.safuelpricinginformation.com.au/publishers.html

Because no token ships with the integration, this provider is ``DISABLED`` by
default — it is built and tested but hidden from the config flow until a user
with a token enables it (see README). ``REQUIRES_API_KEY`` is True; the config
flow collects the token as the API key.

Endpoints used
--------------
  GET /Subscriber/GetCountryBrands?countryId=21               → BrandId → Name
  GET /Subscriber/GetFullSiteDetails?countryId=21
        &geoRegionLevel=3&geoRegionId=4                        → site registry
  GET /Price/GetSitesPrices?countryId=21
        &geoRegionLevel=3&geoRegionId=4                        → per-site prices

countryId 21 = Australia; geoRegionLevel 3 / geoRegionId 4 = South Australia.

Price normalisation
-------------------
SAFPIS prices are in tenths of a cent (e.g. ``1579`` → ``1.579`` AUD/litre), so
every price is divided by 1000. The sentinel ``9999`` means "no price" and is
dropped.

Fuel type mapping (SAFPIS FuelId → StationData key)
---------------------------------------------------
  2  Unleaded                → unleaded
  3  Diesel                  → diesel
  4  LPG                     → lpg
  5  Premium Unleaded 95     → premium_unleaded
  8  Premium Unleaded 98     → premium_unleaded   (cheaper of 95/98 wins)
  12 e10                     → e10
  14 Premium Diesel          → premium_diesel
  19 E85                     → e85
All other FuelIds are ignored.

Only FuelIds 5 (Premium 95) and 14 (Premium Diesel) are confirmed against the
published SAFPIS API guide; the rest are from the scheme's documented fuel-id
constants but are unverified live (confirming them needs GetCountryFuelTypes
plus a subscriber token). See the note on ``_FUELID_MAP``.
"""

from __future__ import annotations

import logging
from typing import Any, ClassVar

from aiohttp import ClientError, ClientSession, ClientTimeout

from ..const import API_TIMEOUT
from ._geo import filter_within_radius
from .base import BaseProvider, ProviderError, StationData

_LOGGER = logging.getLogger(__name__)

_API_BASE = "https://fppdirectapi-prod.safuelpricinginformation.com.au"
_TIMEOUT = ClientTimeout(total=API_TIMEOUT * 3)

_COUNTRY_ID = 21
_GEO_REGION_LEVEL = 3
_GEO_REGION_ID = 4  # South Australia
_PRICE_UNAVAILABLE = 9999
_PRICE_DIVISOR = 1000.0
_DEFAULT_RADIUS_KM = 10.0

# SAFPIS FuelId → StationData key. When two FuelIds map to one key (95/98 both
# premium_unleaded), the cheaper price wins (see _build_station_data).
# ponytail: only ids 5 and 14 are confirmed against the published SAFPIS API
# guide; 2/3/4/8/12/19 come from the scheme's documented fuel-id constants but
# are unverified live (need GetCountryFuelTypes + a subscriber token to
# confirm). A tester with a token should validate these; adjust if any id is
# wrong. Wrong id→key only mislabels one fuel, never crashes.
_FUELID_MAP: dict[int, str] = {
    2: "unleaded",
    3: "diesel",
    4: "lpg",
    5: "premium_unleaded",
    8: "premium_unleaded",
    12: "e10",
    14: "premium_diesel",
    19: "e85",
}


class AuSaProvider(BaseProvider):
    """Fetch South Australian fuel prices from the SAFPIS API.

    All SA sites are returned by the API; the user supplies a location
    (lat/lng + radius) and the provider filters locally, mirroring the other
    location-search Australian providers.

    DISABLED by default: requires a SAFPIS subscriber token that does not ship
    with the integration. Enable via the README once a token is registered.

    Station ID is the SAFPIS numeric ``SiteId`` as a string.
    """

    COUNTRY = "AU"
    TIMEZONE: ClassVar[str | None] = "Australia/Adelaide"
    PROVIDER_KEY = "au_sa"
    LABEL = "SAFPIS SA (Australia)"
    # Keyed provider with no bundled token — ship built-but-hidden until a
    # tester enables it with their own subscriber token (see README).
    DISABLED: ClassVar[bool] = True
    CONFIG_MODE = "location"
    STATION_LOOKUP_MODE = "location_search"
    POLL_INTERVAL_SECONDS = 3600
    CURRENCY: ClassVar[str] = "A$"

    REQUIRES_API_KEY = True
    API_KEY_REGISTRATION_URL = (
        "https://www.safuelpricinginformation.com.au/publishers.html"
    )
    STATION_PAGE_URL: ClassVar[str] = "https://www.safuelpricinginformation.com.au"

    CAPABILITIES: ClassVar[frozenset[str]] = frozenset(
        {
            "unleaded",
            "diesel",
            "lpg",
            "premium_unleaded",
            "premium_diesel",
            "e10",
            "e85",
            "name",
            "brand",
            "county",
            "address",
            "latitude",
            "longitude",
            "lastupdated",
        }
    )

    STATION_ID_HINT = (
        "Enter the SAFPIS SiteId (numeric string). Use the location search to "
        "browse SA stations. A SAFPIS subscriber token (API key) is required — "
        "register at safuelpricinginformation.com.au/publishers.html."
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
            station_id:  SAFPIS SiteId as a string.
            county:      Unused (no county filtering); stored for interface
                         compatibility.
            latitude:    User's reference latitude for location-based searches.
            longitude:   User's reference longitude for location-based searches.
            radius_km:   Search radius in kilometres.
            api_key:     SAFPIS subscriber token. Required — without it the API
                         returns HTTP 401/403.
        """
        self._station_id = station_id
        self._county = county
        self._latitude = latitude
        self._longitude = longitude
        self._radius_km = radius_km if radius_km is not None else _DEFAULT_RADIUS_KM
        self._api_key = api_key or ""

    # ── Public interface ──────────────────────────────────────────────────────

    async def async_fetch(
        self,
        session: ClientSession,
        station_id: str,
    ) -> StationData:
        """Fetch and return normalised data for the given SAFPIS SiteId.

        Args:
            session:    aiohttp ClientSession provided by the coordinator.
            station_id: SAFPIS SiteId string.

        Returns:
            StationData dict for the requested site.

        Raises:
            ProviderError: Site not found, API error, or invalid response.
        """
        sites = await self._fetch_sites(session)
        prices = await self._fetch_prices(session)

        site = sites.get(station_id)
        if site is None:
            raise ProviderError(
                f"SAFPIS SiteId '{station_id}' not found in the SA dataset. "
                "Verify the SiteId is correct via the location search."
            )
        return _build_station_data(site, prices.get(station_id, {}))

    async def async_fetch_station_name(
        self,
        session: ClientSession,
        station_id: str,
    ) -> str | None:
        """Return the station display name for the config flow, or None."""
        try:
            sites = await self._fetch_sites(session)
            site = sites.get(station_id)
            if site:
                name = site.get("name") or None
                brand = site.get("brand") or None
                if name and brand:
                    return f"{brand} — {name}"
                return name or brand or None
        except Exception as err:
            _LOGGER.debug("Failed to fetch station name for %s: %s", station_id, err)
        return None

    async def async_list_stations(
        self,
        session: ClientSession,
        **kwargs: Any,
    ) -> list[tuple[str, str]]:
        """Return (site_id, label) pairs for stations within radius of a point.

        Args:
            session:   aiohttp ClientSession.
            lat:       Centre latitude.
            lng:       Centre longitude.
            radius_km: Search radius in kilometres.

        Returns:
            List of (str(SiteId), "Brand/Name, Address") tuples sorted by label.
            Empty list on any failure.
        """
        lat = kwargs["lat"] if kwargs.get("lat") is not None else self._latitude
        lng = kwargs["lng"] if kwargs.get("lng") is not None else self._longitude
        radius_km = (
            float(kwargs["radius_km"])
            if kwargs.get("radius_km") is not None
            else float(self._radius_km)
        )

        if lat is None or lng is None:
            _LOGGER.debug("au_sa async_list_stations without lat/lng — returning []")
            return []

        try:
            sites = await self._fetch_sites(session)
        except Exception as err:
            _LOGGER.debug("au_sa async_list_stations failed: %s", err)
            return []

        result: list[tuple[str, str]] = []
        filtered = filter_within_radius(sites.items(), lat, lng, radius_km)
        for sid, site in filtered:
            name = site.get("name") or sid
            brand = site.get("brand") or ""
            address = site.get("address") or ""
            name_part = f"{brand} {name}".strip() if brand else name
            label = f"{name_part}, {address}".strip(", ") if address else name_part
            result.append((sid, label))

        result.sort(key=lambda x: x[1].lower())
        return result

    # ── Internal helpers ────────────────────────────────────────────────────

    @property
    def _headers(self) -> dict[str, str]:
        return {
            "Authorization": f"FPDAPI SubscriberToken={self._api_key}",
            "Content-Type": "application/json",
        }

    async def _get_json(self, session: ClientSession, path: str) -> Any:
        """Authenticated GET returning parsed JSON.

        Raises:
            ProviderError: on any HTTP/network/parse failure (the token being
                           missing or invalid surfaces here as HTTP 401/403).
        """
        url = f"{_API_BASE}{path}"
        try:
            async with session.get(
                url, headers=self._headers, timeout=_TIMEOUT
            ) as resp:
                if resp.status in (401, 403):
                    raise ProviderError(
                        "SAFPIS authentication failed (HTTP "
                        f"{resp.status}). Register a subscriber token at "
                        "safuelpricinginformation.com.au/publishers.html."
                    )
                resp.raise_for_status()
                return await resp.json(content_type=None)
        except ProviderError:
            raise
        except (ClientError, OSError, ValueError, TypeError) as err:
            raise ProviderError(f"SAFPIS request failed for {url}: {err}") from err

    async def _fetch_brands(self, session: ClientSession) -> dict[int, str]:
        """Return BrandId → brand name (best-effort; {} on failure)."""
        try:
            data = await self._get_json(
                session, f"/Subscriber/GetCountryBrands?countryId={_COUNTRY_ID}"
            )
        except ProviderError as err:
            _LOGGER.debug("au_sa brand fetch failed: %s; brands omitted", err)
            return {}
        if not isinstance(data, dict):
            return {}
        brands: dict[int, str] = {}
        for b in data.get("Brands") or []:
            if isinstance(b, dict) and "BrandId" in b and b.get("Name"):
                brands[int(b["BrandId"])] = str(b["Name"])
        return brands

    async def _fetch_sites(self, session: ClientSession) -> dict[str, dict[str, Any]]:
        """Return SiteId → site dict (name/brand/address/lat/lng)."""
        brands = await self._fetch_brands(session)
        data = await self._get_json(
            session,
            f"/Subscriber/GetFullSiteDetails?countryId={_COUNTRY_ID}"
            f"&geoRegionLevel={_GEO_REGION_LEVEL}&geoRegionId={_GEO_REGION_ID}",
        )
        if not isinstance(data, dict):
            raise ProviderError("SAFPIS site details: unexpected response shape.")
        sites: dict[str, dict[str, Any]] = {}
        for s in data.get("S") or []:
            if not isinstance(s, dict) or "S" not in s:
                continue
            lat = s.get("Lat")
            lng = s.get("Lng")
            brand_id = s.get("B")
            sites[str(s["S"])] = {
                "name": s.get("N") or None,
                "brand": brands.get(int(brand_id)) if brand_id is not None else None,
                "address": s.get("A") or None,
                "latitude": float(lat) if isinstance(lat, (int, float)) else None,
                "longitude": float(lng) if isinstance(lng, (int, float)) else None,
            }
        return sites

    async def _fetch_prices(
        self, session: ClientSession
    ) -> dict[str, dict[int, dict[str, Any]]]:
        """Return SiteId → FuelId → {price, ts}."""
        data = await self._get_json(
            session,
            f"/Price/GetSitesPrices?countryId={_COUNTRY_ID}"
            f"&geoRegionLevel={_GEO_REGION_LEVEL}&geoRegionId={_GEO_REGION_ID}",
        )
        if not isinstance(data, dict):
            raise ProviderError("SAFPIS prices: unexpected response shape.")
        out: dict[str, dict[int, dict[str, Any]]] = {}
        for p in data.get("SitePrices") or []:
            if not isinstance(p, dict):
                continue
            sid = p.get("SiteId")
            fid = p.get("FuelId")
            if sid is None or fid is None:
                continue
            out.setdefault(str(sid), {})[int(fid)] = {
                "price": p.get("Price"),
                "ts": p.get("TransactionDateUtc") or None,
            }
        return out


# ── Module-level helpers ──────────────────────────────────────────────────────


def _price_aud_per_litre(raw: object) -> float | None:
    """Convert a SAFPIS tenths-of-cent price to AUD/litre, or None."""
    if not isinstance(raw, (int, float)):
        return None
    if raw == _PRICE_UNAVAILABLE or raw <= 0:
        return None
    return round(float(raw) / _PRICE_DIVISOR, 3)


def _build_station_data(
    site: dict[str, Any],
    fuel_prices: dict[int, dict[str, Any]],
) -> StationData:
    """Assemble a StationData dict from a site + its per-fuel prices.

    When two FuelIds map to the same StationData key (95/98 → premium_unleaded)
    the cheaper price wins. The most recent transaction timestamp across the
    site's fuels is used for ``lastupdated``.
    """
    prices: dict[str, float] = {}
    latest_ts: str | None = None
    for fid, rec in fuel_prices.items():
        key = _FUELID_MAP.get(fid)
        if key is None:
            continue
        val = _price_aud_per_litre(rec.get("price"))
        if val is None:
            continue
        existing = prices.get(key)
        if existing is None or val < existing:
            prices[key] = val
        ts = rec.get("ts")
        if isinstance(ts, str) and (latest_ts is None or ts > latest_ts):
            latest_ts = ts

    return {
        "unleaded": prices.get("unleaded"),
        "diesel": prices.get("diesel"),
        "lpg": prices.get("lpg"),
        "premium_unleaded": prices.get("premium_unleaded"),
        "premium_diesel": prices.get("premium_diesel"),
        "e10": prices.get("e10"),
        "e85": prices.get("e85"),
        "name": site.get("name"),
        "brand": site.get("brand"),
        "address": site.get("address"),
        "county": "SA",
        "latitude": site.get("latitude"),
        "longitude": site.get("longitude"),
        "lastupdated": latest_ts,
    }
