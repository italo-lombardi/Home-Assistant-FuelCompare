"""CzCcsProvider — Czech Republic national fuel price caps (Ministry of Finance).

No station-level fuel price API exists for the Czech Republic.  The best
available public source is the government-regulated maximum pump price set
by the Czech Ministry of Finance (Ministerstvo financí ČR), which this
provider reads straight from the ministry's page.

Source
------
  https://mf.gov.cz/cs/kontrola-a-regulace/cenova-regulace-a-kontrola/maximalni-pripustne-ceny-benzinu-a-nafty

(The community mirror github.com/Duchnaa/fuel-prices-cz used previously
stopped updating on 2026-07-17.)

Authentication
--------------
None.  Plain HTTPS GET of a fixed, hard-coded URL (no feed-supplied URLs are
ever followed, so there is no SSRF surface).

Page format
-----------
The caps are stated in Czech prose.  After stripping tags and unescaping
entities the relevant text reads, e.g.::

  ... stanoveny následující stropní ceny pro 12. – 14. 12. 2026:
  Maximální přípustná cena benzinu: 39,50 Kč s DPH / litr
  Maximální přípustná cena nafty: 41,37 Kč s DPH / litr ...

The validity period may be a single day ("15. 12. 2026") or a range whose
start omits the month and/or year it shares with the end ("12. – 14. 12.
2026", "28. 11. – 1. 12. 2026", "30. 12. 2026 – 2. 1. 2027").  If several
periods are listed, the latest one already in force wins (else the latest
announced one).

StationData mapping
-------------------
Page text                   → StationData key     Notes
--------------------------    ----------------     -----
"cena benzinu: X Kč"        → unleaded            CZK/L incl. VAT, cap price
"cena nafty: X Kč"          → diesel              CZK/L incl. VAT, cap price
period start date           → lastupdated         00:00 Europe/Prague as UTC ISO
"Czech Republic"            → name                Fixed label (national cap)
"CZ"                        → source_station_id   Country code used as station id

ProviderError is raised when no caps are found, or when the latest period
ended more than 7 days ago (the page is no longer being maintained).

Because STATION_LOOKUP_MODE is 'global_list', the station_id passed to
async_fetch is the country code 'CZ' (set during config entry creation).
async_list_stations returns a single entry for the national cap.
"""

from __future__ import annotations

import html
import logging
import re
from datetime import UTC, date, datetime, timedelta
from typing import ClassVar
from zoneinfo import ZoneInfo

from aiohttp import ClientResponseError, ClientSession, ClientTimeout

from ..const import API_TIMEOUT, UA_HEADER
from .base import BaseProvider, ProviderError, StationData

_LOGGER = logging.getLogger(__name__)

_PAGE_URL = (
    "https://mf.gov.cz/cs/kontrola-a-regulace/cenova-regulace-a-kontrola/"
    "maximalni-pripustne-ceny-benzinu-a-nafty"
)

_HEADERS: dict[str, str] = {
    "User-Agent": UA_HEADER,
    "Accept": "text/html",
}

_TIMEOUT = ClientTimeout(total=API_TIMEOUT * 2)

_PRAGUE_TZ = ZoneInfo("Europe/Prague")

# Reject data whose validity period ended longer ago than this.
_MAX_AGE = timedelta(days=7)

# "stropní ceny pro 12. – 14. 12. 2026:" → "12. – 14. 12. 2026"
_PERIOD_RE = re.compile(r"ceny pro\s+([\d.\s–—-]+?\d{4})\s*:")
_END_RE = re.compile(r"(\d{1,2})\.\s*(\d{1,2})\.\s*(\d{4})")
_START_RE = re.compile(r"(\d{1,2})\.(?:\s*(\d{1,2})\.)?(?:\s*(\d{4}))?")
_PETROL_RE = re.compile(r"cena benz[ií]nu:\s*(\d+(?:[,.]\d+)?)", re.IGNORECASE)
_DIESEL_RE = re.compile(r"cena nafty:\s*(\d+(?:[,.]\d+)?)", re.IGNORECASE)

# The station_id / source_station_id used for the national-average entry.
_NATIONAL_STATION_ID = "CZ"


class CzCcsProvider(BaseProvider):
    """Fetch Czech Republic government-capped national fuel prices.

    The Czech Ministry of Finance publishes maximum pump prices for petrol
    (Natural95) and diesel, effective since April 2026.  This provider
    parses them from the ministry's web page.

    Because no station-level data source exists for CZ, STATION_LOOKUP_MODE
    is 'global_list' and the provider tracks national-average caps only.
    The station_id for the single virtual "station" is the country code 'CZ'.

    Usage
    -----
    Constructor accepts no required parameters (the national average does not
    vary by location).  async_fetch ignores station_id and always returns the
    current national cap prices.  async_list_stations returns a single entry
    labelled with the current caps.
    """

    COUNTRY = "CZ"
    PROVIDER_KEY = "cz_ccs"
    LABEL = "MF ČR Price Caps (Czech Republic)"
    CONFIG_MODE = "station_id"
    STATION_LOOKUP_MODE = "global_list"
    POLL_INTERVAL_SECONDS = 3600 * 6  # caps change every few days; 6-hour poll is ample
    STATION_PAGE_URL: ClassVar[str] = "https://www.mfcr.cz"
    CURRENCY: ClassVar[str] = "Kč"

    CAPABILITIES: ClassVar[frozenset[str]] = frozenset(
        {
            # Fuel prices (CZK/litre, government-capped maximum)
            "unleaded",  # Natural95 cap price
            "diesel",  # Diesel cap price
            # Station / source identity
            "name",
            # Timing
            "lastupdated",
        }
    )

    STATION_ID_HINT = (
        "Czech Republic national average (government price cap). "
        "No station-level data is available for CZ. "
        "The station ID is fixed to 'CZ'."
    )

    def __init__(self, station_id: str = _NATIONAL_STATION_ID) -> None:
        """Initialise the provider.

        Args:
            station_id: Ignored for national-average providers; kept for
                        BaseProvider interface compatibility.  Defaults to 'CZ'.
        """
        self._station_id = station_id

    # ── Public interface ──────────────────────────────────────────────────────

    async def async_fetch(
        self,
        session: ClientSession,
        station_id: str,
    ) -> StationData:
        """Fetch and return the current Czech national fuel price caps.

        Args:
            session:    aiohttp ClientSession provided by the coordinator.
            station_id: Ignored; national average has no station selector.

        Returns:
            StationData dict with unleaded, diesel, lastupdated, name,
            source_station_id populated.  Values are CZK/litre.

        Raises:
            ProviderError: HTTP error, caps not found on the page, or the
                           latest validity period ended over 7 days ago.
        """
        text = await self._fetch_text(session)
        return _parse_page(text, datetime.now(_PRAGUE_TZ).date())

    async def async_fetch_station_name(
        self,
        session: ClientSession,
        station_id: str,
    ) -> str | None:
        """Return None — location-mode providers have no per-station name.

        The config flow will use the auto-generated 'Country (lat, lon)' title.

        Args:
            session:    aiohttp ClientSession.
            station_id: Ignored.
        """
        return None

    async def async_list_stations(
        self,
        session: ClientSession,
        **kwargs: object,
    ) -> list[tuple[str, str]]:
        """Return a single entry for the national average.

        Called by the config flow global_list step.  For national-average
        providers there is exactly one "station" — the country-wide cap price.

        Args:
            session: aiohttp ClientSession.
            lat:     Optional float — ignored (national average has no location).
            lng:     Optional float — ignored.
            radius_km: Optional float — ignored.

        Returns:
            List with one tuple: ('CZ', 'Czech Republic — National Cap:
            Natural95 … CZK/L, Diesel … CZK/L').  Returns empty list on fetch
            failure so the config flow can show a graceful error.
        """
        try:
            data = await self.async_fetch(session, _NATIONAL_STATION_ID)
        except Exception as err:
            _LOGGER.debug("async_list_stations failed: %s", err)
            return []

        price_parts: list[str] = []
        if data["unleaded"] is not None:
            price_parts.append(f"Natural95 {data['unleaded']:.2f} CZK/L")
        if data["diesel"] is not None:
            price_parts.append(f"Diesel {data['diesel']:.2f} CZK/L")
        label = f"Czech Republic — National Cap: {', '.join(price_parts)}"

        return [(_NATIONAL_STATION_ID, label)]

    # ── Internal helpers ──────────────────────────────────────────────────────

    async def _fetch_text(self, session: ClientSession) -> str:
        """Fetch the ministry page and return its visible text.

        Raises:
            ProviderError: HTTP error status.
            aiohttp.ClientError: Network-level failure (propagates to coordinator).
        """
        _LOGGER.debug("Fetching CZ fuel price caps from %s", _PAGE_URL)
        try:
            async with session.get(
                _PAGE_URL,
                headers=_HEADERS,
                timeout=_TIMEOUT,
            ) as response:
                response.raise_for_status()
                body = await response.text()
        except ClientResponseError as err:
            raise ProviderError(
                f"HTTP error fetching CZ fuel prices: {err.status} {err.message}"
            ) from err
        return _strip_html(body)


# ── Module-level helpers ──────────────────────────────────────────────────────


def _strip_html(body: str) -> str:
    """Drop scripts/styles and tags, unescape entities, collapse whitespace."""
    body = re.sub(r"(?is)<(script|style)\b.*?</\1>", " ", body)
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", body)))


def _safe_price(raw: object) -> float | None:
    """Parse and validate a CZK/litre price value.

    Czech fuel prices are in the range ~30–60 CZK/litre.  Values outside
    the plausible 0–500 CZK/litre range (i.e. non-positive or > 500) are
    rejected.  Czech decimal commas ("39,50") are accepted.

    Args:
        raw: Raw value (float, int, str, or None).

    Returns:
        Validated float rounded to 3 decimal places, or None if invalid.
    """
    if raw is None:
        return None
    try:
        val = float(str(raw).replace(",", "."))
    except ValueError:
        return None
    if val <= 0 or val > 500:
        return None
    return round(val, 3)


def _parse_period(phrase: str) -> tuple[date, date] | None:
    """Parse "12. – 14. 12. 2026" / "15. 12. 2026" into (start, end) dates.

    The start may omit the month and/or year shared with the end; a start
    without a year that would fall after the end belongs to the previous year
    ("30. 12. – 2. 1. 2027").  Returns None for anything unparseable.
    """
    parts = re.split(r"\s*[–—-]\s*", phrase.strip())
    end_m = _END_RE.fullmatch(parts[-1])
    start_m = _START_RE.fullmatch(parts[0])
    if len(parts) > 2 or not end_m or not start_m:
        return None
    try:
        end = date(int(end_m[3]), int(end_m[2]), int(end_m[1]))
        start = date(
            int(start_m[3] or end.year),
            int(start_m[2] or end.month),
            int(start_m[1]),
        )
        if start > end and start_m[2] and not start_m[3]:
            start = start.replace(year=end.year - 1)
    except ValueError:
        return None
    return (start, end) if start <= end else None


def _parse_page(text: str, today: date) -> StationData:
    """Build StationData from the stripped ministry page text.

    Args:
        text:  Visible page text (see _strip_html).
        today: Current date in Prague, for the staleness guard.

    Raises:
        ProviderError: No cap found, or the latest period ended > 7 days ago.
    """
    matches = list(_PERIOD_RE.finditer(text))
    best: tuple[date, date, float | None, float | None] | None = None
    for i, match in enumerate(matches):
        period = _parse_period(match[1])
        if period is None:
            continue
        stop = matches[i + 1].start() if i + 1 < len(matches) else len(text)
        block = text[match.end() : stop]
        petrol = _PETROL_RE.search(block)
        diesel = _DIESEL_RE.search(block)
        unleaded = _safe_price(petrol[1]) if petrol else None
        diesel_price = _safe_price(diesel[1]) if diesel else None
        # The ministry publishes the next period ahead of time: prefer the
        # latest period already in force, else the latest announced one.
        if (unleaded is not None or diesel_price is not None) and (
            best is None
            or (period[0] <= today, period[0]) > (best[0] <= today, best[0])
        ):
            best = (*period, unleaded, diesel_price)

    if best is None:
        raise ProviderError(
            "CZ fuel price caps not found on the Ministry of Finance page. "
            "The page format may have changed."
        )
    start, end, unleaded, diesel_price = best
    if today - end > _MAX_AGE:
        raise ProviderError(
            f"CZ fuel price caps are stale: latest period ended {end.isoformat()}."
        )

    lastupdated = (
        datetime(start.year, start.month, start.day, tzinfo=_PRAGUE_TZ)
        .astimezone(UTC)
        .isoformat()
    )
    _LOGGER.debug(
        "CZ fuel prices parsed: petrol=%s diesel=%s period=%s..%s",
        unleaded,
        diesel_price,
        start,
        end,
    )
    return {
        "unleaded": unleaded,
        "diesel": diesel_price,
        "name": "Czech Republic — National Cap Price",
        "lastupdated": lastupdated,
        "source_station_id": _NATIONAL_STATION_ID,
    }
