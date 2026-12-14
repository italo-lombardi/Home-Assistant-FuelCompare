"""LuCarbuProvider — Luxembourg fuel prices scraped from carbu.com/luxembourg/.

carbu.com is the de-facto community fuel price tracker for Luxembourg.  No
official real-time government API exists; Luxembourg does not mandate
station-level price reporting (the national maximum prices are covered by
the separate ``lu_petrol`` provider).

Same host and markup as ``be_carbu``: the station listing HTML is parsed with
``be_carbu._parse_station_html`` (imported, not copied).

Endpoints used
--------------
1. Location resolver (GET, JSON) — the same reverse-geocoder carbu.com's own
   "find me" button uses:
     https://carbu.com/commonFunctions/getlocation/
         controller.getlocation_JSON.php?SHRT=1&lat={lat}&lng={lng}&L=fr
   Returns ``[{"n": "Luxembourg", "pc": "1009", "ac": "LU_lx_2879", ...}]``,
   the commune nearest to the coordinates.

2. Station listing page (GET, HTML):
     https://carbu.com/luxembourg/liste-stations-service/
         {slug}/{town}/{postalcode}/{areacode}
   Lists ~50 stations within ~12 km of the commune, one fuel per page, as
   ``<div id="item_N" data-id data-name data-address data-lat data-lng
   data-price>`` cards.

The old ``index.php/liste?type=json`` endpoint (used before 0.7.0) still
answers HTTP 200 but no longer returns JSON station data.

Fuel slugs (from the carbu.com/luxembourg search form)
------------------------------------------------------
  unleaded          SP95   Sans Plomb 95 (E5)
  premium_unleaded  SP98   Super 98
  diesel            GO     Gazole (B7)
  lpg               GPL    LPG
  cng               CNG    CNG

Config
------
STATION_LOOKUP_MODE = "location_search": the picker resolves the user's
lat/lng to a commune, merges the Diesel and Super 95 listings, and keeps the
stations within ``radius_km``.  CONFIG_MODE = "station_id": the chosen
carbu.com numeric station ID (``data-id``) is stored.  ``async_fetch``
resolves the same commune from the entry's lat/lng (Luxembourg's centre when
absent) and scans the five fuel listings for that ID.

Throttling
----------
POLL_INTERVAL_SECONDS = 3600, matching ``be_carbu`` on the same host.  The
resolved commune is cached per provider instance, so a poll costs five
listing requests.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any, ClassVar

from aiohttp import ClientSession

from . import be_carbu
from ._geo import haversine_km
from .base import BaseProvider, ProviderError, StationData

_LOGGER = logging.getLogger(__name__)

_LISTING_URL = (
    "https://carbu.com/luxembourg/liste-stations-service/{slug}/{town}/{pc}/{ac}"
)

_REFERER = {"Referer": "https://carbu.com/luxembourg/"}
_HEADERS: dict[str, str] = {**be_carbu._HEADERS, **_REFERER}
_JSON_HEADERS: dict[str, str] = {**be_carbu._JSON_HEADERS, **_REFERER}

_FUEL_SLUGS: dict[str, str] = {
    "unleaded": "SP95",
    "premium_unleaded": "SP98",
    "diesel": "GO",
    "lpg": "GPL",
    "cng": "CNG",
}

_DEFAULT_RADIUS_KM = 10.0

# Geographic centre of Luxembourg (fallback when the entry has no lat/lng)
_LU_CENTRE_LAT = 49.8153
_LU_CENTRE_LNG = 6.1296


class LuCarbuProvider(BaseProvider):
    """Fetch Luxembourg fuel prices by scraping carbu.com station listings."""

    COUNTRY = "LU"
    PROVIDER_KEY = "lu_carbu"
    LABEL = "carbu.com Luxembourg"
    CONFIG_MODE = "station_id"
    STATION_LOOKUP_MODE = "location_search"
    POLL_INTERVAL_SECONDS = 3600  # 1 hour, same as be_carbu on this host
    STATION_PAGE_URL: ClassVar[str] = "https://carbu.com/luxembourg"

    CAPABILITIES: ClassVar[frozenset[str]] = frozenset(
        {
            "unleaded",  # Super 95
            "premium_unleaded",  # Super 98
            "diesel",
            "lpg",
            "cng",
            "name",
            "address",
            "latitude",
            "longitude",
        }
    )

    STATION_ID_HINT = (
        "Enter the carbu.com station ID for your Luxembourg station.  "
        "Use the location search in the config flow to browse nearby stations "
        "and select yours — the ID is set automatically."
    )

    def __init__(
        self,
        station_id: str,
        latitude: float | None = None,
        longitude: float | None = None,
        radius_km: float | None = None,
    ) -> None:
        """Initialise the provider.

        Args:
            station_id:  carbu.com numeric station ID (e.g. "4373").
            latitude:    Search-centre latitude.
            longitude:   Search-centre longitude.
            radius_km:   Picker radius in kilometres (defaults to 10.0).
        """
        self._station_id = station_id
        self._latitude = latitude
        self._longitude = longitude
        self._radius_km = radius_km if radius_km is not None else _DEFAULT_RADIUS_KM
        # (lat, lng) → (town slug, postal code, area code)
        self._locations: dict[tuple[float, float], tuple[str, str, str]] = {}

    # ── Public interface ──────────────────────────────────────────────────────

    async def async_fetch(
        self,
        session: ClientSession,
        station_id: str,
    ) -> StationData:
        """Fetch all five fuel listings and return the configured station.

        Raises:
            ProviderError: Commune lookup failed, or the station ID is absent
                from every fuel listing.
        """
        location = await self._resolve_location(session, *self._search_centre())
        results = await asyncio.gather(
            *(
                self._fetch_fuel_stations(session, fuel_key, location)
                for fuel_key in _FUEL_SLUGS
            )
        )

        meta: dict[str, Any] | None = None
        prices: dict[str, float | None] = {}
        for fuel_key, stations in zip(_FUEL_SLUGS, results):
            record = _find_station(stations, station_id)
            if record is not None:
                prices[fuel_key] = record["price"]
                meta = meta or record

        if not any(results):
            raise ProviderError(
                "carbu.com Luxembourg returned no stations for any fuel; the "
                "site may be down."
            )
        if meta is None:
            raise ProviderError(
                f"Station ID '{station_id}' not found in carbu.com Luxembourg "
                "listings near the configured location.  Re-run the location "
                "search to find your station."
            )

        return {
            **{key: prices.get(key) for key in _FUEL_SLUGS},
            "name": meta["name"],
            "address": meta["address"],
            "latitude": meta["latitude"],
            "longitude": meta["longitude"],
        }

    async def async_fetch_station_name(
        self,
        session: ClientSession,
        station_id: str,
    ) -> str | None:
        """Return the station display name for the config flow, or None."""
        try:
            location = await self._resolve_location(session, *self._search_centre())
            for fuel_key in ("diesel", "unleaded"):
                stations = await self._fetch_fuel_stations(session, fuel_key, location)
                record = _find_station(stations, station_id)
                if record is not None:
                    return record["name"]
        except Exception as err:
            _LOGGER.debug("Failed to fetch station name for %s: %s", station_id, err)
        return None

    async def async_list_stations(
        self,
        session: ClientSession,
        **kwargs: Any,
    ) -> list[tuple[str, str]]:
        """Return (station_id, label) pairs within radius_km of lat/lng.

        Merges the Diesel and Super 95 listings (a station may sell only one).
        Empty list when lat/lng are missing or the lookup fails.
        """
        lat = kwargs.get("lat")
        lng = kwargs.get("lng")
        if lat is None or lng is None:
            return []
        _rk = kwargs.get("radius_km")
        radius_km = float(_rk if _rk is not None else self._radius_km)

        try:
            location = await self._resolve_location(session, lat, lng)
        except ProviderError as err:
            _LOGGER.debug("async_list_stations failed: %s", err)
            return []
        listings = await asyncio.gather(
            self._fetch_fuel_stations(session, "diesel", location),
            self._fetch_fuel_stations(session, "unleaded", location),
        )

        merged: dict[str, dict[str, Any]] = {}
        for stations in listings:
            for s in stations:
                merged.setdefault(s["station_id"], s)

        result: list[tuple[str, str]] = []
        for sid, s in merged.items():
            slat, slng = s["latitude"], s["longitude"]
            if (
                slat is not None
                and slng is not None
                and haversine_km(lat, lng, slat, slng) > radius_km
            ):
                continue
            name = s["name"] or "Unknown"
            address = f", {s['address']}" if s["address"] else ""
            result.append((sid, f"{name}{address} (#{sid[:8]})"))

        result.sort(key=lambda x: x[1].casefold())
        return result

    # ── Internal helpers ──────────────────────────────────────────────────────

    def _search_centre(self) -> tuple[float, float]:
        """Return the entry's lat/lng, or Luxembourg's centre when unset."""
        if self._latitude is None or self._longitude is None:
            return _LU_CENTRE_LAT, _LU_CENTRE_LNG
        return self._latitude, self._longitude

    async def _resolve_location(
        self, session: ClientSession, lat: float, lng: float
    ) -> tuple[str, str, str]:
        """Resolve lat/lng to the nearest carbu.com commune (town, pc, ac).

        Cached per instance.

        Raises:
            ProviderError: Request failed or no commune was returned.
        """
        if (lat, lng) in self._locations:
            return self._locations[lat, lng]
        params = {"SHRT": "1", "lat": str(lat), "lng": str(lng), "L": "fr"}
        try:
            async with session.get(
                be_carbu._LOCATION_URL,
                params=params,
                headers=_JSON_HEADERS,
                timeout=be_carbu._TIMEOUT,
            ) as resp:
                resp.raise_for_status()
                payload = await resp.json(content_type=None)
            entry = payload[0]
            location = (be_carbu._normalise_town(entry["n"]), entry["pc"], entry["ac"])
        except Exception as err:
            raise ProviderError(
                f"carbu.com Luxembourg location lookup failed: {type(err).__name__}"
            ) from err
        self._locations[lat, lng] = location
        return location

    async def _fetch_fuel_stations(
        self,
        session: ClientSession,
        fuel_key: str,
        location: tuple[str, str, str],
    ) -> list[dict[str, Any]]:
        """Fetch and parse one fuel listing page; empty list on any error."""
        slug = _FUEL_SLUGS[fuel_key]
        town, pc, ac = location
        url = _LISTING_URL.format(slug=slug, town=town, pc=pc, ac=ac)
        try:
            async with session.get(
                url, headers=_HEADERS, timeout=be_carbu._TIMEOUT
            ) as resp:
                resp.raise_for_status()
                html = await resp.text()
        except Exception as err:
            _LOGGER.debug(
                "Error fetching carbu.com LU listing slug=%s: %s",
                slug,
                type(err).__name__,
            )
            return []
        return be_carbu._parse_station_html(html, fuel_key)


def _find_station(
    stations: list[dict[str, Any]], station_id: str
) -> dict[str, Any] | None:
    """Return the parsed station matching station_id, or None."""
    return next((s for s in stations if s["station_id"] == station_id), None)
