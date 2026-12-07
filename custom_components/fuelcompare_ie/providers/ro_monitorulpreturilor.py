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
import ssl
from typing import Any, ClassVar
from urllib.parse import quote, urlparse
from xml.etree import ElementTree as ET

import certifi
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

# monitorulpreturilor.info serves the WRONG intermediate: its leaf is issued by
# "Sectigo Public Server Authentication CA DV R36" but the server sends
# "Sectigo RSA Domain Validation Secure Server CA". Browsers repair this via
# AIA fetching; Python's ssl (and therefore Home Assistant) does not, so every
# request failed CERTIFICATE_VERIFY_FAILED. Pin the missing public intermediate
# (from http://crt.sectigo.com/SectigoPublicServerAuthenticationCADVR36.crt,
# sha256 8C:54:C3:34:B6:6B:A4:E4:26:77:2A:F4:A3:F9:13:6C:19:A1:AE:C7:29:FD:B2:8C:
# 53:5C:07:A5:A4:EF:22:E0, expires 2036-03-21). Verification stays ON: the chain
# must still end at Sectigo Root R46, which certifi already trusts.
_SECTIGO_DV_R36_PEM = """\
-----BEGIN CERTIFICATE-----
MIIGTDCCBDSgAwIBAgIQOXpmzCdWNi4NqofKbqvjsTANBgkqhkiG9w0BAQwFADBf
MQswCQYDVQQGEwJHQjEYMBYGA1UEChMPU2VjdGlnbyBMaW1pdGVkMTYwNAYDVQQD
Ey1TZWN0aWdvIFB1YmxpYyBTZXJ2ZXIgQXV0aGVudGljYXRpb24gUm9vdCBSNDYw
HhcNMjEwMzIyMDAwMDAwWhcNMzYwMzIxMjM1OTU5WjBgMQswCQYDVQQGEwJHQjEY
MBYGA1UEChMPU2VjdGlnbyBMaW1pdGVkMTcwNQYDVQQDEy5TZWN0aWdvIFB1Ymxp
YyBTZXJ2ZXIgQXV0aGVudGljYXRpb24gQ0EgRFYgUjM2MIIBojANBgkqhkiG9w0B
AQEFAAOCAY8AMIIBigKCAYEAljZf2HIz7+SPUPQCQObZYcrxLTHYdf1ZtMRe7Yeq
RPSwygz16qJ9cAWtWNTcuICc++p8Dct7zNGxCpqmEtqifO7NvuB5dEVexXn9RFFH
12Hm+NtPRQgXIFjx6MSJcNWuVO3XGE57L1mHlcQYj+g4hny90aFh2SCZCDEVkAja
EMMfYPKuCjHuuF+bzHFb/9gV8P9+ekcHENF2nR1efGWSKwnfG5RawlkaQDpRtZTm
M64TIsv/r7cyFO4nSjs1jLdXYdz5q3a4L0NoabZfbdxVb+CUEHfB0bpulZQtH1Rv
38e/lIdP7OTTIlZh6OYL6NhxP8So0/sht/4J9mqIGxRFc0/pC8suja+wcIUna0HB
pXKfXTKpzgis+zmXDL06ASJf5E4A2/m+Hp6b84sfPAwQ766rI65mh50S0Di9E3Pn
2WcaJc+PILsBmYpgtmgWTR9eV9otfKRUBfzHUHcVgarub/XluEpRlTtZudU5xbFN
xx/DgMrXLUAPaI60fZ6wA+PTAgMBAAGjggGBMIIBfTAfBgNVHSMEGDAWgBRWc1hk
lfmSGrASKgRieaFAFYghSTAdBgNVHQ4EFgQUaMASFhgOr872h6YyV6NGUV3LBycw
DgYDVR0PAQH/BAQDAgGGMBIGA1UdEwEB/wQIMAYBAf8CAQAwHQYDVR0lBBYwFAYI
KwYBBQUHAwEGCCsGAQUFBwMCMBsGA1UdIAQUMBIwBgYEVR0gADAIBgZngQwBAgEw
VAYDVR0fBE0wSzBJoEegRYZDaHR0cDovL2NybC5zZWN0aWdvLmNvbS9TZWN0aWdv
UHVibGljU2VydmVyQXV0aGVudGljYXRpb25Sb290UjQ2LmNybDCBhAYIKwYBBQUH
AQEEeDB2ME8GCCsGAQUFBzAChkNodHRwOi8vY3J0LnNlY3RpZ28uY29tL1NlY3Rp
Z29QdWJsaWNTZXJ2ZXJBdXRoZW50aWNhdGlvblJvb3RSNDYucDdjMCMGCCsGAQUF
BzABhhdodHRwOi8vb2NzcC5zZWN0aWdvLmNvbTANBgkqhkiG9w0BAQwFAAOCAgEA
YtOC9Fy+TqECFw40IospI92kLGgoSZGPOSQXMBqmsGWZUQ7rux7cj1du6d9rD6C8
ze1B2eQjkrGkIL/OF1s7vSmgYVafsRoZd/IHUrkoQvX8FZwUsmPu7amgBfaY3g+d
q1x0jNGKb6I6Bzdl6LgMD9qxp+3i7GQOnd9J8LFSietY6Z4jUBzVoOoz8iAU84OF
h2HhAuiPw1ai0VnY38RTI+8kepGWVfGxfBWzwH9uIjeooIeaosVFvE8cmYUB4TSH
5dUyD0jHct2+8ceKEtIoFU/FfHq/mDaVnvcDCZXtIgitdMFQdMZaVehmObyhRdDD
4NQCs0gaI9AAgFj4L9QtkARzhQLNyRf87Kln+YU0lgCGr9HLg3rGO8q+Y4ppLsOd
unQZ6ZxPNGIfOApbPVf5hCe58EZwiWdHIMn9lPP6+F404y8NNugbQixBber+x536
WrZhFZLjEkhp7fFXf9r32rNPfb74X/U90Bdy4lzp3+X1ukh1BuMxA/EEhDoTOS3l
7ABvc7BYSQubQ2490OcdkIzUh3ZwDrakMVrbaTxUM2p24N6dB+ns2zptWCva6jzW
r8IWKIMxzxLPv5Kt3ePKcUdvkBU/smqujSczTzzSjIoR5QqQA6lN1ZRSnuHIWCvh
JEltkYnTAH41QJ6SAWO66GrrUESwN/cgZzL4JLEqz1Y=
-----END CERTIFICATE-----
"""


def _make_ssl_context() -> ssl.SSLContext:
    ctx = ssl.create_default_context(cafile=certifi.where())
    ctx.load_verify_locations(cadata=_SECTIGO_DV_R36_PEM)
    return ctx


# Built once at import time (runs in HA's import executor), not per request,
# to avoid blocking-call-in-event-loop warnings — same pattern as ie_pumps.
_SSL_CONTEXT: ssl.SSLContext = _make_ssl_context()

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
        async with session.get(
            url, headers=_HEADERS, timeout=_TIMEOUT, ssl=_SSL_CONTEXT
        ) as resp:
            resp.raise_for_status()
            return await resp.read()
