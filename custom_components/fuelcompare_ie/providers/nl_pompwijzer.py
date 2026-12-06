"""NlPompwijzerProvider — per-station Dutch fuel prices from PompWijzer.

Source: PompWijzer public read API (https://api.pompwijzer.nl/api). Keyless,
community-sourced retail prices for ~7000 NL/BE stations. This complements the
national-average nl_anwb provider with per-station data.

API shape
---------
GET /api/version → {"index": <hash>, "prices": <hash>, ...}. The data files are
content-addressed by those hashes; refetch the index only when its hash
changes (it rarely does), refetch prices every poll.

GET /api/v/{indexHash}/index.all.json  — station directory, columnar:
    id[], name[], brand[] (int → brands[idx].name), address[], postal_code[],
    city[], cc[] (int → countries[idx], 0 = NL), lat[], lon[]. All arrays are
    parallel, indexed by station position.

GET /api/v/{pricesHash}/prices.{fuel}.all.json — per fuel, columnar:
    price[], ts[] (ms epoch), flags[] (packed staleness). Parallel to index,
    same length. "index" field echoes the index hash (consistency check).

Fuels published: euro95, euro98, diesel → unleaded, premium_unleaded, diesel.
No new StationData contract keys.

Staleness
---------
A price[] value present in the array may still be rejected by its flags[]
(not currently observed, too old, future-dated). ``_observed_at_ms`` applies
the PompWijzer flag semantics; a None result means "no current price for this
fuel at this station" and the key is left None.

Config
------
CONFIG_MODE='location' / STATION_LOOKUP_MODE='location_search': the user
supplies lat/lng + radius; async_list_stations filters client-side with the
shared _geo helpers (stations carry their own lat/lon, so no geocoding). The
picked station's id becomes the entry's station_id.
"""

from __future__ import annotations

import json
import logging
from datetime import UTC, datetime
from typing import Any, ClassVar

from aiohttp import ClientError, ClientSession, ClientTimeout

from ..const import API_TIMEOUT, UA_HEADER
from . import _geo
from .base import BaseProvider, ProviderError, StationData

_LOGGER = logging.getLogger(__name__)

_API_BASE = "https://api.pompwijzer.nl/api"
_TIMEOUT = ClientTimeout(total=max(API_TIMEOUT, 20))
_HEADERS: dict[str, str] = {"User-Agent": UA_HEADER, "Accept": "application/json"}

# PompWijzer fuel file → StationData key.
_FUELS: dict[str, str] = {
    "euro95": "unleaded",
    "euro98": "premium_unleaded",
    "diesel": "diesel",
}

# Staleness-decode constants (PompWijzer flag semantics).
_RECENT_MAX_MS = 24 * 3_600_000
_CLOCK_TOLERANCE_MS = 5 * 60_000
_FUTURE_EVIDENCE_MS = 30 * 60_000

_POLL_INTERVAL = 1800  # 30 min; matches the integration default cadence


def _observed_at_ms(ts_ms: int | None, flags: int | None, now_ms: int) -> int | None:
    """Return the evidence timestamp (ms) for a price, or None if not current.

    PompWijzer flag semantics. ``flags & 1`` means invalid;
    the evidence time is back-dated by ``(flags>>24)&0xFF`` ten-minute steps;
    ``(flags>>8)&0xFFFF`` is a freshness TTL in minutes; the result must fall
    inside a [-5 min, 24 h) age window relative to the effective 'now'.

    ponytail: only bit0 gates validity here. Live data shows bits 2/3 set on
    ~75% of rows; those are treated as informational (not a drop) — rejecting
    three-quarters of prices would be absurd and they track as valid against
    their timestamps. If PompWijzer ever publishes a flag spec, revisit whether
    bit2/3 carry a reject condition.
    """
    if ts_ms is None or flags is None:
        return None
    if flags & 1:
        return None
    evidence_ms = ts_ms - ((flags >> 24) & 0xFF) * 600_000
    effective_now_ms = (
        max(now_ms, evidence_ms)
        if evidence_ms - now_ms <= _FUTURE_EVIDENCE_MS
        else now_ms
    )
    fresh_minutes = (flags >> 8) & 0xFFFF
    if fresh_minutes and effective_now_ms >= ts_ms + fresh_minutes * 60_000:
        return None
    age_ms = effective_now_ms - evidence_ms
    if age_ms < -_CLOCK_TOLERANCE_MS or age_ms >= _RECENT_MAX_MS:
        return None
    return evidence_ms


class NlPompwijzerProvider(BaseProvider):
    """Per-station Dutch fuel prices from the PompWijzer read API."""

    COUNTRY = "NL"
    PROVIDER_KEY = "nl_pompwijzer"
    LABEL = "PompWijzer (Netherlands)"
    CONFIG_MODE = "location"
    STATION_LOOKUP_MODE = "location_search"
    POLL_INTERVAL_SECONDS = _POLL_INTERVAL
    REQUIRES_API_KEY = False
    STATION_PAGE_URL: ClassVar[str] = "https://pompwijzer.nl"
    CURRENCY: ClassVar[str] = "€"

    CAPABILITIES: ClassVar[frozenset[str]] = frozenset(
        {
            "unleaded",  # euro95
            "premium_unleaded",  # euro98
            "diesel",
            "name",
            "brand",
            "address",
            "county",  # city
            "latitude",
            "longitude",
            "lastupdated",
        }
    )

    # Class-level cache of the parsed index, keyed by its content hash, shared
    # across all configured NL entries so the directory is parsed once per hash.
    _index_cache: ClassVar[dict[str, dict[str, Any]]] = {}

    def __init__(
        self,
        station_id: str = "",
        *,
        latitude: float | None = None,
        longitude: float | None = None,
        radius_km: float = 10.0,
    ) -> None:
        """Store the configured station and the location-search parameters."""
        self._station_id = station_id
        self._latitude = latitude
        self._longitude = longitude
        self._radius_km = radius_km

    # ── Public interface ──────────────────────────────────────────────────────

    async def async_fetch(
        self,
        session: ClientSession,
        station_id: str,
    ) -> StationData:
        """Return current data for ``station_id``.

        Raises:
            ProviderError: station not found, or the API is unreachable /
                           returns an inconsistent read model.
        """
        index, prices, now_ms = await self._fetch_all(session)
        pos = index["_id_pos"].get(station_id)
        if pos is None:
            raise ProviderError(
                f"PompWijzer: station '{station_id}' not found in the directory"
            )
        return self._build_station_data(index, prices, pos, now_ms)

    async def async_fetch_station_name(
        self,
        session: ClientSession,
        station_id: str,
    ) -> str | None:
        """Return the station's display name, or None (location-title fallback)."""
        try:
            index, _prices, _now = await self._fetch_all(session, with_prices=False)
        except ProviderError:
            return None
        pos = index["_id_pos"].get(station_id)
        if pos is None:
            return None
        return index["name"][pos] or None

    async def async_list_stations(
        self,
        session: ClientSession,
        **kwargs: Any,
    ) -> list[tuple[str, str]]:
        """Return (station_id, label) for NL stations within the search radius.

        Sorted cheapest-diesel-first (stations without a current diesel price
        sort last). Empty list on any fetch failure.
        """
        lat = kwargs.get("lat", self._latitude)
        lng = kwargs.get("lng", self._longitude)
        radius_km = (
            float(kwargs["radius_km"])
            if kwargs.get("radius_km") is not None
            else float(self._radius_km)
        )
        if lat is None or lng is None:
            _LOGGER.debug("PompWijzer: async_list_stations without lat/lng")
            return []

        try:
            index, prices, now_ms = await self._fetch_all(session)
        except ProviderError as err:
            _LOGGER.debug("PompWijzer: station list unavailable: %s", err)
            return []

        # Build (station_id, row-dict) pairs for NL stations with coords, then
        # radius-filter with the shared helper.
        candidates: list[tuple[str, dict[str, Any]]] = []
        for pos, sid in enumerate(index["id"]):
            if index["cc"][pos] != 0:  # 0 = NL (countries[0]); skip BE etc.
                continue
            slat, slon = index["lat"][pos], index["lon"][pos]
            if slat is None or slon is None:
                continue
            candidates.append((sid, {"latitude": slat, "longitude": slon, "_pos": pos}))

        near = _geo.filter_within_radius(candidates, lat, lng, radius_km)

        diesel = prices.get("diesel")
        result: list[tuple[str, str, float | None]] = []
        for sid, row in near:
            pos = row["_pos"]
            name = index["name"][pos] or sid
            city = index["city"][pos] or ""
            dprice = self._price_at(diesel, pos, now_ms) if diesel else None
            label = f"{name}, {city}" if city else name
            if dprice is not None:
                label = f"{label} — Diesel €{dprice:.3f}/L"
            result.append((sid, label, dprice))

        # Cheapest diesel first; None (no current price) last.
        result.sort(key=lambda r: (r[2] is None, r[2] if r[2] is not None else 0.0))
        return [(sid, label) for sid, label, _ in result]

    # ── Internal helpers ──────────────────────────────────────────────────────

    async def _fetch_all(
        self,
        session: ClientSession,
        *,
        with_prices: bool = True,
    ) -> tuple[dict[str, Any], dict[str, Any], int]:
        """Fetch version → index (hash-cached) → prices. Return (index, prices, now_ms)."""
        version = await self._get_json(session, f"{_API_BASE}/version")
        index_hash = version.get("index")
        prices_hash = version.get("prices")
        if not index_hash or not prices_hash:
            raise ProviderError("PompWijzer: /version missing index/prices hash")

        index = await self._fetch_index(session, index_hash)

        prices: dict[str, dict[str, Any]] = {}
        if with_prices:
            for fuel in _FUELS:
                raw = await self._get_json(
                    session, f"{_API_BASE}/v/{prices_hash}/prices.{fuel}.all.json"
                )
                if raw.get("index") != index_hash:
                    raise ProviderError(
                        f"PompWijzer: {fuel} price file references a stale index "
                        f"({raw.get('index')} != {index_hash})"
                    )
                prices[fuel] = raw

        return index, prices, _now_ms()

    async def _fetch_index(
        self,
        session: ClientSession,
        index_hash: str,
    ) -> dict[str, Any]:
        """Return the parsed index for ``index_hash`` (cached by hash)."""
        cached = NlPompwijzerProvider._index_cache.get(index_hash)
        if cached is not None:
            return cached
        raw = await self._get_json(
            session, f"{_API_BASE}/v/{index_hash}/index.all.json"
        )
        ids = raw.get("id")
        if not isinstance(ids, list) or not ids:
            raise ProviderError("PompWijzer: index.all.json has no stations")
        # The index is columnar: every consumed column must be parallel to id[].
        # A ragged read-model would otherwise IndexError mid-poll (uncaught) and
        # crash the coordinator; turn it into a clean ProviderError instead.
        n = len(ids)
        for col in ("name", "brand", "address", "city", "cc", "lat", "lon"):
            column = raw.get(col)
            if not isinstance(column, list) or len(column) != n:
                raise ProviderError(
                    f"PompWijzer: index column '{col}' is missing or not "
                    f"aligned with id[] ({n} rows)"
                )
        raw["_id_pos"] = {sid: pos for pos, sid in enumerate(ids)}
        NlPompwijzerProvider._index_cache[index_hash] = raw
        return raw

    async def _get_json(self, session: ClientSession, url: str) -> dict[str, Any]:
        """GET + parse JSON; raise ProviderError on any failure or non-200."""
        try:
            async with session.get(url, headers=_HEADERS, timeout=_TIMEOUT) as response:
                if response.status != 200:
                    raise ProviderError(
                        f"PompWijzer returned HTTP {response.status} for {url}"
                    )
                text = await response.text()
        except ClientError as err:
            raise ProviderError(f"PompWijzer request failed: {err}") from err
        except TimeoutError as err:
            raise ProviderError("PompWijzer request timed out") from err
        try:
            data = json.loads(text)
        except ValueError as err:
            raise ProviderError(f"PompWijzer returned invalid JSON: {err}") from err
        if not isinstance(data, dict):
            raise ProviderError("PompWijzer JSON was not an object")
        return data

    def _price_at(
        self,
        price_file: dict[str, Any],
        pos: int,
        now_ms: int,
    ) -> float | None:
        """Return the current price at ``pos`` in a price file, or None if stale/absent."""
        prices = price_file.get("price") or []
        tss = price_file.get("ts") or []
        flags = price_file.get("flags") or []
        if pos >= len(prices):
            return None
        value = prices[pos]
        if value is None:
            return None
        ts = tss[pos] if pos < len(tss) else None
        flag = flags[pos] if pos < len(flags) else None
        if _observed_at_ms(ts, flag, now_ms) is None:
            return None
        try:
            return round(float(value), 3)
        except (TypeError, ValueError):
            return None

    def _build_station_data(
        self,
        index: dict[str, Any],
        prices: dict[str, dict[str, Any]],
        pos: int,
        now_ms: int,
    ) -> StationData:
        """Assemble StationData for the station at ``pos``."""
        brands = index.get("brands") or []
        brand_idx = index["brand"][pos]
        brand = (
            brands[brand_idx].get("name")
            if isinstance(brand_idx, int) and 0 <= brand_idx < len(brands)
            else None
        )

        # Most recent evidence timestamp across the fuels, for lastupdated.
        latest_ts: int | None = None
        fuel_values: dict[str, float | None] = {}
        for fuel, key in _FUELS.items():
            pf = prices.get(fuel)
            fuel_values[key] = self._price_at(pf, pos, now_ms) if pf else None
            if pf and fuel_values[key] is not None:
                ts = (pf.get("ts") or [None] * (pos + 1))[pos]
                if ts is not None and (latest_ts is None or ts > latest_ts):
                    latest_ts = ts

        last_updated = (
            datetime.fromtimestamp(latest_ts / 1000, tz=UTC).isoformat()
            if latest_ts is not None
            else None
        )

        return {
            "unleaded": fuel_values.get("unleaded"),
            "premium_unleaded": fuel_values.get("premium_unleaded"),
            "diesel": fuel_values.get("diesel"),
            "name": index["name"][pos] or None,
            "brand": brand,
            "address": index["address"][pos] or None,
            "county": index["city"][pos] or None,
            "latitude": index["lat"][pos],
            "longitude": index["lon"][pos],
            "lastupdated": last_updated,
        }


def _now_ms() -> int:
    """Current wall-clock time in ms (ample precision for a 24h staleness window)."""
    return int(datetime.now(tz=UTC).timestamp() * 1000)
