"""RoMonitorulPreturilorProvider — Romanian fuel prices from Monitorul Prețurilor.

Source: Consiliul Concurenței (Romanian Competition Council), the official
fuel-price monitor at monitorulpreturilor.info. Public, keyless.

The service is organised by UAT (unitate administrativ-teritorială — a
Romanian administrative locality), NOT by free coordinates: there is no
all-country station dump and no coordinate → station endpoint. So the config
flow uses a *locality-name* search:

  1. GET /pmonsvc/Gas/GetUATByName?uatname=<text>
       → <UATs><UAT><Id>179132</Id><Name>...Bucureşti...</Name>...</UAT>...
     Resolves a typed locality name to one or more UAT ids (capped substring
     match — an empty query returns nothing, so a name is required).

  2. GET /pmonsvc/Gas/GetGasItemsByUat?UatId=<id>&CSVGasCatalogProductIds=<pid>
       → <GasItems>
            <Stations><GasStation><Id>041B11</Id><Name/><Network><Name/></Network>
              <Addr><Addrstring/><Location><Lat/><Lon/></Location></Addr>
              <Updatedate>dd/MM/yyyy HH:mm </Updatedate></GasStation>…</Stations>
            <Products><GasProduct><Catprod><Id>11</Id></Catprod>
              <Price>8.92</Price><Stationid>R1008</Stationid></GasProduct>…</Products>
          </GasItems>
     Returns every station in that UAT plus a price list. The endpoint honours
     only ONE product id per request (a repeated CSVGasCatalogProductIds
     parameter is ignored past the first), so one GET is made per fuel and the
     results are merged on Stationid. Prices are joined to stations via
     ``GasProduct.Stationid == GasStation.Id``.

Because a station is only reachable through its UAT, the UAT id is encoded into
the stored station_id as ``"<uatid>:<stationid>"`` (the picker owns the uid
format). ``async_fetch`` splits it back out to re-query the UAT.

Fuel catalogue ids (from /pmonsvc/Gas/GetGasProductsFromCatalog):
  11 Benzină standard  → unleaded
  12 Benzină premium   → premium_unleaded
  21 Motorină standard → diesel
  22 Motorină premium  → premium_diesel
  31 GPL               → lpg
  41 Electric          → skipped (no fuel-price key)

Prices are already in RON/litre — no conversion.

POLL_INTERVAL_SECONDS = 3600.
"""

from __future__ import annotations

import logging
from typing import Any, ClassVar
from urllib.parse import quote, urlparse
from xml.etree import ElementTree as ET

from aiohttp import ClientSession, ClientTimeout

from ..const import API_TIMEOUT, UA_HEADER
from .base import BaseProvider, ProviderError, StationData

_LOGGER = logging.getLogger(__name__)

# XML safety: xml.etree.ElementTree is protected against the billion-laughs
# entity-expansion attack since Python 3.8 and does not resolve external
# entities (no XXE). The Monitorul Prețurilor feeds are a trusted government
# HTTPS source.

# Apex host only — the www. host 301-redirects and strips the request path.
_BASE_URL = "https://monitorulpreturilor.info/pmonsvc/Gas"
_UAT_URL = f"{_BASE_URL}/GetUATByName"
_ITEMS_URL = f"{_BASE_URL}/GetGasItemsByUat"
# The only host _get will fetch from. URLs are built from _BASE_URL today, but
# pin the host in _get so a future caller passing a derived URL cannot be
# steered off-host (SSRF guard, matching ad_govern / se_bensinpriser).
_EXPECTED_HOST = "monitorulpreturilor.info"

# Datacontract XML namespace on every element in the responses.
_NS = "{http://schemas.datacontract.org/2004/07/pmonsvc.Models.Protos}"

_TIMEOUT = ClientTimeout(total=API_TIMEOUT * 2)

_HEADERS: dict[str, str] = {
    "User-Agent": UA_HEADER,
    "Accept": "text/xml,application/xml,*/*",
}

# Catalogue product id → StationData fuel key. 41 (electric) is intentionally
# absent — there is no matching price key. Order defines the GET sequence.
_PRODUCT_KEYS: tuple[tuple[str, str], ...] = (
    ("11", "unleaded"),
    ("12", "premium_unleaded"),
    ("21", "diesel"),
    ("22", "premium_diesel"),
    ("31", "lpg"),
)


def _text(el: ET.Element | None, *path: str) -> str | None:
    """Return the stripped text at a namespaced child path, or None."""
    for part in path:
        if el is None:
            return None
        el = el.find(f"{_NS}{part}")
    if el is None or el.text is None:
        return None
    text = el.text.strip()
    return text or None


def _parse_price(raw: str | None) -> float | None:
    """Parse a RON/litre price string to a positive float, or None."""
    if raw is None:
        return None
    try:
        value = float(raw)
    except (ValueError, TypeError):
        return None
    if value <= 0:
        return None
    return round(value, 3)


def _parse_float(raw: str | None) -> float | None:
    """Parse a coordinate string to float, or None."""
    if raw is None:
        return None
    try:
        return float(raw)
    except (ValueError, TypeError):
        return None


def _split_station_id(station_id: str) -> tuple[str | None, str]:
    """Split a stored ``"<uatid>:<stationid>"`` id into (uatid, stationid).

    A bare id without a colon (e.g. a hand-typed station id) returns
    (None, station_id) so the caller can surface a clear error.
    """
    uatid, sep, sid = station_id.partition(":")
    if not sep:
        return None, station_id
    return uatid or None, sid


def _parse_uats(raw_bytes: bytes) -> list[tuple[str, str]]:
    """Parse the GetUATByName feed → list of (uat_id, uat_name)."""
    try:
        root = ET.fromstring(raw_bytes)
    except ET.ParseError as err:
        _LOGGER.debug("Failed to parse RO UAT XML: %s", err)
        return []
    uats: list[tuple[str, str]] = []
    # UATs are wrapped in an <Items> element: <UATs><Items><UAT>…</UAT></Items>.
    items = root.find(f"{_NS}Items")
    for uat in items.findall(f"{_NS}UAT") if items is not None else []:
        uid = _text(uat, "Id")
        name = _text(uat, "Name") or ""
        if uid:
            uats.append((uid, name))
    return uats


def _parse_items(
    raw_bytes: bytes,
) -> tuple[dict[str, dict[str, Any]], dict[str, float]]:
    """Parse one GetGasItemsByUat response (one fuel category).

    Returns ``(stations, prices)`` where ``stations`` maps station id → metadata
    and ``prices`` maps station id → the price in this response.
    """
    try:
        root = ET.fromstring(raw_bytes)
    except ET.ParseError as err:
        _LOGGER.debug("Failed to parse RO items XML: %s", err)
        return {}, {}

    stations: dict[str, dict[str, Any]] = {}
    station_root = root.find(f"{_NS}Stations")
    for st in (
        station_root.findall(f"{_NS}GasStation") if station_root is not None else []
    ):
        sid = _text(st, "Id")
        if not sid:
            continue
        stations[sid] = {
            "name": _text(st, "Name"),
            "brand": _text(st, "Network", "Name"),
            "address": _text(st, "Addr", "Addrstring"),
            "latitude": _parse_float(_text(st, "Addr", "Location", "Lat")),
            "longitude": _parse_float(_text(st, "Addr", "Location", "Lon")),
        }

    prices: dict[str, float] = {}
    product_root = root.find(f"{_NS}Products")
    for gp in (
        product_root.findall(f"{_NS}GasProduct") if product_root is not None else []
    ):
        sid = _text(gp, "Stationid")
        if not sid or sid in prices:
            continue
        price = _parse_price(_text(gp, "Price"))
        if price is not None:
            prices[sid] = price
    return stations, prices


class RoMonitorulPreturilorProvider(BaseProvider):
    """Fetch Romanian fuel prices from the Monitorul Prețurilor service.

    Stations are reached per-UAT (locality); the stored station_id encodes the
    UAT as ``"<uatid>:<stationid>"``. One GET per fuel category is merged into a
    single station view.
    """

    COUNTRY = "RO"
    PROVIDER_KEY = "ro_monitorulpreturilor"
    LABEL = "Monitorul Prețurilor (Romania)"
    CONFIG_MODE = "station_id"
    # Locality-name search: the config flow shows a free-text locality field for
    # RO (no fixed county list), and async_list_stations resolves it via
    # GetUATByName. There is no coordinate → station path on this service.
    STATION_LOOKUP_MODE = "county_search"
    STATION_PAGE_URL: ClassVar[str] = "https://monitorulpreturilor.info"
    POLL_INTERVAL_SECONDS = 3600
    CURRENCY: ClassVar[str] = "lei"

    CAPABILITIES: ClassVar[frozenset[str]] = frozenset(
        {
            "unleaded",
            "premium_unleaded",
            "diesel",
            "premium_diesel",
            "lpg",
            "name",
            "brand",
            "address",
            "latitude",
            "longitude",
        }
    )

    STATION_ID_HINT = (
        "Use the locality search in the config flow: type a Romanian locality "
        "name (e.g. Bucuresti, Cluj-Napoca) and pick your station from the list."
    )

    def __init__(self, station_id: str, county: str | None = None) -> None:
        self._station_id = station_id
        self._county = county  # typed locality name, used by async_list_stations

    # ── Public interface ──────────────────────────────────────────────────────

    async def async_fetch(self, session: ClientSession, station_id: str) -> StationData:
        """Return the station matching the stored ``"<uatid>:<stationid>"`` id."""
        uatid, sid = _split_station_id(station_id)
        if uatid is None:
            raise ProviderError(
                f"Romanian station id '{station_id}' is missing its locality "
                "prefix. Re-add the station via the config-flow locality search."
            )
        stations, prices = await self._fetch_uat(session, uatid)
        meta = stations.get(sid)
        if meta is None:
            raise ProviderError(
                f"Station '{sid}' not found in Romanian locality {uatid}. "
                "Re-add it via the config-flow locality search."
            )
        data: StationData = {
            "unleaded": None,
            "premium_unleaded": None,
            "diesel": None,
            "premium_diesel": None,
            "lpg": None,
            "name": meta.get("name"),
            "brand": meta.get("brand"),
            "address": meta.get("address"),
            "latitude": meta.get("latitude"),
            "longitude": meta.get("longitude"),
            "source_station_id": sid,
        }
        for key, price in prices.get(sid, {}).items():
            data[key] = price  # type: ignore[literal-required]
        return data

    async def async_fetch_station_name(
        self, session: ClientSession, station_id: str
    ) -> str | None:
        """Return the station name for the config flow, or None."""
        try:
            uatid, sid = _split_station_id(station_id)
            if uatid is None:
                return None
            stations, _ = await self._fetch_uat(session, uatid)
            meta = stations.get(sid)
            if meta:
                return meta.get("name") or None
        except Exception as err:
            _LOGGER.debug("RO station-name lookup failed for %s: %s", station_id, err)
        return None

    async def async_list_stations(
        self, session: ClientSession, **kwargs: Any
    ) -> list[tuple[str, str]]:
        """Return (``"<uatid>:<stationid>"``, label) pairs for a typed locality.

        ``county`` carries the user-typed locality name; it is resolved to a UAT
        via GetUATByName and that UAT's stations are listed.
        """
        locality = str(kwargs.get("county") or "").strip()
        if not locality:
            return []
        try:
            uats = await self._resolve_uats(session, locality)
        except Exception as err:
            _LOGGER.debug("RO locality resolve failed for %r: %s", locality, err)
            return []
        if not uats:
            return []

        result: list[tuple[str, str]] = []
        seen: set[str] = set()
        for uatid, _uatname in uats:
            try:
                stations, prices = await self._fetch_uat(session, uatid)
            except Exception as err:
                _LOGGER.debug("RO station list fetch failed for UAT %s: %s", uatid, err)
                continue
            for sid, meta in stations.items():
                uid = f"{uatid}:{sid}"
                if uid in seen:
                    continue
                seen.add(uid)
                name = meta.get("name") or meta.get("brand") or f"Station {sid}"
                addr = meta.get("address")
                label = f"{name}, {addr}" if addr else str(name)
                result.append((uid, f"{label} (#{sid})"))
        result.sort(key=lambda x: x[1].lower())
        return result

    # ── Internal helpers ──────────────────────────────────────────────────────

    async def _resolve_uats(
        self, session: ClientSession, name: str
    ) -> list[tuple[str, str]]:
        """Resolve a typed locality name to candidate (uat_id, uat_name)s."""
        raw = await self._get(session, f"{_UAT_URL}?uatname={quote(name)}")
        return _parse_uats(raw)

    async def _fetch_uat(
        self, session: ClientSession, uatid: str
    ) -> tuple[dict[str, dict[str, Any]], dict[str, dict[str, float]]]:
        """Fetch one UAT's stations + per-station prices across all fuels.

        One GET per fuel category (the endpoint honours only the first product
        id per request), merged on station id.
        """
        stations: dict[str, dict[str, Any]] = {}
        prices: dict[str, dict[str, float]] = {}
        for product_id, fuel_key in _PRODUCT_KEYS:
            url = (
                f"{_ITEMS_URL}?UatId={quote(uatid)}"
                f"&CSVGasCatalogProductIds={product_id}&OrderBy=dist"
            )
            raw = await self._get(session, url)
            uat_stations, uat_prices = _parse_items(raw)
            # First fuel establishes the station set; later fuels only add prices
            # (station metadata is identical across the per-fuel responses).
            for sid, meta in uat_stations.items():
                stations.setdefault(sid, meta)
            for sid, price in uat_prices.items():
                prices.setdefault(sid, {})[fuel_key] = price
        if not stations:
            raise ProviderError(
                f"Romanian locality {uatid} returned no stations "
                "(empty or unparseable response)."
            )
        return stations, prices

    async def _get(self, session: ClientSession, url: str) -> bytes:
        # Pin the host: every URL is built from _BASE_URL, but guard here so a
        # future caller cannot fetch an off-host (feed-derived) URL (SSRF).
        if urlparse(url).netloc != _EXPECTED_HOST:
            raise ProviderError(f"RO: refusing fetch to unexpected host in {url!r}")
        async with session.get(url, headers=_HEADERS, timeout=_TIMEOUT) as resp:
            resp.raise_for_status()
            return await resp.read()
