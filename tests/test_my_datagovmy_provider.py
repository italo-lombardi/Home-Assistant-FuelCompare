"""Tests for MyDatagovmyProvider (Malaysia, data.gov.my / MOF weekly prices)."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import pytest
from aiohttp import ClientResponseError

from custom_components.fuelcompare_ie.providers import PROVIDER_REGISTRY
from custom_components.fuelcompare_ie.providers.base import ProviderError
from custom_components.fuelcompare_ie.providers.my_datagovmy import (
    SOURCE_URL,
    MyDatagovmyProvider,
    _lastupdated,
    _parse_station_data,
    _price,
)

# Live sample 2026-12-10 (meta=true envelope). Subsidy tiers must be ignored.
_ROW = {
    "date": "2026-12-10",
    "ron95": 3.42,
    "ron97": 3.75,
    "diesel": 4.37,
    "ron95_skps": 2.05,
    "diesel_budi": 2.1,
    "diesel_skds": 2.15,
    "series_type": "level",
    "ron95_budi95": 1.99,
    "diesel_eastmsia": 4.30,
}
_BODY = {"meta": {"catalogue_id": "fuelprice", "total": 1}, "data": [_ROW]}


def _resp(body: object) -> MagicMock:
    r = MagicMock()
    r.raise_for_status = MagicMock()
    r.json = AsyncMock(return_value=body)
    r.__aenter__ = AsyncMock(return_value=r)
    r.__aexit__ = AsyncMock(return_value=False)
    return r


def _session(body: object) -> MagicMock:
    s = MagicMock()
    s.get = MagicMock(return_value=_resp(body))
    return s


# ── metadata ──────────────────────────────────────────────────────────────────


def test_metadata_and_registry() -> None:
    assert PROVIDER_REGISTRY["my_datagovmy"] is MyDatagovmyProvider
    assert MyDatagovmyProvider.COUNTRY == "MY"
    assert MyDatagovmyProvider.CURRENCY == "RM"
    assert MyDatagovmyProvider.STATION_LOOKUP_MODE == "global_list"
    assert MyDatagovmyProvider.CAPABILITIES == frozenset(
        {"unleaded", "premium_unleaded", "diesel", "name", "lastupdated"}
    )
    # Always the level series, newest first, trailing slash (bare path 301s).
    assert SOURCE_URL.startswith("https://api.data.gov.my/data-catalogue/?")
    assert "filter=level@series_type" in SOURCE_URL
    assert "sort=-date" in SOURCE_URL


def test_init_default_station() -> None:
    assert MyDatagovmyProvider()._station_id == "MY"
    assert MyDatagovmyProvider("")._station_id == "MY"
    assert MyDatagovmyProvider("MY-EAST")._station_id == "MY-EAST"


# ── parsing ───────────────────────────────────────────────────────────────────


def test_parse_peninsular() -> None:
    data = _parse_station_data(_BODY, "MY")
    assert data["unleaded"] == 3.42
    assert data["premium_unleaded"] == 3.75
    assert data["diesel"] == 4.37
    assert data["name"].startswith("Malaysia — Peninsular")
    # Effective Thursday at Kuala Lumpur midnight (UTC+8) → previous day 16:00Z.
    assert data["lastupdated"] == "2026-12-09T16:00:00+00:00"


def test_parse_east_uses_eastmsia_diesel() -> None:
    data = _parse_station_data(_BODY, "MY-EAST")
    assert data["unleaded"] == 3.42
    assert data["premium_unleaded"] == 3.75
    assert data["diesel"] == 4.30
    assert "Sabah" in data["name"]


def test_parse_unknown_station() -> None:
    with pytest.raises(ProviderError, match="unknown station"):
        _parse_station_data(_BODY, "SG")


_CHANGE_ROW = {"date": "2026-12-10", "ron97": 0.1, "series_type": "change_weekly"}


@pytest.mark.parametrize(
    "body",
    [[], {}, {"data": []}, {"data": ["x"]}, None, {"data": [_CHANGE_ROW]}],
)
def test_parse_no_level_row(body: object) -> None:
    with pytest.raises(ProviderError, match="no level fuelprice row"):
        _parse_station_data(body, "MY")


def test_parse_no_usable_prices() -> None:
    with pytest.raises(ProviderError, match="no usable prices"):
        _parse_station_data({"data": [{"series_type": "level", "ron95": None}]}, "MY")


def test_parse_partial_prices() -> None:
    data = _parse_station_data(
        {"data": [{"series_type": "level", "ron97": 3.75}]}, "MY"
    )
    assert data["premium_unleaded"] == 3.75
    assert data["unleaded"] is None
    assert data["diesel"] is None
    assert data["lastupdated"] is None


@pytest.mark.parametrize(
    ("value", "expected"),
    [(3.42, 3.42), (4, 4.0), (3.12345, 3.123), (0, None), (-1.0, None)]
    + [(None, None), ("3.42", None), (True, None)],
)
def test_price(value: object, expected: float | None) -> None:
    assert _price({"k": value}, "k") == expected


@pytest.mark.parametrize("raw", [None, "", "10/12/2026", "2026-13-01"])
def test_lastupdated_invalid(raw: object) -> None:
    assert _lastupdated(raw) is None


# ── public interface ──────────────────────────────────────────────────────────


async def test_async_fetch() -> None:
    session = _session(_BODY)
    data = await MyDatagovmyProvider().async_fetch(session, "MY-EAST")
    assert data["diesel"] == 4.30
    assert session.get.call_args.args[0] == SOURCE_URL


async def test_async_fetch_http_error_propagates() -> None:
    resp = _resp(_BODY)
    resp.raise_for_status = MagicMock(
        side_effect=ClientResponseError(MagicMock(), (), status=503)
    )
    session = MagicMock()
    session.get = MagicMock(return_value=resp)
    with pytest.raises(ClientResponseError):
        await MyDatagovmyProvider().async_fetch(session, "MY")


async def test_async_fetch_station_name() -> None:
    prov = MyDatagovmyProvider()
    assert (await prov.async_fetch_station_name(MagicMock(), "MY")).startswith(
        "Malaysia — Peninsular"
    )
    assert await prov.async_fetch_station_name(MagicMock(), "XX") is None


async def test_async_list_stations() -> None:
    session = MagicMock()
    stations = await MyDatagovmyProvider().async_list_stations(session, lat=3.1)
    assert [sid for sid, _ in stations] == ["MY", "MY-EAST"]
    session.get.assert_not_called()
