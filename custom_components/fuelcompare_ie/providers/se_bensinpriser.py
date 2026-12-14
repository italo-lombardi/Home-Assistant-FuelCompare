"""SEBensinpriserProvider — Swedish fuel prices from Bensinpriser.nu.

Bensinpriser.nu is a community-driven fuel price tracker for Sweden.
Prices are crowd-sourced and shown for a maximum of 3 days per station;
after 3 days with no new reports the price is removed.

Endpoint
--------
GET https://bensinpriser.nu/karta/data
    Returns a JSON array of all registered Swedish fuel stations (~3 000).
    No API key required.  No documented rate limit; the site serves the
    full dataset to the Leaflet map on every page load.

    Fields per station:
      id           — int, internal station identifier
      lat          — float, WGS84 latitude
      lng          — float, WGS84 longitude
      company      — str, brand/operator name (e.g. "St1", "Preem")
      address      — str, street address
      commune      — str, municipality (e.g. "Göteborg")
      county       — str, county/region (e.g. "Västra Götalands län")
      link         — str, relative URL path to station detail page
      price95      — float|null, petrol 95 (E10) price in SEK/litre
      priceDiesel  — float|null, diesel price in SEK/litre
      priceEtanol  — float|null, E85/ethanol price in SEK/litre
      priceBiodiesel — float|null, biodiesel price in SEK/litre
      countyLink   — str, URL slug for the county
      communeLink  — str, URL slug for the municipality
      companyLink  — str, URL slug for the company

Discovered via the map page (https://bensinpriser.nu/karta/) which
loads station data with ``$.getJSON("/karta/data", ...)``.

API investigation notes
-----------------------
- GET /api/stations?lat={lat}&lng={lng}  → HTTP 404 (endpoint does not exist)
- https://api.bensinpriser.nu/v1/stations → DNS lookup failure (subdomain
  does not exist)
- The only working data endpoint is /karta/data — a full-dataset dump.

Strategy
--------
Because the API returns all stations in a single response (no proximity
filter), distance filtering is performed client-side using haversine_km
from .base.  The full payload (~3 000 items, typically ~200 KB) is
fetched once per poll cycle and cached on the session; subsequent calls
within the same poll window reuse the cached copy.

STATION_LOOKUP_MODE = "location_search":
  async_list_stations() downloads the full dataset, applies haversine
  filtering, and returns stations within the configured radius sorted
  cheapest-first by petrol 95 price.

CONFIG_MODE = "station_id":
  The station ``id`` integer (stored as a string) is used as station_id.
  async_fetch() downloads the full dataset and finds the matching record.

Price source (changed Dec 2026)
-------------------------------
The ``/karta/data`` dump still lists every station with coordinates, brand,
and address, but it **no longer carries live prices** — the ``price95`` /
``priceDiesel`` / ``priceEtanol`` fields are now always null (the map UI moved
prices to a per-station ``tiers`` report-count object that is not an actual
price). The real prices are published on each station's detail page under a
``Aktuella kända priser`` ("current known prices") section:

    <section aria-labelledby="current-prices-h2">
      <ul>
        <li><span>95 (E10)</span><strong>18,09 kr/l</strong><small>7/12</small></li>
        <li><span>98 (E5)</span> <strong>19,29 kr/l</strong><small>7/12</small></li>
        <li><span>Diesel</span>  <strong>22,54 kr/l</strong><small>7/12</small></li>
        <li><span>Etanol</span>  <strong>15,14 kr/l</strong><small>7/12</small></li>
      </ul>
    </section>

So ``async_fetch`` finds the station in the dataset (for coordinates / brand /
the detail-page ``link``) and then fetches that one detail page to read prices.
This is a single extra GET per configured station per poll — not the full
dataset — so the added cost is bounded. The config-flow station list and name
lookup still use ``/karta/data`` only (no per-station fetch while browsing).

Price normalisation
-------------------
Bensinpriser.nu prices are already in SEK/litre (e.g. 17.54).  No cents
conversion is applied.  Swedish uses a comma decimal separator ("18,09"), so
the detail-page parser converts "," → "." before float().  "95 (E10)" maps to
'unleaded', "98 (E5)" to 'premium_unleaded', "Diesel" to 'diesel', "Etanol"
to 'e85'.

Report date
-----------
Each price carries a ``<small>DD/MM</small>`` report date (no year, no time).
The most recent one becomes ``lastupdated`` as local midnight
(Europe/Stockholm). The year is the current one unless that would put the
date in the future (a December date read in January is last year's).

POLL_INTERVAL_SECONDS = 3600
    STATION_PAGE_URL: ClassVar[str] = "https://bensinpriser.nu"
"""

from __future__ import annotations

import logging
import re
from datetime import date, datetime
from typing import Any, ClassVar
from urllib.parse import urlparse
from zoneinfo import ZoneInfo

from aiohttp import ClientSession, ClientTimeout

from ..const import API_TIMEOUT, UA_HEADER
from ._geo import haversine_km
from .base import BaseProvider, ProviderError, StationData

_LOGGER = logging.getLogger(__name__)

_DATA_URL = "https://bensinpriser.nu/karta/data"
_STATION_BASE_URL = "https://bensinpriser.nu"
# The only host we will fetch a detail page from. ``link`` comes from the
# third-party crowd-sourced feed, so an absolute/foreign URL there must not be
# fetched verbatim (SSRF) — same guard precedent as mt_fuel / me_fuel.
_EXPECTED_HOST = "bensinpriser.nu"

_HEADERS: dict[str, str] = {
    "User-Agent": UA_HEADER,
    "Accept": "application/json",
    "Referer": "https://bensinpriser.nu/karta/",
}

# Headers for the per-station HTML detail page (prices live here now).
_HTML_HEADERS: dict[str, str] = {
    "User-Agent": UA_HEADER,
    "Accept": "text/html",
    "Referer": "https://bensinpriser.nu/karta/",
}

_TIMEOUT = ClientTimeout(total=API_TIMEOUT)

# Map a detail-page fuel label to a StationData price key. Matched as a
# lowercased substring so "95 (E10)" → unleaded, "Diesel" → diesel, etc.
_FUEL_LABEL_KEYS: tuple[tuple[str, str], ...] = (
    ("95", "unleaded"),
    ("98", "premium_unleaded"),
    ("diesel", "diesel"),
    ("etanol", "e85"),
    ("e85", "e85"),
)

# Fallback regex: a price list item "<span>LABEL</span> ... <strong>NN,NN kr/l</strong>".
_PRICE_LI_RE = re.compile(
    r"<span>(?P<label>[^<]+)</span>\s*<strong>\s*(?P<price>[\d]+[.,]\d+)\s*kr",
    re.IGNORECASE,
)


_STOCKHOLM_TZ = ZoneInfo("Europe/Stockholm")

# Per-price report date "<small ...>DD/MM</small>" inside the price section.
_REPORT_DATE_RE = re.compile(r"<small[^>]*>\s*(\d{1,2})/(\d{1,2})\s*</small>")


def _parse_report_date(html: str, today: date | None = None) -> str | None:
    """Return the newest price report date in the price section as ISO 8601.

    The page gives DD/MM only; the year is ``today``'s unless that lands in
    the future, then the previous year. Returns None when no date is found.
    """
    start = html.find("current-prices-h2")
    if start < 0:
        return None
    end = html.find("</section>", start)
    section = html[start : end if end >= 0 else None]
    today = today or datetime.now(_STOCKHOLM_TZ).date()
    newest: date | None = None
    for m in _REPORT_DATE_RE.finditer(section):
        day, month = int(m.group(1)), int(m.group(2))
        for year in (today.year, today.year - 1):
            try:
                found = date(year, month, day)
            except ValueError:
                continue
            if found <= today:
                newest = max(newest or found, found)
                break
    if newest is None:
        return None
    return datetime(
        newest.year, newest.month, newest.day, tzinfo=_STOCKHOLM_TZ
    ).isoformat()


def _price_key_for_label(label: str) -> str | None:
    """Return the StationData price key for a detail-page fuel label, or None."""
    low = label.strip().lower()
    for needle, key in _FUEL_LABEL_KEYS:
        if needle in low:
            return key
    return None


def _parse_detail_prices(html: str) -> dict[str, float]:
    """Extract {price_key: price} from a station detail page's price section.

    Prefers BeautifulSoup (HA-core-bundled); falls back to a regex scan — the
    same precedent as be_carbu / md_fuel / lu_petrol. Swedish comma decimals
    are normalised. Only the first value seen per fuel key is kept.
    """
    prices: dict[str, float] = {}

    try:
        from bs4 import BeautifulSoup  # type: ignore[import-untyped]

        soup = BeautifulSoup(html, "html.parser")
        section = soup.find(attrs={"aria-labelledby": "current-prices-h2"})
        items = section.find_all("li") if section else []
        for li in items:
            span = li.find("span")
            strong = li.find("strong")
            if not span or not strong:
                continue
            key = _price_key_for_label(span.get_text())
            if key is None or key in prices:
                continue
            price = _parse_price(
                strong.get_text().replace("kr/l", "").replace(",", ".")
            )
            if price is not None:
                prices[key] = price
        if prices:
            return prices
    except Exception as err:  # pragma: no cover - bs4 present in CI/HA
        _LOGGER.debug("bs4 parse of Bensinpriser.nu detail page failed: %s", err)

    # Regex fallback (bs4 unavailable, or markup the soup path missed).
    for m in _PRICE_LI_RE.finditer(html):
        key = _price_key_for_label(m.group("label"))
        if key is None or key in prices:
            continue
        price = _parse_price(m.group("price").replace(",", "."))
        if price is not None:
            prices[key] = price
    return prices


def _parse_price(raw: Any) -> float | None:
    """Parse a Bensinpriser.nu price field.

    Returns None when the value is None, zero, or an unparseable value.
    Prices are already in SEK/litre — no cents conversion applied.

    Args:
        raw: Raw price value (float, int, None, or a string such as a
            comma-normalised figure scraped from the detail page).

    Returns:
        Rounded float price in SEK/litre, or None if invalid/unavailable.
    """
    if raw is None:
        return None
    try:
        val = float(raw)
    except (ValueError, TypeError):
        return None
    if val <= 0:
        return None
    return round(val, 3)


def _parse_station(station: dict[str, Any]) -> StationData:
    """Build a StationData dict from a Bensinpriser.nu station record.

    Args:
        station: Single station dict from the /karta/data array.

    Returns:
        Populated StationData dict.
    """
    lat_raw = station.get("lat")
    lng_raw = station.get("lng")
    try:
        latitude: float | None = float(lat_raw) if lat_raw is not None else None
    except (ValueError, TypeError):
        latitude = None
    try:
        longitude: float | None = float(lng_raw) if lng_raw is not None else None
    except (ValueError, TypeError):
        longitude = None

    link: str | None = station.get("link") or None
    website: str | None = f"{_STATION_BASE_URL}{link}" if link else None

    return {
        # Prices are no longer in /karta/data (always null there now); they are
        # filled in from the station detail page by async_fetch. Start as None.
        "unleaded": None,
        "premium_unleaded": None,
        "diesel": None,
        "e85": None,
        "name": station.get("company") or None,
        "brand": station.get("company") or None,
        "address": station.get("address") or None,
        "county": station.get("county") or None,
        "latitude": latitude,
        "longitude": longitude,
        "website": website,
    }


class SEBensinpriserProvider(BaseProvider):
    """Fetch Swedish fuel prices from Bensinpriser.nu.

    The full station dataset (~3 000 stations) is downloaded from
    /karta/data once per poll cycle.  Stations are identified by their
    integer ``id`` field (stored as a string in the config entry).

    Usage
    -----
    STATION_LOOKUP_MODE = 'location_search': the config flow supplies
    STATION_PAGE_URL: ClassVar[str] = "https://bensinpriser.nu"
    lat/lng + radius_km to async_list_stations(), which filters the full
    dataset by haversine distance and returns nearby stations.

    CONFIG_MODE = 'station_id': the user selects a station from the picker;
    async_fetch() looks up the selected station id in the full dataset.
    """

    COUNTRY = "SE"
    PROVIDER_KEY = "se_bensinpriser"
    LABEL = "Bensinpriser.nu (Sweden)"
    CONFIG_MODE = "station_id"
    STATION_LOOKUP_MODE = "location_search"
    PRESERVE_PICKER_ORDER = True  # nearest-first; see async_list_stations
    STATION_PAGE_URL: ClassVar[str] = "https://bensinpriser.nu"
    POLL_INTERVAL_SECONDS = 3600  # 1 hour as specified
    CURRENCY: ClassVar[str] = "kr"

    CAPABILITIES: ClassVar[frozenset[str]] = frozenset(
        {
            # Fuel prices
            "unleaded",
            "premium_unleaded",
            "diesel",
            "e85",
            "lastupdated",
            # Station identity
            "name",
            "brand",
            "address",
            "county",
            "latitude",
            "longitude",
            "website",
        }
    )

    STATION_ID_HINT = (
        "Enter the Bensinpriser.nu station ID (integer).  Use the station "
        "location search in the config flow to find your nearest stations "
        "and select one from the list."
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
            station_id:  Bensinpriser.nu station id integer as a string
                         (e.g. ``'13'``).
            latitude:    WGS84 latitude of the search centre used by
                         async_list_stations (stored for convenience).
            longitude:   WGS84 longitude of the search centre.
            radius_km:   Search radius in kilometres for async_list_stations.
        """
        self._station_id = station_id
        self._latitude = latitude
        self._longitude = longitude
        self._radius_km = radius_km if radius_km is not None else 10.0

    # ── Public interface ──────────────────────────────────────────────────────

    async def async_fetch(
        self,
        session: ClientSession,
        station_id: str,
    ) -> StationData:
        """Fetch and return normalised station data for station_id.

        Downloads the full /karta/data dataset for the station's metadata
        (coordinates, brand, address, detail-page link), then fetches that one
        detail page and parses the live prices from it — the /karta/data dump
        no longer carries prices. The dataset is not cached between poll cycles
        (the coordinator manages cadence via POLL_INTERVAL_SECONDS).

        Args:
            session:    aiohttp ClientSession provided by the coordinator.
            station_id: Bensinpriser.nu station id (integer as string).

        Returns:
            StationData dict with all CAPABILITIES keys populated.

        Raises:
            ProviderError: station_id not found in the dataset, or the
                           dataset could not be parsed as a JSON array.
        """
        stations = await self._fetch_all_stations(session)

        station = _find_station(stations, station_id)
        if station is None:
            raise ProviderError(
                f"Bensinpriser.nu station id '{station_id}' not found in the "
                "full dataset.  Verify the id is correct by using the location "
                "search in the config flow, or check "
                "https://bensinpriser.nu/karta/ directly."
            )

        data = _parse_station(station)

        # Prices live only on the detail page now. Fetch it and merge; a
        # priceless page leaves prices None, a failed request raises.
        link = station.get("link")
        if link:
            html = await self._fetch_detail_html(session, str(link))
            for key, value in _parse_detail_prices(html).items():
                data[key] = value  # type: ignore[literal-required]
            data["lastupdated"] = _parse_report_date(html)

        _LOGGER.debug(
            "Bensinpriser.nu parsed data for station %s: unleaded=%s diesel=%s e85=%s",
            station_id,
            data.get("unleaded"),
            data.get("diesel"),
            data.get("e85"),
        )

        return data

    async def _fetch_detail_html(self, session: ClientSession, link: str) -> str:
        """Fetch one station detail page and return its HTML.

        A reachable page with no fresh crowd-sourced price parses to {} (prices
        stay None, which is the truth). A failed request (network error, HTTP
        error such as a Cloudflare 403 challenge) raises ProviderError so the
        coordinator keeps the last good prices and surfaces the failure,
        instead of silently blanking every price sensor.

        ``link`` originates from the untrusted /karta/data feed, so the
        resolved URL is pinned to the bensinpriser.nu host before any request —
        an absolute/foreign link is refused (SSRF guard), not fetched.
        """
        url = link if link.startswith("http") else f"{_STATION_BASE_URL}{link}"
        parsed = urlparse(url)
        if parsed.scheme not in ("http", "https") or parsed.netloc != _EXPECTED_HOST:
            _LOGGER.warning(
                "Bensinpriser.nu: refusing detail fetch to unexpected host %r "
                "(SSRF guard); station loads without prices",
                parsed.netloc,
            )
            return ""
        try:
            async with session.get(
                url, headers=_HTML_HEADERS, timeout=_TIMEOUT
            ) as response:
                response.raise_for_status()
                html = await response.text()
        except Exception as err:
            raise ProviderError(
                f"Bensinpriser.nu detail page fetch failed for {url}: {err}"
            ) from err
        return html

    async def async_fetch_station_name(
        self,
        session: ClientSession,
        station_id: str,
    ) -> str | None:
        """Return the station display name for the config flow, or None.

        Downloads the full dataset and returns the ``company`` field for
        the matching station.  Returns None on any failure so the config
        flow can fall back to ``'Station {id}'``.

        Args:
            session:    aiohttp ClientSession.
            station_id: Bensinpriser.nu station id (integer as string).
        """
        try:
            stations = await self._fetch_all_stations(session)
            record = _find_station(stations, station_id)
            if record:
                name: str | None = record.get("company") or None
                address: str | None = record.get("address") or None
                if name and address:
                    return f"{name} — {address}"
                return name or None
        except Exception as err:
            _LOGGER.debug("Failed to fetch station name for %s: %s", station_id, err)
        return None

    async def async_list_stations(
        self,
        session: ClientSession,
        **kwargs: Any,
    ) -> list[tuple[str, str]]:
        """Return (station_id, display_label) pairs for the config flow station picker.

        Downloads the full /karta/data dataset, filters by haversine distance,
        and returns stations within radius_km sorted nearest-first.

        Args:
            session:   aiohttp ClientSession.
            lat:       Search centre latitude (overrides constructor value).
            lng:       Search centre longitude (overrides constructor value).
            radius_km: Search radius in kilometres (overrides constructor value).

        Returns:
            List of (str(id), "Company, Address (#id[:8])")
            tuples sorted by distance (label breaks ties).  Empty list on any
            failure.
        """
        lat: float | None = (
            kwargs["lat"] if kwargs.get("lat") is not None else self._latitude
        )  # type: ignore[assignment]
        lng: float | None = (
            kwargs["lng"] if kwargs.get("lng") is not None else self._longitude
        )  # type: ignore[assignment]
        radius_km: float = (
            float(kwargs["radius_km"])
            if kwargs.get("radius_km") is not None
            else float(self._radius_km)
        )

        if lat is None or lng is None:
            _LOGGER.debug(
                "async_list_stations called without lat/lng for Bensinpriser.nu; "
                "returning empty list"
            )
            return []

        try:
            stations = await self._fetch_all_stations(session)
        except Exception as err:
            _LOGGER.debug(
                "async_list_stations failed to fetch Bensinpriser.nu dataset: %s", err
            )
            return []

        result: list[tuple[float, str, str]] = []
        for station in stations:
            s_lat_raw = station.get("lat")
            s_lng_raw = station.get("lng")
            try:
                s_lat = float(s_lat_raw) if s_lat_raw is not None else None
                s_lng = float(s_lng_raw) if s_lng_raw is not None else None
            except (ValueError, TypeError):
                continue

            if s_lat is None or s_lng is None:
                continue

            dist = haversine_km(lat, lng, s_lat, s_lng)
            if dist > radius_km:
                continue

            sid = station.get("id")
            if sid is None:
                continue
            uid = str(sid)

            company: str = station.get("company") or ""
            address: str = station.get("address") or ""

            # Build label: "{company/name}, {address} (#{station_id[:8]})"
            name_part = company or address or uid
            addr_part = address if company and address else ""
            if addr_part:
                label = f"{name_part}, {addr_part} (#{uid[:8]})"
            else:
                label = f"{name_part} (#{uid[:8]})"

            result.append((dist, uid, label))

        # Nearest first: crowd-sourced prices go stale per brand, so an
        # alphabetical sort buried fresh nearby stations behind stale ones.
        result.sort(key=lambda x: (x[0], x[2]))
        return [(uid, label) for _dist, uid, label in result]

    # ── Internal helpers ──────────────────────────────────────────────────────

    async def _fetch_all_stations(
        self,
        session: ClientSession,
    ) -> list[dict[str, Any]]:
        """Download and return the full /karta/data station list.

        The endpoint returns the stations either as a bare JSON array (older
        shape) or wrapped in an object ``{"stations": [...]}`` (current shape);
        both are accepted.

        Args:
            session: aiohttp ClientSession.

        Returns:
            List of station dicts.

        Raises:
            ProviderError: Response was not a recognised stations shape or the
                           request returned an HTTP error.
            aiohttp.ClientError: On network errors (propagates to coordinator).
        """
        _LOGGER.debug(
            "Fetching Bensinpriser.nu full station dataset from %s", _DATA_URL
        )

        async with session.get(
            _DATA_URL,
            headers=_HEADERS,
            timeout=_TIMEOUT,
        ) as response:
            response.raise_for_status()
            payload: Any = await response.json(content_type=None)

        # Current API shape: {"stations": [...]}. Older shape: a bare [...].
        if isinstance(payload, dict):
            payload = payload.get("stations")
        if not isinstance(payload, list):
            raise ProviderError(
                "Bensinpriser.nu /karta/data returned unexpected format "
                "(expected a stations array or an object with a 'stations' list)"
            )

        return payload  # type: ignore[return-value]


# ── Module-level helpers ──────────────────────────────────────────────────────


def _find_station(
    stations: list[dict[str, Any]], station_id: str
) -> dict[str, Any] | None:
    """Return the station record matching station_id, or None.

    Matches on the ``id`` field (integer in the API).  station_id may be
    passed as a string (config entry storage format) and is compared by
    string equality against str(station["id"]).

    Args:
        stations:   List of station dicts from /karta/data.
        station_id: Target id as a string.

    Returns:
        Matching station dict, or None if not found.
    """
    for station in stations:
        if str(station.get("id", "")) == station_id:
            return station
    return None
