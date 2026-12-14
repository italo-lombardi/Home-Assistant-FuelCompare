"""ClCopecProvider — Chilean per-station fuel prices from Copec's station feed.

Source: Copec S.A. station locator backend, no API key:

  GET https://integracion.copec.cl/stations?codEs=-1&company=-1&region=-1&comuna=-1

One request returns every service station in Chile (~1900, all brands: COPEC,
SHELL, ARAMCO, unbranded, ...) as a JSON list, ~1.5 MB::

    [{"CodEs": "10004", "Compania": "COPEC", "Comuna": "Antofagasta",
      "Direccion": "Av. Antonio Rendic N° 3855", "Region": "ANTOFAGASTA",
      "Latitud": "-23.63", "Longitud": "-70.38",
      "Prices": [{"CodPro": "1", "Producto": "Gasolina 93",
                  "Precio": "1638", "Fecha": "2026-12-14"}, ...], ...}, ...]

Prices are whole Chilean pesos (CLP) per litre — no cents conversion. Values
outside 300-5000 CLP/L are placeholders (1, 100000, ...) and are dropped.
``Fecha`` is a date only; it is reported as midnight Chile time.

Fuel mapping (``CodPro``), shared with cl_cne:
  1  Gasolina 93 → unleaded           (base grade)
  7  Gasolina 95 → products["Gasolina 95"]  (mid grade, own sensor)
  2  Gasolina 97 → premium_unleaded   (top grade)
  3  Diesel      → diesel
  4  Kerosene    → kerosene
  20 Bluemax     → adblue
GNC (per m³) and GLP (always 0 in the feed) and the "Descuento" pseudo product
are skipped. 95 is not ``premium_unleaded_98`` (that sensor is named "98").

The feed is downloaded at most hourly and parsed in a worker thread; the result
is shared at module level by every entry and the config-flow picker.

Terms: the endpoint is undocumented. Copec's website terms
(ww2.copec.cl/personas/terminos-y-condiciones) allow personal, informational,
non-commercial use; the app terms forbid automated extraction from the app.
"""

from __future__ import annotations

import asyncio
import json
import logging
import time
from datetime import datetime
from typing import Any, ClassVar
from zoneinfo import ZoneInfo

from aiohttp import ClientError, ClientResponseError, ClientSession, ClientTimeout

from ..const import API_TIMEOUT, UA_HEADER
from ._geo import filter_within_radius
from .base import BaseProvider, ProviderError, StationData

_LOGGER = logging.getLogger(__name__)

_URL = "https://integracion.copec.cl/stations"
_PARAMS = {"codEs": "-1", "company": "-1", "region": "-1", "comuna": "-1"}
_HEADERS = {"User-Agent": UA_HEADER, "Accept": "application/json"}
_TIMEOUT = ClientTimeout(total=API_TIMEOUT * 3)  # ~1.5 MB body
_TZ = ZoneInfo("America/Santiago")

# Plausible CLP-per-litre range. The feed carries placeholder prices (1, 2,
# 183, 10970, 100000) at some stations; those must not become sensor values.
_PRICE_MIN = 300.0
_PRICE_MAX = 5000.0

# Product name for the mid grade, shared with cl_cne so both name it the same.
GASOLINA_95 = "Gasolina 95"

_CODPRO_KEYS: dict[str, str] = {
    "1": "unleaded",
    "7": GASOLINA_95,
    "2": "premium_unleaded",
    "3": "diesel",
    "4": "kerosene",
    "20": "adblue",
}

_CACHE_TTL = 3600
_cache: tuple[float, dict[str, StationData]] | None = None
_lock = asyncio.Lock()
# Monotonic time of the last failed download: while recent, callers fail fast
# instead of each queueing on _lock for another full request timeout.
_failed_at: float | None = None
_FAIL_FAST_SECONDS = 300


def parse_price(raw: Any) -> float | None:
    """Parse a CLP-per-litre price string to a float, or None if implausible."""
    try:
        value = float(raw)
    except (TypeError, ValueError):
        return None
    return value if _PRICE_MIN <= value <= _PRICE_MAX else None


def _chile_midnight(raw: Any) -> str | None:
    """'2026-12-14' → ISO timestamp of that day's midnight in Chile, or None."""
    try:
        return datetime.fromisoformat(raw).replace(tzinfo=_TZ).isoformat()
    except (TypeError, ValueError):
        return None


def parse_coord(raw: Any) -> float | None:
    """Parse a coordinate string to float, or None."""
    try:
        return float(raw)
    except (TypeError, ValueError):
        return None


def station_data(
    code_keys: dict[str, str],
    prices: dict[str, float],
    lastupdated: str | None,
    *,
    brand: str | None,
    address: str | None,
    county: str | None,
    latitude: float | None,
    longitude: float | None,
    source_station_id: str,
) -> StationData:
    """Build the StationData dict shared by cl_copec and cl_cne.

    One price key per fuel the source maps in ``code_keys`` (so each provider
    returns only its own CAPABILITIES); Gasolina 95 goes into ``products``.
    """
    gas95 = prices.get(GASOLINA_95)
    return {  # type: ignore[return-value]
        **{key: prices.get(key) for key in code_keys.values() if key != GASOLINA_95},
        "products": {GASOLINA_95: gas95} if gas95 is not None else None,
        "name": " ".join(p for p in (brand, address) if p) or None,
        "brand": brand,
        "address": address,
        "county": county,
        "latitude": latitude,
        "longitude": longitude,
        "lastupdated": lastupdated,
        "source_station_id": source_station_id,
    }


def _parse(raw: bytes) -> dict[str, StationData]:
    """Parse the feed → {CodEs: StationData}. Sync: runs in a worker thread."""
    try:
        rows = json.loads(raw)
    except ValueError as err:
        raise ProviderError("Copec station feed returned non-JSON data.") from err
    if not isinstance(rows, list):
        raise ProviderError("Copec station feed changed shape (expected a list).")

    stations: dict[str, StationData] = {}
    for row in rows:
        if not isinstance(row, dict) or not row.get("CodEs"):
            continue
        prices: dict[str, float] = {}
        dates: list[str] = []
        items = row.get("Prices")
        for item in items if isinstance(items, list) else []:
            if not isinstance(item, dict):
                continue
            key = _CODPRO_KEYS.get(str(item.get("CodPro")))
            price = parse_price(item.get("Precio"))
            if key is None or price is None:
                continue
            prices[key] = price
            if stamp := _chile_midnight(item.get("Fecha")):
                dates.append(stamp)
        sid = str(row["CodEs"])
        stations[sid] = station_data(
            _CODPRO_KEYS,
            prices,
            max(dates) if dates else None,
            brand=row.get("Compania") or None,
            address=row.get("Direccion") or None,
            county=row.get("Comuna") or None,
            latitude=parse_coord(row.get("Latitud")),
            longitude=parse_coord(row.get("Longitud")),
            source_station_id=sid,
        )
    if not stations:
        raise ProviderError("Copec station feed returned no stations.")
    return stations


def station_label(sid: str, station: StationData) -> str:
    """Picker label: 'BRAND Address, Comuna (#id)'."""
    label = station.get("name") or f"Station {sid}"
    if station.get("county"):
        label = f"{label}, {station['county']}"
    return f"{label} (#{sid})"


def stations_near(
    stations: dict[str, StationData], lat: float, lng: float, radius_km: float
) -> list[tuple[str, str]]:
    """(id, label) pairs for stations within radius_km of (lat, lng)."""
    kept = filter_within_radius(stations.items(), lat, lng, radius_km)
    return [(sid, station_label(sid, st)) for sid, st in kept]


async def _stations(session: ClientSession) -> dict[str, StationData]:
    """Return the parsed feed, downloading it at most once per _CACHE_TTL."""
    global _cache, _failed_at
    async with _lock:
        now = time.monotonic()
        if _cache is not None and now - _cache[0] < _CACHE_TTL:
            return _cache[1]
        if _failed_at is not None and now - _failed_at < _FAIL_FAST_SECONDS:
            raise ProviderError("Copec station feed unavailable (recent failure).")
        try:
            async with session.get(
                _URL, params=_PARAMS, headers=_HEADERS, timeout=_TIMEOUT
            ) as resp:
                resp.raise_for_status()
                raw = await resp.read()
            stations = await asyncio.to_thread(_parse, raw)
        except ClientResponseError as err:
            _failed_at = time.monotonic()
            raise ProviderError(
                f"Copec station feed returned HTTP {err.status}."
            ) from err
        except (ClientError, TimeoutError, ProviderError):
            _failed_at = time.monotonic()
            raise
        _failed_at = None
        _cache = (time.monotonic(), stations)
        return stations


class ClCopecProvider(BaseProvider):
    """Chilean per-station prices (all brands) from Copec's station feed."""

    COUNTRY = "CL"
    PROVIDER_KEY = "cl_copec"
    LABEL = "Copec station feed (Chile)"
    CONFIG_MODE = "station_id"
    STATION_LOOKUP_MODE = "location_search"
    STATION_PAGE_URL: ClassVar[str] = "https://ww2.copec.cl/personas/estaciones"
    POLL_INTERVAL_SECONDS = _CACHE_TTL
    CURRENCY: ClassVar[str] = "$"

    CAPABILITIES: ClassVar[frozenset[str]] = frozenset(
        {
            "unleaded",
            "premium_unleaded",
            "diesel",
            "kerosene",
            "adblue",
            "products",
            "name",
            "brand",
            "address",
            "county",
            "latitude",
            "longitude",
            "lastupdated",
        }
    )

    STATION_ID_HINT = (
        "Enter the Copec station code (CodEs). Use the location search in the "
        "config flow to find nearby stations and pick one."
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

    async def async_fetch(self, session: ClientSession, station_id: str) -> StationData:
        """Return the station with code ``station_id`` from the shared feed."""
        station = (await _stations(session)).get(station_id)
        if station is None:
            raise ProviderError(
                f"Copec station '{station_id}' not found in the feed. "
                "Pick it again via the config-flow location search."
            )
        return dict(station)

    async def async_fetch_station_name(
        self, session: ClientSession, station_id: str
    ) -> str | None:
        """Return the station name for the config flow, or None."""
        try:
            station = (await _stations(session)).get(station_id)
        except Exception as err:
            _LOGGER.debug("Copec station-name lookup failed: %s", err)
            return None
        return station.get("name") if station else None

    async def async_list_stations(
        self, session: ClientSession, **kwargs: Any
    ) -> list[tuple[str, str]]:
        """Return (station code, label) pairs within the radius."""
        lat = kwargs.get("lat", self._latitude)
        lng = kwargs.get("lng", self._longitude)
        radius_km = float(kwargs.get("radius_km") or self._radius_km)
        if lat is None or lng is None:
            return []
        try:
            stations = await _stations(session)
        except Exception as err:
            _LOGGER.debug("Copec station list failed: %s", err)
            return []
        return stations_near(stations, lat, lng, radius_km)
