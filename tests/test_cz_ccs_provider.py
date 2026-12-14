"""Tests for CzCcsProvider (Czech Republic national fuel price caps)."""

from __future__ import annotations

from datetime import date
from unittest.mock import AsyncMock, MagicMock

import pytest
from aiohttp import ClientError, ClientResponseError

from custom_components.fuelcompare_ie.providers.base import ProviderError
from custom_components.fuelcompare_ie.providers.cz_ccs import (
    _HEADERS,
    _NATIONAL_STATION_ID,
    _PAGE_URL,
    CzCcsProvider,
    _parse_page,
    _parse_period,
    _safe_price,
    _strip_html,
)

# ---------------------------------------------------------------------------
# Fixtures — excerpt of the live mf.gov.cz page (2026-12-14)
# ---------------------------------------------------------------------------

# Raw HTML as served (entities, &nbsp;, <br />, a script block).
_PAGE_HTML = (
    "<html><head><script>var x = 'ceny pro 1. 1. 2020: cena benzinu: 1,00';"
    "</script><style>p{color:red}</style></head><body>"
    '<p style="text-align:justify">Opatřen&iacute; omezuje marže čerpac&iacute;ch '
    "stanic u nepr&eacute;miov&yacute;ch paliv na maxim&aacute;lně 2,50 Kč/l.&nbsp;</p>\n"
    '<p style="text-align:justify"><strong>Na z&aacute;kladě těchto pravidel byly '
    "stanoveny n&aacute;sleduj&iacute;c&iacute; stropn&iacute; ceny pro "
    "12. – 14. 12. 2026:</strong></p>\n<p>&nbsp;</p>\n"
    '<h4 style="text-align:center">Maxim&aacute;ln&iacute; př&iacute;pustn&aacute; '
    "cena benzinu: 39,50&nbsp;Kč s DPH / litr<br />\n"
    "Maxim&aacute;ln&iacute; př&iacute;pustn&aacute; cena nafty: 41,37&nbsp;Kč "
    "s DPH / litr</h4>\n<p>&nbsp;</p>\n"
    "<p><em>Port&aacute;l veřejn&eacute; spr&aacute;vy je moment&aacute;lně "
    "nedostupn&yacute;.</em></p></body></html>"
)

# Stripped page text (as produced by _strip_html on the live page).
_PAGE_TEXT = (
    " Opatření omezuje marže čerpacích stanic u neprémiových paliv na maximálně "
    "2,50 Kč/l s cílem tlumit růst cen a zamezit lokálním extrémům. Na základě "
    "těchto pravidel byly stanoveny následující stropní ceny pro 12. – 14. 12. "
    "2026: Maximální přípustná cena benzinu: 39,50 Kč s DPH / litr Maximální "
    "přípustná cena nafty: 41,37 Kč s DPH / litr Portál veřejné správy, na "
    "kterém Ministerstvo financí zveřejňuje oficiální sdělení k regulaci cen "
    "pohonných hmot, je momentálně nedostupný kvůli kybernetickému útoku. "
    "Maximální přípustná maloobchodní cena je stanovena jako součet následujících "
    "tří hodnot: Průměr velkoobchodních denních indexů + 2,50 Kč/l marže + DPH. "
)

_TODAY = date(2026, 12, 14)


def _caps_text(period: str, petrol: str = "39,50", diesel: str = "41,37") -> str:
    return (
        f"stanoveny následující stropní ceny pro {period}: "
        f"Maximální přípustná cena benzinu: {petrol} Kč s DPH / litr "
        f"Maximální přípustná cena nafty: {diesel} Kč s DPH / litr "
    )


def _make_mock_response(
    text: str = _PAGE_HTML,
    raise_on_raise_for_status: Exception | None = None,
) -> AsyncMock:
    """Build a mock aiohttp response usable as an async context manager."""
    mock_resp = AsyncMock()
    mock_resp.text = AsyncMock(return_value=text)
    mock_resp.raise_for_status = MagicMock(side_effect=raise_on_raise_for_status)
    mock_resp.__aenter__ = AsyncMock(return_value=mock_resp)
    mock_resp.__aexit__ = AsyncMock(return_value=False)
    return mock_resp


def _make_session(response: AsyncMock) -> MagicMock:
    session = MagicMock()
    session.get = MagicMock(return_value=response)
    return session


@pytest.fixture
def frozen_today(freezer):
    """Freeze 'now' to 2026-12-14 noon Prague time."""
    freezer.move_to("2026-12-14 11:00:00+00:00")


# ---------------------------------------------------------------------------
# Provider metadata
# ---------------------------------------------------------------------------


def test_provider_metadata() -> None:
    assert CzCcsProvider.COUNTRY == "CZ"
    assert CzCcsProvider.PROVIDER_KEY == "cz_ccs"
    assert "Czech" in CzCcsProvider.LABEL
    assert CzCcsProvider.CONFIG_MODE == "station_id"
    assert CzCcsProvider.STATION_LOOKUP_MODE == "global_list"
    assert CzCcsProvider.POLL_INTERVAL_SECONDS >= 3600
    assert CzCcsProvider.CURRENCY == "Kč"


def test_capabilities() -> None:
    assert CzCcsProvider.CAPABILITIES == frozenset(
        {"unleaded", "diesel", "name", "lastupdated"}
    )


def test_constructor_station_id() -> None:
    assert CzCcsProvider()._station_id == "CZ"
    assert CzCcsProvider(station_id="X")._station_id == "X"


def test_module_constants() -> None:
    assert _PAGE_URL.startswith("https://mf.gov.cz/")
    assert "User-Agent" in _HEADERS
    assert _NATIONAL_STATION_ID == "CZ"


# ---------------------------------------------------------------------------
# _safe_price
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("39,50", 39.5),
        ("41.37", 41.37),
        (41.4999, 41.5),
        (40, 40.0),
        (None, None),
        ("abc", None),
        ("0", None),
        (-1, None),
        ("501", None),
    ],
)
def test_safe_price(raw, expected) -> None:
    assert _safe_price(raw) == expected


# ---------------------------------------------------------------------------
# _strip_html / _parse_period
# ---------------------------------------------------------------------------


def test_strip_html_drops_tags_scripts_and_unescapes() -> None:
    text = _strip_html(_PAGE_HTML)
    assert "<" not in text
    assert "1. 1. 2020" not in text  # script content removed
    assert "color:red" not in text
    assert "stropní ceny pro 12. – 14. 12. 2026:" in text
    assert "cena benzinu: 39,50 Kč" in text


@pytest.mark.parametrize(
    ("phrase", "expected"),
    [
        ("12. – 14. 12. 2026", (date(2026, 12, 12), date(2026, 12, 14))),
        ("15. 12. 2026", (date(2026, 12, 15), date(2026, 12, 15))),
        ("28. 11. – 1. 12. 2026", (date(2026, 11, 28), date(2026, 12, 1))),
        ("30. 12. 2026 – 2. 1. 2027", (date(2026, 12, 30), date(2027, 1, 2))),
        ("30. 12. – 2. 1. 2027", (date(2026, 12, 30), date(2027, 1, 2))),
        ("1.-2. 1. 2027", (date(2027, 1, 1), date(2027, 1, 2))),
        ("14. – 12. 12. 2026", None),  # start after end, no month to roll
        ("2. 1. 2027 – 1. 1. 2027", None),  # explicit year, start after end
        ("30. 2. 2026", None),  # invalid date
        ("1. – 2. – 3. 12. 2026", None),  # too many parts
        ("12. 2026", None),  # end lacks day/month
        ("x – 3. 12. 2026", None),  # unparseable start
    ],
)
def test_parse_period(phrase, expected) -> None:
    assert _parse_period(phrase) == expected


# ---------------------------------------------------------------------------
# _parse_page
# ---------------------------------------------------------------------------


def test_parse_page_live_fixture() -> None:
    assert _parse_page(_PAGE_TEXT, _TODAY) == {
        "unleaded": 39.5,
        "diesel": 41.37,
        "name": "Czech Republic — National Cap Price",
        "lastupdated": "2026-12-11T23:00:00+00:00",  # 12.12. 00:00 CET
        "source_station_id": "CZ",
    }


def test_parse_page_summer_time_offset() -> None:
    data = _parse_page(_caps_text("1. – 3. 7. 2026"), date(2026, 7, 3))
    assert data["lastupdated"] == "2026-06-30T22:00:00+00:00"  # CEST


def test_parse_page_prefers_latest_period_in_force() -> None:
    """The next period is published ahead of time; today's caps still win."""
    text = (
        _caps_text("9. – 11. 12. 2026", "38,00", "40,00")
        + _caps_text("15. 12. 2026", "39,90", "41,90")
        + _caps_text("12. – 14. 12. 2026")
    )
    data = _parse_page(text, _TODAY)
    assert (data["unleaded"], data["diesel"]) == (39.5, 41.37)
    assert data["lastupdated"] == "2026-12-11T23:00:00+00:00"


def test_parse_page_only_future_periods_takes_latest() -> None:
    text = _caps_text("15. 12. 2026", "39,90", "41,90") + _caps_text(
        "16. 12. 2026", "40,10", "42,10"
    )
    data = _parse_page(text, _TODAY)
    assert (data["unleaded"], data["diesel"]) == (40.1, 42.1)


def test_parse_page_accepts_decimal_point_and_accented_spelling() -> None:
    text = (
        "stropní ceny pro 12. – 14. 12. 2026: Maximální přípustná cena "
        "benzínu: 39.50 Kč s DPH / litr Maximální přípustná cena nafty: "
        "41.37 Kč s DPH / litr"
    )
    data = _parse_page(text, _TODAY)
    assert (data["unleaded"], data["diesel"]) == (39.5, 41.37)


def test_parse_page_year_rollover() -> None:
    data = _parse_page(_caps_text("30. 12. 2026 – 2. 1. 2027"), date(2027, 1, 1))
    assert data["lastupdated"] == "2026-12-29T23:00:00+00:00"


def test_parse_page_skips_unparseable_and_capless_periods() -> None:
    text = (
        _caps_text("30. 2. 2026")
        + "stropní ceny pro 13. 12. 2026: nic "
        + _caps_text("12. – 14. 12. 2026")
    )
    data = _parse_page(text, _TODAY)
    assert data["unleaded"] == 39.5
    assert data["lastupdated"] == "2026-12-11T23:00:00+00:00"


def test_parse_page_single_cap_only() -> None:
    text = "stropní ceny pro 12. 12. 2026: cena nafty: 41,37 Kč"
    data = _parse_page(text, _TODAY)
    assert data["unleaded"] is None
    assert data["diesel"] == 41.37


def test_parse_page_raises_when_caps_missing() -> None:
    with pytest.raises(ProviderError, match="not found"):
        _parse_page("Stránka nenalezena", _TODAY)


def test_parse_page_raises_when_stale() -> None:
    with pytest.raises(ProviderError, match="stale.*2026-12-06"):
        _parse_page(_caps_text("4. – 6. 12. 2026"), _TODAY)


def test_parse_page_accepts_seven_days_old() -> None:
    assert _parse_page(_caps_text("5. – 7. 12. 2026"), _TODAY)["diesel"] == 41.37


# ---------------------------------------------------------------------------
# async_fetch
# ---------------------------------------------------------------------------


async def test_async_fetch_parses_page(frozen_today) -> None:
    session = _make_session(_make_mock_response())
    data = await CzCcsProvider().async_fetch(session, "ignored")
    assert data["unleaded"] == 39.5
    assert data["diesel"] == 41.37
    assert data["lastupdated"] == "2026-12-11T23:00:00+00:00"
    assert data["source_station_id"] == "CZ"
    assert session.get.call_args.args[0] == _PAGE_URL
    assert session.get.call_args.kwargs["headers"] is _HEADERS


async def test_async_fetch_stale_page(freezer) -> None:
    freezer.move_to("2026-12-22 11:00:00+00:00")
    session = _make_session(_make_mock_response())
    with pytest.raises(ProviderError, match="stale"):
        await CzCcsProvider().async_fetch(session, "CZ")


async def test_async_fetch_wraps_http_error() -> None:
    err = ClientResponseError(
        request_info=MagicMock(), history=(), status=503, message="Down"
    )
    session = _make_session(_make_mock_response(raise_on_raise_for_status=err))
    with pytest.raises(ProviderError, match="503 Down"):
        await CzCcsProvider().async_fetch(session, "CZ")


async def test_async_fetch_propagates_client_error() -> None:
    session = MagicMock()
    session.get = MagicMock(side_effect=ClientError("boom"))
    with pytest.raises(ClientError):
        await CzCcsProvider().async_fetch(session, "CZ")


async def test_async_fetch_station_name_returns_none() -> None:
    session = MagicMock()
    assert await CzCcsProvider().async_fetch_station_name(session, "CZ") is None
    session.get.assert_not_called()


# ---------------------------------------------------------------------------
# async_list_stations
# ---------------------------------------------------------------------------


async def test_async_list_stations_label_includes_prices(frozen_today) -> None:
    session = _make_session(_make_mock_response())
    result = await CzCcsProvider().async_list_stations(session, lat=50.0, lng=14.4)
    assert result == [
        (
            "CZ",
            "Czech Republic — National Cap: Natural95 39.50 CZK/L, Diesel 41.37 CZK/L",
        )
    ]


@pytest.mark.parametrize(
    ("cap", "label"),
    [
        ("cena benzinu: 39,50", "Natural95 39.50 CZK/L"),
        ("cena nafty: 41,37", "Diesel 41.37 CZK/L"),
    ],
)
async def test_async_list_stations_single_price(frozen_today, cap, label) -> None:
    html = f"<p>stropní ceny pro 12. 12. 2026:</p><p>{cap} Kč</p>"
    session = _make_session(_make_mock_response(html))
    result = await CzCcsProvider().async_list_stations(session)
    assert result == [("CZ", f"Czech Republic — National Cap: {label}")]


async def test_async_list_stations_empty_on_failure() -> None:
    session = MagicMock()
    session.get = MagicMock(side_effect=ClientError("boom"))
    assert await CzCcsProvider().async_list_stations(session) == []
