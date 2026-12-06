"""Tests for NlPompwijzerProvider (PompWijzer per-station NL fuel prices)."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from unittest.mock import AsyncMock, MagicMock

import pytest
from aiohttp import ClientError

from custom_components.fuelcompare_ie.providers.base import ProviderError
from custom_components.fuelcompare_ie.providers.nl_pompwijzer import (
    NlPompwijzerProvider,
    _now_ms,
    _observed_at_ms,
)

_IDX_HASH = "idxhash"
_PR_HASH = "prhash"

# Fresh ts so the staleness window keeps the row (now - evidence within 24h).
_NOW_MS = int(datetime(2026, 12, 6, 12, 0, tzinfo=UTC).timestamp() * 1000)
_FRESH_TS = _NOW_MS - 3_600_000  # 1h ago


def _index() -> dict:
    # 3 stations: 2 NL (cc 0), 1 BE (cc 1). Amsterdam-ish + a far one + BE.
    return {
        "v": _IDX_HASH,
        "countries": ["NL", "BE"],
        "brands": [{"name": "Shell", "slug": "shell"}, {"name": "BP", "slug": "bp"}],
        "id": ["nl-close", "nl-far", "be-station"],
        "name": ["Shell Amsterdam", "BP Groningen", "Shell Antwerpen"],
        "brand": [0, 1, 0],
        "address": ["Damrak 1", "Grote Markt 2", "Meir 3"],
        "postal_code": ["1012 AB", "9711 AA", "2000"],
        "city": ["Amsterdam", "Groningen", "Antwerpen"],
        "cc": [0, 0, 1],
        "lat": [52.3730, 53.2194, 51.2194],
        "lon": [4.8924, 6.5665, 4.4025],
    }


def _price_file(fuel: str, values: list) -> dict:
    # values: list of (price, ts, flags) per station position.
    return {
        "v": _PR_HASH,
        "index": _IDX_HASH,
        "fuel": fuel,
        "price": [v[0] for v in values],
        "ts": [v[1] for v in values],
        "flags": [v[2] for v in values],
    }


def _store(
    euro95=None, euro98=None, diesel=None, idx=None, index_hash=_IDX_HASH
) -> dict:
    B = "https://api.pompwijzer.nl/api"
    good = (2.0, _FRESH_TS, 0)
    euro95 = euro95 or [good, good, good]
    euro98 = euro98 or [(None, None, None), good, good]
    diesel = diesel or [(2.1, _FRESH_TS, 0), (2.2, _FRESH_TS, 0), good]
    return {
        f"{B}/version": json.dumps({"index": index_hash, "prices": _PR_HASH}),
        f"{B}/v/{index_hash}/index.all.json": json.dumps(idx or _index()),
        f"{B}/v/{_PR_HASH}/prices.euro95.all.json": json.dumps(
            _price_file("euro95", euro95)
        ),
        f"{B}/v/{_PR_HASH}/prices.euro98.all.json": json.dumps(
            _price_file("euro98", euro98)
        ),
        f"{B}/v/{_PR_HASH}/prices.diesel.all.json": json.dumps(
            _price_file("diesel", diesel)
        ),
    }


def _session(
    store: dict, *, status: int = 200, exc: Exception | None = None
) -> MagicMock:
    def _get(url, **kw):
        resp = AsyncMock()
        resp.status = status
        if exc is not None:
            resp.text = AsyncMock(side_effect=exc)
        else:
            resp.text = AsyncMock(return_value=store.get(url, "{}"))
        resp.__aenter__ = AsyncMock(return_value=resp)
        resp.__aexit__ = AsyncMock(return_value=False)
        return resp

    session = MagicMock()
    session.get = MagicMock(side_effect=_get)
    return session


@pytest.fixture(autouse=True)
def _clear_index_cache():
    NlPompwijzerProvider._index_cache.clear()
    yield
    NlPompwijzerProvider._index_cache.clear()


@pytest.fixture
def _fixed_now(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(
        "custom_components.fuelcompare_ie.providers.nl_pompwijzer._now_ms",
        lambda: _NOW_MS,
    )


# ── _observed_at_ms (flag decode) ───────────────────────────────────────────


def test_observed_bit0_drops() -> None:
    # flags=3 → bit0 set → None even though a price exists in the array.
    assert _observed_at_ms(_FRESH_TS, 3, _NOW_MS) is None


def test_observed_good_row_kept() -> None:
    # flags=0, fresh ts → evidence == ts, within window → returned.
    assert _observed_at_ms(_FRESH_TS, 0, _NOW_MS) == _FRESH_TS


def test_observed_none_inputs() -> None:
    assert _observed_at_ms(None, 0, _NOW_MS) is None
    assert _observed_at_ms(_FRESH_TS, None, _NOW_MS) is None


def test_observed_too_old_dropped() -> None:
    old = _NOW_MS - 25 * 3_600_000  # 25h → age >= 24h window
    assert _observed_at_ms(old, 0, _NOW_MS) is None


def test_observed_fresh_ttl_expired() -> None:
    # freshMinutes in bits 8..23; small TTL already elapsed → None.
    flags = 1 << 8  # freshMinutes = 1
    ts = _NOW_MS - 2 * 60_000  # 2 min ago, TTL 1 min → expired
    assert _observed_at_ms(ts, flags, _NOW_MS) is None


def test_observed_evidence_backdate() -> None:
    # (flags>>24)&0xFF ten-minute steps backdate the evidence time.
    flags = 2 << 24  # 2 steps = 20 min backdate
    ev = _observed_at_ms(_FRESH_TS, flags, _NOW_MS)
    assert ev == _FRESH_TS - 20 * 60_000


def test_observed_future_dated_clamped() -> None:
    # ts slightly in the future but within tolerance of effective now → kept.
    ts = _NOW_MS + 60_000  # 1 min future
    assert _observed_at_ms(ts, 0, _NOW_MS) == ts


# ── async_fetch ─────────────────────────────────────────────────────────────


async def test_async_fetch_station(_fixed_now) -> None:
    prov = NlPompwijzerProvider()
    data = await prov.async_fetch(_session(_store()), "nl-close")
    assert data["unleaded"] == 2.0
    assert data["premium_unleaded"] is None  # euro98 None at pos 0
    assert data["diesel"] == 2.1
    assert data["name"] == "Shell Amsterdam"
    assert data["brand"] == "Shell"
    assert data["county"] == "Amsterdam"
    assert data["latitude"] == 52.3730
    assert data["lastupdated"] is not None


async def test_async_fetch_flag_dropped_price(_fixed_now) -> None:
    # euro95 at pos 0 has a price but flags&1 → dropped to None.
    store = _store(
        euro95=[(2.5, _FRESH_TS, 3), (2.0, _FRESH_TS, 0), (2.0, _FRESH_TS, 0)]
    )
    prov = NlPompwijzerProvider()
    data = await prov.async_fetch(_session(store), "nl-close")
    assert data["unleaded"] is None  # flags=3 dropped despite price 2.5


async def test_async_fetch_station_not_found(_fixed_now) -> None:
    prov = NlPompwijzerProvider()
    with pytest.raises(ProviderError, match="not found"):
        await prov.async_fetch(_session(_store()), "does-not-exist")


async def test_async_fetch_missing_hash() -> None:
    B = "https://api.pompwijzer.nl/api"
    store = {f"{B}/version": json.dumps({"index": "", "prices": ""})}
    prov = NlPompwijzerProvider()
    with pytest.raises(ProviderError, match="missing index/prices"):
        await prov.async_fetch(_session(store), "nl-close")


async def test_async_fetch_stale_index_mismatch(_fixed_now) -> None:
    store = _store()
    B = "https://api.pompwijzer.nl/api"
    bad = json.loads(store[f"{B}/v/{_PR_HASH}/prices.euro95.all.json"])
    bad["index"] = "different"
    store[f"{B}/v/{_PR_HASH}/prices.euro95.all.json"] = json.dumps(bad)
    prov = NlPompwijzerProvider()
    with pytest.raises(ProviderError, match="stale index"):
        await prov.async_fetch(_session(store), "nl-close")


async def test_async_fetch_http_error() -> None:
    prov = NlPompwijzerProvider()
    with pytest.raises(ProviderError, match="HTTP 500"):
        await prov.async_fetch(_session(_store(), status=500), "nl-close")


async def test_async_fetch_client_error() -> None:
    prov = NlPompwijzerProvider()
    with pytest.raises(ProviderError, match="request failed"):
        await prov.async_fetch(_session(_store(), exc=ClientError("boom")), "nl-close")


async def test_async_fetch_timeout() -> None:
    prov = NlPompwijzerProvider()
    with pytest.raises(ProviderError, match="timed out"):
        await prov.async_fetch(_session(_store(), exc=TimeoutError()), "nl-close")


async def test_async_fetch_invalid_json() -> None:
    B = "https://api.pompwijzer.nl/api"
    store = {f"{B}/version": "not json {"}
    prov = NlPompwijzerProvider()
    with pytest.raises(ProviderError, match="invalid JSON"):
        await prov.async_fetch(_session(store), "nl-close")


async def test_async_fetch_json_not_object() -> None:
    B = "https://api.pompwijzer.nl/api"
    store = {f"{B}/version": "[1, 2, 3]"}
    prov = NlPompwijzerProvider()
    with pytest.raises(ProviderError, match="not an object"):
        await prov.async_fetch(_session(store), "nl-close")


async def test_async_fetch_empty_index(_fixed_now) -> None:
    idx = _index()
    idx["id"] = []
    prov = NlPompwijzerProvider()
    with pytest.raises(ProviderError, match="no stations"):
        await prov.async_fetch(_session(_store(idx=idx)), "nl-close")


@pytest.mark.parametrize(
    "col", ["name", "brand", "address", "city", "cc", "lat", "lon"]
)
async def test_async_fetch_ragged_index_raises(_fixed_now, col: str) -> None:
    # A column shorter than id[] (ragged read-model) must raise ProviderError,
    # not IndexError-crash the coordinator mid-poll.
    idx = _index()
    idx[col] = idx[col][:-1]  # drop one entry → length mismatch
    prov = NlPompwijzerProvider()
    with pytest.raises(ProviderError, match=f"column '{col}'"):
        await prov.async_fetch(_session(_store(idx=idx)), "nl-close")


async def test_async_fetch_missing_index_column_raises(_fixed_now) -> None:
    idx = _index()
    del idx["lat"]
    prov = NlPompwijzerProvider()
    with pytest.raises(ProviderError, match="column 'lat'"):
        await prov.async_fetch(_session(_store(idx=idx)), "nl-close")


# ── async_list_stations ─────────────────────────────────────────────────────


async def test_list_stations_radius_and_sort(_fixed_now) -> None:
    prov = NlPompwijzerProvider()
    stations = await prov.async_list_stations(
        _session(_store()), lat=52.3676, lng=4.9041, radius_km=10.0
    )
    # Only the Amsterdam NL station is within 10km; Groningen + BE excluded.
    assert len(stations) == 1
    assert stations[0][0] == "nl-close"
    assert "Diesel" in stations[0][1]


async def test_list_stations_cheapest_diesel_first(_fixed_now) -> None:
    # Two NL stations close together; cheaper diesel sorts first.
    idx = _index()
    idx["lat"] = [52.3730, 52.3740, 51.2194]
    idx["lon"] = [4.8924, 4.8930, 4.4025]
    store = _store(
        idx=idx,
        diesel=[(2.30, _FRESH_TS, 0), (2.10, _FRESH_TS, 0), (2.0, _FRESH_TS, 0)],
    )
    prov = NlPompwijzerProvider()
    stations = await prov.async_list_stations(
        _session(store), lat=52.3735, lng=4.8927, radius_km=10.0
    )
    assert [s[0] for s in stations] == ["nl-far", "nl-close"]  # 2.10 before 2.30


async def test_list_stations_no_latlng() -> None:
    prov = NlPompwijzerProvider()
    assert await prov.async_list_stations(_session(_store())) == []


async def test_list_stations_fetch_failure() -> None:
    prov = NlPompwijzerProvider()
    stations = await prov.async_list_stations(
        _session(_store(), status=500), lat=52.0, lng=4.0, radius_km=10.0
    )
    assert stations == []


async def test_list_stations_uses_ctor_coords(_fixed_now) -> None:
    prov = NlPompwijzerProvider(latitude=52.3676, longitude=4.9041, radius_km=10.0)
    stations = await prov.async_list_stations(_session(_store()))
    assert len(stations) == 1


async def test_list_stations_station_without_diesel_sorts_last(_fixed_now) -> None:
    idx = _index()
    idx["lat"] = [52.3730, 52.3740, 51.2194]
    idx["lon"] = [4.8924, 4.8930, 4.4025]
    # nl-close has no current diesel (flags drop); nl-far has one.
    store = _store(
        idx=idx,
        diesel=[(2.1, _FRESH_TS, 1), (2.2, _FRESH_TS, 0), (2.0, _FRESH_TS, 0)],
    )
    prov = NlPompwijzerProvider()
    stations = await prov.async_list_stations(
        _session(store), lat=52.3735, lng=4.8927, radius_km=10.0
    )
    assert stations[-1][0] == "nl-close"  # no diesel → last


# ── async_fetch_station_name ────────────────────────────────────────────────


async def test_station_name(_fixed_now) -> None:
    prov = NlPompwijzerProvider()
    name = await prov.async_fetch_station_name(_session(_store()), "nl-close")
    assert name == "Shell Amsterdam"


async def test_station_name_not_found(_fixed_now) -> None:
    prov = NlPompwijzerProvider()
    assert await prov.async_fetch_station_name(_session(_store()), "nope") is None


async def test_station_name_fetch_failure() -> None:
    prov = NlPompwijzerProvider()
    assert (
        await prov.async_fetch_station_name(_session(_store(), status=500), "nl-close")
        is None
    )


# ── index hash caching ──────────────────────────────────────────────────────


async def test_index_cached_by_hash(_fixed_now) -> None:
    session = _session(_store())
    prov = NlPompwijzerProvider()
    await prov.async_fetch(session, "nl-close")
    await prov.async_fetch(session, "nl-far")
    # Second fetch reuses the cached index (only version + 3 price files re-GET,
    # index NOT re-fetched).
    index_url = "https://api.pompwijzer.nl/api/v/idxhash/index.all.json"
    index_gets = [
        c for c in session.get.call_args_list if c.args and c.args[0] == index_url
    ]
    assert len(index_gets) == 1  # fetched once despite two async_fetch calls


def test_now_ms_monotonic_positive() -> None:
    assert _now_ms() > 0


async def test_list_stations_skips_station_without_coords(_fixed_now) -> None:
    idx = _index()
    idx["lat"] = [None, 53.2194, 51.2194]  # nl-close has no latitude
    idx["lon"] = [None, 6.5665, 4.4025]
    prov = NlPompwijzerProvider()
    stations = await prov.async_list_stations(
        _session(_store(idx=idx)), lat=52.3676, lng=4.9041, radius_km=10.0
    )
    # nl-close dropped (no coords); nothing else within 10km → empty.
    assert all(s[0] != "nl-close" for s in stations)


async def test_price_at_short_array(_fixed_now) -> None:
    # A price file shorter than the index position → treated as no price.
    store = _store(diesel=[(2.1, _FRESH_TS, 0)])  # only 1 entry, index has 3
    prov = NlPompwijzerProvider()
    data = await prov.async_fetch(_session(store), "nl-far")  # pos 1, out of range
    assert data["diesel"] is None


async def test_price_at_non_numeric(_fixed_now) -> None:
    # A non-numeric price value → None (never raises).
    store = _store(
        euro95=[("abc", _FRESH_TS, 0), (2.0, _FRESH_TS, 0), (2.0, _FRESH_TS, 0)]
    )
    prov = NlPompwijzerProvider()
    data = await prov.async_fetch(_session(store), "nl-close")
    assert data["unleaded"] is None
