"""Tests for KrOpinetProvider — South Korean Opinet national-average API."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import pytest
from aiohttp import ClientError

from custom_components.fuelcompare_ie.providers.base import ProviderError
from custom_components.fuelcompare_ie.providers.kr_opinet import (
    KrOpinetProvider,
    _price_krw_per_litre,
)

_KEY = "test-opinet-key"

# A realistic avgAllPrice.do response: five <OIL> rows, one per product code,
# plus one unknown code that must be ignored.
_AVG_XML = """<?xml version="1.0" encoding="UTF-8"?>
<RESULT>
  <OIL><PRODCD>B027</PRODCD><PRODNM>휘발유</PRODNM><PRICE>1650.50</PRICE><DIFF>-2.3</DIFF></OIL>
  <OIL><PRODCD>B034</PRODCD><PRODNM>고급휘발유</PRODNM><PRICE>1899.00</PRICE><DIFF>1.1</DIFF></OIL>
  <OIL><PRODCD>D047</PRODCD><PRODNM>경유</PRODNM><PRICE>1540.25</PRICE><DIFF>-0.5</DIFF></OIL>
  <OIL><PRODCD>K015</PRODCD><PRODNM>등유</PRODNM><PRICE>1320.00</PRICE><DIFF>0.0</DIFF></OIL>
  <OIL><PRODCD>C004</PRODCD><PRODNM>LPG</PRODNM><PRICE>1010.80</PRICE><DIFF>0.2</DIFF></OIL>
  <OIL><PRODCD>Z999</PRODCD><PRODNM>unknown</PRODNM><PRICE>500.00</PRICE><DIFF>0</DIFF></OIL>
</RESULT>"""

_EMPTY_XML = '<?xml version="1.0" encoding="UTF-8"?>\n<RESULT>\n</RESULT>'


def _make_response(status: int = 200, text: str = "") -> AsyncMock:
    resp = AsyncMock()
    resp.status = status
    resp.text = AsyncMock(return_value=text)
    resp.raise_for_status = MagicMock()
    resp.__aenter__ = AsyncMock(return_value=resp)
    resp.__aexit__ = AsyncMock(return_value=False)
    return resp


def _make_session(text: str = _AVG_XML, status: int = 200) -> MagicMock:
    session = MagicMock()
    session.get = MagicMock(return_value=_make_response(status=status, text=text))
    return session


def _provider(**kw) -> KrOpinetProvider:
    kw.setdefault("api_key", _KEY)
    return KrOpinetProvider(**kw)


# ── Metadata ──────────────────────────────────────────────────────────────


def test_provider_country() -> None:
    assert KrOpinetProvider.COUNTRY == "KR"


def test_provider_key() -> None:
    assert KrOpinetProvider.PROVIDER_KEY == "kr_opinet"


def test_provider_disabled_by_default() -> None:
    """Keyed provider ships DISABLED (no bundled key)."""
    assert KrOpinetProvider.DISABLED is True


def test_provider_requires_api_key() -> None:
    assert KrOpinetProvider.REQUIRES_API_KEY is True


def test_registration_url_is_opinet() -> None:
    assert "opinet.co.kr" in KrOpinetProvider.API_KEY_REGISTRATION_URL


def test_currency_is_won() -> None:
    assert KrOpinetProvider.CURRENCY == "₩"


def test_lookup_mode_is_global_list() -> None:
    assert KrOpinetProvider.STATION_LOOKUP_MODE == "global_list"


def test_capabilities() -> None:
    caps = KrOpinetProvider.CAPABILITIES
    for k in ("unleaded", "premium_unleaded", "diesel", "kerosene", "lpg", "name"):
        assert k in caps


def test_constructor_stores_api_key() -> None:
    assert _provider()._api_key == _KEY


def test_constructor_defaults_station_id_kr() -> None:
    assert KrOpinetProvider()._station_id == "KR"


# ── _price_krw_per_litre ────────────────────────────────────────────────────


def test_price_parses_won_per_litre() -> None:
    assert _price_krw_per_litre("1650.50") == 1650.50


def test_price_strips_whitespace() -> None:
    assert _price_krw_per_litre("  1540.25 ") == 1540.25


def test_price_nonpositive_is_none() -> None:
    assert _price_krw_per_litre("0") is None
    assert _price_krw_per_litre("-5") is None


def test_price_non_numeric_is_none() -> None:
    assert _price_krw_per_litre("abc") is None
    assert _price_krw_per_litre(None) is None


# ── async_fetch (happy path) ────────────────────────────────────────────────


async def test_async_fetch_maps_all_five_fuels() -> None:
    data = await _provider().async_fetch(_make_session(), "KR")
    assert data["unleaded"] == 1650.50
    assert data["premium_unleaded"] == 1899.00
    assert data["diesel"] == 1540.25
    assert data["kerosene"] == 1320.00
    assert data["lpg"] == 1010.80
    assert data["name"] == "South Korea (national average)"


async def test_async_fetch_ignores_unknown_product_code() -> None:
    """The Z999 row (unmapped) must not appear anywhere in the result."""
    data = await _provider().async_fetch(_make_session(), "KR")
    assert 500.00 not in data.values()


# ── async_fetch (the four malformed/empty paths → ProviderError) ─────────────


async def test_async_fetch_empty_result_raises() -> None:
    """Valid XML but no <OIL> rows (what an invalid key returns) → error."""
    with pytest.raises(ProviderError, match="no fuel prices"):
        await _provider().async_fetch(_make_session(text=_EMPTY_XML), "KR")


async def test_async_fetch_no_recognised_codes_raises() -> None:
    """RESULT with only unknown product codes → no prices → error."""
    xml = (
        '<?xml version="1.0"?><RESULT>'
        "<OIL><PRODCD>Z999</PRODCD><PRICE>500</PRICE></OIL>"
        "</RESULT>"
    )
    with pytest.raises(ProviderError, match="no fuel prices"):
        await _provider().async_fetch(_make_session(text=xml), "KR")


async def test_async_fetch_non_xml_body_raises() -> None:
    """A 200 with a non-XML body (e.g. an HTML error page) → error, no crash."""
    with pytest.raises(ProviderError, match="non-XML or malformed"):
        await _provider().async_fetch(_make_session(text="<html>oops"), "KR")


async def test_async_fetch_truncated_xml_raises() -> None:
    """Truncated/garbage XML → ParseError → ProviderError, never a crash."""
    with pytest.raises(ProviderError, match="non-XML or malformed"):
        await _provider().async_fetch(
            _make_session(text='<?xml version="1.0"?><RESULT><OIL><PRODCD>B027'), "KR"
        )


async def test_async_fetch_network_error_raises() -> None:
    session = MagicMock()
    session.get = MagicMock(side_effect=ClientError("down"))
    with pytest.raises(ProviderError, match="request failed"):
        await _provider().async_fetch(session, "KR")


async def test_async_fetch_http_error_raises() -> None:
    """raise_for_status raising (e.g. HTTP 500) surfaces as ProviderError."""
    resp = _make_response(status=500)
    resp.raise_for_status = MagicMock(side_effect=ClientError("500"))
    session = MagicMock()
    session.get = MagicMock(return_value=resp)
    with pytest.raises(ProviderError, match="request failed"):
        await _provider().async_fetch(session, "KR")


async def test_async_fetch_error_does_not_leak_api_key() -> None:
    """The API key is a ?code= query param; aiohttp's ClientResponseError str
    embeds the full request URL. The ProviderError must NOT carry it."""
    from aiohttp import ClientResponseError
    from yarl import URL

    leaky = ClientResponseError(
        request_info=MagicMock(
            real_url=URL(
                f"https://www.opinet.co.kr/api/avgAllPrice.do?code={_KEY}&out=xml"
            )
        ),
        history=(),
        status=500,
        message="Server Error",
    )
    resp = _make_response(status=500)
    resp.raise_for_status = MagicMock(side_effect=leaky)
    session = MagicMock()
    session.get = MagicMock(return_value=resp)
    with pytest.raises(ProviderError) as excinfo:
        await _provider().async_fetch(session, "KR")
    assert _KEY not in str(excinfo.value)
    assert _KEY not in repr(excinfo.value)


async def test_async_fetch_skips_unparseable_price_row() -> None:
    """A recognised code with a junk PRICE is skipped; other fuels still map."""
    xml = (
        '<?xml version="1.0"?><RESULT>'
        "<OIL><PRODCD>B027</PRODCD><PRICE>oops</PRICE></OIL>"
        "<OIL><PRODCD>D047</PRODCD><PRICE>1540.25</PRICE></OIL>"
        "</RESULT>"
    )
    data = await _provider().async_fetch(_make_session(text=xml), "KR")
    assert data["unleaded"] is None
    assert data["diesel"] == 1540.25


# ── async_list_stations / name ───────────────────────────────────────────────


async def test_list_stations_returns_single_national_entry() -> None:
    stations = await _provider().async_list_stations(session=_make_session())
    assert stations == [("KR", "South Korea (national average)")]


async def test_list_stations_ignores_latlng() -> None:
    stations = await _provider().async_list_stations(
        session=_make_session(), lat=37.5, lng=127.0, radius_km=5.0
    )
    assert stations == [("KR", "South Korea (national average)")]


async def test_fetch_station_name() -> None:
    name = await _provider().async_fetch_station_name(_make_session(), "KR")
    assert name == "Opinet (South Korea) - South Korea"
