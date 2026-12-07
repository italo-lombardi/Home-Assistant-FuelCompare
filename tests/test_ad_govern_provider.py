"""Tests for the AdGovernProvider (Andorra — Govern d'Andorra feed)."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import pytest
from aiohttp import ClientError

from custom_components.fuelcompare_ie.providers.ad_govern import (
    AdGovernProvider,
    _parse_price,
    _parse_prices,
    _parse_stations,
)
from custom_components.fuelcompare_ie.providers.base import ProviderError

# Trimmed GetPreus fragment: 2 parishes, 3 stations, prices with comma decimals.
# Row shape mirrors the live markup (TRHeader_<id>, name <a onclick>, address
# td with a "Navega" link, brand td, price td "N,NNN €/l").
_FRAGMENT_95 = """
<h3 style="color:#ec2f82">Canillo</h3>
<table>
  <tr class="TRHeader TRHeader_53">
    <td><a onclick="ipe.showDetail(this, 53)" class="text-primary">Arap BP VI <i class="fas"></i></a></td>
    <td>Ctra. General 2 , Incles <br/> <a href="https://maps">Navega</a></td>
    <td>BP</td>
    <td>1,323 €/l</td>
  </tr>
  <tr class="TRHeader TRHeader_57">
    <td><a onclick="ipe.showDetail(this, 57)">Esso Soldeu</a></td>
    <td>Av. Soldeu 10 <br/> <a href="https://maps">Navega</a></td>
    <td>Esso</td>
    <td>1,315 €/l</td>
  </tr>
</table>
<h3>Andorra la Vella</h3>
<table>
  <tr class="TRHeader TRHeader_10">
    <td><a onclick="ipe.showDetail(this, 10)">Carburants Pyrenees</a></td>
    <td>Av. Meritxell 100 <br/> <a href="https://maps">Navega</a></td>
    <td>Total</td>
    <td>1,316 €/l</td>
  </tr>
</table>
"""

# Diesel fragment: same stations, different prices; station 57 absent (no diesel).
_FRAGMENT_DIESEL = """
<h3>Canillo</h3>
<tr class="TRHeader TRHeader_53"><td><a onclick="ipe.showDetail(this, 53)">Arap BP VI</a></td><td>x</td><td>BP</td><td>1,553 €/l</td></tr>
<tr class="TRHeader TRHeader_10"><td><a onclick="ipe.showDetail(this, 10)">Carburants Pyrenees</a></td><td>y</td><td>Total</td><td>1,545 €/l</td></tr>
"""


def _resp(status: int = 200, text: str = "") -> AsyncMock:
    r = AsyncMock()
    r.status = status
    r.text = AsyncMock(return_value=text)
    r.raise_for_status = MagicMock()
    r.__aenter__ = AsyncMock(return_value=r)
    r.__aexit__ = AsyncMock(return_value=False)
    return r


def _session(*responses: AsyncMock) -> MagicMock:
    s = MagicMock()
    it = iter(responses)
    s.get = MagicMock(side_effect=lambda *a, **k: next(it))
    return s


# ── metadata ──────────────────────────────────────────────────────────────────


def test_identity() -> None:
    assert AdGovernProvider.COUNTRY == "AD"
    assert AdGovernProvider.PROVIDER_KEY == "ad_govern"
    assert AdGovernProvider.CURRENCY == "€"
    assert AdGovernProvider.STATION_LOOKUP_MODE == "global_list"


def test_capabilities() -> None:
    caps = AdGovernProvider.CAPABILITIES
    assert {"unleaded", "premium_unleaded", "diesel", "kerosene"} <= caps
    assert {"name", "brand", "address", "county"} <= caps


# ── parse helpers ───────────────────────────────────────────────────────────────


def test_parse_price_comma_decimal() -> None:
    assert _parse_price("1,323") == pytest.approx(1.323)


@pytest.mark.parametrize("raw", ["0", "abc", "", "-1,0"])
def test_parse_price_invalid_is_none(raw) -> None:
    assert _parse_price(raw) is None


def test_parse_prices_extracts_all_rows() -> None:
    prices = _parse_prices(_FRAGMENT_95)
    assert prices == {
        "53": pytest.approx(1.323),
        "57": pytest.approx(1.315),
        "10": pytest.approx(1.316),
    }


# Odd fragment: a non-TRHeader <tr>, a TRHeader row with too few <td>s, a zero
# price (parses to None), and a duplicate id (first value wins).
_FRAGMENT_ODD = """
<h3>Encamp</h3>
<tr class="someOtherRow"><td>not a station</td></tr>
<tr class="TRHeader TRHeader_90"><td>only one cell</td></tr>
<tr class="TRHeader TRHeader_91"><td><a onclick="ipe.showDetail(this, 91)">Zero Co</a></td><td>addr</td><td>Z</td><td>0,000 €/l</td></tr>
<tr class="TRHeader TRHeader_92"><td><a onclick="ipe.showDetail(this, 92)">Dup Co</a></td><td>addr</td><td>D</td><td>1,200 €/l</td></tr>
<tr class="TRHeader TRHeader_92"><td><a onclick="ipe.showDetail(this, 92)">Dup Co</a></td><td>addr</td><td>D</td><td>9,999 €/l</td></tr>
"""


def test_parse_prices_skips_zero_and_dup() -> None:
    prices = _parse_prices(_FRAGMENT_ODD)
    assert "91" not in prices  # 0,000 → None → skipped
    assert prices["92"] == pytest.approx(1.200)  # first dup wins, 9,999 ignored


def test_parse_stations_skips_non_station_and_short_rows() -> None:
    stations = _parse_stations(_FRAGMENT_ODD)
    assert "90" not in stations  # TRHeader but <3 tds
    assert "92" in stations  # valid row kept
    assert all("not a station" not in (m.get("name") or "") for m in stations.values())


def test_parse_stations_name_brand_address_county() -> None:
    stations = _parse_stations(_FRAGMENT_95)
    assert stations["53"]["name"] == "Arap BP VI"
    assert stations["53"]["brand"] == "BP"
    assert "Incles" in stations["53"]["address"]
    assert "Navega" not in stations["53"]["address"]
    assert stations["53"]["county"] == "Canillo"
    # county follows the h3 grouping
    assert stations["10"]["county"] == "Andorra la Vella"


def test_parse_stations_regex_fallback() -> None:
    import sys
    from unittest.mock import patch

    import custom_components.fuelcompare_ie.providers.ad_govern as mod

    with patch.dict(sys.modules, {"bs4": None}):
        stations = mod._parse_stations(_FRAGMENT_95)
    # Fallback still gets id + name (address/county best-effort None).
    assert stations["53"]["name"] == "Arap BP VI"


def test_parse_stations_regex_fallback_dedups() -> None:
    """The regex fallback keeps the first row per id (dup id ignored)."""
    import sys
    from unittest.mock import patch

    import custom_components.fuelcompare_ie.providers.ad_govern as mod

    with patch.dict(sys.modules, {"bs4": None}):
        stations = mod._parse_stations(_FRAGMENT_ODD)
    assert stations["92"]["name"] == "Dup Co"


# ── async_fetch ─────────────────────────────────────────────────────────────────


async def test_async_fetch_merges_fuels() -> None:
    # 4 product GETs: 95, 98 (reuse _FRAGMENT_95 shape), diesel, kerosene.
    session = _session(
        _resp(text=_FRAGMENT_95),  # unleaded (also seeds metadata)
        _resp(text=_FRAGMENT_95),  # premium_unleaded
        _resp(text=_FRAGMENT_DIESEL),  # diesel
        _resp(text=""),  # kerosene — empty
    )
    data = await AdGovernProvider("53").async_fetch(session, "53")
    assert data["name"] == "Arap BP VI"
    assert data["county"] == "Canillo"
    assert data["unleaded"] == pytest.approx(1.323)
    assert data["diesel"] == pytest.approx(1.553)
    assert data["kerosene"] is None  # empty kerosene feed
    assert data["source_station_id"] == "53"


async def test_async_fetch_unknown_station_raises() -> None:
    session = _session(
        _resp(text=_FRAGMENT_95),
        _resp(text=_FRAGMENT_95),
        _resp(text=_FRAGMENT_DIESEL),
        _resp(text=""),
    )
    with pytest.raises(ProviderError, match="9999"):
        await AdGovernProvider("9999").async_fetch(session, "9999")


async def test_async_fetch_all_feeds_empty_raises() -> None:
    session = _session(_resp(text=""), _resp(text=""), _resp(text=""), _resp(text=""))
    with pytest.raises(ProviderError, match="no stations"):
        await AdGovernProvider("53").async_fetch(session, "53")


async def test_async_fetch_tolerates_one_feed_error() -> None:
    bad = _resp()
    bad.raise_for_status = MagicMock(side_effect=ClientError("boom"))
    session = _session(
        _resp(text=_FRAGMENT_95),  # unleaded ok → metadata + price
        bad,  # premium errors → skipped
        _resp(text=_FRAGMENT_DIESEL),  # diesel ok
        _resp(text=""),  # kerosene empty
    )
    data = await AdGovernProvider("53").async_fetch(session, "53")
    assert data["unleaded"] == pytest.approx(1.323)
    assert data["premium_unleaded"] is None  # errored feed → no price
    assert data["diesel"] == pytest.approx(1.553)


# ── station name + list ─────────────────────────────────────────────────────────


async def test_station_name() -> None:
    session = _session(
        _resp(text=_FRAGMENT_95), _resp(text=""), _resp(text=""), _resp(text="")
    )
    name = await AdGovernProvider("57").async_fetch_station_name(session, "57")
    assert name == "Esso Soldeu"


async def test_station_name_on_error_none() -> None:
    bad = _resp()
    bad.raise_for_status = MagicMock(side_effect=ClientError("boom"))
    session = _session(bad, bad, bad, bad)
    assert await AdGovernProvider("53").async_fetch_station_name(session, "53") is None


async def test_station_name_unknown_none() -> None:
    session = _session(
        _resp(text=_FRAGMENT_95), _resp(text=""), _resp(text=""), _resp(text="")
    )
    assert (
        await AdGovernProvider("9999").async_fetch_station_name(session, "9999") is None
    )


async def test_list_stations_returns_all_with_county_label() -> None:
    session = _session(
        _resp(text=_FRAGMENT_95), _resp(text=""), _resp(text=""), _resp(text="")
    )
    result = await AdGovernProvider("53").async_list_stations(session)
    ids = {sid for sid, _ in result}
    assert ids == {"53", "57", "10"}
    label = dict(result)["53"]
    assert "Arap BP VI" in label
    assert "Canillo" in label


async def test_list_stations_fetch_error_empty() -> None:
    bad = _resp()
    bad.raise_for_status = MagicMock(side_effect=ClientError("boom"))
    session = _session(bad, bad, bad, bad)
    assert await AdGovernProvider("53").async_list_stations(session) == []
