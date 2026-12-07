"""AdGovernProvider — Andorran fuel prices from the Govern d'Andorra feed.

Source: Govern d'Andorra, Oficina de l'Energia i del Canvi Climàtic — the
official "preus carburants" price list, served by the sig.govern.ad IPE app.
No API key, anonymous.

Endpoint (one call per fuel product; returns an HTML fragment listing every
station grouped by parish):

  GET https://sig.govern.ad/IPE/PreusCarburants/GetPreus
      ?idProducte=<int>&data=<YYYY-MM-DD HH:MM:SS>&idParroquia=

  - idProducte selects the fuel (see _PRODUCTS below).
  - data is REQUIRED (a current datetime); omitting it is what made the old
    community endpoint return HTTP 500.
  - idParroquia empty = all 7 parishes.

HTML shape (per station row, grouped under a parish ``<h3>``):

  <h3 ...>Canillo</h3>
  <tr class="TRHeader TRHeader_53">
    <td><a onclick="ipe.showDetail(this, 53)">Arap BP VI ...</a></td>  <!-- name + id -->
    <td>Ctra. General 2 , Incles <br/> <a ...>Navega</a></td>          <!-- address -->
    <td>BP</td>                                                        <!-- brand -->
    <td>1,323 €/l</td>                                                 <!-- price (comma decimal) -->
  </tr>

Prices are EUR/litre with a comma decimal separator. No coordinates — only a
free-text address + parish (used as ``county``). ~55 stations across 7 parishes.

Fuel mapping (idProducte → StationData key — all existing keys, no new ones):
  4 → unleaded          (Gasolina sense plom 95)
  5 → premium_unleaded  (Gasolina sense plom 98)
  6 → diesel            (Gasoil de locomoció)
  7 → kerosene          (Gasoil de calefacció — heating oil)

STATION_LOOKUP_MODE = "global_list": the whole national list is small, so
async_list_stations returns every station; station_id is the AD numeric id.

POLL_INTERVAL_SECONDS = 3600.
    STATION_PAGE_URL: ClassVar[str] = "https://www.govern.ad"
"""

from __future__ import annotations

import html as html_lib
import logging
import re
from typing import Any, ClassVar

import homeassistant.util.dt as dt_util
from aiohttp import ClientSession, ClientTimeout

from ..const import API_TIMEOUT, UA_HEADER
from .base import BaseProvider, ProviderError, StationData

_LOGGER = logging.getLogger(__name__)

_BASE_URL = "https://sig.govern.ad/IPE/PreusCarburants/GetPreus"
_EXPECTED_HOST = "sig.govern.ad"

_TIMEOUT = ClientTimeout(total=API_TIMEOUT)

_HEADERS: dict[str, str] = {
    "User-Agent": UA_HEADER,
    "Accept": "text/html,*/*",
}

# idProducte → StationData fuel key. Only these four are fetched per poll.
_PRODUCTS: dict[int, str] = {
    4: "unleaded",
    5: "premium_unleaded",
    6: "diesel",
    7: "kerosene",
}

# A station row: capture the id (TRHeader_<id>) and the first price "N,NNN €".
_ROW_RE = re.compile(
    r'TRHeader_(?P<id>\d+)"'  # station id in the row class
    r".*?"  # name/address/brand columns
    r"(?P<price>\d+,\d+)\s*€",  # price with comma decimal
    re.IGNORECASE | re.DOTALL,
)


def _parse_price(raw: str) -> float | None:
    """Parse '1,323' (EUR/litre, comma decimal) → 1.323, or None."""
    try:
        value = float(raw.replace(",", "."))
    except (ValueError, TypeError):
        return None
    return round(value, 3) if value > 0 else None


def _parse_prices(html: str) -> dict[str, float]:
    """Return {station_id: price} from one GetPreus HTML fragment."""
    prices: dict[str, float] = {}
    for m in _ROW_RE.finditer(html):
        sid = m.group("id")
        if sid in prices:
            continue
        price = _parse_price(m.group("price"))
        if price is not None:
            prices[sid] = price
    return prices


def _parse_stations(html: str) -> dict[str, dict[str, Any]]:
    """Return {station_id: {name, brand, address, county}} from one fragment.

    Uses BeautifulSoup when available (HA-core-bundled), else a regex fallback —
    the be_carbu / lu_petrol / md_fuel precedent. Parish (county) is the nearest
    preceding ``<h3>`` heading.
    """
    out: dict[str, dict[str, Any]] = {}
    try:
        from bs4 import BeautifulSoup  # type: ignore[import-untyped]

        soup = BeautifulSoup(html, "html.parser")
        parish = None
        # Walk the document in order so each row inherits the latest parish h3.
        for el in soup.find_all(["h3", "tr"]):
            if el.name == "h3":
                parish = el.get_text(strip=True) or parish
                continue
            cls = " ".join(el.get("class") or [])
            mid = re.search(r"TRHeader_(\d+)", cls)
            if not mid:
                continue
            sid = mid.group(1)
            tds = el.find_all("td")
            if len(tds) < 3:
                continue
            name = tds[0].get_text(" ", strip=True)
            # strip trailing icon artefacts / caret text
            name = re.sub(r"\s+$", "", name)
            # address is the first text line of td[1] (before the "Navega" link)
            address = tds[1].get_text(" ", strip=True)
            address = re.sub(r"\s*Navega.*$", "", address).strip() or None
            brand = tds[2].get_text(strip=True) or None
            out[sid] = {
                "name": name or None,
                "brand": brand,
                "address": address,
                "county": parish,
            }
        if out:
            return out
    except Exception as err:  # pragma: no cover - bs4 present in CI/HA
        _LOGGER.debug("bs4 parse of Andorra page failed: %s", err)

    # Regex fallback: id + name + brand (address/parish best-effort omitted).
    for m in re.finditer(
        r'TRHeader_(?P<id>\d+)".*?showDetail\(this,\s*\d+\)[^>]*>(?P<name>[^<]+)',
        html,
        re.DOTALL,
    ):
        sid = m.group("id")
        if sid not in out:
            out[sid] = {
                "name": html_lib.unescape(m.group("name")).strip() or None,
                "brand": None,
                "address": None,
                "county": None,
            }
    return out


class AdGovernProvider(BaseProvider):
    """Fetch Andorran fuel prices from the Govern d'Andorra IPE feed."""

    COUNTRY = "AD"
    PROVIDER_KEY = "ad_govern"
    LABEL = "Govern d'Andorra"
    CONFIG_MODE = "station_id"
    STATION_LOOKUP_MODE = "global_list"
    STATION_PAGE_URL: ClassVar[str] = "https://www.govern.ad"
    POLL_INTERVAL_SECONDS = 3600
    CURRENCY: ClassVar[str] = "€"

    CAPABILITIES: ClassVar[frozenset[str]] = frozenset(
        {
            "unleaded",
            "premium_unleaded",
            "diesel",
            "kerosene",
            "name",
            "brand",
            "address",
            "county",
        }
    )

    STATION_ID_HINT = (
        "Pick a station from the list — Andorra's national list is small and "
        "loaded in full."
    )

    def __init__(self, station_id: str, **_: Any) -> None:
        self._station_id = station_id

    # ── Public interface ──────────────────────────────────────────────────────

    async def async_fetch(self, session: ClientSession, station_id: str) -> StationData:
        """Fetch all fuel feeds, merge by station id, return one station."""
        stations, prices = await self._fetch_all(session)
        meta = stations.get(station_id)
        if meta is None:
            raise ProviderError(
                f"Andorra station id '{station_id}' not found in the Govern "
                "d'Andorra list. Re-pick it from the config-flow station list."
            )
        return {
            "unleaded": prices.get("unleaded", {}).get(station_id),
            "premium_unleaded": prices.get("premium_unleaded", {}).get(station_id),
            "diesel": prices.get("diesel", {}).get(station_id),
            "kerosene": prices.get("kerosene", {}).get(station_id),
            "name": meta.get("name"),
            "brand": meta.get("brand"),
            "address": meta.get("address"),
            "county": meta.get("county"),
            "source_station_id": station_id,
        }

    async def async_fetch_station_name(
        self, session: ClientSession, station_id: str
    ) -> str | None:
        try:
            stations, _ = await self._fetch_all(session)
            meta = stations.get(station_id)
            if meta:
                return meta.get("name") or None
        except Exception as err:
            _LOGGER.debug(
                "Andorra station-name lookup failed for %s: %s", station_id, err
            )
        return None

    async def async_list_stations(
        self, session: ClientSession, **_: Any
    ) -> list[tuple[str, str]]:
        """Return every station (id, label) — the national list is small."""
        try:
            stations, _ = await self._fetch_all(session)
        except Exception as err:
            _LOGGER.debug("Andorra async_list_stations fetch failed: %s", err)
            return []
        result: list[tuple[str, str]] = []
        for sid, meta in stations.items():
            name = meta.get("name") or f"Station {sid}"
            county = meta.get("county")
            label = f"{name} — {county}" if county else name
            result.append((sid, label))
        result.sort(key=lambda x: x[1].lower())
        return result

    # ── Internal helpers ──────────────────────────────────────────────────────

    async def _fetch_all(
        self, session: ClientSession
    ) -> tuple[dict[str, dict[str, Any]], dict[str, dict[str, float]]]:
        """Fetch every fuel product; return (station metadata, prices-by-fuel).

        Metadata is taken from the first product fragment that parses stations;
        prices is {fuel_key: {station_id: price}}. Raises ProviderError only if
        no station metadata could be obtained at all.
        """
        now = dt_util.utcnow().strftime("%Y-%m-%d %H:%M:%S")
        stations: dict[str, dict[str, Any]] = {}
        prices: dict[str, dict[str, float]] = {}
        for product_id, fuel_key in _PRODUCTS.items():
            try:
                page = await self._get(session, product_id, now)
            except Exception as err:
                _LOGGER.debug("Andorra product %s fetch failed: %s", product_id, err)
                continue
            prices[fuel_key] = _parse_prices(page)
            if not stations:
                stations = _parse_stations(page)
        if not stations:
            raise ProviderError(
                "Govern d'Andorra feed returned no stations (empty or changed)."
            )
        return stations, prices

    async def _get(self, session: ClientSession, product_id: int, now: str) -> str:
        from urllib.parse import urlparse

        params = {"idProducte": str(product_id), "data": now, "idParroquia": ""}
        # The URL is a hardcoded constant, but guard the host defensively in
        # line with the other scrape providers (mt_fuel / se_bensinpriser).
        if urlparse(_BASE_URL).netloc != _EXPECTED_HOST:  # pragma: no cover
            raise ProviderError("Andorra: unexpected host")
        async with session.get(
            _BASE_URL, params=params, headers=_HEADERS, timeout=_TIMEOUT
        ) as resp:
            resp.raise_for_status()
            return await resp.text()
