"""LuPetrolProvider — Luxembourg official maximum fuel prices from petrol.lu.

Source: https://www.petrol.lu/en/official-prices/
Published by the Groupement Pétrolier Luxembourgeois (GPL); these are the
national statutory *maximum* prices set by the Ministry of the Economy, not
retail pump prices.

There is no public API — the page renders a single HTML table of maximum
prices with two rows per effective date (``TVAC`` = incl. VAT, ``HTVA`` =
excl. VAT) and one column per petroleum product.  This provider scrapes it
politely (descriptive User-Agent, daily poll cadence) and takes the TVAC
(incl.-VAT) value of the latest row whose effective date is not in the future.

Luxembourg has no station-level open data — the GPL maximum is national — so
this is a single-row ``global_list`` provider exposing one pseudo-station
``LU`` (the same shape as the other national-average providers in this
integration, e.g. PlBenzynaProvider / EuOilBulletinProvider).

Product → StationData key mapping
----------------------------------
petrol.lu column      → StationData key    Notes
------------------      ----------------    -----
Super 98 oct.         → premium_unleaded    Super 98
Super 95 oct.         → unleaded            Super 95 (standard)
Diesel / Gazole       → diesel              Automotive diesel
Gasoil chauffage      → kerosene            Standard heating oil
Gasoil chauff. BTS    → (skipped)           Low-sulphur heating oil; no distinct
                                            key, would collide with kerosene

Graceful degradation
--------------------
petrol.lu is a WordPress site with a history of server-side 5xx outages.  The
provider MUST degrade, never crash: a non-200 response, a timeout, or a page
with no recognisable price table all raise ProviderError, which the
coordinator surfaces as "unavailable".  A silently-empty result is a bug (cf.
the se_bensinpriser swallowed-parse-error incident) — absence of a table is an
error, not empty data.

POLL_INTERVAL_SECONDS = 86400
    Maxima change at most once per day (new rows published by the Ministry).
"""

from __future__ import annotations

import logging
import re
from datetime import UTC, date, datetime
from typing import ClassVar

from aiohttp import ClientError, ClientSession, ClientTimeout

from ..const import API_TIMEOUT, UA_HEADER
from .base import BaseProvider, ProviderError, StationData

_LOGGER = logging.getLogger(__name__)

SOURCE_URL = "https://www.petrol.lu/en/official-prices/"

_HEADERS: dict[str, str] = {
    "User-Agent": UA_HEADER,
    "Accept": "text/html,application/xhtml+xml",
}
_TIMEOUT = ClientTimeout(total=max(API_TIMEOUT, 30))

# Stable station_id for the single national maximum-price record.
_NATIONAL_STATION_ID = "LU"

_DATE_RE = re.compile(r"(\d{2})/(\d{2})/(\d{4})")

# Header-substring → StationData key.  Order matters: "98"/"95" before generic
# words so "Super 98" and "Super 95" land in distinct columns.  Confirmed
# against the live petrol.lu table (header: Date | Super 98 oct. | Super 95
# oct. | Diesel | Gasoil chauffage | Gasoil chauff. BTS | TVA).
_HEADER_MATCHERS: tuple[tuple[str, str], ...] = (
    ("98", "premium_unleaded"),
    ("95", "unleaded"),
    ("gasoil chauffage", "kerosene"),
    ("heating", "kerosene"),
    ("diesel", "diesel"),
    ("gazole", "diesel"),
)
# BTS (low-sulphur heating oil) deliberately excluded — maps to no distinct key
# and would collide with kerosene.
_BTS_MARKERS: tuple[str, ...] = ("bts",)


class LuPetrolProvider(BaseProvider):
    """Scraper for the petrol.lu national maximum-price table (Luxembourg).

    Single national pseudo-station ``LU``; no station-level data exists.
    STATION_LOOKUP_MODE='global_list' so the config flow skips the location
    step and async_list_stations returns the single national record.
    """

    COUNTRY = "LU"
    PROVIDER_KEY = "lu_petrol"
    LABEL = "petrol.lu (Groupement Pétrolier Luxembourgeois)"
    CONFIG_MODE = "station_id"
    STATION_LOOKUP_MODE = "global_list"
    STATION_PAGE_URL: ClassVar[str] = SOURCE_URL
    POLL_INTERVAL_SECONDS = 86400  # daily — maxima change at most once per day
    REQUIRES_API_KEY = False
    CURRENCY: ClassVar[str] = "€"

    CAPABILITIES: ClassVar[frozenset[str]] = frozenset(
        {
            # Fuel prices (EUR/litre, TVAC = incl. VAT)
            "unleaded",  # Super 95
            "premium_unleaded",  # Super 98
            "diesel",  # Automotive diesel
            "kerosene",  # Gasoil chauffage (heating oil)
            # Station identity (national maximum-price pseudo-station)
            "name",
            "county",
            # Timing
            "lastupdated",
        }
    )

    STATION_ID_HINT = (
        "Luxembourg publishes a single national maximum-price schedule. "
        "Enter 'LU' or leave blank."
    )

    def __init__(self, station_id: str = _NATIONAL_STATION_ID) -> None:
        """Store the station id (always 'LU' — ignored, single national record)."""
        self._station_id = _NATIONAL_STATION_ID

    # ── Public interface ──────────────────────────────────────────────────────

    async def async_fetch(
        self,
        session: ClientSession,
        station_id: str,
    ) -> StationData:
        """Fetch and parse the petrol.lu maximum-price table.

        Args:
            session:    aiohttp ClientSession provided by the coordinator.
            station_id: Ignored; always the national 'LU' record.

        Returns:
            StationData dict with TVAC (incl.-VAT) prices in EUR/litre.

        Raises:
            ProviderError: on network failure, non-200, or no usable table.
        """
        html = await self._async_fetch_html(session)
        return _parse_station_data(html)

    async def async_fetch_station_name(
        self,
        session: ClientSession,
        station_id: str,
    ) -> str | None:
        """Return the static display name (no API call needed)."""
        return "petrol.lu — Luxembourg (national maximum prices)"

    async def async_list_stations(
        self,
        session: ClientSession,
        **kwargs: object,
    ) -> list[tuple[str, str]]:
        """Return the single national record for the station picker.

        global_list single-row provider: lat/lng are accepted but ignored
        (no station-level data in Luxembourg).  Returns [] on fetch failure
        so the config flow can report the source as unavailable.
        """
        try:
            html = await self._async_fetch_html(session)
            data = _parse_station_data(html)
        except ProviderError as err:
            _LOGGER.debug("petrol.lu: station list unavailable: %s", err)
            return []

        parts: list[str] = []
        if data.get("unleaded") is not None:
            parts.append(f"Super 95: {data['unleaded']:.3f} €/L")
        if data.get("diesel") is not None:
            parts.append(f"Diesel: {data['diesel']:.3f} €/L")
        label = "petrol.lu — Luxembourg (national maximum)"
        if parts:
            label = f"{label} — {', '.join(parts)}"
        return [(_NATIONAL_STATION_ID, label)]

    # ── Internal helpers ──────────────────────────────────────────────────────

    async def _async_fetch_html(self, session: ClientSession) -> str:
        """GET the price page; raise ProviderError on any failure or non-200."""
        try:
            async with session.get(
                SOURCE_URL,
                headers=_HEADERS,
                timeout=_TIMEOUT,
            ) as response:
                if response.status != 200:
                    raise ProviderError(f"petrol.lu returned HTTP {response.status}")
                return await response.text()
        except ClientError as err:
            raise ProviderError(f"Could not reach petrol.lu: {err}") from err
        except TimeoutError as err:
            raise ProviderError("petrol.lu request timed out") from err


# ── Module-level parsing ───────────────────────────────────────────────────────


def _parse_station_data(html: str) -> StationData:
    """Parse the petrol.lu HTML into a StationData dict.

    Takes the TVAC (incl.-VAT) row with the latest effective date that is not
    in the future.  Raises ProviderError if no usable table is found — a
    silently-empty result would hide outages (se_bensinpriser lesson).

    Raises:
        ProviderError: no recognisable price table, or no usable row.
    """
    columns, rows = _extract_table(html)
    if not rows:
        raise ProviderError("petrol.lu: no price table found on page")

    today = datetime.now(tz=UTC).date()
    # date → {key: price} for TVAC (incl.-VAT) rows only.
    by_date: dict[date, dict[str, float]] = {}
    for cells in rows:
        day = _parse_date(cells[0]) if cells else None
        if day is None:
            continue
        if _row_vat_kind(cells) != "incl":
            continue
        bucket = by_date.setdefault(day, {})
        for key, idx in columns.items():
            if idx < len(cells):
                value = _parse_decimal(cells[idx])
                if value is not None:
                    bucket[key] = value

    # Latest effective date not in the future.
    usable = sorted(d for d in by_date if d <= today)
    if not usable:
        raise ProviderError(
            "petrol.lu: price table contained no current (non-future) rows"
        )
    current = by_date[usable[-1]]
    if not current:
        raise ProviderError("petrol.lu: latest row contained no usable prices")

    data: StationData = {
        "unleaded": current.get("unleaded"),
        "premium_unleaded": current.get("premium_unleaded"),
        "diesel": current.get("diesel"),
        "kerosene": current.get("kerosene"),
        "name": "petrol.lu — Luxembourg (national maximum)",
        "county": "LU",
        "lastupdated": usable[-1].isoformat(),
    }
    _LOGGER.debug(
        "petrol.lu parsed %s: unleaded=%s premium=%s diesel=%s kerosene=%s",
        data["lastupdated"],
        data.get("unleaded"),
        data.get("premium_unleaded"),
        data.get("diesel"),
        data.get("kerosene"),
    )
    return data


def _extract_table(html: str) -> tuple[dict[str, int], list[list[str]]]:
    """Return (column-map, data-rows) from the price page HTML.

    Uses BeautifulSoup when available, else a minimal regex fallback (same
    precedent as md_fuel / be_carbu — bs4 is HA-core-bundled and intentionally
    NOT in manifest requirements).  Returns ([], []) on no table; the caller
    raises ProviderError so an outage never looks like empty data.
    """
    try:
        from bs4 import BeautifulSoup  # type: ignore[import-untyped]
    except ImportError:
        _LOGGER.debug("petrol.lu: BeautifulSoup unavailable, regex fallback")
        return _extract_table_regex(html)

    soup = BeautifulSoup(html, "html.parser")
    table = _find_price_table(soup)
    if table is None:
        return {}, []

    rows: list[list[str]] = []
    for tr in table.find_all("tr"):
        cells = [c.get_text(strip=True) for c in tr.find_all(["td", "th"])]
        if cells:
            rows.append(cells)

    columns = _resolve_columns(rows)
    data_rows = [r for r in rows if _DATE_RE.search(r[0] if r else "")]
    return columns, data_rows


def _find_price_table(soup: object) -> object | None:
    """Return the <table> holding fuel prices, scored by date-row count."""
    best: tuple[int, object] | None = None
    for table in soup.find_all("table"):  # type: ignore[attr-defined]
        text = table.get_text(" ", strip=True).lower()
        if "diesel" in text and ("95" in text or "super" in text):
            score = len(_DATE_RE.findall(text))
            if best is None or score > best[0]:
                best = (score, table)
    return best[1] if best else None


def _resolve_columns(rows: list[list[str]]) -> dict[str, int]:
    """Map each StationData key to its column index, read from the header row."""
    for cells in rows:
        if not cells or _parse_date(cells[0]):
            continue  # skip data rows; header has no leading date
        lowered = [c.lower() for c in cells]
        resolved: dict[str, int] = {}
        for idx, text in enumerate(lowered):
            if any(m in text for m in _BTS_MARKERS):
                continue  # skip low-sulphur heating oil column
            for needle, key in _HEADER_MATCHERS:
                if needle in text and key not in resolved:
                    resolved[key] = idx
        if "diesel" in resolved and "unleaded" in resolved:
            return resolved
    return {}


def _extract_table_regex(html: str) -> tuple[dict[str, int], list[list[str]]]:
    """bs4-absent fallback: pull <tr>/<td> rows with a regex, no column map.

    Without a parsed header we cannot resolve columns reliably, so return the
    raw rows with an empty column map — the caller then finds no prices and
    raises ProviderError rather than emitting wrong data.
    """
    rows: list[list[str]] = []
    for tr in re.findall(r"<tr[^>]*>(.*?)</tr>", html, re.IGNORECASE | re.DOTALL):
        cells = [
            re.sub(r"<[^>]+>", "", c).strip()
            for c in re.findall(
                r"<t[dh][^>]*>(.*?)</t[dh]>", tr, re.IGNORECASE | re.DOTALL
            )
        ]
        if cells:
            rows.append(cells)
    data_rows = [r for r in rows if _DATE_RE.search(r[0] if r else "")]
    return {}, data_rows


def _parse_date(text: str) -> date | None:
    """Parse a ``DD/MM/YYYY`` date from a cell, or None."""
    match = _DATE_RE.search(text)
    if not match:
        return None
    day, month, year = (int(g) for g in match.groups())
    try:
        return date(year, month, day)
    except ValueError:
        return None


def _row_vat_kind(cells: list[str]) -> str:
    """Classify a row as incl. ('incl') or excl. ('excl') VAT; default incl."""
    joined = " ".join(cells).lower()
    if "htva" in joined or "hors tva" in joined or "excl" in joined:
        return "excl"
    return "incl"


def _parse_decimal(text: str) -> float | None:
    """Parse a European-formatted price cell to a float, or None for blanks."""
    cleaned = text.replace("\xa0", "").replace(" ", "").replace("€", "").strip()
    if not cleaned or cleaned in {"-", "--", "n/a", "N/A"}:
        return None
    if "," in cleaned and "." in cleaned:
        cleaned = cleaned.replace(".", "").replace(",", ".")
    else:
        cleaned = cleaned.replace(",", ".")
    try:
        value = float(cleaned)
    except ValueError:
        return None
    return round(value, 4) if value > 0 else None
