"""AuTasProvider — FuelCheck TAS fuel price data (Tasmania, Australia).

Source: FuelCheck TAS, the Tasmanian Government's fuel price reporting scheme
(run with Consumer, Building and Occupational Services). Tasmanian retailers
must report price changes, so coverage is statewide (~290 stations).
Endpoint: GET https://www.fuelcheck.tas.gov.au/fuel/api/v1/fuel/prices/bylocation

The endpoint is the public JSON API behind the FuelCheck TAS website. No key,
no token; plain requests with our own User-Agent are served.

Request shape
-------------
  ?fuelType=<code>&bottomLeftLatitude=..&bottomLeftLongitude=..
                  &topRightLatitude=..&topRightLongitude=..

One fuel type per request (a multi-value ``fuelType`` returns ``[]``), and the
response holds only stations that sell that fuel. Each station's ``Prices``
list carries *all* of its fuels, not just the requested one. So:

* the station list (config flow) fetches every fuel type over a statewide
  bounding box and merges by ``ServiceStationID`` — U91 alone misses the
  diesel-only and premium-only sites;
* a single-station lookup (poll, config-flow name lookup) requests one fuel
  type at a time and stops at the first response that holds the station.
  The fuel that hit is remembered and tried first on the next poll; U91 is
  tried first otherwise, and it covers most stations.

A normal poll is therefore one request; the station list is
``len(_FUEL_CODES)``, as is a lookup for a station that is no longer listed.

Station shape (relevant keys)
-----------------------------
  {"ServiceStationID": 78, "Name": "...", "Brand": "United",
   "Address": "3 East Cam Road, CAMDALE TAS 7320", "Lat": -41.04, "Long": 145.84,
   "Prices": [{"FuelType": "U91", "Price": 189.5, "Unit": "litre"}, ...],
   "tradinghours": [{"Day": "MONDAY", "DayOrder": 1, "IsOpen24Hours": true,
                     "IsClose": false, "StartTime": "", "EndTime": ""}, ...],
   "IsAdBlueAvailable": false, ...}

Price unit: CENTS per litre, converted to A$/litre (same as au_nsw).
The response has no price timestamp, so ``lastupdated`` is not offered.

Fuel type mapping (FuelType → StationData key), same codes as NSW FuelCheck:
  U91 → unleaded, E10 → e10, P95 → premium_unleaded,
  P98 → premium_unleaded_98, DL → diesel, PDL → premium_diesel,
  E85 → e85, LPG → lpg

Trading hours ("06:00 AM" / "10:00 PM", or IsOpen24Hours / IsClose flags)
map to the OSM ``opening_hours`` string via ``_hours.compress_week``.

Poll interval: 3600 s (hourly), the same cadence as NSW FuelCheck.
"""

from __future__ import annotations

import asyncio
import json
import logging
from datetime import datetime
from typing import Any, ClassVar

from aiohttp import ClientError, ClientSession, ClientTimeout

from ..const import API_TIMEOUT, UA_HEADER
from ._geo import filter_within_radius
from ._hours import compress_week
from .base import BaseProvider, ProviderError, StationData

_LOGGER = logging.getLogger(__name__)

_API_URL = "https://www.fuelcheck.tas.gov.au/fuel/api/v1/fuel/prices/bylocation"
_TIMEOUT = ClientTimeout(total=max(API_TIMEOUT, 30))
_DEFAULT_RADIUS_KM = 10.0

# Statewide bounding box: mainland Tasmania plus King and Flinders Islands.
_STATE_BOX: dict[str, str] = {
    "bottomLeftLatitude": "-43.8",
    "bottomLeftLongitude": "143.5",
    "topRightLatitude": "-39.4",
    "topRightLongitude": "148.6",
}

_HEADERS: dict[str, str] = {
    "User-Agent": UA_HEADER,
    "Accept": "application/json",
}

# FuelType → StationData key. Iteration order is the request order.
_FUEL_CODES: dict[str, str] = {
    "U91": "unleaded",
    "DL": "diesel",
    "P95": "premium_unleaded",
    "P98": "premium_unleaded_98",
    "PDL": "premium_diesel",
    "E10": "e10",
    "E85": "e85",
    "LPG": "lpg",
}

_DAYS = ("MONDAY", "TUESDAY", "WEDNESDAY", "THURSDAY", "FRIDAY", "SATURDAY", "SUNDAY")


class AuTasProvider(BaseProvider):
    """Fetch Tasmanian fuel prices from FuelCheck TAS.

    The user selects a location (lat/lng + radius); the provider lists the
    stations within the radius. Station ID is ``ServiceStationID`` (numeric
    string, e.g. ``"78"``).
    """

    COUNTRY = "AU"
    TIMEZONE: ClassVar[str | None] = "Australia/Hobart"
    PROVIDER_KEY = "au_tas"
    LABEL = "FuelCheck TAS (Australia)"
    CONFIG_MODE = "location"
    STATION_LOOKUP_MODE = "location_search"
    POLL_INTERVAL_SECONDS = 3600
    CURRENCY: ClassVar[str] = "A$"
    STATION_PAGE_URL: ClassVar[str] = "https://www.fuelcheck.tas.gov.au"

    CAPABILITIES: ClassVar[frozenset[str]] = frozenset(
        {
            *_FUEL_CODES.values(),
            "name",
            "brand",
            "county",
            "address",
            "latitude",
            "longitude",
            "opening_hours",
        }
    )

    STATION_ID_HINT = (
        "Enter the FuelCheck TAS station ID (numeric). "
        "Use the location search to browse available stations."
    )

    def __init__(
        self,
        station_id: str,
        county: str | None = None,
        latitude: float | None = None,
        longitude: float | None = None,
        radius_km: float | None = None,
    ) -> None:
        """Initialise the provider.

        Args:
            station_id:  FuelCheck TAS ``ServiceStationID`` (e.g. ``"78"``).
            county:      Unused (no county filtering); stored for compatibility.
            latitude:    User's reference latitude for location-based searches.
            longitude:   User's reference longitude for location-based searches.
            radius_km:   Search radius in kilometres.
        """
        self._station_id = station_id
        self._county = county
        self._latitude = latitude
        self._longitude = longitude
        self._radius_km = radius_km if radius_km is not None else _DEFAULT_RADIUS_KM
        # station_id → a fuel code the station sells; one request per poll.
        self._probe_fuel: dict[str, str] = {}

    # ── Public interface ──────────────────────────────────────────────────────

    async def async_fetch(
        self,
        session: ClientSession,
        station_id: str,
    ) -> StationData:
        """Fetch normalised data for one FuelCheck TAS station.

        Raises:
            ProviderError: station not found, HTTP/network error, or an
                           unexpected response shape.
        """
        station = await self._find_station(session, station_id)
        if station is None:
            raise ProviderError(
                f"Station '{station_id}' not found in FuelCheck TAS data. "
                "Verify the station via the location search."
            )
        return _build_station_data(station)

    async def async_fetch_station_name(
        self,
        session: ClientSession,
        station_id: str,
    ) -> str | None:
        """Return the station display name for the config flow, or None."""
        try:
            station = await self._find_station(session, station_id)
        except ProviderError as err:
            _LOGGER.debug("au_tas name lookup failed: %s", err)
            return None
        return (station.get("Name") or None) if station else None

    async def async_list_stations(
        self,
        session: ClientSession,
        **kwargs: Any,
    ) -> list[tuple[str, str]]:
        """Return (station_id, label) pairs within radius of a point.

        Returns an empty list on any failure or when no location is given.
        """
        lat = kwargs["lat"] if kwargs.get("lat") is not None else self._latitude
        lng = kwargs["lng"] if kwargs.get("lng") is not None else self._longitude
        radius_km = (
            float(kwargs["radius_km"])
            if kwargs.get("radius_km") is not None
            else float(self._radius_km)
        )
        if lat is None or lng is None:
            _LOGGER.debug("au_tas async_list_stations without lat/lng — []")
            return []

        try:
            stations = await self._fetch_all(session)
        except ProviderError as err:
            _LOGGER.debug("au_tas async_list_stations failed: %s", err)
            return []

        result = [
            (sid, _station_label(sid, station))
            for sid, station in filter_within_radius(
                stations.items(), lat, lng, radius_km, lat_key="Lat", lng_key="Long"
            )
        ]
        result.sort(key=lambda x: x[1])
        return result

    # ── Internal helpers ──────────────────────────────────────────────────────

    async def _find_station(
        self, session: ClientSession, station_id: str
    ) -> dict[str, Any] | None:
        """Return one station's record, stopping at the first fuel that lists it.

        The remembered fuel goes first (stable sort); a miss on every fuel
        forgets it, so a delisted station does not keep an extra request.
        """
        probe = self._probe_fuel.get(station_id)
        for code in sorted(_FUEL_CODES, key=lambda c: c != probe):
            station = (await self._fetch_fuel(session, code)).get(station_id)
            if station is not None:
                self._probe_fuel[station_id] = code
                return station
        self._probe_fuel.pop(station_id, None)
        return None

    async def _fetch_all(self, session: ClientSession) -> dict[str, dict[str, Any]]:
        """Fetch every fuel type and merge by station id."""
        merged: dict[str, dict[str, Any]] = {}
        for code in _FUEL_CODES:
            for sid, station in (await self._fetch_fuel(session, code)).items():
                merged.setdefault(sid, station)
        return merged

    async def _fetch_fuel(
        self, session: ClientSession, fuel_code: str
    ) -> dict[str, dict[str, Any]]:
        """GET the statewide station list for one fuel type → {station_id: station}."""
        params = {"fuelType": fuel_code, **_STATE_BOX}
        try:
            async with session.get(
                _API_URL, params=params, headers=_HEADERS, timeout=_TIMEOUT
            ) as resp:
                if resp.status != 200:
                    raise ProviderError(
                        f"FuelCheck TAS request failed (HTTP {resp.status})."
                    )
                body = await resp.read()
        except ProviderError:
            raise
        except (ClientError, OSError) as err:
            raise ProviderError(
                f"FuelCheck TAS request failed ({type(err).__name__})."
            ) from err

        try:
            data = await asyncio.to_thread(json.loads, body)
        except ValueError as err:
            raise ProviderError(
                f"FuelCheck TAS returned a non-JSON response ({type(err).__name__})."
            ) from err
        if not isinstance(data, list):
            raise ProviderError(
                "FuelCheck TAS returned an unexpected response (not a station list)."
            )
        out: dict[str, dict[str, Any]] = {}
        for station in data:
            if not isinstance(station, dict):
                continue
            sid = station.get("ServiceStationID")
            if sid is None or isinstance(sid, bool):
                continue
            out[str(sid)] = station
        return out


# ── Module-level helpers ──────────────────────────────────────────────────────


def _price_entries(station: dict[str, Any]) -> list[dict[str, Any]]:
    """The station's ``Prices`` list, dict entries only."""
    prices = station.get("Prices")
    if not isinstance(prices, list):
        return []
    return [p for p in prices if isinstance(p, dict)]


def _extract_prices(station: dict[str, Any]) -> dict[str, float]:
    """Return {StationData key: A$/litre} from the station's Prices list.

    Cents/litre are divided by 100. Non-litre units, non-positive and
    non-numeric prices are skipped; a repeated fuel keeps the lower price.
    """
    out: dict[str, float] = {}
    for entry in _price_entries(station):
        key = _FUEL_CODES.get(entry.get("FuelType") or "")
        if key is None or (entry.get("Unit") or "litre").lower() != "litre":
            continue
        raw = entry.get("Price")
        if isinstance(raw, bool) or not isinstance(raw, (int, float)) or raw <= 0:
            continue
        price = round(raw / 100, 4)
        if key not in out or price < out[key]:
            out[key] = price
    return out


def _to_24h(raw: Any) -> str | None:
    """Convert "06:00 AM" → "06:00"; a midnight/23:59 close is rendered later."""
    if not isinstance(raw, str) or not raw.strip():
        return None
    try:
        return datetime.strptime(raw.strip(), "%I:%M %p").strftime("%H:%M")
    except ValueError:
        return None


def _day_window(day: dict[str, Any]) -> str | None:
    """One day's OSM window ("06:00-22:00", "00:00-24:00", "closed") or None."""
    if day.get("IsClose"):
        return "closed"
    if day.get("IsOpen24Hours"):
        return "00:00-24:00"
    start, end = _to_24h(day.get("StartTime")), _to_24h(day.get("EndTime"))
    if start is None or end is None:
        return None
    # "12:00 AM" or "11:59 PM" as the closing time means open until midnight.
    if end in ("00:00", "23:59"):
        end = "24:00"
    return f"{start}-{end}"


def _opening_hours(station: dict[str, Any]) -> str | None:
    """Build the OSM opening_hours string from ``tradinghours``."""
    hours = station.get("tradinghours")
    if not isinstance(hours, list):
        return None
    by_day = {str(h.get("Day") or "").upper(): h for h in hours if isinstance(h, dict)}
    return compress_week(
        [_day_window(by_day[d]) if d in by_day else None for d in _DAYS]
    )


def _coord(raw: Any) -> float | None:
    """Parse a lat/long value to float, or None."""
    if isinstance(raw, bool) or not isinstance(raw, (int, float)):
        return None
    return float(raw)


def _station_label(sid: str, station: dict[str, Any]) -> str:
    """Picker label: "Brand, Name, Address (#id)" (brand dropped if in name)."""
    name = station.get("Name") or "Unknown"
    brand = station.get("Brand") or ""
    address = station.get("Address") or ""
    display = (
        f"{brand}, {name}" if brand and brand.lower() not in name.lower() else name
    )
    return f"{display}, {address} (#{sid})" if address else f"{display} (#{sid})"


def _build_station_data(station: dict[str, Any]) -> StationData:
    """Assemble a StationData dict from one FuelCheck TAS station record."""
    prices = _extract_prices(station)
    data: StationData = {key: prices.get(key) for key in _FUEL_CODES.values()}  # type: ignore[assignment]
    data.update(
        {
            "name": station.get("Name") or None,
            "brand": station.get("Brand") or None,
            "address": station.get("Address") or None,
            # The source covers Tasmania only.
            "county": "TAS",
            "latitude": _coord(station.get("Lat")),
            "longitude": _coord(station.get("Long")),
            "opening_hours": _opening_hours(station),
            "source_station_id": str(station["ServiceStationID"]),
        }
    )
    return data
