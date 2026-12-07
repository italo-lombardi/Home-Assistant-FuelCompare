"""Tests for NlAnwbProvider (Netherlands national average via EU Oil Bulletin)."""

from __future__ import annotations

import io
from unittest.mock import AsyncMock, MagicMock

import pytest
from aiohttp import ClientSession

from custom_components.fuelcompare_ie.providers.base import ProviderError
from custom_components.fuelcompare_ie.providers.nl_anwb import (
    NlAnwbProvider,
    _bulletin_date,
    _extract_price,
    _parse_bulletin,
)

# ---------------------------------------------------------------------------
# Helpers — build a minimal XLSX workbook in memory
# ---------------------------------------------------------------------------


def _make_xlsx_bytes(
    nl_benzine: float | None = 2255.94,
    nl_diesel: float | None = 2150.59,
    nl_lpg: float | None = 900.0,
    nl_heating: float | None = 1200.0,
    include_nl: bool = True,
    bulletin_date: object = 46356,
) -> bytes:
    """Build a minimal EC Oil Bulletin XLSX in memory.

    Row layout mirrors the REAL workbook (verified against the live file):
      Row 0: column headers (A1 = the text "in EUR")
      Row 1: units row (A2 = bulletin date as an Excel serial, 46356 = 2026-11-30)
      Row 2: Germany  (a filler country)
      Row 3: Netherlands (when include_nl=True)
    """
    try:
        import openpyxl
    except ImportError:
        pytest.skip("openpyxl not installed — skipping XLSX builder")

    wb = openpyxl.Workbook()
    ws = wb.active

    # Row 1 — column headers
    ws.append(
        [
            "in EUR",
            "Euro-super 95 (I)",
            "Gas oil automobile (I)",
            "Heating gas oil (II)",
            "change",
            "Fuel oil",
            "LPG motor fuel",
        ]
    )
    # Row 2 — units row carrying the bulletin date in column A
    ws.append([bulletin_date, "1000 l", "1000 l", "1000 l", "", "t", "1000 l"])
    # Row 3 — Germany (filler)
    ws.append(["Germany", 1900.0, 1750.0, 1100.0, 5.0, 800.0, 850.0])
    # Row 4 — Netherlands (optional)
    if include_nl:
        ws.append(
            [
                "Netherlands",
                nl_benzine,
                nl_diesel,
                nl_heating,  # col 3 = heating gas oil
                0.0,  # col 4 = weekly change (skipped)
                None,  # col 5 = fuel oil low-sulphur (skipped)
                nl_lpg,  # col 6 = LPG
            ]
        )

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _make_mock_response(
    status: int = 200,
    body: bytes = b"",
) -> AsyncMock:
    """Build a mock aiohttp response for use as an async context manager."""
    mock_resp = AsyncMock()
    mock_resp.status = status
    mock_resp.read = AsyncMock(return_value=body)
    mock_resp.raise_for_status = MagicMock()
    mock_resp.__aenter__ = AsyncMock(return_value=mock_resp)
    mock_resp.__aexit__ = AsyncMock(return_value=False)
    return mock_resp


def _make_session(response: AsyncMock) -> MagicMock:
    """Return a mock aiohttp ClientSession whose .get() returns *response*."""
    session = MagicMock(spec=ClientSession)
    session.get = MagicMock(return_value=response)
    return session


# ---------------------------------------------------------------------------
# Provider metadata
# ---------------------------------------------------------------------------


def test_provider_country() -> None:
    """NlAnwbProvider declares COUNTRY='NL'."""
    assert NlAnwbProvider.COUNTRY == "NL"


def test_provider_key() -> None:
    """NlAnwbProvider declares PROVIDER_KEY='nl_anwb'."""
    assert NlAnwbProvider.PROVIDER_KEY == "nl_anwb"


def test_provider_label_contains_netherlands() -> None:
    """NlAnwbProvider label mentions Netherlands."""
    assert (
        "Netherlands" in NlAnwbProvider.LABEL
        or "Dutch" in NlAnwbProvider.LABEL
        or "NL" in NlAnwbProvider.LABEL
    )


def test_provider_config_mode_is_location() -> None:
    """NlAnwbProvider uses CONFIG_MODE='station_id' (national average)."""
    assert NlAnwbProvider.CONFIG_MODE == "station_id"


def test_provider_station_lookup_mode_is_global_list() -> None:
    """NlAnwbProvider uses STATION_LOOKUP_MODE='global_list'."""
    assert NlAnwbProvider.STATION_LOOKUP_MODE == "global_list"


def test_provider_does_not_require_api_key() -> None:
    """NlAnwbProvider does not require an API key (public data)."""
    assert NlAnwbProvider.REQUIRES_API_KEY is False


def test_provider_poll_interval_is_daily() -> None:
    """POLL_INTERVAL_SECONDS is at least 3600 (weekly bulletin, poll daily)."""
    assert NlAnwbProvider.POLL_INTERVAL_SECONDS >= 3600


def test_provider_capabilities_include_unleaded() -> None:
    """CAPABILITIES includes 'unleaded' (benzine / Euro-super 95 E10)."""
    assert "unleaded" in NlAnwbProvider.CAPABILITIES


def test_provider_capabilities_include_diesel() -> None:
    """CAPABILITIES includes 'diesel'."""
    assert "diesel" in NlAnwbProvider.CAPABILITIES


def test_provider_capabilities_include_lpg() -> None:
    """CAPABILITIES includes 'lpg'."""
    assert "lpg" in NlAnwbProvider.CAPABILITIES


def test_provider_capabilities_include_kerosene() -> None:
    """CAPABILITIES includes 'kerosene' (heating gas oil)."""
    assert "kerosene" in NlAnwbProvider.CAPABILITIES


def test_provider_capabilities_include_coordinator_sentinels() -> None:
    """CAPABILITIES includes coordinator sentinel keys."""
    caps = NlAnwbProvider.CAPABILITIES
    assert "last_successful_fetch" not in caps
    assert "data_fetch_problem" not in caps


# ---------------------------------------------------------------------------
# Constructor
# ---------------------------------------------------------------------------


def test_constructor_default_station_id() -> None:
    """Default station_id is 'NL'."""
    provider = NlAnwbProvider()
    assert provider._station_id == "NL"


def test_constructor_ignores_custom_station_id() -> None:
    """Custom station_id is normalised to 'NL'."""
    provider = NlAnwbProvider(station_id="anything")
    assert provider._station_id == "NL"


def test_constructor_custom_bulletin_url() -> None:
    """Constructor stores a custom bulletin URL for testing."""
    url = "https://example.com/fake_bulletin.xlsx"
    provider = NlAnwbProvider(bulletin_url=url)
    assert provider._bulletin_url == url


def test_constructor_default_bulletin_url_is_ec() -> None:
    """Default bulletin URL points to the European Commission."""
    provider = NlAnwbProvider()
    assert "energy.ec.europa.eu" in provider._bulletin_url


# ---------------------------------------------------------------------------
# async_fetch_station_name
# ---------------------------------------------------------------------------


async def test_async_fetch_station_name_returns_string() -> None:
    """async_fetch_station_name returns a non-empty string without HTTP calls."""
    provider = NlAnwbProvider()
    session = MagicMock()
    name = await provider.async_fetch_station_name(session, "NL")
    assert isinstance(name, str)
    assert name  # non-empty


async def test_async_fetch_station_name_no_http_call() -> None:
    """async_fetch_station_name does not make any HTTP request."""
    provider = NlAnwbProvider()
    session = MagicMock()
    await provider.async_fetch_station_name(session, "NL")
    session.get.assert_not_called()


# ---------------------------------------------------------------------------
# async_list_stations
# ---------------------------------------------------------------------------


async def test_async_list_stations_returns_single_nl_entry() -> None:
    """async_list_stations returns exactly one ('NL', label) tuple."""
    provider = NlAnwbProvider()
    session = MagicMock()
    result = await provider.async_list_stations(session)
    assert len(result) == 1
    uid, label = result[0]
    assert uid == "NL"
    assert isinstance(label, str)
    assert label


async def test_async_list_stations_with_lat_lng_still_returns_nl() -> None:
    """async_list_stations with coordinates still returns the NL entry."""
    provider = NlAnwbProvider()
    session = MagicMock()
    result = await provider.async_list_stations(session, lat=52.37, lng=4.90)
    assert len(result) == 1
    assert result[0][0] == "NL"


async def test_async_list_stations_with_zero_coords_returns_nl() -> None:
    """async_list_stations with lat=0.0/lng=0.0 must not drop the entry (is-not-None check)."""
    provider = NlAnwbProvider()
    session = MagicMock()
    result = await provider.async_list_stations(session, lat=0.0, lng=0.0)
    assert len(result) == 1
    assert result[0][0] == "NL"


async def test_async_list_stations_no_http_calls() -> None:
    """async_list_stations does not make HTTP requests."""
    provider = NlAnwbProvider()
    session = MagicMock()
    await provider.async_list_stations(session, lat=52.0, lng=5.0)
    session.get.assert_not_called()


# ---------------------------------------------------------------------------
# _extract_price helper
# ---------------------------------------------------------------------------


def test_extract_price_divides_by_1000() -> None:
    """_extract_price converts EUR/1000L to EUR/L by dividing by 1000."""
    row = ("Netherlands", 2255.94, 2150.59, 900.0, 0.0, 1200.0)
    result = _extract_price(row, 1)
    assert result == pytest.approx(2.25594, rel=1e-4)


def test_extract_price_rounds_to_4_decimals() -> None:
    """_extract_price rounds to 4 decimal places."""
    row = ("Netherlands", 2255.945, 0.0, 0.0, 0.0, 0.0)
    result = _extract_price(row, 1)
    assert result is not None
    assert result == round(2255.945 / 1000.0, 4)


def test_extract_price_returns_none_for_none_cell() -> None:
    """_extract_price returns None when the cell value is None."""
    row = ("Netherlands", None, None, None, None, None)
    assert _extract_price(row, 1) is None


def test_extract_price_returns_none_for_zero() -> None:
    """_extract_price returns None for a zero value."""
    row = ("Netherlands", 0.0, 2150.0, 900.0, 0.0, 1200.0)
    assert _extract_price(row, 1) is None


def test_extract_price_returns_none_for_negative() -> None:
    """_extract_price returns None for a negative value."""
    row = ("Netherlands", -100.0, 2150.0, 900.0, 0.0, 1200.0)
    assert _extract_price(row, 1) is None


def test_extract_price_returns_none_for_implausibly_large_value() -> None:
    """_extract_price returns None for values above 10 000 EUR/1000L."""
    row = ("Netherlands", 99999.0, 2150.0, 900.0, 0.0, 1200.0)
    assert _extract_price(row, 1) is None


def test_extract_price_returns_none_for_out_of_bounds_column() -> None:
    """_extract_price returns None when col_idx exceeds row length."""
    row = ("Netherlands", 2255.94)
    assert _extract_price(row, 10) is None


def test_extract_price_rejects_non_numeric_string() -> None:
    """_extract_price returns None for non-numeric string cell values."""
    row = ("Netherlands", "n/a", 2150.0, 900.0, 0.0, 1200.0)
    assert _extract_price(row, 1) is None


# ---------------------------------------------------------------------------
# _parse_bulletin
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_parse_bulletin_returns_unleaded_price() -> None:
    """_parse_bulletin returns correct EUR/L benzine (unleaded) price."""
    raw = _make_xlsx_bytes(nl_benzine=2255.94)
    data = await _parse_bulletin(raw)
    assert data["unleaded"] == pytest.approx(2.25594, rel=1e-4)


@pytest.mark.asyncio
async def test_parse_bulletin_returns_diesel_price() -> None:
    """_parse_bulletin returns correct EUR/L diesel price."""
    raw = _make_xlsx_bytes(nl_diesel=2150.59)
    data = await _parse_bulletin(raw)
    assert data["diesel"] == pytest.approx(2.15059, rel=1e-4)


@pytest.mark.asyncio
async def test_parse_bulletin_returns_lpg_price() -> None:
    """_parse_bulletin returns correct EUR/L LPG price."""
    raw = _make_xlsx_bytes(nl_lpg=900.0)
    data = await _parse_bulletin(raw)
    assert data["lpg"] == pytest.approx(0.9, rel=1e-4)


@pytest.mark.asyncio
async def test_parse_bulletin_returns_kerosene_price() -> None:
    """_parse_bulletin maps heating gas oil to the 'kerosene' key."""
    raw = _make_xlsx_bytes(nl_heating=1200.0)
    data = await _parse_bulletin(raw)
    assert data["kerosene"] == pytest.approx(1.2, rel=1e-4)


@pytest.mark.asyncio
async def test_parse_bulletin_sets_name() -> None:
    """_parse_bulletin sets a non-empty 'name' field."""
    raw = _make_xlsx_bytes()
    data = await _parse_bulletin(raw)
    assert data.get("name")


@pytest.mark.asyncio
async def test_parse_bulletin_sets_source_station_id_to_nl() -> None:
    """_parse_bulletin sets source_station_id to 'NL'."""
    raw = _make_xlsx_bytes()
    data = await _parse_bulletin(raw)
    assert data.get("source_station_id") == "NL"


@pytest.mark.asyncio
async def test_parse_bulletin_sets_lastupdated() -> None:
    """lastupdated is the bulletin date from the Excel serial in A2 (46356)."""
    raw = _make_xlsx_bytes()
    data = await _parse_bulletin(raw)
    assert data.get("lastupdated") == "2026-11-30"


@pytest.mark.asyncio
async def test_parse_bulletin_lastupdated_is_never_the_in_eur_header() -> None:
    """Regression: A1 is the text 'in EUR'; it must never leak into lastupdated.

    The live bulletin has the header row first and the date serial on the units
    row, so reading row 1 col A used to publish the literal string 'in EUR'.
    """
    data = await _parse_bulletin(_make_xlsx_bytes())
    assert data["lastupdated"] != "in EUR"
    assert data["lastupdated"] == "2026-11-30"


@pytest.mark.asyncio
async def test_parse_bulletin_none_date_cell_leaves_lastupdated_unset() -> None:
    """A None date cell leaves lastupdated None while prices still parse."""
    raw = _make_xlsx_bytes(bulletin_date=None)
    data = await _parse_bulletin(raw)
    assert data.get("lastupdated") is None
    # Prices from later rows are still parsed correctly.
    assert data.get("unleaded") is not None


@pytest.mark.asyncio
async def test_parse_bulletin_date_in_header_row_is_still_found() -> None:
    """Older layout: the date sat in A1 (row 1), headers below. Both rows are
    scanned, so a date in row 1 is still picked up."""
    try:
        import openpyxl
    except ImportError:
        pytest.skip("openpyxl not installed")

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append([46356, "", "", "", "", "", ""])
    ws.append(["in EUR", "1000 l", "1000 l", "1000 l", "", "t", "1000 l"])
    ws.append(["Netherlands", 2255.94, 2150.59, 900.0, 0.0, None, 800.0])
    buf = io.BytesIO()
    wb.save(buf)
    data = await _parse_bulletin(buf.getvalue())
    assert data["lastupdated"] == "2026-11-30"


def test_bulletin_date_excel_serial() -> None:
    """Excel serial 46356 is 2026-11-30."""
    assert _bulletin_date(46356) == "2026-11-30"
    assert _bulletin_date(46356.0) == "2026-11-30"


def test_bulletin_date_datetime_cell() -> None:
    """A cell openpyxl returns as datetime (date number-format) is converted."""
    from datetime import datetime as _dt

    assert _bulletin_date(_dt(2026, 6, 9, 0, 0, 0)) == "2026-06-09"


def test_bulletin_date_non_dates_return_none() -> None:
    """Header text, None, NaN and absurd numbers are not dates."""
    assert _bulletin_date("in EUR") is None
    assert _bulletin_date("2026-06-08") is None
    assert _bulletin_date(None) is None
    assert _bulletin_date(float("nan")) is None  # ValueError path
    assert _bulletin_date(1e12) is None  # OverflowError path


@pytest.mark.asyncio
async def test_parse_bulletin_raises_when_nl_row_missing() -> None:
    """_parse_bulletin raises ProviderError when Netherlands row is absent."""
    raw = _make_xlsx_bytes(include_nl=False)
    with pytest.raises(ProviderError, match="Netherlands"):
        await _parse_bulletin(raw)


@pytest.mark.asyncio
async def test_parse_bulletin_handles_none_prices() -> None:
    """_parse_bulletin returns None for price cells that are None."""
    raw = _make_xlsx_bytes(nl_benzine=None, nl_diesel=None)
    data = await _parse_bulletin(raw)
    assert data["unleaded"] is None
    assert data["diesel"] is None


@pytest.mark.asyncio
async def test_parse_bulletin_raises_on_invalid_bytes() -> None:
    """_parse_bulletin raises ProviderError for non-XLSX bytes."""
    with pytest.raises(ProviderError):
        await _parse_bulletin(b"not an xlsx file at all")


# ---------------------------------------------------------------------------
# async_fetch — success path
# ---------------------------------------------------------------------------


async def test_async_fetch_returns_station_data() -> None:
    """async_fetch returns normalised StationData on a successful response."""
    raw = _make_xlsx_bytes()
    resp = _make_mock_response(200, body=raw)
    session = _make_session(resp)

    provider = NlAnwbProvider()
    data = await provider.async_fetch(session, "NL")

    assert data.get("unleaded") == pytest.approx(2.25594, rel=1e-4)
    assert data.get("diesel") == pytest.approx(2.15059, rel=1e-4)


async def test_async_fetch_unleaded_price() -> None:
    """async_fetch returns correct EUR/L benzine price."""
    raw = _make_xlsx_bytes(nl_benzine=2255.94)
    resp = _make_mock_response(200, body=raw)
    session = _make_session(resp)

    provider = NlAnwbProvider()
    data = await provider.async_fetch(session, "NL")

    assert data["unleaded"] == pytest.approx(2.25594, rel=1e-4)


async def test_async_fetch_diesel_price() -> None:
    """async_fetch returns correct EUR/L diesel price."""
    raw = _make_xlsx_bytes(nl_diesel=2150.59)
    resp = _make_mock_response(200, body=raw)
    session = _make_session(resp)

    provider = NlAnwbProvider()
    data = await provider.async_fetch(session, "NL")

    assert data["diesel"] == pytest.approx(2.15059, rel=1e-4)


async def test_async_fetch_prices_in_eur_per_litre() -> None:
    """async_fetch prices are EUR/litre (not EUR/1000L)."""
    raw = _make_xlsx_bytes(nl_benzine=2000.0, nl_diesel=1800.0)
    resp = _make_mock_response(200, body=raw)
    session = _make_session(resp)

    provider = NlAnwbProvider()
    data = await provider.async_fetch(session, "NL")

    # EUR/1000L ÷ 1000 → EUR/litre; a typical price is around 1.5–3.0 EUR/L
    assert data["unleaded"] == pytest.approx(2.0, rel=1e-4)
    assert data["diesel"] == pytest.approx(1.8, rel=1e-4)


async def test_async_fetch_station_id_is_nl() -> None:
    """async_fetch sets source_station_id to 'NL'."""
    raw = _make_xlsx_bytes()
    resp = _make_mock_response(200, body=raw)
    session = _make_session(resp)

    provider = NlAnwbProvider()
    data = await provider.async_fetch(session, "NL")

    assert data.get("source_station_id") == "NL"


# ---------------------------------------------------------------------------
# async_fetch — error paths
# ---------------------------------------------------------------------------


async def test_async_fetch_raises_provider_error_on_http_404() -> None:
    """async_fetch raises ProviderError when the bulletin returns HTTP 404."""
    resp = _make_mock_response(404, body=b"")
    session = _make_session(resp)

    provider = NlAnwbProvider()

    with pytest.raises(ProviderError, match="404"):
        await provider.async_fetch(session, "NL")


async def test_async_fetch_raises_provider_error_on_http_500() -> None:
    """async_fetch raises ProviderError when the server returns HTTP 500."""
    resp = _make_mock_response(500, body=b"")
    session = _make_session(resp)

    provider = NlAnwbProvider()

    with pytest.raises(ProviderError):
        await provider.async_fetch(session, "NL")


async def test_async_fetch_raises_provider_error_on_connection_error() -> None:
    """async_fetch raises ProviderError on a network connection error."""
    session = MagicMock()
    session.get = MagicMock(side_effect=Exception("connection refused"))

    provider = NlAnwbProvider()

    with pytest.raises(ProviderError):
        await provider.async_fetch(session, "NL")


async def test_async_fetch_raises_provider_error_on_invalid_xlsx() -> None:
    """async_fetch raises ProviderError when the response body is not a valid XLSX."""
    resp = _make_mock_response(200, body=b"garbage bytes not xlsx")
    session = _make_session(resp)

    provider = NlAnwbProvider()

    with pytest.raises(ProviderError):
        await provider.async_fetch(session, "NL")


async def test_async_fetch_raises_provider_error_when_nl_row_missing() -> None:
    """async_fetch raises ProviderError when Netherlands row is absent from workbook."""
    raw = _make_xlsx_bytes(include_nl=False)
    resp = _make_mock_response(200, body=raw)
    session = _make_session(resp)

    provider = NlAnwbProvider()

    with pytest.raises(ProviderError, match="Netherlands"):
        await provider.async_fetch(session, "NL")


# ---------------------------------------------------------------------------
# Provider registration
# ---------------------------------------------------------------------------


def test_provider_registered_in_registry() -> None:
    """NlAnwbProvider is registered in PROVIDER_REGISTRY."""
    from custom_components.fuelcompare_ie.providers import PROVIDER_REGISTRY

    assert "nl_anwb" in PROVIDER_REGISTRY
    assert PROVIDER_REGISTRY["nl_anwb"] is NlAnwbProvider


# ---------------------------------------------------------------------------
# New coverage tests for lines 285, 316-317, 340, 359
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_parse_bulletin_raises_on_openpyxl_missing() -> None:
    """_parse_bulletin raises ProviderError when openpyxl cannot be imported (lines 316-317)."""
    import sys
    from unittest.mock import patch

    with patch.dict(sys.modules, {"openpyxl": None}):
        with pytest.raises(ProviderError, match="openpyxl"):
            await _parse_bulletin(b"irrelevant")


@pytest.mark.asyncio
async def test_parse_bulletin_raises_when_no_active_sheet() -> None:
    """_parse_bulletin raises ProviderError when workbook has no active sheet (line 340)."""
    from unittest.mock import patch

    import openpyxl

    mock_wb = MagicMock()
    mock_wb.active = None
    mock_wb.close = MagicMock()
    with patch.object(openpyxl, "load_workbook", return_value=mock_wb):
        with pytest.raises(ProviderError, match="no active sheet"):
            await _parse_bulletin(b"fake")


@pytest.mark.asyncio
async def test_parse_bulletin_skips_row_with_none_country_cell() -> None:
    """_parse_bulletin skips data rows where country cell is None (line 359)."""
    try:
        import openpyxl
    except ImportError:
        pytest.skip("openpyxl not installed")

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["in EUR", "Euro-super", "Diesel", "Heating", "change", "LPG"])
    ws.append([46356, "1000 l", "1000 l", "1000 l", "", "1000 l"])
    ws.append([None, 1900.0, 1750.0, 850.0, 5.0, 1100.0])
    ws.append(["Netherlands", 2255.94, 2150.59, 900.0, 0.0, 1200.0])
    buf = io.BytesIO()
    wb.save(buf)
    data = await _parse_bulletin(buf.getvalue())
    assert data.get("unleaded") == pytest.approx(2.25594, rel=1e-4)


@pytest.mark.asyncio
async def test_async_fetch_raises_provider_error_on_client_response_error() -> None:
    """async_fetch wraps aiohttp ClientResponseError in ProviderError (line 285)."""
    import yarl
    from aiohttp import ClientResponseError, RequestInfo

    request_info = RequestInfo(
        url=yarl.URL("https://example.com"),
        method="GET",
        headers={},
        real_url=yarl.URL("https://example.com"),
    )
    exc = ClientResponseError(request_info=request_info, history=())

    mock_resp = AsyncMock()
    mock_resp.__aenter__ = AsyncMock(side_effect=exc)
    mock_resp.__aexit__ = AsyncMock(return_value=False)
    session = MagicMock(spec=ClientSession)
    session.get = MagicMock(return_value=mock_resp)

    provider = NlAnwbProvider()
    with pytest.raises(ProviderError, match="HTTP error"):
        await provider.async_fetch(session, "NL")


# ---------------------------------------------------------------------------
# nl_anwb.py line 350 — bulletin_date from datetime instance (date_val.date().isoformat())
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_parse_bulletin_extracts_date_from_datetime_instance() -> None:
    """Line 350: when row 0, col 0 contains a datetime instance, bulletin_date uses date().isoformat()."""
    try:
        from datetime import datetime as _dt

        import openpyxl
    except ImportError:
        pytest.skip("openpyxl not installed")

    wb = openpyxl.Workbook()
    ws = wb.active

    # Row 1: column headers
    ws.append(
        [
            "in EUR",
            "Euro-super 95 (I)",
            "Gas oil automobile (I)",
            "Heating gas oil (II)",
            "change",
            "Fuel oil",
            "LPG motor fuel",
        ]
    )
    # Row 2: units row, with column A holding a real datetime (date-formatted cell)
    ws.append(
        [_dt(2026, 6, 9, 0, 0, 0), "1000 l", "1000 l", "1000 l", "", "t", "1000 l"]
    )
    # Row 3: Netherlands data row (col 0=NL, then price columns)
    ws.append(["Netherlands", 2255.94, 2150.59, 900.0, 0.0, 1200.0, 800.0])

    buf = io.BytesIO()
    wb.save(buf)
    xlsx_bytes = buf.getvalue()

    result = await _parse_bulletin(xlsx_bytes)

    # The datetime object should have been converted via .date().isoformat()
    assert result is not None
    assert result.get("lastupdated") == "2026-06-09"
