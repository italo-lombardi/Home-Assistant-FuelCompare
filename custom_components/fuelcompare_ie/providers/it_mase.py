"""ItMaseProvider — Italian government fuel price data (MIMIT/MASE).

Source: Ministero delle Imprese e del Made in Italy (MIMIT), Italy.
Mandatory fuel price disclosure under Italian law (Decreto Trasparenza).
Endpoints (both pipe-delimited CSV, updated daily ~08:00 local time):
  1. https://www.mimit.gov.it/images/exportCSV/prezzo_alle_8.csv
     Price file — 5 fields per row, ~93 k rows.
  2. https://www.mimit.gov.it/images/exportCSV/anagrafica_impianti_attivi.csv
     Station metadata — 10 fields per row (with a resilient parser for the
     ~0.4 % of rows that embed a literal pipe in the station name field).

Both files share the same quirk: line 1 is a human-readable extraction-date
banner ("Estrazione del YYYY-MM-DD") that must be skipped; the actual column
header is on line 2; data begins on line 3.

Join key: idImpianto (numeric integer string, e.g. "3464").

Fuel type mapping (descCarburante → StationData key):
  Benzina          → unleaded
  Gasolio          → diesel
  GPL              → lpg
  Metano           → cng
  Branded grades   → premium_unleaded / premium_diesel (see _PREMIUM_*_DESCS;
                     e.g. Blue Super, HiQ Perform+, Blue Diesel, Hi-Q Diesel)
  Every non-base product (incl. unmapped ones such as HVO) is also exposed
  under its MIMIT name via the ``products`` dict → one sensor per product.

Prices come from the live osservaprezzi detail API when it answers (the
daily CSV is an extract of the previous day and lags up to ~32 h); the CSV
is the fallback.

The two CSVs (~7.5 MB) are cached at module level, shared by every entry and
re-downloaded at most once a day. A failed download serves the cached copy;
with no cache at all, a working detail API still yields live prices plus its
name/brand/address (no coordinates or province until the CSVs load).

Opening hours come from the detail API ``orariapertura`` list
(giornoSettimanaId 1..7 = Mon..Sun; 8 = holidays, ignored) and are exposed as
an OSM opening_hours string, e.g. "Mo-Sa 08:00-12:30,15:30-18:30". H24 days
are "00:00-24:00", closed days "off"; not-communicated days are omitted.

isSelf: "0" = attended / full-service; "1" = self-service.
When both variants exist for the same fuel type, the cheapest price wins
(self-service is typically 10–20 c/L cheaper than attended).

dtComu format: DD/MM/YYYY HH:MM:SS, Italian local time (converted to UTC).

Licence: IODL 2.0 (Italian Open Data Licence v2.0).
"""

from __future__ import annotations

import asyncio
import functools
import logging
import time
from datetime import UTC, datetime
from typing import Any, ClassVar
from zoneinfo import ZoneInfo

from aiohttp import ClientSession, ClientTimeout

from ..const import API_TIMEOUT, UA_HEADER
from ._geo import haversine_km as _haversine_km
from ._hours import compress_week
from .base import (
    BaseProvider,
    ProviderError,
    StationData,
)

_LOGGER = logging.getLogger(__name__)

# ── Endpoint URLs ─────────────────────────────────────────────────────────────

_PRICE_URL = "https://www.mimit.gov.it/images/exportCSV/prezzo_alle_8.csv"
_META_URL = "https://www.mimit.gov.it/images/exportCSV/anagrafica_impianti_attivi.csv"

# Osservaprezzi per-station detail API (phone/website/services). Best-effort
# enrichment only — a failure here must never break the price fetch.
_DETAIL_URL = "https://carburanti.mise.gov.it/ospzApi/registry/servicearea/{station_id}"

# ── HTTP settings ─────────────────────────────────────────────────────────────

_HEADERS: dict[str, str] = {
    "User-Agent": UA_HEADER,
    "Accept": "*/*",
}
# The price CSV is ~3.6 MB and may be slow on Italian government servers;
# give it 3× the standard timeout.
_TIMEOUT = ClientTimeout(total=API_TIMEOUT * 3)

# ── Shared CSV cache ─────────────────────────────────────────────────────────

# url → (time.monotonic() of download, parsed data). Shared by every entry so
# N stations cost one download a day, not N per hour.
# ponytail: plain 24 h age, not aligned to MIMIT's ~08:00 regeneration; the CSV
# is only metadata + price fallback now that live prices come from the detail API.
_CSV_TTL_SECONDS = 86400
_CSV_RETRY_SECONDS = 3600  # after a failed refresh, keep the stale copy this long
_CSV_CACHE: dict[str, tuple[float, Any]] = {}
_CSV_LOCKS: dict[str, asyncio.Lock] = {}
# URL -> monotonic time of the last failed download when nothing is cached, so
# entries queued on the lock fail fast instead of each waiting out a timeout.
_CSV_FAILED: dict[str, float] = {}
_CSV_FAIL_FAST_SECONDS = 300

# ── Field encodings ───────────────────────────────────────────────────────────

_PRICE_ENCODING = "latin-1"
_META_ENCODING = "utf-8"

# ── Fuel type mapping ─────────────────────────────────────────────────────────

# The four base fuels every station reports under a generic name.
_BASE_DESC_TO_KEY: dict[str, str] = {
    "Benzina": "unleaded",
    "Gasolio": "diesel",
    "GPL": "lpg",
    "Metano": "cng",
}

# Branded / special grades as published in the live MIMIT feed (Dec 2026),
# folded into the canonical premium keys the card and cheapest-station
# comparison understand. The cheapest premium product at a station wins.
# ponytail: explicit list, a renamed brand product drops out until added here;
# every product is still exposed by name via the per-product sensors.
_PREMIUM_UNLEADED_DESCS: frozenset[str] = frozenset(
    {
        "Blue Super",
        "HiQ Perform+",
        "HiQ Perform B100 Ottani",
        "Benzina speciale",
        "Benzina WR 100",
        "Benzina Shell V Power",
        "Benzina Energy 98 ottani",
        "Benzina Plus 98",
    }
)
_PREMIUM_DIESEL_DESCS: frozenset[str] = frozenset(
    {
        "Blue Diesel",
        "Supreme Diesel",
        "Hi-Q Diesel",
        "Gasolio speciale",
        "Gasolio Premium",
        "Diesel Shell V Power",
        "DieselMax",
        "S-Diesel",
        "Excellium Diesel",
        "Gasolio Oro Diesel",
        "Gasolio Energy D",
        "E-DIESEL",
        "GP DIESEL",
        "Gasolio Ecoplus",
    }
)

_DESC_TO_KEY: dict[str, str] = {
    **_BASE_DESC_TO_KEY,
    **dict.fromkeys(_PREMIUM_UNLEADED_DESCS, "premium_unleaded"),
    **dict.fromkeys(_PREMIUM_DIESEL_DESCS, "premium_diesel"),
}

# Every non-base product is also bucketed by its MIMIT name so it can get its
# own sensor. Self-service and attended prices are kept apart: the product
# sensor shows the self price and falls back to attended when only that exists.
_PRODUCT_SELF_PREFIX = "product_self:"
_PRODUCT_SERVITO_PREFIX = "product_servito:"

# dtComu and the detail API's local fields are Italian wall-clock time.
_ROME_TZ = ZoneInfo("Europe/Rome")

# Base fuel key → its attended-service (servito) variant. Only the two
# mainstream fuels carry a servito split (self vs attended diverge mostly on
# these; ~40% of stations price servito for them in the MIMIT feed).
_SERVITO_KEYS: dict[str, str] = {
    "unleaded": "unleaded_servito",
    "diesel": "diesel_servito",
}


# ── Module-level CSV parsing helpers ─────────────────────────────────────────


def _skip_banner(text: str) -> str:
    """Strip the 'Estrazione del YYYY-MM-DD' banner (line 1) from a CSV text.

    Both MIMIT CSV files begin with a single non-header line.  This function
    removes it so the remaining text can be fed to a standard CSV reader with
    the header on its first line.

    Args:
        text: Raw decoded CSV text.

    Returns:
        Text with the first line removed.
    """
    idx = text.find("\n")
    if idx == -1:
        return text
    return text[idx + 1 :]


def _parse_price_csv(
    text: str,
) -> tuple[dict[str, dict[str, list[float]]], dict[str, str | None]]:
    """Parse the price CSV and return prices and per-station timestamps.

    The returned tuple contains two dicts:

    1. prices — station → fuel → [prices]::

        {
          "3464": {
            "unleaded": [2.389, 2.029],
            "diesel":   [2.479, 2.119],
            ...
          },
          ...
        }

    2. timestamps — station → latest ISO 8601 dtComu string (or None)::

        {"3464": "2026-06-13T08:00:00", ...}

    Multiple price rows exist per (station, fuel) pair because attended ("0")
    and self-service ("1") prices are reported on separate rows.  Both are
    collected; the caller selects the cheapest.  The *latest* dtComu seen for
    each station is stored; rows are typically all identical for a given station
    but the maximum is taken to be safe.

    Args:
        text: Decoded price CSV text (banner already stripped).

    Returns:
        Tuple of (prices dict, timestamps dict).
    """
    prices: dict[str, dict[str, list[float]]] = {}
    timestamps: dict[str, str | None] = {}
    lines = text.splitlines()
    # Skip the header row (first line after banner strip)
    for line in lines[1:]:
        line = line.strip()
        if not line:
            continue
        parts = line.split("|")
        if len(parts) < 3:
            continue
        station_id = parts[0].strip()
        desc = parts[1].strip()
        price_str = parts[2].strip()

        # Extract dtComu timestamp from index 4 when present
        dtcomu_raw = parts[4].strip() if len(parts) >= 5 else ""
        iso_ts = _parse_dtcomu(dtcomu_raw) if dtcomu_raw else None

        try:
            price = float(price_str)
        except ValueError:
            price = 0.0
        if price > 0:
            is_self = parts[3].strip() if len(parts) >= 4 else ""
            _add_price(prices.setdefault(station_id, {}), desc, price, is_self == "1")

        # Keep the latest timestamp seen for this station
        if iso_ts is not None:
            existing = timestamps.get(station_id)
            if existing is None or iso_ts > existing:
                timestamps[station_id] = iso_ts

    return prices, timestamps


def _add_price(
    station_prices: dict[str, list[float]], desc: str, price: float, is_self: bool
) -> None:
    """Bucket one (fuel name, price, self/attended) row into a station's prices.

    Mapped fuels go to their canonical key (cheapest of self + attended wins);
    base fuels additionally keep the attended price under ``*_servito``; every
    non-base product is also kept by name for its per-product sensor.
    """
    fuel_key = _DESC_TO_KEY.get(desc)
    if fuel_key is not None:
        station_prices.setdefault(fuel_key, []).append(price)
        servito_key = _SERVITO_KEYS.get(fuel_key)
        if servito_key is not None and not is_self:
            station_prices.setdefault(servito_key, []).append(price)
    if desc and desc not in _BASE_DESC_TO_KEY:
        prefix = _PRODUCT_SELF_PREFIX if is_self else _PRODUCT_SERVITO_PREFIX
        station_prices.setdefault(prefix + desc, []).append(price)


def _products(prices: dict[str, list[float]]) -> dict[str, float]:
    """Return {MIMIT product name: price} — self price, attended as fallback."""
    names = {
        key.split(":", 1)[1]
        for key in prices
        if key.startswith((_PRODUCT_SELF_PREFIX, _PRODUCT_SERVITO_PREFIX))
    }
    # Every bucketed name has at least one positive price, so never None.
    return {
        name: _cheapest_price(prices.get(_PRODUCT_SELF_PREFIX + name, []))
        or _cheapest_price(prices[_PRODUCT_SERVITO_PREFIX + name])
        for name in sorted(names)
    }


def _parse_detail_prices(
    detail: dict[str, Any],
) -> tuple[dict[str, list[float]], str | None]:
    """Build live prices from the detail API ``fuels`` list.

    The daily CSV is an extract of the previous day, so it lags the live
    registry by up to ~32 h; the detail API carries each price as submitted.
    Duplicate (name, isSelf) rows keep only the latest ``insertDate``.

    Returns:
        (fuel_key → [prices], latest insertDate as UTC ISO 8601 or None).
        Empty prices when the payload has no usable fuel rows.
    """
    latest: dict[tuple[str, bool], tuple[str, float]] = {}
    fuels = detail.get("fuels")
    if not isinstance(fuels, list):
        return {}, None
    for row in fuels:
        if not isinstance(row, dict):
            continue
        name = _clean_str(row.get("name"))
        price = row.get("price")
        inserted = _clean_str(row.get("insertDate"))
        if not name or isinstance(price, bool) or not isinstance(price, (int, float)):
            continue
        if price <= 0:
            continue
        key = (name, row.get("isSelf") is True)
        if key not in latest or inserted > latest[key][0]:
            latest[key] = (inserted, float(price))

    prices: dict[str, list[float]] = {}
    for (name, is_self), (_inserted, price) in latest.items():
        _add_price(prices, name, price, is_self)
    stamps = [_parse_insert_date(ins) for ins, _price in latest.values()]
    valid = [s for s in stamps if s is not None]
    return prices, (max(valid) if valid else None)


def _parse_insert_date(value: str) -> str | None:
    """Normalise a detail-API ``insertDate`` (UTC, 'Z') to UTC ISO 8601."""
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC).isoformat()


def _parse_meta_csv(text: str) -> dict[str, dict[str, Any]]:
    """Parse the station metadata CSV.

    Field order (10 canonical fields)::

        idImpianto | Gestore | Bandiera | Tipo Impianto | Nome Impianto |
        Indirizzo  | Comune  | Provincia | Latitudine   | Longitudine

    CAUTION: ~103 rows (~0.4 %) embed a literal pipe inside "Nome Impianto",
    producing 11 or more fields.  The safe strategy is to anchor from the
    right: Latitudine and Longitudine are always the last two fields and are
    always numeric decimal strings.  Fields [4..n-5] are joined back as the
    station name.

    Args:
        text: Decoded metadata CSV text (banner already stripped).

    Returns:
        Dict: station_id → {gestore, bandiera, tipo, nome, indirizzo,
                             comune, provincia, lat, lon}
    """
    result: dict[str, dict[str, Any]] = {}
    lines = text.splitlines()
    # Skip header row
    for line in lines[1:]:
        line = line.strip()
        if not line:
            continue
        parts = line.split("|")
        if len(parts) < 10:
            continue  # malformed row — skip

        station_id = parts[0].strip()
        gestore = parts[1].strip()
        bandiera = parts[2].strip()
        tipo = parts[3].strip()

        # Anchor from the right to handle embedded pipes in station name
        # Last two fields are always Latitudine, Longitudine (numeric).
        # Fields [-5:] are: Indirizzo, Comune, Provincia, Lat, Lon.
        lon_str = parts[-1].strip()
        lat_str = parts[-2].strip()
        provincia = parts[-3].strip()
        comune = parts[-4].strip()
        indirizzo = parts[-5].strip()

        # Reconstruct station name from any middle parts
        nome_parts = parts[4 : len(parts) - 5]
        nome = "|".join(nome_parts).strip()

        try:
            lat = float(lat_str)
            lon = float(lon_str)
        except ValueError:
            lat = None  # type: ignore[assignment]
            lon = None  # type: ignore[assignment]

        result[station_id] = {
            "gestore": gestore,
            "bandiera": bandiera,
            "tipo": tipo,
            "nome": nome,
            "indirizzo": indirizzo,
            "comune": comune,
            "provincia": provincia,
            "lat": lat,
            "lon": lon,
        }

    return result


def _load_price_csv(
    text: str,
) -> tuple[dict[str, dict[str, list[float]]], dict[str, str | None]]:
    """Parse the raw price CSV; raise ProviderError when it yields no prices."""
    price_data, timestamps_data = _parse_price_csv(_skip_banner(text))
    if not price_data:
        raise ProviderError(
            "MIMIT price CSV parsed to empty dataset — possible format change."
        )
    return price_data, timestamps_data


def _load_meta_csv(text: str) -> dict[str, dict[str, Any]]:
    """Parse the raw metadata CSV; raise ProviderError when it yields no rows."""
    meta_data = _parse_meta_csv(_skip_banner(text))
    if not meta_data:
        raise ProviderError(
            "MIMIT metadata CSV parsed to empty dataset — possible format change."
        )
    return meta_data


def _day_window(day: dict[str, Any]) -> str | None:
    """Return one ``orariapertura`` day as an OSM time spec, or None (no data)."""
    if day.get("flagNonComunicato") is True:
        return None
    if day.get("flagH24") is True:
        return "00:00-24:00"
    if day.get("flagChiusura") is True:
        return "off"
    if day.get("flagOrarioContinuato") is True:
        pairs = [("oraAperturaOrarioContinuato", "oraChiusuraOrarioContinuato")]
    else:
        pairs = [
            ("oraAperturaMattina", "oraChiusuraMattina"),
            ("oraAperturaPomeriggio", "oraChiusuraPomeriggio"),
        ]
    windows = [
        f"{_clean_str(day.get(start))}-{_clean_str(day.get(end))}"
        for start, end in pairs
        if _clean_str(day.get(start)) and _clean_str(day.get(end))
    ]
    return ",".join(windows) or None


def _parse_opening_hours(days: object) -> str | None:
    """Build an OSM opening_hours string from the detail API ``orariapertura``."""
    if not isinstance(days, list):
        return None
    # ponytail: one row per weekday seen live; if MIMIT ever sends separate
    # self/servito rows for a day, the last one wins.
    by_day = {
        day.get("giornoSettimanaId"): day for day in days if isinstance(day, dict)
    }
    return compress_week(
        [
            _day_window(by_day[idx]) if idx in by_day else None
            for idx in range(1, 8)  # 1..7 = Mon..Sun; 8 (holidays) ignored
        ]
    )


def _parse_dtcomu(dtcomu: str) -> str | None:
    """Parse an Italian DD/MM/YYYY HH:MM:SS timestamp to ISO 8601.

    Args:
        dtcomu: Timestamp string in "DD/MM/YYYY HH:MM:SS" format.

    dtComu is Italian local time (CET/CEST); it is converted to UTC so the
    sensor does not mislabel wall-clock time as UTC (+1 h winter, +2 h summer).

    Returns:
        UTC ISO 8601 string (e.g. "2026-06-11T17:30:07+00:00"), or None.
    """
    try:
        dt = datetime.strptime(dtcomu, "%d/%m/%Y %H:%M:%S")
        return dt.replace(tzinfo=_ROME_TZ).astimezone(UTC).isoformat()
    except (ValueError, TypeError):
        return None


def _cheapest_price(prices: list[float]) -> float | None:
    """Return the cheapest price from a list, or None if the list is empty."""
    if not prices:
        return None
    return round(min(prices), 3)


def _clean_str(value: object) -> str:
    """Return a stripped string only when ``value`` is a str, else ''.

    Guards against non-string JSON values (e.g. a numeric phoneNumber) that
    would raise AttributeError on ``.strip()`` and crash the price fetch.
    """
    return value.strip() if isinstance(value, str) else ""


def _merge_detail(data: StationData, detail: dict[str, Any]) -> None:
    """Merge best-effort enrichment fields from the detail API into StationData.

    Mutates ``data`` in place. Only sets keys when the detail payload actually
    carries a non-empty value, so a sparse detail record never blanks out data
    already present. Non-string field values are ignored (never raise).

    Args:
        data:   StationData dict to enrich (mutated).
        detail: Parsed JSON from the osservaprezzi per-station detail API.
    """
    phone = _clean_str(detail.get("phoneNumber"))
    if phone:
        data["phone"] = phone

    website = _clean_str(detail.get("website"))
    if website:
        data["website"] = website

    # services: list of {id, description} → amenities dict {description: True}.
    services = detail.get("services")
    if isinstance(services, list):
        amenities: dict[str, bool] = {}
        for svc in services:
            if isinstance(svc, dict):
                desc = _clean_str(svc.get("description"))
                if desc:
                    amenities[desc] = True
        if amenities:
            data["amenities"] = amenities

    opening_hours = _parse_opening_hours(detail.get("orariapertura"))
    if opening_hours:
        data["opening_hours"] = opening_hours


def _build_station_data(
    station_id: str,
    meta: dict[str, Any],
    prices: dict[str, list[float]],
    last_updated: str | None,
) -> StationData:
    """Assemble a StationData dict from parsed metadata and prices.

    Args:
        station_id:   MIMIT numeric station ID string.
        meta:         Metadata dict from _parse_meta_csv.
        prices:       fuel_key → [prices] from _parse_price_csv.
        last_updated: ISO 8601 timestamp of the most recent price submission,
                      or None.

    Returns:
        Populated StationData dict.
    """
    lat = meta.get("lat")
    lon = meta.get("lon")

    # Address: combine street + municipality
    indirizzo = meta.get("indirizzo") or ""
    comune = meta.get("comune") or ""
    address_parts = [p for p in [indirizzo, comune] if p]
    address = ", ".join(address_parts) or None

    return {
        "unleaded": _cheapest_price(prices.get("unleaded", [])),
        "diesel": _cheapest_price(prices.get("diesel", [])),
        "lpg": _cheapest_price(prices.get("lpg", [])),
        "cng": _cheapest_price(prices.get("cng", [])),
        "premium_unleaded": _cheapest_price(prices.get("premium_unleaded", [])),
        "premium_diesel": _cheapest_price(prices.get("premium_diesel", [])),
        "products": _products(prices),
        "unleaded_servito": _cheapest_price(prices.get("unleaded_servito", [])),
        "diesel_servito": _cheapest_price(prices.get("diesel_servito", [])),
        "name": meta.get("nome") or None,
        "brand": meta.get("bandiera") or None,
        "address": address,
        "county": meta.get("provincia") or None,
        "latitude": lat if isinstance(lat, float) else None,
        "longitude": lon if isinstance(lon, float) else None,
        "lastupdated": last_updated,
    }


# ── Provider class ────────────────────────────────────────────────────────────


class ItMaseProvider(BaseProvider):
    """Fetch Italian fuel prices from the MIMIT/MASE open-data CSV files.

    Both CSV files (the price file is ~3.6 MB, the metadata file is ~2 MB)
    are cached module-wide for a day and joined on idImpianto.  STATION_LOOKUP_MODE
    is 'location_search': the user supplies lat/lng + radius_km and all
    matching stations are returned sorted cheapest-first.

    CONFIG_MODE is 'location' — the coordinator creates one entity entry per
    nearby station rather than tracking a single fixed station by ID.

    Polling interval: 3600 s (1 hour) — the files are regenerated once daily
    at ~08:00 local time but this aligns with any intra-day republications.
    """

    COUNTRY = "IT"
    PROVIDER_KEY = "it_mase"
    LABEL = "MIMIT/MASE (Italy)"
    CONFIG_MODE = "location"
    STATION_LOOKUP_MODE = "location_search"
    POLL_INTERVAL_SECONDS = 3600
    STATION_PAGE_URL: ClassVar[str] = "https://www.mimit.gov.it"

    CAPABILITIES: ClassVar[frozenset[str]] = frozenset(
        {
            "unleaded",
            "diesel",
            "lpg",
            "cng",
            "premium_unleaded",
            "premium_diesel",
            "products",
            "unleaded_servito",
            "diesel_servito",
            "lastupdated",
            "name",
            "brand",
            "county",
            "address",
            "latitude",
            "longitude",
            # Identity/contact + services enrichment from the per-station
            # osservaprezzi detail API (best-effort; may be absent per station).
            "phone",
            "website",
            "amenities",
            "opening_hours",
        }
    )

    STATION_ID_HINT = (
        "Enter the MIMIT station ID (idImpianto) — a numeric string "
        "found in the MIMIT open-data CSV files, e.g. '3464'."
    )

    def __init__(
        self,
        station_id: str,
        county: str | None = None,
        latitude: float | None = None,
        longitude: float | None = None,
        radius_km: float | None = None,
    ) -> None:
        """Initialise the provider.

        Args:
            station_id:  MIMIT numeric station ID (idImpianto) as a string.
                         Also used as the coordinator entity key.
            county:      Optional Italian province code (e.g. 'RM' for Rome).
                         Not used for filtering — stored for informational use.
            latitude:    WGS84 latitude of the user's location.
            longitude:   WGS84 longitude of the user's location.
            radius_km:   Search radius in kilometres.  Stations beyond this
                         distance are excluded from async_list_stations results.
        """
        self._station_id = station_id
        self._county = county
        self._latitude = latitude
        self._longitude = longitude
        self._radius_km = radius_km if radius_km is not None else 10.0
        # Last live (detail-API) prices + their timestamp. When a lookup fails,
        # these beat the daily CSV while newer than it — otherwise one failed
        # poll would flip the sensor back to yesterday's price and fire a
        # false price change. Only a successful lookup with fuels replaces it.
        self._last_live: tuple[dict[str, list[float]], str | None] | None = None

    # ── Public interface ──────────────────────────────────────────────────────

    async def async_fetch(
        self,
        session: ClientSession,
        station_id: str,
    ) -> StationData:
        """Fetch and return normalised data for the given station.

        Joins the (cached) CSVs on idImpianto with the live detail API and
        returns a StationData dict for the requested station ID. When the
        CSVs are unavailable and never cached, the detail API alone is used.

        Args:
            session:    aiohttp ClientSession provided by the coordinator.
            station_id: MIMIT idImpianto string (e.g. '3464').

        Returns:
            Populated StationData dict.

        Raises:
            ProviderError: Station not found in the national dataset or the
                           CSV data is structurally invalid.
        """
        csv_error: Exception | None = None
        price_data: dict[str, dict[str, list[float]]] = {}
        timestamps_data: dict[str, str | None] = {}
        try:
            price_data, timestamps_data, meta_data = await self._fetch_both_csvs(
                session
            )
        except Exception as err:
            csv_error = err
        else:
            if station_id not in meta_data:
                raise ProviderError(
                    f"Station ID '{station_id}' not found in MIMIT station "
                    "metadata. The station may have been decommissioned."
                )

        # Best-effort detail lookup: live prices + phone/website/services.
        # Never let it break the fetch — on failure the daily CSV prices are
        # used and phone/website/amenities come back None (the coordinator
        # keeps their last value, like every provider's partial failure).
        detail = await self._fetch_station_detail(session, station_id)
        live_prices, live_updated = (
            _parse_detail_prices(detail) if detail else ({}, None)
        )
        if csv_error is not None:
            if not detail:
                raise csv_error
            # No CSV yet: identity from the detail API, no coordinates/province.
            meta: dict[str, Any] = {
                "nome": _clean_str(detail.get("name")),
                "bandiera": _clean_str(detail.get("brand")),
                "indirizzo": _clean_str(detail.get("address")),
            }
        else:
            meta = meta_data[station_id]

        if live_prices:
            self._last_live = (live_prices, live_updated)
        csv_updated = self._extract_latest_timestamp(timestamps_data, station_id)
        if live_prices:
            prices, last_updated = live_prices, live_updated
        elif self._last_live is not None and (
            csv_updated is None or (self._last_live[1] or "") > csv_updated
        ):
            prices, last_updated = self._last_live
        else:
            prices = price_data.get(station_id)
            if prices is None:
                if csv_error is not None:
                    raise csv_error
                raise ProviderError(
                    f"Station ID '{station_id}' not found in MIMIT price dataset. "
                    "Verify the station ID or check that the station is still "
                    "active."
                )
            last_updated = csv_updated

        data = _build_station_data(station_id, meta, prices, last_updated)
        if detail:
            _merge_detail(data, detail)
        return data

    async def async_fetch_station_name(
        self,
        session: ClientSession,
        station_id: str,
    ) -> str | None:
        """Return the station display name for the config flow, or None.

        CONFIG_MODE is 'location' so the config flow uses an auto-generated
        location title; this method is provided for completeness and for any
        future manual-ID lookup flows.

        Args:
            session:    aiohttp ClientSession.
            station_id: MIMIT idImpianto string.

        Returns:
            Station name string, or None on failure.
        """
        try:
            _, _timestamps, meta_data = await self._fetch_both_csvs(session)
            meta = meta_data.get(station_id)
            if meta:
                nome = meta.get("nome")
                bandiera = meta.get("bandiera")
                if nome and bandiera:
                    return f"{bandiera} — {nome}"
                return nome or bandiera or None
        except Exception as err:
            _LOGGER.debug("Failed to fetch station name for %s: %s", station_id, err)
        return None

    async def _fetch_station_detail(
        self,
        session: ClientSession,
        station_id: str,
    ) -> dict[str, Any] | None:
        """Return the per-station detail payload, or None on any failure.

        Best-effort enrichment via the osservaprezzi detail API. This is never
        allowed to break the price fetch, so ALL errors (network, HTTP, JSON,
        unexpected shape) are swallowed and return None — the caller then simply
        omits the enrichment fields.

        Args:
            session:    aiohttp ClientSession.
            station_id: MIMIT idImpianto string.

        Returns:
            Parsed JSON dict, or None.
        """
        url = _DETAIL_URL.format(station_id=station_id)
        try:
            async with session.get(url, headers=_HEADERS, timeout=_TIMEOUT) as response:
                if response.status != 200:
                    _LOGGER.debug(
                        "Station detail for %s returned HTTP %s; skipping enrichment",
                        station_id,
                        response.status,
                    )
                    return None
                payload = await response.json(content_type=None)
        except Exception as err:
            _LOGGER.debug(
                "Station detail fetch failed for %s: %s; skipping enrichment",
                station_id,
                err,
            )
            return None
        return payload if isinstance(payload, dict) else None

    async def async_list_stations(
        self,
        session: ClientSession,
        **kwargs: Any,
    ) -> list[tuple[str, str]]:
        """Return (station_id, display_label) pairs for stations near the user.

        Downloads both CSV files and returns all stations within radius_km of
        the configured coordinates, sorted alphabetically by label.

        Label format: "{brand/name}, {address} (#{station_id[:8]})"

        Args:
            session:   aiohttp ClientSession.
            lat:       Override latitude (falls back to constructor value).
            lng:       Override longitude (falls back to constructor value).
            radius_km: Override search radius (falls back to constructor value).

        Returns:
            List of (station_id, display_label) tuples, sorted alphabetically.
            Empty list on any failure.
        """
        raw_lat = kwargs.get("lat") if kwargs.get("lat") is not None else self._latitude
        raw_lng = (
            kwargs.get("lng") if kwargs.get("lng") is not None else self._longitude
        )
        if raw_lat is None or raw_lng is None:
            _LOGGER.warning("async_list_stations called without coordinates")
            return []
        lat: float = float(raw_lat)
        lng: float = float(raw_lng)
        radius_km: float = float(kwargs.get("radius_km", self._radius_km))

        try:
            _price_data, _timestamps, meta_data = await self._fetch_both_csvs(session)
        except Exception as err:
            _LOGGER.debug("async_list_stations failed to fetch CSVs: %s", err)
            return []

        results: list[tuple[str, str]] = []

        for station_id, meta in meta_data.items():
            slat = meta.get("lat")
            slon = meta.get("lon")
            if not isinstance(slat, float) or not isinstance(slon, float):
                continue

            dist = _haversine_km(lat, lng, slat, slon)
            if dist > radius_km:
                continue

            nome = meta.get("nome") or ""
            bandiera = meta.get("bandiera") or ""
            brand_name = (
                f"{bandiera}/{nome}"
                if bandiera and nome
                else (nome or bandiera or f"Station {station_id}")
            )

            indirizzo = meta.get("indirizzo") or ""
            comune = meta.get("comune") or ""
            address_parts = [p for p in [indirizzo, comune] if p]
            address = ", ".join(address_parts) if address_parts else ""

            short_id = station_id[:8]
            if address:
                label = f"{brand_name}, {address} (#{short_id})"
            else:
                label = f"{brand_name} (#{short_id})"

            results.append((station_id, label))

        results.sort(key=lambda x: x[1].lower())
        return results

    # ── Internal helpers ──────────────────────────────────────────────────────

    async def _fetch_both_csvs(
        self,
        session: ClientSession,
    ) -> tuple[
        dict[str, dict[str, list[float]]],
        dict[str, str | None],
        dict[str, dict[str, Any]],
    ]:
        """Return both parsed MIMIT CSV files from the shared daily cache.

        Returns:
            Tuple of (price_data, timestamps_data, meta_data).

        Raises:
            ProviderError / aiohttp errors: download or parse failed and no
            cached copy exists.
        """
        (price_data, timestamps_data), meta_data = await asyncio.gather(
            self._cached_csv(session, _PRICE_URL, _PRICE_ENCODING, _load_price_csv),
            self._cached_csv(session, _META_URL, _META_ENCODING, _load_meta_csv),
        )
        return price_data, timestamps_data, meta_data

    async def _cached_csv(
        self,
        session: ClientSession,
        url: str,
        encoding: str,
        loader: Any,
    ) -> Any:
        """Return ``loader(csv text)`` for ``url``, downloading at most daily.

        The per-URL lock makes concurrent entries wait for one download. A
        failed download or parse falls back to the cached copy when one exists.
        """
        async with _CSV_LOCKS.setdefault(url, asyncio.Lock()):
            cached = _CSV_CACHE.get(url)
            if cached and time.monotonic() - cached[0] < _CSV_TTL_SECONDS:
                return cached[1]
            failed_at = _CSV_FAILED.get(url)
            if (
                cached is None
                and failed_at is not None
                and time.monotonic() - failed_at < _CSV_FAIL_FAST_SECONDS
            ):
                raise ProviderError(f"MIMIT CSV {url} unavailable (recent failure)")
            try:
                text = await self._fetch_csv(session, url, encoding)
                parsed = await asyncio.get_running_loop().run_in_executor(
                    None, functools.partial(loader, text)
                )
            except Exception as err:
                if cached is None:
                    _CSV_FAILED[url] = time.monotonic()
                    raise
                _LOGGER.debug("MIMIT CSV %s failed (%s); using cached copy", url, err)
                # Retry in an hour, not on every poll of every entry.
                _CSV_CACHE[url] = (
                    time.monotonic() - _CSV_TTL_SECONDS + _CSV_RETRY_SECONDS,
                    cached[1],
                )
                return cached[1]
            _CSV_CACHE[url] = (time.monotonic(), parsed)
            _CSV_FAILED.pop(url, None)
            return parsed

    async def _fetch_csv(
        self,
        session: ClientSession,
        url: str,
        encoding: str,
    ) -> str:
        """Fetch a MIMIT CSV file and return the decoded text.

        Args:
            session:  aiohttp ClientSession.
            url:      Full URL to fetch.
            encoding: Character encoding to use when decoding the response.

        Returns:
            Decoded CSV text string.

        Raises:
            ProviderError: On HTTP 4xx/5xx or decoding failure.
        """
        _LOGGER.debug("Fetching MIMIT CSV: %s (encoding=%s)", url, encoding)
        async with session.get(url, headers=_HEADERS, timeout=_TIMEOUT) as resp:
            resp.raise_for_status()
            raw_bytes = await resp.read()

        try:
            return raw_bytes.decode(encoding)
        except UnicodeDecodeError:
            # Fallback: try utf-8 with replacement characters
            _LOGGER.debug(
                "Failed to decode %s as %s; falling back to utf-8 with replacement",
                url,
                encoding,
            )
            return raw_bytes.decode("utf-8", errors="replace")

    def _extract_latest_timestamp(
        self,
        timestamps_data: dict[str, str | None],
        station_id: str,
    ) -> str | None:
        """Return the most recent dtComu timestamp for a station, or None.

        Args:
            timestamps_data: station_id → ISO 8601 timestamp dict from
                             _parse_price_csv.
            station_id:      MIMIT idImpianto string to look up.

        Returns:
            ISO 8601 timestamp string, or None if not present.
        """
        return timestamps_data.get(station_id)
