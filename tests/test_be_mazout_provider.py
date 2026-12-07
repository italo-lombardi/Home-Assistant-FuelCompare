"""Tests for the BeMazoutProvider (Belgium heating-oil max price, in4fuels)."""

from __future__ import annotations

from datetime import date
from unittest.mock import AsyncMock, MagicMock

import pytest
from aiohttp import ClientError

import custom_components.fuelcompare_ie.providers.be_mazout as be_mazout_mod
from custom_components.fuelcompare_ie.providers.base import ProviderError
from custom_components.fuelcompare_ie.providers.be_mazout import (
    BeMazoutProvider,
    _parse_price,
    _parse_station_data,
    _today,
    _valid_from,
)


@pytest.fixture(autouse=True)
def _freeze_today(monkeypatch) -> None:
    """Fixture pages are dated around 2026-12-07; pin 'today' so they stay valid."""
    monkeypatch.setattr(be_mazout_mod, "_today", lambda: date(2026, 12, 7))


# Trimmed in4fuels table: header + two body rows, newest first. The top row is
# TOMORROW's price (08/12, not yet in force when today = 07/12); the second row
# is the one in force. Mirrors live markup: date cell, quantity <ul>,
# "Gasoil de chauffage" column <ul> with €-prices.
_PAGE = """
<table>
  <thead><tr class="table-border">
    <th>Valable à partir du</th><th>Quantité</th>
    <th>Gasoil de chauffage</th><th>Gasoil Diesel (application chauffage)</th>
  </tr></thead>
  <tbody class="table__body">
    <tr class="table__body-row">
      <td class="table__body-row--item" data-label="Valable à partir du">08/12/2026</td>
      <td class="table__body-row--item" data-label="Quantité">
        <ul class="list-unstyled"><li>&lt; 2.000 L</li><li>≥ 2.000 L</li><li>à la pompe</li></ul>
      </td>
      <td class="table__body-row--item" data-label="Gasoil de chauffage">
        <ul class="list-unstyled"><li>€ 1.2548 /L</li><li>€ 1.2117 /L</li><li>€ 1.2548 /L</li></ul>
      </td>
      <td class="table__body-row--item" data-label="Gasoil Diesel (application chauffage)">
        <ul class="list-unstyled"><li>€ 1.3660 /L</li></ul>
      </td>
    </tr>
    <tr class="table__body-row">
      <td data-label="Valable à partir du">07/12/2026</td>
      <td data-label="Gasoil de chauffage"><ul><li>€ 1.3014 /L</li></ul></td>
    </tr>
  </tbody>
</table>
"""

_PAGE_NO_PRICE = "<table><tbody></tbody></table>"

# bs4 finds the body row but it has NO 'Gasoil de chauffage' column and no
# cells of use → bs4 price stays None → regex fallback picks the first €-price.
# bs4 finds the heating column but it holds no parseable €-price → bs4 price
# stays None → regex fallback picks a price elsewhere on the page.
_PAGE_HEATING_NO_PRICE = """
<tr class="table__body-row">
  <td data-label="Valable à partir du">05/12/2026</td>
  <td data-label="Gasoil de chauffage"><ul><li>n/a</li></ul></td>
</tr>
<p>€ 1.2222 /L</p>
"""

_PAGE_BS4_MISS = """
<tr class="table__body-row"></tr>
<p>Prix officiel valable du 06/12/2026 : € 1.1999 /L</p>
"""

# Row with a valid date but NO 'Gasoil de chauffage' column → bs4 price None →
# regex fallback.
_PAGE_NO_HEATING_COL = """
<tr class="table__body-row"><td data-label="Valable à partir du">05/12/2026</td></tr>
<p>€ 1.3333 /L</p>
"""

# Malformed top-row date (31/02) is skipped; the next valid row is used.
_PAGE_BAD_DATE = """
<tr class="table__body-row">
  <td data-label="Valable à partir du">31/02/2026</td>
  <td data-label="Gasoil de chauffage"><ul><li>€ 9.9999 /L</li></ul></td>
</tr>
<tr class="table__body-row">
  <td data-label="Valable à partir du">06/12/2026</td>
  <td data-label="Gasoil de chauffage"><ul><li>€ 1.3014 /L</li></ul></td>
</tr>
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
    assert BeMazoutProvider.COUNTRY == "BE"
    assert BeMazoutProvider.PROVIDER_KEY == "be_mazout"
    assert BeMazoutProvider.STATION_LOOKUP_MODE == "global_list"
    assert BeMazoutProvider.CAPABILITIES == frozenset(
        {"kerosene", "name", "lastupdated"}
    )


# ── parse ───────────────────────────────────────────────────────────────────────


def test_parse_price_dot_decimal() -> None:
    assert _parse_price("1.2548") == pytest.approx(1.2548)


@pytest.mark.parametrize("raw", ["0", "abc", "", "-1.0"])
def test_parse_price_invalid_is_none(raw) -> None:
    assert _parse_price(raw) is None


def test_parse_skips_tomorrows_row_takes_in_force_row() -> None:
    """Top row (08/12) is tomorrow's price → use the in-force 07/12 row."""
    data = _parse_station_data(_PAGE)
    assert data["kerosene"] == pytest.approx(1.3014)  # not tomorrow's 1.2548
    assert data["lastupdated"] == "07/12/2026"
    assert "Belgium" in data["name"]


def test_parse_takes_first_small_tier_price(monkeypatch) -> None:
    """Once tomorrow's row is in force, its first (< 2000 L) tier price is used."""
    monkeypatch.setattr(be_mazout_mod, "_today", lambda: date(2026, 12, 8))
    data = _parse_station_data(_PAGE)
    assert data["kerosene"] == pytest.approx(1.2548)  # not 1.2117 (≥ 2000 L)
    assert data["lastupdated"] == "08/12/2026"


def test_parse_skips_malformed_date_row() -> None:
    data = _parse_station_data(_PAGE_BAD_DATE)
    assert data["kerosene"] == pytest.approx(1.3014)
    assert data["lastupdated"] == "06/12/2026"


def test_parse_valid_row_without_heating_column_falls_back() -> None:
    assert _parse_station_data(_PAGE_NO_HEATING_COL)["kerosene"] == pytest.approx(
        1.3333
    )


def test_valid_from_parses_and_rejects() -> None:
    assert _valid_from("07/12/2026") == date(2026, 12, 7)
    assert _valid_from("31/02/2026") is None


def test_today_returns_a_date() -> None:
    # The module attribute is frozen by the autouse fixture; the name imported at
    # the top of this file is still the real function.
    assert isinstance(_today(), date)


def test_parse_no_price_raises() -> None:
    with pytest.raises(ProviderError, match="no usable"):
        _parse_station_data(_PAGE_NO_PRICE)


def test_parse_bs4_miss_falls_back_to_regex() -> None:
    """bs4 finds the row but no heating column → regex fallback gets the price."""
    data = _parse_station_data(_PAGE_BS4_MISS)
    assert data["kerosene"] == pytest.approx(1.1999)
    assert data["lastupdated"] == "06/12/2026"


def test_parse_heating_column_without_price_falls_back() -> None:
    """Heating column present but no €-price in it → regex fallback."""
    data = _parse_station_data(_PAGE_HEATING_NO_PRICE)
    assert data["kerosene"] == pytest.approx(1.2222)


def test_parse_regex_fallback() -> None:
    import sys
    from unittest.mock import patch

    import custom_components.fuelcompare_ie.providers.be_mazout as mod

    with patch.dict(sys.modules, {"bs4": None}):
        data = mod._parse_station_data(_PAGE)
    assert data["kerosene"] == pytest.approx(1.2548)
    assert data["lastupdated"] == "08/12/2026"


# ── async interface ─────────────────────────────────────────────────────────────


async def test_async_fetch_returns_price() -> None:
    data = await BeMazoutProvider("BE").async_fetch(_session(_resp(text=_PAGE)), "BE")
    assert data["kerosene"] == pytest.approx(1.3014)


async def test_async_fetch_network_error_propagates() -> None:
    bad = _resp()
    bad.raise_for_status = MagicMock(side_effect=ClientError("boom"))
    with pytest.raises(ClientError):
        await BeMazoutProvider("BE").async_fetch(_session(bad), "BE")


async def test_list_stations_single_record() -> None:
    result = await BeMazoutProvider("BE").async_list_stations(
        _session(_resp(text=_PAGE))
    )
    assert len(result) == 1
    sid, label = result[0]
    assert sid == "BE"
    assert "1.3014" in label


async def test_list_stations_fetch_error_empty() -> None:
    result = await BeMazoutProvider("BE").async_list_stations(
        _session(_resp(text=_PAGE_NO_PRICE))
    )
    assert result == []


async def test_station_name_static() -> None:
    name = await BeMazoutProvider("BE").async_fetch_station_name(_session(), "BE")
    assert "Belgium" in name
