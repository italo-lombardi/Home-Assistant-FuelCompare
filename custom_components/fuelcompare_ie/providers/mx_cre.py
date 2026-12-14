"""MxCreProvider — Mexican fuel prices from the CRE open-data feeds.

Source: Comisión Reguladora de Energía (CRE), the Mexican energy regulator.
Two public XML feeds, no API key:

  GET https://publicacionexterna.azurewebsites.net/publicaciones/places
      <places><place place_id="2039">
        <name>…</name><cre_id>…</cre_id>
        <location><x>LNG</x><y>LAT</y></location>
      </place>…</places>

  GET https://publicacionexterna.azurewebsites.net/publicaciones/prices
      <places><place place_id="11703">
        <gas_price type="regular">22.95</gas_price>
        <gas_price type="premium">27.9</gas_price>
        <gas_price type="diesel">27</gas_price>
      </place>…</places>

``places`` carries station metadata + coordinates; ``prices`` carries the
per-station fuel prices. They are joined on ``place_id``. A place_id may appear
in more than one ``<place>`` block in the prices feed (one block per fuel), so
prices are aggregated per place_id.

Fuel mapping (MXN per litre, already in currency/litre — no cents conversion):
  regular → unleaded
  premium → premium_unleaded
  diesel  → diesel

STATION_LOOKUP_MODE = "location_search":
  async_list_stations downloads both feeds, joins, haversine-filters to the
  configured radius, and returns nearby stations.

CONFIG_MODE = "station_id":
  station_id is the CRE ``place_id`` (integer as string). async_fetch joins the
  feeds and returns the matching station.

POLL_INTERVAL_SECONDS = 3600 (feeds update a few times a day).
    STATION_PAGE_URL: ClassVar[str] = "https://www.gob.mx/cre"
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any, ClassVar
from xml.etree import ElementTree as ET

from aiohttp import ClientSession, ClientTimeout

from ..const import API_TIMEOUT, UA_HEADER
from ._geo import filter_within_radius
from .base import BaseProvider, ProviderError, StationData

_LOGGER = logging.getLogger(__name__)

# XML safety: xml.etree.ElementTree is protected against the billion-laughs
# entity-expansion attack since Python 3.8 and does not resolve external
# entities (no XXE). The CRE feeds are a trusted government HTTPS source.

_PLACES_URL = "https://publicacionexterna.azurewebsites.net/publicaciones/places"
_PRICES_URL = "https://publicacionexterna.azurewebsites.net/publicaciones/prices"

# Feeds are multi-MB; allow extra time.
_TIMEOUT = ClientTimeout(total=API_TIMEOUT * 3)

_HEADERS: dict[str, str] = {
    "User-Agent": UA_HEADER,
    "Accept": "text/xml,application/xml,*/*",
}

# CRE gas_price type → StationData fuel key.
_FUEL_TYPE_KEYS: dict[str, str] = {
    "regular": "unleaded",
    "premium": "premium_unleaded",
    "diesel": "diesel",
}


def _parse_price(raw: str | None) -> float | None:
    """Parse a CRE price string (MXN/litre) to a positive float, or None."""
    if raw is None:
        return None
    try:
        value = float(raw)
    except (ValueError, TypeError):
        return None
    if value <= 0:
        return None
    return round(value, 3)


def _parse_coord(raw: str | None) -> float | None:
    """Parse a coordinate string to float, or None."""
    if raw is None:
        return None
    try:
        return float(raw)
    except (ValueError, TypeError):
        return None


def _parse_places(raw_bytes: bytes) -> dict[str, dict[str, Any]]:
    """Parse the places feed → {place_id: {name, latitude, longitude, cre_id}}."""
    try:
        root = ET.fromstring(raw_bytes)
    except ET.ParseError as err:
        _LOGGER.debug("Failed to parse CRE places XML: %s", err)
        return {}

    places: dict[str, dict[str, Any]] = {}
    for place in root.findall("place"):
        pid = place.get("place_id")
        if not pid:
            continue
        name_el = place.find("name")
        cre_el = place.find("cre_id")
        loc = place.find("location")
        lat = lng = None
        if loc is not None:
            x = loc.find("x")
            y = loc.find("y")
            lng = _parse_coord(x.text if x is not None else None)
            lat = _parse_coord(y.text if y is not None else None)
        places[pid] = {
            "name": (
                name_el.text.strip() if name_el is not None and name_el.text else None
            ),
            "cre_id": (
                cre_el.text.strip() if cre_el is not None and cre_el.text else None
            ),
            "latitude": lat,
            "longitude": lng,
        }
    return places


def _parse_prices(raw_bytes: bytes) -> dict[str, dict[str, float]]:
    """Parse the prices feed → {place_id: {fuel_key: price}}.

    A place_id may span several <place> blocks (one per fuel); all are merged.
    """
    try:
        root = ET.fromstring(raw_bytes)
    except ET.ParseError as err:
        _LOGGER.debug("Failed to parse CRE prices XML: %s", err)
        return {}

    prices: dict[str, dict[str, float]] = {}
    for place in root.findall("place"):
        pid = place.get("place_id")
        if not pid:
            continue
        bucket = prices.setdefault(pid, {})
        for gp in place.findall("gas_price"):
            fuel_key = _FUEL_TYPE_KEYS.get((gp.get("type") or "").lower())
            if fuel_key is None or fuel_key in bucket:
                continue
            price = _parse_price(gp.text)
            if price is not None:
                bucket[fuel_key] = price
    return prices


def _parse_feeds(
    places_raw: bytes, prices_raw: bytes
) -> tuple[dict[str, dict[str, Any]], dict[str, dict[str, float]]]:
    """Parse both feeds; sync so it can run in a worker thread."""
    return _parse_places(places_raw), _parse_prices(prices_raw)


def _build_station(
    place: dict[str, Any], prices: dict[str, float], place_id: str
) -> StationData:
    """Join one place's metadata with its prices into a StationData dict."""
    return {
        "unleaded": prices.get("unleaded"),
        "premium_unleaded": prices.get("premium_unleaded"),
        "diesel": prices.get("diesel"),
        "name": place.get("name"),
        "brand": place.get("name"),
        "latitude": place.get("latitude"),
        "longitude": place.get("longitude"),
        "source_station_id": place_id,
    }


class MxCreProvider(BaseProvider):
    """Fetch Mexican fuel prices from the CRE open-data XML feeds.

    Both feeds (~12 000 stations total) are downloaded per poll cycle and
    joined on ``place_id``. Stations are identified by their CRE ``place_id``.
    """

    COUNTRY = "MX"
    PROVIDER_KEY = "mx_cre"
    LABEL = "CRE (Mexico)"
    CONFIG_MODE = "station_id"
    STATION_LOOKUP_MODE = "location_search"
    STATION_PAGE_URL: ClassVar[str] = "https://www.gob.mx/cre"
    POLL_INTERVAL_SECONDS = 3600
    CURRENCY: ClassVar[str] = "$"

    CAPABILITIES: ClassVar[frozenset[str]] = frozenset(
        {
            "unleaded",
            "premium_unleaded",
            "diesel",
            "name",
            "brand",
            "latitude",
            "longitude",
        }
    )

    STATION_ID_HINT = (
        "Enter the CRE place_id (integer) for your station. Use the location "
        "search in the config flow to find nearby stations and pick one."
    )

    def __init__(
        self,
        station_id: str,
        latitude: float | None = None,
        longitude: float | None = None,
        radius_km: float | None = None,
    ) -> None:
        self._station_id = station_id
        self._latitude = latitude
        self._longitude = longitude
        self._radius_km = radius_km if radius_km is not None else 10.0

    # ── Public interface ──────────────────────────────────────────────────────

    async def async_fetch(self, session: ClientSession, station_id: str) -> StationData:
        """Join the CRE feeds and return the station matching place_id."""
        places, prices = await self._fetch_feeds(session)
        place = places.get(station_id)
        if place is None:
            raise ProviderError(
                f"CRE place_id '{station_id}' not found in the places feed. "
                "Verify the id via the config-flow location search."
            )
        return _build_station(place, prices.get(station_id, {}), station_id)

    async def async_fetch_station_name(
        self, session: ClientSession, station_id: str
    ) -> str | None:
        """Return the station name for the config flow, or None."""
        try:
            places, _ = await self._fetch_feeds(session)
            place = places.get(station_id)
            if place:
                return place.get("name") or None
        except Exception as err:
            _LOGGER.debug("CRE station-name lookup failed for %s: %s", station_id, err)
        return None

    async def async_list_stations(
        self, session: ClientSession, **kwargs: Any
    ) -> list[tuple[str, str]]:
        """Return (place_id, label) pairs within radius, sorted by label."""
        lat = kwargs["lat"] if kwargs.get("lat") is not None else self._latitude
        lng = kwargs["lng"] if kwargs.get("lng") is not None else self._longitude
        radius_km = (
            float(kwargs["radius_km"])
            if kwargs.get("radius_km") is not None
            else float(self._radius_km)
        )
        if lat is None or lng is None:
            return []

        try:
            places, _ = await self._fetch_feeds(session)
        except Exception as err:
            _LOGGER.debug("CRE async_list_stations fetch failed: %s", err)
            return []

        # (place_id, {latitude, longitude, ...}) → haversine filter.
        candidates = [
            (
                pid,
                {
                    "latitude": p["latitude"],
                    "longitude": p["longitude"],
                    "name": p["name"],
                },
            )
            for pid, p in places.items()
            if p.get("latitude") is not None and p.get("longitude") is not None
        ]
        kept = filter_within_radius(candidates, lat, lng, radius_km)

        result: list[tuple[str, str]] = []
        for pid, meta in kept:
            name = meta.get("name") or f"Station {pid}"
            result.append((pid, f"{name} (#{pid})"))
        result.sort(key=lambda x: x[1].lower())
        return result

    # ── Internal helpers ──────────────────────────────────────────────────────

    async def _fetch_feeds(
        self, session: ClientSession
    ) -> tuple[dict[str, dict[str, Any]], dict[str, dict[str, float]]]:
        """Download and parse both CRE feeds. Raises ProviderError if places
        is empty/unparseable (prices alone cannot locate a station).

        Parsing (~13k-station XML) runs in a worker thread so the event loop
        is not blocked."""
        places_raw = await self._get(session, _PLACES_URL)
        prices_raw = await self._get(session, _PRICES_URL)
        places, prices = await asyncio.to_thread(_parse_feeds, places_raw, prices_raw)
        if not places:
            raise ProviderError(
                "CRE places feed returned no stations (empty or unparseable)."
            )
        return places, prices

    async def _get(self, session: ClientSession, url: str) -> bytes:
        async with session.get(url, headers=_HEADERS, timeout=_TIMEOUT) as resp:
            resp.raise_for_status()
            return await resp.read()
