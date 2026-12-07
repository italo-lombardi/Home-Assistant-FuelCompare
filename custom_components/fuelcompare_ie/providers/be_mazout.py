"""BeMazoutProvider — Belgian heating-oil (mazout) max price.

Source: in4fuels.be (ASBL — the Belgian liquid-fuels sector federation,
formerly Informazout), which republishes the official SPF Économie / FOD
Economie daily *maximum* prices for heating oil in a clean, server-rendered
HTML table. The SPF Économie site itself is behind an anti-bot CAPTCHA and is
not directly fetchable; in4fuels mirrors the same official figures.

  GET https://in4fuels.be/fr/tools/prix-combustibles

The table lists ~60 days of history, newest first. The top row is usually
tomorrow's price ("Prix à partir de demain"), so the row used is the newest one
whose valid-from date is <= today (Europe/Brussels). Each body row:
  <td data-label="Valable à partir du">08/12/2026</td>        <!-- valid-from date -->
  <td data-label="Quantité"><ul><li>&lt; 2.000 L</li>
                                <li>≥ 2.000 L</li>
                                <li>à la pompe</li></ul></td>  <!-- tiers -->
  <td data-label="Gasoil de chauffage"><ul><li>€ 1.2548 /L</li>
                                            <li>€ 1.2117 /L</li>
                                            <li>€ 1.2548 /L</li></ul></td>

Prices are EUR/litre, DOT decimal. We take the in-force row's first
"Gasoil de chauffage" price — the < 2.000 L (small-delivery) retail tier, the
consumer-relevant figure — and map it to the existing ``kerosene`` key (the
project's heating-oil convention). No new fuel key, no translations.

This is a single national pseudo-station (COUNTRY=BE), like lu_petrol /
eu_oil_bulletin. No per-station data exists.

Attribution / terms: the figures are the official SPF Économie / FOD Economie
maximum prices (public-sector regulated data), republished by in4fuels.be.
in4fuels' site terms permit this reuse — verbatim: "La reproduction,
communication et mise à disposition au public … à des fins non commerciales
sont autorisées, à condition d'en mentionner la source." (Non-commercial
reproduction allowed, provided the source is credited.) robots.txt allows all.
This free, non-commercial OSS integration cites in4fuels / SPF Économie as the
source accordingly.

POLL_INTERVAL_SECONDS = 86400 (official price updates once daily).
    STATION_PAGE_URL: ClassVar[str] = SOURCE_URL
"""

from __future__ import annotations

import logging
import re
from datetime import date, datetime
from typing import ClassVar
from zoneinfo import ZoneInfo

from aiohttp import ClientSession, ClientTimeout

from ..const import API_TIMEOUT, UA_HEADER
from .base import BaseProvider, ProviderError, StationData

_LOGGER = logging.getLogger(__name__)

SOURCE_URL = "https://in4fuels.be/fr/tools/prix-combustibles"
_EXPECTED_HOST = "in4fuels.be"
_NATIONAL_STATION_ID = "BE"

_TIMEOUT = ClientTimeout(total=API_TIMEOUT)

# A browser-ish UA; the site is a plain server-rendered page but a generic
# client UA is harmless and consistent with the other scrape providers.
_HEADERS: dict[str, str] = {
    "User-Agent": UA_HEADER,
    "Accept": "text/html,*/*",
}

# "€ 1.2548 /L" → 1.2548 (dot decimal).
_PRICE_RE = re.compile(r"€\s*([0-9]+\.[0-9]+)\s*/\s*L", re.IGNORECASE)
# "Valable à partir du" cell → DD/MM/YYYY.
_DATE_RE = re.compile(r"(\d{2}/\d{2}/\d{4})")
# Prices take effect on the Belgian calendar day, whatever the host timezone.
_BRUSSELS_TZ = ZoneInfo("Europe/Brussels")


def _today() -> date:
    return datetime.now(_BRUSSELS_TZ).date()


def _valid_from(raw: str) -> date | None:
    """Parse a DD/MM/YYYY 'valid from' cell → date, or None if malformed."""
    try:
        return datetime.strptime(raw, "%d/%m/%Y").date()
    except ValueError:
        return None


def _parse_price(raw: str) -> float | None:
    """Parse a '1.2548' heating-oil price (EUR/litre) → float, or None."""
    try:
        value = float(raw)
    except (ValueError, TypeError):
        return None
    return round(value, 4) if value > 0 else None


def _parse_station_data(html: str) -> StationData:
    """Parse the in-force heating-oil max price from the in4fuels table.

    bs4 primary: the 'Gasoil de chauffage' column of the newest body row whose
    valid-from date is <= today (the top row is often tomorrow's price).
    Regex fallback (bs4 missing/failed): first €-price on the page.
    Raises ProviderError if no price can be found.
    """
    price: float | None = None
    date_str: str | None = None

    try:
        from bs4 import BeautifulSoup  # type: ignore[import-untyped]

        soup = BeautifulSoup(html, "html.parser")
        today = _today()
        # Rows are newest-first, but the top row is usually tomorrow's price
        # ("Prix à partir de demain", not yet in force). Use the first row whose
        # valid-from date is today or earlier.
        for row in soup.find_all("tr", class_="table__body-row"):
            dm = _DATE_RE.search(row.get_text(" ", strip=True))
            valid_from = _valid_from(dm.group(1)) if dm else None
            if dm is None or valid_from is None or valid_from > today:
                continue
            date_str = dm.group(1)
            # The 'Gasoil de chauffage' column — match by data-label.
            heating = row.find("td", attrs={"data-label": "Gasoil de chauffage"})
            if heating is not None:
                pm = _PRICE_RE.search(heating.get_text(" ", strip=True))
                if pm:
                    price = _parse_price(pm.group(1))
            break
    except Exception as err:  # pragma: no cover - bs4 present in CI/HA
        _LOGGER.debug("bs4 parse of in4fuels page failed: %s", err)

    if price is None:
        # Regex fallback: first price anywhere after the first date.
        # ponytail: ignores validity dates (may return tomorrow's price); only
        # reached when bs4 is missing/failed, add date filtering if that happens.
        dm = _DATE_RE.search(html)
        date_str = date_str or (dm.group(1) if dm else None)
        pm = _PRICE_RE.search(html)
        if pm:
            price = _parse_price(pm.group(1))

    if price is None:
        raise ProviderError(
            "in4fuels.be returned no usable heating-oil price (table markup "
            "may have changed)."
        )

    return {
        "kerosene": price,
        "name": "Belgium — official maximum heating-oil price",
        "lastupdated": date_str,
    }


class BeMazoutProvider(BaseProvider):
    """Belgian national maximum heating-oil (mazout) price from in4fuels.be.

    Single national pseudo-station ``BE``; no station-level data exists.
    STATION_LOOKUP_MODE='global_list' so the config flow skips the location
    step and async_list_stations returns the single national record.
    """

    COUNTRY = "BE"
    PROVIDER_KEY = "be_mazout"
    LABEL = "Belgium heating-oil max price (in4fuels / SPF Économie)"
    CONFIG_MODE = "station_id"
    STATION_LOOKUP_MODE = "global_list"
    STATION_PAGE_URL: ClassVar[str] = SOURCE_URL
    POLL_INTERVAL_SECONDS = 86400
    CURRENCY: ClassVar[str] = "€"

    CAPABILITIES: ClassVar[frozenset[str]] = frozenset(
        {
            "kerosene",
            "name",
            "lastupdated",
        }
    )

    STATION_ID_HINT = (
        "Belgium publishes a single national maximum heating-oil price; no "
        "station selection is needed."
    )

    def __init__(self, station_id: str = _NATIONAL_STATION_ID, **_: object) -> None:
        self._station_id = _NATIONAL_STATION_ID

    # ── Public interface ──────────────────────────────────────────────────────

    async def async_fetch(self, session: ClientSession, station_id: str) -> StationData:
        """Fetch + parse the newest official heating-oil max price."""
        return _parse_station_data(await self._get(session))

    async def async_fetch_station_name(
        self, session: ClientSession, station_id: str
    ) -> str | None:
        return "Belgium — official maximum heating-oil price"

    async def async_list_stations(
        self, session: ClientSession, **_: object
    ) -> list[tuple[str, str]]:
        """Return the single national record (global_list single-row provider)."""
        try:
            data = _parse_station_data(await self._get(session))
        except ProviderError as err:
            _LOGGER.debug("be_mazout: station list unavailable: %s", err)
            return []
        # _parse_station_data always returns a price or raises, so kerosene is set.
        label = f"Belgium — heating-oil max price: {data['kerosene']:.4f} €/L"
        return [(_NATIONAL_STATION_ID, label)]

    # ── Internal ────────────────────────────────────────────────────────────────

    async def _get(self, session: ClientSession) -> str:
        from urllib.parse import urlparse

        if urlparse(SOURCE_URL).netloc != _EXPECTED_HOST:  # pragma: no cover
            raise ProviderError("be_mazout: unexpected host")
        async with session.get(SOURCE_URL, headers=_HEADERS, timeout=_TIMEOUT) as resp:
            resp.raise_for_status()
            return await resp.text()
