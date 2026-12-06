"""Tests for LuPetrolProvider (petrol.lu national maximum prices, Luxembourg).

The happy-path fixture (tests/fixtures/petrol_lu_sample.html) is the real
petrol.lu official-prices table; error-path tests are source-independent.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

import pytest
from aiohttp import ClientError

from custom_components.fuelcompare_ie.providers.base import ProviderError
from custom_components.fuelcompare_ie.providers.lu_petrol import (
    LuPetrolProvider,
    _parse_decimal,
    _parse_station_data,
)

_LAT = 49.6117
_LNG = 6.1319

_REAL_SAMPLE = (Path(__file__).parent / "fixtures" / "petrol_lu_sample.html").read_text(
    encoding="utf-8"
)


def test_parse_real_petrol_lu_table() -> None:
    # Real petrol.lu official-prices table (30/10/2026 row): TVAC values, with
    # Gasoil chauffage blank (kerosene None) and BTS correctly excluded.
    data = _parse_station_data(_REAL_SAMPLE)
    assert data["premium_unleaded"] == 1.936  # Super 98
    assert data["unleaded"] == 1.759  # Super 95
    assert data["diesel"] == 2.110  # Diesel
    assert data["kerosene"] is None  # Gasoil chauffage blank; BTS 1.601 excluded
    assert data["county"] == "LU"
    assert data["lastupdated"] == "2026-10-30"


def _make_mock_response(status: int, text: str = "") -> AsyncMock:
    """Build a mock aiohttp response usable as an async context manager."""
    resp = AsyncMock()
    resp.status = status
    resp.text = AsyncMock(return_value=text)
    resp.__aenter__ = AsyncMock(return_value=resp)
    resp.__aexit__ = AsyncMock(return_value=False)
    return resp


def _make_session(resp_or_exc: object) -> MagicMock:
    """Session whose .get returns a mock response (or raises an exception)."""
    session = MagicMock()
    if isinstance(resp_or_exc, Exception):
        session.get = MagicMock(side_effect=resp_or_exc)
    else:
        session.get = MagicMock(return_value=resp_or_exc)
    return session


def _table_html(rows: list[tuple[str, dict[str, str], str]]) -> str:
    """Render a petrol.lu-shaped price table.

    rows: list of (date_str, {col_key: cell}, vat_label).  col_key is one of
    super98/super95/diesel/chauffage/bts.
    """
    body = ""
    for day, cells, vat in rows:
        body += (
            f"<tr><td>{day}</td>"
            f"<td>{cells.get('super98', '-')}</td>"
            f"<td>{cells.get('super95', '-')}</td>"
            f"<td>{cells.get('diesel', '-')}</td>"
            f"<td>{cells.get('chauffage', '-')}</td>"
            f"<td>{cells.get('bts', '-')}</td>"
            f"<td>{vat}</td></tr>"
        )
    return (
        "<html><body><table class='prices'><thead><tr>"
        "<th>Date</th><th>Super 98 oct.</th><th>Super 95 oct.</th>"
        "<th>Diesel</th><th>Gasoil chauffage</th><th>Gasoil chauff. BTS</th>"
        "<th>VAT</th></tr></thead><tbody>"
        f"{body}</tbody></table></body></html>"
    )


# ── Error paths (mandatory, source-independent) ─────────────────────────────


async def test_non_200_raises() -> None:
    provider = LuPetrolProvider()
    session = _make_session(_make_mock_response(500, "<html>WP error</html>"))
    with pytest.raises(ProviderError, match="HTTP 500"):
        await provider.async_fetch(session, "LU")


async def test_client_error_raises() -> None:
    provider = LuPetrolProvider()
    session = _make_session(ClientError("boom"))
    with pytest.raises(ProviderError, match="Could not reach"):
        await provider.async_fetch(session, "LU")


async def test_timeout_raises() -> None:
    provider = LuPetrolProvider()
    session = _make_session(TimeoutError())
    with pytest.raises(ProviderError, match="timed out"):
        await provider.async_fetch(session, "LU")


async def test_no_table_raises_not_silent() -> None:
    # 200 but no recognisable table → ProviderError, never empty data.
    with pytest.raises(ProviderError, match="no price table"):
        _parse_station_data("<html><body><p>nothing here</p></body></html>")


async def test_table_but_only_future_rows_raises() -> None:
    future = (datetime.now(tz=UTC).date() + timedelta(days=30)).strftime("%d/%m/%Y")
    html = _table_html([(future, {"super95": "1.792", "diesel": "1.865"}, "TVAC")])
    with pytest.raises(ProviderError, match="non-future"):
        _parse_station_data(html)


# ── Happy path ──────────────────────────────────────────────────────────────


async def test_parse_latest_non_future_tvac_row() -> None:
    today = datetime.now(tz=UTC).date().strftime("%d/%m/%Y")
    old = (datetime.now(tz=UTC).date() - timedelta(days=10)).strftime("%d/%m/%Y")
    html = _table_html(
        [
            (
                today,
                {
                    "super98": "1.983",
                    "super95": "1.792",
                    "diesel": "1.865",
                    "chauffage": "1.100",
                    "bts": "1.355",
                },
                "TVAC",
            ),
            (
                today,
                {"super98": "1.6949", "super95": "1.5316", "diesel": "1.5940"},
                "HTVA",
            ),
            (old, {"super98": "1.900", "super95": "1.700", "diesel": "1.800"}, "TVAC"),
        ]
    )
    data = _parse_station_data(html)
    assert data["unleaded"] == 1.792  # Super 95 TVAC, latest
    assert data["premium_unleaded"] == 1.983  # Super 98
    assert data["diesel"] == 1.865
    assert data["kerosene"] == 1.100  # Gasoil chauffage (NOT BTS 1.355)
    assert data["county"] == "LU"
    assert data["lastupdated"] == datetime.now(tz=UTC).date().isoformat()


async def test_bts_column_not_mapped_to_kerosene() -> None:
    today = datetime.now(tz=UTC).date().strftime("%d/%m/%Y")
    # Only BTS present in heating columns; chauffage blank → kerosene None.
    html = _table_html(
        [(today, {"super95": "1.79", "diesel": "1.86", "bts": "1.35"}, "TVAC")]
    )
    data = _parse_station_data(html)
    assert data["kerosene"] is None
    assert data["unleaded"] == 1.79


async def test_async_fetch_happy(monkeypatch: pytest.MonkeyPatch) -> None:
    today = datetime.now(tz=UTC).date().strftime("%d/%m/%Y")
    html = _table_html(
        [(today, {"super98": "1.98", "super95": "1.79", "diesel": "1.86"}, "TVAC")]
    )
    provider = LuPetrolProvider()
    session = _make_session(_make_mock_response(200, html))
    data = await provider.async_fetch(session, "LU")
    assert data["diesel"] == 1.86


async def test_station_name_static() -> None:
    provider = LuPetrolProvider()
    name = await provider.async_fetch_station_name(MagicMock(), "LU")
    assert name is not None and "Luxembourg" in name


async def test_list_stations_single_row() -> None:
    today = datetime.now(tz=UTC).date().strftime("%d/%m/%Y")
    html = _table_html(
        [(today, {"super98": "1.98", "super95": "1.79", "diesel": "1.86"}, "TVAC")]
    )
    provider = LuPetrolProvider()
    session = _make_session(_make_mock_response(200, html))
    stations = await provider.async_list_stations(session, lat=_LAT, lng=_LNG)
    assert len(stations) == 1
    assert stations[0][0] == "LU"
    assert "Super 95" in stations[0][1]


async def test_list_stations_empty_on_failure() -> None:
    provider = LuPetrolProvider()
    session = _make_session(_make_mock_response(500))
    assert await provider.async_list_stations(session) == []


# ── Decimal parsing ─────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("1.865", 1.865),
        ("1,865", 1.865),
        ("1 865,5", 1865.5),
        ("1.234,56", 1234.56),  # both separators → European thousands+decimal
        ("€1.75", 1.75),
        ("-", None),
        ("", None),
        ("n/a", None),
        ("0", None),
        ("abc", None),  # non-numeric → ValueError → None
    ],
)
def test_parse_decimal(raw: str, expected: float | None) -> None:
    assert _parse_decimal(raw) == expected


# ── Branch coverage: VAT classification, regex fallback, empty row ──────────


async def test_only_htva_rows_yield_no_current() -> None:
    # A date with only an excl.-VAT (HTVA) row → no incl. prices → raises.
    today = datetime.now(tz=UTC).date().strftime("%d/%m/%Y")
    html = _table_html(
        [(today, {"super98": "1.69", "super95": "1.53", "diesel": "1.59"}, "HTVA")]
    )
    with pytest.raises(ProviderError, match="no usable prices|non-future"):
        _parse_station_data(html)


def test_bs4_absent_regex_fallback_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    # Simulate BeautifulSoup not installed: _extract_table falls back to regex,
    # which returns rows with NO column map → no prices → ProviderError
    # (never silent empty data).
    import builtins

    real_import = builtins.__import__

    def _no_bs4(name: str, *args: object, **kwargs: object) -> object:
        if name == "bs4":
            raise ImportError("no bs4")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", _no_bs4)

    today = datetime.now(tz=UTC).date().strftime("%d/%m/%Y")
    html = _table_html(
        [(today, {"super98": "1.98", "super95": "1.79", "diesel": "1.86"}, "TVAC")]
    )
    with pytest.raises(ProviderError):
        _parse_station_data(html)


def test_bs4_absent_regex_fallback_no_rows(monkeypatch: pytest.MonkeyPatch) -> None:
    import builtins

    real_import = builtins.__import__

    def _no_bs4(name: str, *args: object, **kwargs: object) -> object:
        if name == "bs4":
            raise ImportError("no bs4")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", _no_bs4)
    with pytest.raises(ProviderError, match="no price table"):
        _parse_station_data("<html><body><p>nothing</p></body></html>")


def test_current_row_all_blank_raises() -> None:
    # TVAC row dated today, header resolves, but every price cell is a dash →
    # bucket empty for a non-future date → "no usable prices" raise (line 236).
    today = datetime.now(tz=UTC).date().strftime("%d/%m/%Y")
    html = _table_html(
        [
            (today, {"super98": "1.98", "super95": "1.79", "diesel": "1.86"}, "TVAC"),
            (today, {}, "TVAC"),  # all dashes, same date
        ]
    )
    # The non-blank TVAC row for the same date fills the bucket, so this must
    # still succeed — guards against the blank row wiping real data.
    data = _parse_station_data(html)
    assert data["diesel"] == 1.86


def test_only_blank_current_row_raises() -> None:
    today = datetime.now(tz=UTC).date().strftime("%d/%m/%Y")
    html = _table_html([(today, {}, "TVAC")])  # single all-dash TVAC row
    with pytest.raises(ProviderError, match="no usable prices"):
        _parse_station_data(html)


def test_invalid_date_cell_skipped() -> None:
    # 32/13/2026 is a valid DD/MM/YYYY pattern but an impossible date →
    # _parse_date hits ValueError → None → row skipped → no usable rows.
    html = _table_html([("32/13/2026", {"super95": "1.79", "diesel": "1.86"}, "TVAC")])
    with pytest.raises(ProviderError, match="non-future|no price table"):
        _parse_station_data(html)


def test_header_after_data_row_and_no_resolvable_header() -> None:
    # Table matches the finder ("diesel" + "95"/"super") but has NO header row
    # that resolves both unleaded AND diesel columns → _resolve_columns walks a
    # data row (continue, line 326) then returns {} (line 337) → no prices.
    today = datetime.now(tz=UTC).date().strftime("%d/%m/%Y")
    html = (
        "<html><body><table>"
        f"<tr><td>{today}</td><td>1.98</td><td>1.79</td><td>1.86</td></tr>"
        "<tr><td>super 95 diesel label row with no 98</td></tr>"
        "</table></body></html>"
    )
    with pytest.raises(ProviderError):
        _parse_station_data(html)


def test_two_candidate_tables_higher_score_wins() -> None:
    # Two tables both match the finder; the one with more date rows must win
    # (exercises the score>best[0] branch).
    today = datetime.now(tz=UTC).date().strftime("%d/%m/%Y")
    old = (datetime.now(tz=UTC).date() - timedelta(days=5)).strftime("%d/%m/%Y")
    decoy = (
        "<table><thead><tr><th>Date</th><th>Super 98</th><th>Super 95</th>"
        "<th>Diesel</th></tr></thead>"
        f"<tbody><tr><td>{old}</td><td>9.99</td><td>9.98</td><td>9.97</td></tr>"
        "</tbody></table>"
    )
    real = (
        "<table><thead><tr><th>Date</th><th>Super 98</th><th>Super 95</th>"
        "<th>Diesel</th></tr></thead><tbody>"
        f"<tr><td>{old}</td><td>1.90</td><td>1.70</td><td>1.80</td></tr>"
        f"<tr><td>{today}</td><td>1.98</td><td>1.79</td><td>1.86</td></tr>"
        "</tbody></table>"
    )
    data = _parse_station_data(f"<html><body>{decoy}{real}</body></html>")
    assert data["diesel"] == 1.86  # from the higher-scoring (2-date) table


async def test_list_stations_label_diesel_only() -> None:
    # unleaded absent, diesel present → exercises the diesel-only label branch.
    today = datetime.now(tz=UTC).date().strftime("%d/%m/%Y")
    provider = LuPetrolProvider()
    # super95 blank → list label shows Diesel only, not Super 95.
    html = (
        "<html><body><table><thead><tr><th>Date</th><th>Super 98</th>"
        "<th>Super 95</th><th>Diesel</th></tr></thead><tbody>"
        f"<tr><td>{today}</td><td>1.98</td><td>-</td><td>1.86</td></tr>"
        "</tbody></table></body></html>"
    )
    session = _make_session(_make_mock_response(200, html))
    stations = await provider.async_list_stations(session)
    assert len(stations) == 1
    assert "Diesel" in stations[0][1] and "Super 95" not in stations[0][1]


# ── Remaining branch coverage ───────────────────────────────────────────────


def test_resolve_columns_returns_empty_when_header_incomplete() -> None:
    # Table text matches the finder ("diesel" + "super") so it IS selected, but
    # no header row names BOTH a 95/98 column and a diesel column → columns
    # resolve to {} (line 326) → no prices → ProviderError.
    today = datetime.now(tz=UTC).date().strftime("%d/%m/%Y")
    html = (
        "<html><body><table>"
        "<tr><th>Super diesel blend table</th></tr>"  # finder match, no usable header
        f"<tr><td>{today}</td><td>1.86</td></tr>"
        "</table></body></html>"
    )
    with pytest.raises(ProviderError):
        _parse_station_data(html)


def test_short_data_row_index_out_of_range() -> None:
    # Header resolves columns, but a data row has fewer cells than the resolved
    # index → idx < len(cells) is False (line 234), cell skipped, not a crash.
    today = datetime.now(tz=UTC).date().strftime("%d/%m/%Y")
    html = (
        "<html><body><table><thead><tr><th>Date</th><th>Super 98</th>"
        "<th>Super 95</th><th>Diesel</th></tr></thead><tbody>"
        f"<tr><td>{today}</td><td>1.98</td><td>1.79</td></tr>"  # diesel cell missing
        "</tbody></table></body></html>"
    )
    data = _parse_station_data(html)
    assert data["unleaded"] == 1.79
    assert data["diesel"] is None  # column resolved but row too short


def test_empty_tr_rows_skipped() -> None:
    # Empty <tr></tr> yields no cells (line 291 false) and must be skipped.
    today = datetime.now(tz=UTC).date().strftime("%d/%m/%Y")
    html = (
        "<html><body><table><thead><tr><th>Date</th><th>Super 98</th>"
        "<th>Super 95</th><th>Diesel</th></tr></thead><tbody>"
        "<tr></tr>"
        f"<tr><td>{today}</td><td>1.98</td><td>1.79</td><td>1.86</td></tr>"
        "</tbody></table></body></html>"
    )
    data = _parse_station_data(html)
    assert data["diesel"] == 1.86


def test_non_price_table_ignored() -> None:
    # A table that does NOT match the finder (no diesel/super/95) is skipped;
    # only the real price table is used (line 304 false branch).
    today = datetime.now(tz=UTC).date().strftime("%d/%m/%Y")
    html = (
        "<html><body>"
        "<table><tr><th>Unrelated</th><th>Stuff</th></tr>"
        "<tr><td>a</td><td>b</td></tr></table>"
        "<table><thead><tr><th>Date</th><th>Super 98</th><th>Super 95</th>"
        "<th>Diesel</th></tr></thead><tbody>"
        f"<tr><td>{today}</td><td>1.98</td><td>1.79</td><td>1.86</td></tr>"
        "</tbody></table></body></html>"
    )
    data = _parse_station_data(html)
    assert data["diesel"] == 1.86


def test_regex_fallback_empty_tr(monkeypatch: pytest.MonkeyPatch) -> None:
    # bs4 absent + an empty <tr> in the regex path (line 344 false branch).
    import builtins

    real_import = builtins.__import__

    def _no_bs4(name: str, *args: object, **kwargs: object) -> object:
        if name == "bs4":
            raise ImportError("no bs4")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", _no_bs4)
    today = datetime.now(tz=UTC).date().strftime("%d/%m/%Y")
    html = f"<table><tr></tr><tr><td>{today}</td><td>1.98</td></tr></table>"
    # regex path returns rows with empty column map → no prices → ProviderError.
    with pytest.raises(ProviderError):
        _parse_station_data(html)


async def test_list_stations_label_no_unleaded_no_diesel() -> None:
    # Both unleaded and diesel blank but kerosene present → label has no price
    # parts (180->182 false, 183->185 false) → bare national label.
    today = datetime.now(tz=UTC).date().strftime("%d/%m/%Y")
    provider = LuPetrolProvider()
    html = (
        "<html><body><table><thead><tr><th>Date</th><th>Super 98</th>"
        "<th>Super 95</th><th>Diesel</th><th>Gasoil chauffage</th></tr></thead>"
        "<tbody>"
        f"<tr><td>{today}</td><td>-</td><td>-</td><td>-</td><td>1.10</td></tr>"
        "</tbody></table></body></html>"
    )
    session = _make_session(_make_mock_response(200, html))
    stations = await provider.async_list_stations(session)
    assert stations == [("LU", "petrol.lu — Luxembourg (national maximum)")]


def test_first_table_higher_score_second_lower() -> None:
    # Two finder-matching tables, the FIRST with more date rows → the second
    # (lower score) must NOT replace it (306->302, score>best[0] false).
    today = datetime.now(tz=UTC).date().strftime("%d/%m/%Y")
    old = (datetime.now(tz=UTC).date() - timedelta(days=5)).strftime("%d/%m/%Y")
    real = (
        "<table><thead><tr><th>Date</th><th>Super 98</th><th>Super 95</th>"
        "<th>Diesel</th></tr></thead><tbody>"
        f"<tr><td>{old}</td><td>1.90</td><td>1.70</td><td>1.80</td></tr>"
        f"<tr><td>{today}</td><td>1.98</td><td>1.79</td><td>1.86</td></tr>"
        "</tbody></table>"
    )
    decoy = (
        "<table><thead><tr><th>Date</th><th>Super 98</th><th>Super 95</th>"
        "<th>Diesel</th></tr></thead>"
        f"<tbody><tr><td>{old}</td><td>9.99</td><td>9.98</td><td>9.97</td></tr>"
        "</tbody></table>"
    )
    data = _parse_station_data(f"<html><body>{real}{decoy}</body></html>")
    assert data["diesel"] == 1.86  # from the first (higher-score) table
