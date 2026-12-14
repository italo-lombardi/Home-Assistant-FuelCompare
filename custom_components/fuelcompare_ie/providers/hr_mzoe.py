"""HRMzoeProvider — Croatian government fuel price data (mzoe-gor.hr).

Source: Ministry of Economy and Sustainable Development (MINGOR), Croatia.
Mandatory fuel price disclosure under Croatian law.
Endpoint: GET https://mzoe-gor.hr/data.gz — single hourly gzip JSON, no auth.
906 stations, all Croatian counties.

NOTE: The API has swapped lat/lng fields:
  - 'lat' field contains the LONGITUDE (e.g. 16.15)
  - 'long' field contains the LATITUDE (e.g. 45.79)
  This is corrected in _parse_station().

Fuel type mapping (vrsta_gorivas tip_goriva_id):
  1 = Benzinska goriva (petrol/unleaded)
  2 = Dizelska goriva (diesel)
  3 = Autoplin (LPG)
  7 = Struja (EV charging — not a fuel, excluded)
"""

from __future__ import annotations

import gzip
import json
import logging
from typing import Any, ClassVar

from aiohttp import ClientSession, ClientTimeout

from ..const import API_TIMEOUT, UA_HEADER
from .base import BaseProvider, ProviderError, StationData

_LOGGER = logging.getLogger(__name__)

_DATA_URL = "https://mzoe-gor.hr/data.gz"
_HEADERS: dict[str, str] = {
    "User-Agent": UA_HEADER,
    "Accept": "*/*",
    "Accept-Encoding": "gzip, deflate",
}
_TIMEOUT = ClientTimeout(total=API_TIMEOUT * 3)  # larger timeout for 906-station gzip

# tip_goriva_id values we map to StationData keys
_TIP_TO_KEY: dict[int, str] = {
    1: "unleaded",  # Benzinska goriva → unleaded/petrol
    2: "diesel",  # Dizelska goriva → diesel
    3: "lpg",  # Autoplin → LPG
}


class HRMzoeProvider(BaseProvider):
    """Fetch Croatian fuel prices from the government mzoe-gor.hr API.

    All 906 stations are returned in a single gzip request, so CONFIG_MODE
    is 'location' — the user picks their station from a county-filtered list.
    Station ID is the numeric mzoe-gor.hr internal station ID as a string.
    """

    COUNTRY = "HR"
    PROVIDER_KEY = "hr_mzoe"
    LABEL = "MINGOR (Croatia)"
    CONFIG_MODE = "station_id"
    STATION_LOOKUP_MODE = "county_search"
    POLL_INTERVAL_SECONDS = 3600  # updated hourly; align poll to :05 past the hour
    STATION_PAGE_URL: ClassVar[str] = "https://mzoe-gor.hr"
    STATION_PAGE_URL_TEMPLATE: ClassVar[str] = (
        "https://mzoe-gor.hr/cjenici-postaja/{station_id}"
    )

    CAPABILITIES: ClassVar[frozenset[str]] = frozenset(
        {
            "unleaded",
            "diesel",
            "lpg",
            "name",
            "brand",
            "county",
            "address",
            "latitude",
            "longitude",
        }
    )

    STATION_ID_HINT = (
        "Enter the station ID from the Croatian MINGOR fuel price register. "
        "Use the county selector to browse available stations."
    )

    def __init__(self, station_id: str, county: str | None = None) -> None:
        self._station_id = station_id
        self._county = county  # not used for fetching (national dump), stored for info

    # ── Public interface ──────────────────────────────────────────────────────

    async def async_fetch(
        self,
        session: ClientSession,
        station_id: str,
    ) -> StationData:
        """Fetch the full national dataset and return data for the configured station."""
        raw = await self._fetch_raw(session)
        station = _find_station_in_data(raw, station_id)
        if station is None:
            raise ProviderError(
                f"Station ID '{station_id}' not found in Croatian MINGOR dataset. "
                "Verify the station ID is correct."
            )
        return _parse_station(station, raw)

    async def async_fetch_station_name(
        self,
        session: ClientSession,
        station_id: str,
    ) -> str | None:
        """Return station name for the config flow."""
        try:
            raw = await self._fetch_raw(session)
            station = _find_station_in_data(raw, station_id)
            if station:
                return station.get("naziv") or None
        except Exception as err:
            _LOGGER.debug("Failed to fetch station name for %s: %s", station_id, err)
        return None

    async def async_list_stations(
        self,
        session: ClientSession,
        **kwargs: object,
    ) -> list[tuple[str, str]]:
        """Return (station_id, display_label) for all stations, optionally filtered by county.

        Args:
            county: Croatian county name (e.g. 'Grad Zagreb') or 'croatia' for all.
        """
        county_filter = str(kwargs.get("county", "croatia")).lower().replace(" ", "_")
        try:
            raw = await self._fetch_raw(session)
        except Exception as err:
            _LOGGER.debug("async_list_stations failed: %s", err)
            return []

        places = _county_by_place(raw)

        # Build operator/brand lookup
        brand_map = {o["id"]: o.get("naziv", "") for o in raw.get("obvezniks", [])}

        result: list[tuple[str, str]] = []
        for station in raw.get("postajas", []):
            sid = str(station.get("id", ""))
            if not sid:
                continue

            # County filter — exact match on normalized names (lowercase,
            # spaces→underscores). A station whose county can't be resolved is
            # kept in every county list: the setup form has no all-Croatia
            # option, so skipping it would make it impossible to pick.
            if county_filter != "croatia":
                station_county = _station_county(station, places)
                if (
                    station_county is not None
                    and station_county.lower().replace(" ", "_") != county_filter
                ):
                    continue

            name = station.get("naziv", "Unknown")
            brand = brand_map.get(station.get("obveznik_id"), "") or ""
            display_name = (
                f"{brand} — {name}"
                if brand and brand.lower() not in name.lower()
                else name
            )
            address = station.get("adresa", "") or ""
            label = f"{display_name}, {address} (#{sid[:8]})"
            result.append((sid, label))

        result.sort(key=lambda x: x[1])
        return result

    # ── Internal helpers ──────────────────────────────────────────────────────

    async def _fetch_raw(self, session: ClientSession) -> dict[str, Any]:
        """Fetch and decompress the mzoe-gor.hr data.gz file."""
        async with session.get(_DATA_URL, headers=_HEADERS, timeout=_TIMEOUT) as resp:
            resp.raise_for_status()
            compressed = await resp.read()

        try:
            return json.loads(gzip.decompress(compressed))
        except (gzip.BadGzipFile, OSError, ValueError) as err:
            raise ProviderError(
                f"Failed to decompress/parse mzoe-gor.hr response: {err}"
            ) from err


# ── Module-level helpers ──────────────────────────────────────────────────────


def _find_station_in_data(raw: dict, station_id: str) -> dict | None:
    """Find a station by numeric string ID in the raw dataset."""
    for station in raw.get("postajas", []):
        if str(station.get("id", "")) == station_id:
            return station
    return None


# ponytail: fixed ceiling. Real EUR/L prices sit ~1.0-2.3; ~30 stations still
# publish years-old kuna-scale values (7.8-14.8, LPG 3.5-8.0) plus garbage
# (166, 536). A kuna value is stale, so drop it rather than convert it.
# Raise the ceiling if real prices ever approach 3 EUR/L.
_MAX_PLAUSIBLE_EUR = 3.0


def _county_by_place(raw: dict) -> dict[str, str]:
    """Map an upper-cased place name to its county name.

    Stations carry only a place name (``mjesto``); the county is reached via
    naselje (settlement) -> opcina_grad (municipality) -> zupanija (county).
    A place name shared by settlements in different counties is left out, so
    those stations get no county rather than a wrong one.
    """
    counties = {z["id"]: z.get("naziv", "") for z in raw.get("zupanijas", [])}
    municipality_county = {
        o["id"]: o.get("zupanija_id") for o in raw.get("opcina_grads", [])
    }
    candidates: dict[str, set[str]] = {}
    for settlement in raw.get("naseljes", []):
        county = counties.get(municipality_county.get(settlement.get("opcina_grad_id")))
        name = (settlement.get("ime") or "").upper()
        if county and name:
            candidates.setdefault(name, set()).add(county)
    return {name: next(iter(c)) for name, c in candidates.items() if len(c) == 1}


def _station_county(station: dict, places: dict[str, str]) -> str | None:
    """Return the station's county name, or None if it can't be resolved."""
    return places.get((station.get("mjesto") or "").upper())


def _extract_prices(
    station: dict,
    vrsta_tip: dict[int, int],
    gorivo_vrsta: dict[int, int],
) -> dict[str, float | None]:
    """Extract normalised fuel prices from a station's cjenici (price list)."""
    prices: dict[str, list[float]] = {}
    for entry in station.get("cjenici", []):
        gorivo_id = entry.get("gorivo_id")
        cijena = entry.get("cijena")
        if gorivo_id is None or cijena is None:
            continue
        vrsta_id = gorivo_vrsta.get(gorivo_id)
        if vrsta_id is None:
            continue
        tip_id = vrsta_tip.get(vrsta_id)
        key = _TIP_TO_KEY.get(tip_id or 0)
        if key is None:
            continue
        try:
            price = float(cijena)
            if 0 < price <= _MAX_PLAUSIBLE_EUR:
                prices.setdefault(key, []).append(price)
        except (ValueError, TypeError):
            pass

    # Average multiple brands of same type, then return best (cheapest)
    return {k: round(min(v), 3) for k, v in prices.items()}


def _parse_station(station: dict, raw: dict) -> StationData:
    """Build StationData from a raw station dict.

    IMPORTANT: lat/lng fields are swapped in the source data:
      station['lat']  → actual longitude
      station['long'] → actual latitude
    """
    vrsta_tip = {v["id"]: v["tip_goriva_id"] for v in raw.get("vrsta_gorivas", [])}
    gorivo_vrsta = {g["id"]: g["vrsta_goriva_id"] for g in raw.get("gorivos", [])}
    brand_map = {o["id"]: o.get("naziv", "") for o in raw.get("obvezniks", [])}

    prices = _extract_prices(station, vrsta_tip, gorivo_vrsta)

    # lat/lng fields are swapped — correct them
    raw_lat = station.get("long")  # 'long' actually holds latitude
    raw_lng = station.get("lat")  # 'lat' actually holds longitude
    try:
        latitude: float | None = float(raw_lat) if raw_lat is not None else None
    except (ValueError, TypeError):
        latitude = None
    try:
        longitude: float | None = float(raw_lng) if raw_lng is not None else None
    except (ValueError, TypeError):
        longitude = None

    brand = brand_map.get(station.get("obveznik_id"), "") or None
    county = _station_county(station, _county_by_place(raw))

    name = station.get("naziv") or None

    return {
        "unleaded": prices.get("unleaded"),
        "diesel": prices.get("diesel"),
        "lpg": prices.get("lpg"),
        "name": name,
        "brand": brand,
        "county": county,
        "address": station.get("adresa") or None,
        "latitude": latitude,
        "longitude": longitude,
        "source_station_id": str(station.get("id", "")),
    }
