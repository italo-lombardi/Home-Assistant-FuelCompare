"""Live smoke tests for providers without prior end-to-end verification.

One test per provider key. Each spawns a real provider, queries the
upstream API for a capital-city or canonical sample, and asserts that
at least one station was returned with at least one fuel price.

Capital coordinates are the lowest-friction "this country exists"
probe. Real users will pick stations in their own town; if the capital
returns nothing the upstream is broken, geo-blocked, or has changed.

Disabled providers are skipped via ``skipif(<Provider>.DISABLED)`` so a
re-run after an upstream fix flips them green. Providers that need an API
key skip unless the key's env var (e.g. ``AU_VIC_API_KEY``) is set.
"""

from __future__ import annotations

import asyncio
import os
from datetime import UTC, datetime, timedelta

import pytest

from custom_components.fuelcompare_ie.providers._hours import today_hours
from custom_components.fuelcompare_ie.providers.ad_govern import AdGovernProvider
from custom_components.fuelcompare_ie.providers.al_fuel import AlFuelProvider
from custom_components.fuelcompare_ie.providers.at_econtrol import AtEcontrolProvider
from custom_components.fuelcompare_ie.providers.au_fuelwatch import AuFuelwatchProvider
from custom_components.fuelcompare_ie.providers.au_nsw import AuNswProvider
from custom_components.fuelcompare_ie.providers.au_qld import AuQldProvider
from custom_components.fuelcompare_ie.providers.au_sa import AuSaProvider
from custom_components.fuelcompare_ie.providers.au_tas import AuTasProvider
from custom_components.fuelcompare_ie.providers.au_vic import AuVicProvider
from custom_components.fuelcompare_ie.providers.ba_fuel import BaFuelProvider
from custom_components.fuelcompare_ie.providers.be_carbu import BeCarbuProvider
from custom_components.fuelcompare_ie.providers.be_mazout import BeMazoutProvider
from custom_components.fuelcompare_ie.providers.ca_qc import CaQcProvider
from custom_components.fuelcompare_ie.providers.ch_tcs import ChTcsProvider
from custom_components.fuelcompare_ie.providers.cl_cne import ClCneProvider
from custom_components.fuelcompare_ie.providers.cl_copec import ClCopecProvider
from custom_components.fuelcompare_ie.providers.cz_ccs import CzCcsProvider
from custom_components.fuelcompare_ie.providers.cz_mbenzin import CzMbenzinProvider
from custom_components.fuelcompare_ie.providers.de_tankerkoenig import (
    DeTankerkoenigProvider,
)
from custom_components.fuelcompare_ie.providers.es_minetur import EsMineturProvider
from custom_components.fuelcompare_ie.providers.eu_oil_bulletin import (
    EuOilBulletinProvider,
)
from custom_components.fuelcompare_ie.providers.fi_tankille import FiTankilleProvider
from custom_components.fuelcompare_ie.providers.fr_carburants import (
    FrCarburantsProvider,
)
from custom_components.fuelcompare_ie.providers.gb_fuelfinder import (
    GbFuelfinderProvider,
)
from custom_components.fuelcompare_ie.providers.gr_fuelgov import GrFuelgovProvider
from custom_components.fuelcompare_ie.providers.hr_mzoe import HRMzoeProvider
from custom_components.fuelcompare_ie.providers.ie_fuelfinder import (
    IEFuelFinderProvider,
)
from custom_components.fuelcompare_ie.providers.is_fuel import IsFuelProvider
from custom_components.fuelcompare_ie.providers.it_mase import ItMaseProvider
from custom_components.fuelcompare_ie.providers.kr_opinet import KrOpinetProvider
from custom_components.fuelcompare_ie.providers.lt_saurida import LtSauridaProvider
from custom_components.fuelcompare_ie.providers.lu_carbu import LuCarbuProvider
from custom_components.fuelcompare_ie.providers.lu_petrol import LuPetrolProvider
from custom_components.fuelcompare_ie.providers.md_fuel import MdFuelProvider
from custom_components.fuelcompare_ie.providers.me_fuel import MeFuelProvider
from custom_components.fuelcompare_ie.providers.mt_fuel import MtFuelProvider
from custom_components.fuelcompare_ie.providers.mx_cre import MxCreProvider
from custom_components.fuelcompare_ie.providers.my_datagovmy import MyDatagovmyProvider
from custom_components.fuelcompare_ie.providers.nl_anwb import NlAnwbProvider
from custom_components.fuelcompare_ie.providers.nl_pompwijzer import (
    NlPompwijzerProvider,
)
from custom_components.fuelcompare_ie.providers.no_drivstoff import (
    NoDrivstoffProvider,
)
from custom_components.fuelcompare_ie.providers.pl_benzyna import PlBenzynaProvider
from custom_components.fuelcompare_ie.providers.pt_dgeg import PtDgegProvider
from custom_components.fuelcompare_ie.providers.ro_monitorulpreturilor import (
    RoMonitorulPreturilorProvider,
)
from custom_components.fuelcompare_ie.providers.se_bensinpriser import (
    SEBensinpriserProvider,
)
from custom_components.fuelcompare_ie.providers.si_goriva import SiGorivaProvider

pytestmark = [pytest.mark.smoke, pytest.mark.asyncio]


# ── BA: cijenegoriva.ba — Sarajevo ──────────────────────────────────────────
@pytest.mark.skipif(
    BaFuelProvider.DISABLED, reason="provider disabled pending upstream fix"
)
async def test_ba_fuel_sarajevo(session) -> None:
    prov = BaFuelProvider("")
    stations = await prov.async_list_stations(
        session, lat=43.8563, lng=18.4131, radius_km=25.0
    )
    assert stations, "BA: no stations near Sarajevo"


# ── DE: Tankerkoenig — Berlin (skipped without API key) ─────────────────────
async def test_de_tankerkoenig_berlin(session) -> None:
    api_key = os.environ.get("TANKERKOENIG_API_KEY")
    if not api_key:
        pytest.skip("Set TANKERKOENIG_API_KEY to smoke-test this provider.")
    prov = DeTankerkoenigProvider(
        "", api_key=api_key, latitude=52.52, longitude=13.405, radius_km=5.0
    )
    stations = await prov.async_list_stations(
        session, lat=52.52, lng=13.405, radius_km=5.0
    )
    assert stations, "DE Tankerkoenig: no Berlin stations"


# ── ES: MINETUR — Madrid ────────────────────────────────────────────────────
@pytest.mark.skipif(
    EsMineturProvider.DISABLED, reason="provider disabled pending upstream fix"
)
async def test_es_minetur_madrid(session) -> None:
    prov = EsMineturProvider("", latitude=40.4168, longitude=-3.7038, radius_km=5.0)
    stations = await prov.async_list_stations(
        session, lat=40.4168, lng=-3.7038, radius_km=5.0
    )
    assert stations, "ES MINETUR: no Madrid stations"


# ── FI: Statistics Finland — National average has no spatial filter ─────────
@pytest.mark.skipif(
    FiTankilleProvider.DISABLED, reason="provider disabled pending upstream fix"
)
async def test_fi_tankille_national(session) -> None:
    prov = FiTankilleProvider("FI", latitude=60.1699, longitude=24.9384)
    data = await prov.async_fetch(session, "FI")
    # Pre-fix the query used the renamed 'Tiedot' dimension → HTTP 400, and
    # requested D (fuel oil in EUR/MWh) as kerosene. Assert every fuel is a
    # plausible EUR/l price and the table stamp is recent.
    for key in ("e10", "diesel", "kerosene", "premium_diesel"):
        price = data.get(key)
        assert price is not None and 0.8 < price < 4.0, f"FI {key}={price}: {data}"
    stamp = datetime.fromisoformat(str(data.get("lastupdated")).replace("Z", "+00:00"))
    assert datetime.now(UTC) - stamp < timedelta(days=200), data


async def _skip_if_carbu_blocked(session) -> None:
    """Skip (reason shown with -rs) when a carbu.com listing URL, fetched with
    the provider's headers, returns 403. Since Dec 2026 carbu.com serves a
    site-wide Cloudflare challenge or "Automated access is not permitted"
    licence notice to hosting/CI networks, so one probe covers BE and LU.
    Any other empty result still fails."""
    from custom_components.fuelcompare_ie.providers import be_carbu

    async with session.get(
        be_carbu._STATION_LISTING_URL, headers=be_carbu._HEADERS
    ) as resp:
        if resp.status == 403:
            pytest.skip("carbu.com refuses automated access from this network (403)")


# ── LU: carbu.com Luxembourg — Luxembourg City ──────────────────────────────
async def test_lu_carbu_luxembourg_city(session) -> None:
    # Pre-fix the JSON endpoint parsed to 0 stations; the HTML listing path
    # must yield Lux City stations and a priced fetch for a picked station.
    prov = LuCarbuProvider("", latitude=49.6116, longitude=6.1319, radius_km=10.0)
    stations = await prov.async_list_stations(
        session, lat=49.6116, lng=6.1319, radius_km=10.0
    )
    if len(stations) < 5:
        await _skip_if_carbu_blocked(session)
    assert len(stations) >= 5, f"LU carbu: too few Lux City stations ({stations})"
    for sid, _ in stations[:3]:
        data = await prov.async_fetch(session, sid)
        assert 49.4 < data["latitude"] < 50.2, data
        assert 5.7 < data["longitude"] < 6.6, data
        if any(0.3 < (data.get(k) or 0) < 5 for k in ("diesel", "unleaded", "lpg")):
            break
    else:
        pytest.fail("LU carbu: no priced station among the first three")


# ── LU: petrol.lu official max prices — national ────────────────────────────
async def test_lu_petrol_national(session) -> None:
    # petrol.lu is a WordPress site prone to 5xx outages. Skip (don't fail) when
    # the site itself is unreachable/erroring; still fail on a parse regression
    # once the page is served. The fixture-based unit test is the green gate.
    from custom_components.fuelcompare_ie.providers.base import ProviderError

    prov = LuPetrolProvider("LU")
    try:
        data = await prov.async_fetch(session, "LU")
    except ProviderError as err:
        msg = str(err).lower()
        if "http 5" in msg or "could not reach" in msg or "timed out" in msg:
            pytest.skip(f"petrol.lu unreachable (upstream outage): {err}")
        raise  # parse/no-table errors are real regressions — fail loudly
    assert any(
        data.get(k) is not None
        for k in ("unleaded", "premium_unleaded", "diesel", "kerosene")
    ), f"LU petrol.lu: no fuel prices in national maximum ({data})"


# ── ME: Min. of Energy — Podgorica ──────────────────────────────────────────
async def test_me_fuel_podgorica(session) -> None:
    # data.gov.me (Montenegro CKAN) is a global_list provider: one national
    # record, all prices from a single fetch. It can be slow/unreachable from
    # some networks (15s+ timeouts observed) — skip on an upstream outage, fail
    # on a real parse/price regression.
    from custom_components.fuelcompare_ie.providers.base import ProviderError

    prov = MeFuelProvider("")
    stations = await prov.async_list_stations(
        session, lat=42.4304, lng=19.2594, radius_km=15.0
    )
    assert stations, "ME: no Podgorica stations"
    sid = stations[0][0]
    try:
        data = await prov.async_fetch(session, sid)
    except ProviderError as err:
        msg = str(err).lower()
        if "request failed" in msg or "timed out" in msg or "timeout" in msg:
            pytest.skip(f"data.gov.me unreachable (upstream outage): {err}")
        raise
    assert any(data.get(k) is not None for k in _PRICE_KEYS), (
        f"ME: national record has no prices ({data})"
    )


# ── NL: PompWijzer — Amsterdam (per-station, keyless) ───────────────────────
async def test_nl_pompwijzer_amsterdam(session) -> None:
    # api.pompwijzer.nl can be briefly unavailable; skip on upstream outage,
    # fail on a real parse regression (empty near a major city = broken).
    from custom_components.fuelcompare_ie.providers.base import ProviderError

    prov = NlPompwijzerProvider(latitude=52.3676, longitude=4.9041, radius_km=5.0)
    try:
        stations = await prov.async_list_stations(
            session, lat=52.3676, lng=4.9041, radius_km=5.0
        )
    except ProviderError as err:
        msg = str(err).lower()
        if "http 5" in msg or "request failed" in msg or "timed out" in msg:
            pytest.skip(f"PompWijzer unreachable (upstream outage): {err}")
        raise
    assert stations, "NL PompWijzer: no Amsterdam stations"
    data = await prov.async_fetch(session, stations[0][0])
    assert any(
        data.get(k) is not None for k in ("unleaded", "premium_unleaded", "diesel")
    ), f"NL PompWijzer: no fuel prices for {stations[0][0]} ({data})"


# ── NO: Drivstoffpriser — Oslo (requires API key) ──────────────────────────
async def test_no_drivstoff_oslo(session) -> None:
    api_key = os.environ.get("DRIVSTOFF_API_KEY")
    if not api_key:
        pytest.skip("Set DRIVSTOFF_API_KEY to smoke-test this provider.")
    prov = NoDrivstoffProvider(
        "", api_key=api_key, latitude=59.9139, longitude=10.7522, radius_km=5.0
    )
    stations = await prov.async_list_stations(
        session, lat=59.9139, lng=10.7522, radius_km=5.0
    )
    assert stations, "NO Drivstoffpriser: no Oslo stations"


# ── AU QLD — Brisbane (requires API key from AU FOI portal) ─────────────────
async def test_au_qld_brisbane(session) -> None:
    api_key = os.environ.get("AU_QLD_API_KEY")
    if not api_key:
        pytest.skip("Set AU_QLD_API_KEY to smoke-test this provider.")
    prov = AuQldProvider(
        "", api_key=api_key, latitude=-27.4698, longitude=153.0251, radius_km=10.0
    )
    stations = await prov.async_list_stations(
        session, lat=-27.4698, lng=153.0251, radius_km=10.0
    )
    assert stations, "AU QLD: no Brisbane stations"


# ── AU VIC Servo Saver — Melbourne (requires API key) ──────────────────────
async def test_au_vic_melbourne(session) -> None:
    api_key = os.environ.get("AU_VIC_API_KEY")
    if not api_key:
        pytest.skip("Set AU_VIC_API_KEY to smoke-test this provider.")
    prov = AuVicProvider(
        "", api_key=api_key, latitude=-37.8136, longitude=144.9631, radius_km=10.0
    )
    stations = await prov.async_list_stations(
        session, lat=-37.8136, lng=144.9631, radius_km=10.0
    )
    assert stations, "AU VIC: no Melbourne stations"
    data = await _first_priced(
        prov, session, stations, "AU VIC: no priced station among first 5"
    )
    # Catches unit bugs: the API reports cents/litre (185.9) → must become A$/L.
    for key in _PRICE_KEYS:
        if data.get(key) is not None:
            assert 0.5 < data[key] < 5, f"AU VIC: {key}={data[key]} not in A$/L"
    assert data.get("brand"), "AU VIC: brandId not resolved via reference-data/brands"


# ── AU SA SAFPIS — Adelaide (requires subscriber token) ─────────────────────
async def test_au_sa_adelaide(session) -> None:
    api_key = os.environ.get("AU_SA_API_KEY")
    if not api_key:
        pytest.skip("Set AU_SA_API_KEY to smoke-test this provider.")
    prov = AuSaProvider(
        "", api_key=api_key, latitude=-34.9285, longitude=138.6007, radius_km=10.0
    )
    stations = await prov.async_list_stations(
        session, lat=-34.9285, lng=138.6007, radius_km=10.0
    )
    assert stations, "AU SA SAFPIS: no Adelaide stations"


# ── KR: Opinet — national average (requires a free Opinet key) ──────────────
async def test_kr_opinet_national(session) -> None:
    api_key = os.environ.get("KR_OPINET_API_KEY")
    if not api_key:
        pytest.skip("Set KR_OPINET_API_KEY to smoke-test this provider.")
    prov = KrOpinetProvider(api_key=api_key)
    data = await prov.async_fetch(session, "KR")
    assert any(data.get(k) for k in ("unleaded", "diesel", "kerosene", "lpg")), (
        "KR Opinet: no national prices returned"
    )


# ── CZ: mBenzin.cz — Prague (requires a free access key) ────────────────────
async def test_cz_mbenzin_prague(session) -> None:
    api_key = os.environ.get("CZ_MBENZIN_API_KEY")
    if not api_key:
        pytest.skip("Set CZ_MBENZIN_API_KEY to smoke-test this provider.")
    prov = CzMbenzinProvider(
        "", api_key=api_key, latitude=50.0875, longitude=14.4213, radius_km=10.0
    )
    stations = await prov.async_list_stations(
        session, lat=50.0875, lng=14.4213, radius_km=10.0
    )
    assert stations, "CZ mBenzin: no Prague stations"


# ── CL: CNE — Santiago (requires a free api.cne.cl account) ─────────────────
async def test_cl_cne_santiago(session) -> None:
    email = os.environ.get("CL_CNE_EMAIL")
    password = os.environ.get("CL_CNE_PASSWORD")
    if not email or not password:
        pytest.skip("Set CL_CNE_EMAIL and CL_CNE_PASSWORD to smoke-test this provider.")
    prov = ClCneProvider("", api_key=f"{email}:{password}")
    await prov.async_validate_login(session)
    stations = await prov.async_list_stations(
        session, lat=-33.4489, lng=-70.6693, radius_km=5.0
    )
    assert stations, "CL CNE: no Santiago stations"
    data = await prov.async_fetch(session, stations[0][0])
    assert any(data.get(k) for k in ("unleaded", "premium_unleaded", "diesel")), (
        "CL CNE: station has no prices"
    )


# ── location_search multi-station providers (affected by #44 unique_id fix) ─


# ── AT: econtrol.at — Vienna ────────────────────────────────────────────────
async def test_at_econtrol_vienna(session) -> None:
    prov = AtEcontrolProvider("", latitude=48.2082, longitude=16.3738, radius_km=5.0)
    stations = await prov.async_list_stations(
        session, lat=48.2082, lng=16.3738, radius_km=5.0
    )
    assert stations, "AT econtrol: no Vienna stations"
    await _first_priced(
        prov,
        session,
        stations,
        "AT econtrol: no priced station among first 5 Vienna results",
    )


async def test_at_econtrol_vienna_radius_filter(session) -> None:
    """radius_km narrows the Vienna list (PR #46 follow-up: at_econtrol).

    Fetch with a generous radius first, then again with a small radius —
    the small-radius list must be strictly smaller (or equal but no larger).
    """
    prov = AtEcontrolProvider("", latitude=48.2082, longitude=16.3738)
    wide = await prov.async_list_stations(
        session, lat=48.2082, lng=16.3738, radius_km=50.0
    )
    narrow = await prov.async_list_stations(
        session, lat=48.2082, lng=16.3738, radius_km=1.0
    )
    assert narrow, "AT econtrol: no stations within 1 km of Vienna centre"
    assert len(narrow) <= len(wide), (
        f"AT econtrol: 1 km radius not narrower than 50 km "
        f"({len(narrow)} vs {len(wide)})"
    )


# ── AU WA: FuelWatch — Perth Metro (Region 25) ──────────────────────────────
async def test_au_fuelwatch_perth(session) -> None:
    prov = AuFuelwatchProvider("", county="25")
    stations = await prov.async_list_stations(session, county="25")
    assert stations, "AU FuelWatch: no Perth Metro stations"
    await _first_priced(
        prov,
        session,
        stations,
        "AU FuelWatch: no priced station among first 5 Perth Metro results",
    )
    await _assert_hours(
        prov,
        session,
        stations,
        "AU FuelWatch: no Perth station with resolvable opening hours",
    )


async def test_au_fuelwatch_perth_two_stations_distinct(session) -> None:
    """Verify at least two distinct station IDs exist in Perth Metro.

    This directly validates the multi-station config scenario from issue #44.
    """
    prov = AuFuelwatchProvider("", county="25")
    stations = await prov.async_list_stations(session, county="25")
    assert len(stations) >= 2, (
        f"AU FuelWatch Perth: expected ≥2 stations, got {len(stations)}"
    )
    ids = {sid for sid, _ in stations}
    assert len(ids) >= 2, "AU FuelWatch Perth: station IDs not unique"


async def test_au_fuelwatch_perth_radius_filter(session) -> None:
    """radius_km narrows the Perth Metro list (issue #44 follow-up).

    Fetch unfiltered list, then again with a small radius around Perth CBD
    (-31.9523, 115.8613) — the filtered list must be strictly smaller.
    """
    prov = AuFuelwatchProvider("", county="25")
    all_stations = await prov.async_list_stations(session, county="25")
    near_cbd = await prov.async_list_stations(
        session,
        county="25",
        lat=-31.9523,
        lng=115.8613,
        radius_km=5.0,
    )
    assert near_cbd, "AU FuelWatch: no stations within 5 km of Perth CBD"
    assert len(near_cbd) < len(all_stations), (
        f"AU FuelWatch: radius_km did not filter "
        f"({len(near_cbd)} vs {len(all_stations)} total)"
    )


# ── AU NSW: FuelCheck — Sydney ──────────────────────────────────────────────
async def test_au_nsw_sydney(session) -> None:
    prov = AuNswProvider("", latitude=-33.8688, longitude=151.2093, radius_km=5.0)
    stations = await prov.async_list_stations(
        session, lat=-33.8688, lng=151.2093, radius_km=5.0
    )
    assert stations, "AU NSW FuelCheck: no Sydney stations"
    await _first_priced(
        prov,
        session,
        stations,
        "AU NSW FuelCheck: no priced station among first 5 Sydney results",
    )


# ── AU TAS: FuelCheck TAS — Hobart ──────────────────────────────────────────
async def test_au_tas_hobart(session) -> None:
    prov = AuTasProvider("", latitude=-42.8821, longitude=147.3272, radius_km=5.0)
    stations = await prov.async_list_stations(
        session, lat=-42.8821, lng=147.3272, radius_km=5.0
    )
    assert stations, "AU TAS FuelCheck: no Hobart stations"
    data = await _first_priced(
        prov,
        session,
        stations,
        "AU TAS FuelCheck: no priced station among first 5 Hobart results",
    )
    osm = data.get("opening_hours")
    assert osm and any(today_hours(osm, d) is not None for d in range(7)), (
        f"AU TAS FuelCheck: opening hours not parsed ({osm!r})"
    )
    # Second poll of the same station is served by a single-fuel request.
    assert data["source_station_id"] in prov._probe_fuel


# ── BE: carbu.com Belgium — Brussels (postal code 1000) ─────────────────────
async def test_be_carbu_brussels(session) -> None:
    prov = BeCarbuProvider(
        "", latitude=50.8503, longitude=4.3517, radius_km=5.0, postal_code="1000"
    )
    stations = await prov.async_list_stations(
        session, lat=50.8503, lng=4.3517, radius_km=5.0, postal_code="1000"
    )
    if not stations:
        await _skip_if_carbu_blocked(session)
    assert stations, "BE carbu: no Brussels stations"
    await _first_priced(
        prov,
        session,
        stations,
        "BE carbu: no priced station among first 5 Brussels results",
    )


# ── BE: in4fuels / SPF Économie — national heating-oil max price ─────────────
async def test_be_mazout_national(session) -> None:
    prov = BeMazoutProvider("BE")
    stations = await prov.async_list_stations(session)
    assert stations, "BE mazout: no national record"
    data = await prov.async_fetch(session, "BE")
    assert data.get("kerosene") is not None, "BE mazout: no heating-oil price"


# ── CA QC: CAA-Québec — Montréal ────────────────────────────────────────────
async def test_ca_qc_montreal(session) -> None:
    prov = CaQcProvider("", latitude=45.5017, longitude=-73.5673, radius_km=5.0)
    stations = await prov.async_list_stations(
        session, lat=45.5017, lng=-73.5673, radius_km=5.0
    )
    assert stations, "CA QC: no Montréal stations"
    await _first_priced(
        prov,
        session,
        stations,
        "CA QC: no priced station among first 5 Montréal results",
    )


# ── CH: TCS — Bern ──────────────────────────────────────────────────────────
async def test_ch_tcs_bern(session) -> None:
    prov = ChTcsProvider("", latitude=46.9481, longitude=7.4474, radius_km=5.0)
    stations = await prov.async_list_stations(
        session, lat=46.9481, lng=7.4474, radius_km=5.0
    )
    assert stations, "CH TCS: no Bern stations"
    await _first_priced(
        prov, session, stations, "CH TCS: no priced station among first 5 Bern results"
    )


# ── FR: prix-carburants.gouv.fr — Paris ─────────────────────────────────────
async def test_fr_carburants_paris(session) -> None:
    prov = FrCarburantsProvider("", latitude=48.8566, longitude=2.3522, radius_km=5.0)
    stations = await prov.async_list_stations(
        session, lat=48.8566, lng=2.3522, radius_km=5.0
    )
    assert stations, "FR carburants: no Paris stations"
    await _first_priced(
        prov,
        session,
        stations,
        "FR carburants: no priced station among first 5 Paris results",
    )


# ── GB: fuelfinder.uk — London ──────────────────────────────────────────────
async def test_gb_fuelfinder_london(session) -> None:
    prov = GbFuelfinderProvider("", latitude=51.5074, longitude=-0.1278, radius_km=5.0)
    stations = await prov.async_list_stations(
        session, lat=51.5074, lng=-0.1278, radius_km=5.0
    )
    assert stations, "GB fuelfinder: no London stations"
    await _first_priced(
        prov,
        session,
        stations,
        "GB fuelfinder: no priced station among first 5 London results",
    )
    await _assert_hours(
        prov,
        session,
        stations,
        "GB fuelfinder: no London station with resolvable opening hours",
    )


# ── GR: fuelgov.gr — Attica prefecture ──────────────────────────────────────
async def test_gr_fuelgov_athens(session) -> None:
    prov = GrFuelgovProvider("GR", prefecture_id=1)  # Attica
    stations = await prov.async_list_stations(session)
    assert stations, "GR fuelgov: no Attica stations"
    await _first_priced(
        prov,
        session,
        stations,
        "GR fuelgov: no priced station among first 5 Attica results",
    )


# ── IS: gasvaktin.is — Reykjavík ────────────────────────────────────────────
async def test_is_fuel_reykjavik(session) -> None:
    prov = IsFuelProvider("", latitude=64.1265, longitude=-21.8174, radius_km=20.0)
    stations = await prov.async_list_stations(
        session, lat=64.1265, lng=-21.8174, radius_km=20.0
    )
    assert stations, "IS gasvaktin: no Reykjavík stations"
    await _first_priced(
        prov,
        session,
        stations,
        "IS gasvaktin: no priced station among first 5 Reykjavík results",
    )


# ── IT: MASE — Rome ─────────────────────────────────────────────────────────
async def test_it_mase_rome(session) -> None:
    prov = ItMaseProvider("", latitude=41.9028, longitude=12.4964, radius_km=5.0)
    stations = await prov.async_list_stations(
        session, lat=41.9028, lng=12.4964, radius_km=5.0
    )
    assert stations, "IT MASE: no Rome stations"
    await _first_priced(
        prov, session, stations, "IT MASE: no priced station among first 5 Rome results"
    )


async def test_it_mase_fetch_with_enrichment(session) -> None:
    """async_fetch returns live prices AND runs the osservaprezzi detail
    enrichment path (phone/website/services) without breaking the fetch.

    Picks a real Rome-area station from the live list, fetches it, and asserts
    at least one fuel price came back. Enrichment fields are best-effort (a
    given station may have none), so we assert the fetch SUCCEEDS and prices
    are present — proving the extra detail call never breaks the price path.
    """
    prov = ItMaseProvider("", latitude=41.9028, longitude=12.4964, radius_km=5.0)
    stations = await prov.async_list_stations(
        session, lat=41.9028, lng=12.4964, radius_km=5.0
    )
    assert stations, "IT MASE: no Rome stations to fetch"
    station_id = stations[0][0]
    data = await prov.async_fetch(session, station_id)
    assert any(
        data.get(k) is not None
        for k in ("unleaded", "diesel", "lpg", "cng", "premium_unleaded")
    ), f"IT MASE: no fuel price for station {station_id}: {data}"
    # Enrichment keys, when present, must be the right types (never crash the
    # fetch). amenities is a dict; phone/website are strings.
    if data.get("amenities") is not None:
        assert isinstance(data["amenities"], dict)
    if data.get("phone") is not None:
        assert isinstance(data["phone"], str)
    if data.get("website") is not None:
        assert isinstance(data["website"], str)


async def test_it_mase_live_premium_products_amenities(session) -> None:
    """Prod-check regressions on a real station (Q8 Padula, 30896): live
    prices, a branded grade in premium_unleaded, per-product prices, amenities
    from the detail API and a UTC timestamp (dtComu is Italian local time)."""
    prov = ItMaseProvider("30896")
    data = await prov.async_fetch(session, "30896")
    assert data.get("unleaded") is not None, f"IT MASE 30896: no unleaded: {data}"
    products = data.get("products") or {}
    assert products, f"IT MASE 30896: no named products: {data}"
    assert all(isinstance(v, float) and v > 0 for v in products.values()), products
    if "HiQ Perform+" in products:
        assert data.get("premium_unleaded") is not None, data
    assert data.get("amenities"), f"IT MASE 30896: amenities missing: {data}"
    assert str(data.get("lastupdated", "")).endswith("+00:00"), data


async def test_it_mase_opening_hours_and_shared_csv_cache(session) -> None:
    """Station 56628 (Shell Roma) publishes Mon-Sat split-shift hours; the
    detail API orariapertura must become an OSM string. A second entry then
    fetches without re-downloading the ~7.5 MB CSVs (shared daily cache)."""
    from custom_components.fuelcompare_ie.providers import it_mase

    it_mase._CSV_CACHE.clear()
    # MIMIT's detail API sometimes answers empty under parallel smoke load.
    for _ in range(3):
        data = await ItMaseProvider("56628").async_fetch(session, "56628")
        if hours := data.get("opening_hours"):
            break
        await asyncio.sleep(2)
    assert hours and hours.startswith("Mo-"), f"IT MASE 56628: hours {hours!r}"
    assert "," in hours, f"IT MASE 56628: split shift lost: {hours!r}"
    stamps = {url: entry[0] for url, entry in it_mase._CSV_CACHE.items()}
    assert set(stamps) == {it_mase._PRICE_URL, it_mase._META_URL}, stamps
    data2 = await ItMaseProvider("30896").async_fetch(session, "30896")
    assert data2.get("name"), data2
    assert {u: e[0] for u, e in it_mase._CSV_CACHE.items()} == stamps


async def test_it_mase_premium_names_still_in_live_feed(session) -> None:
    """The premium mapping is an explicit list of MIMIT product names; flag
    renames (a renamed grade silently drops out of Premium sensors)."""
    from custom_components.fuelcompare_ie.providers.it_mase import (
        _PREMIUM_DIESEL_DESCS,
        _PREMIUM_UNLEADED_DESCS,
        _PRICE_URL,
    )

    async with session.get(_PRICE_URL) as resp:
        assert resp.status == 200
        text = (await resp.read()).decode("latin-1")
    live = {line.split("|")[1] for line in text.splitlines()[2:] if "|" in line}
    mapped = _PREMIUM_UNLEADED_DESCS | _PREMIUM_DIESEL_DESCS
    missing = sorted(mapped - live)
    # Small brands come and go; most of the list must still be live.
    assert len(missing) <= len(mapped) // 5, f"IT MASE premium names gone: {missing}"


def _assert_recent(lastupdated: str | None, *, days: int, label: str) -> None:
    """lastupdated is an ISO timestamp no older than ``days`` (and not far in
    the future) — catches a frozen or date-less source."""
    assert lastupdated, f"{label}: lastupdated missing"
    stamp = datetime.fromisoformat(lastupdated)
    if stamp.tzinfo is None:
        stamp = stamp.replace(tzinfo=UTC)
    age = datetime.now(UTC) - stamp
    assert timedelta(days=-2) < age < timedelta(days=days), (
        f"{label}: lastupdated {lastupdated} is not recent"
    )


# ── LT: saurida.lt — Vilnius ────────────────────────────────────────────────
async def test_lt_saurida_vilnius(session) -> None:
    prov = LtSauridaProvider("")
    stations = await prov.async_list_stations(
        session, lat=54.6872, lng=25.2797, radius_km=5.0
    )
    assert stations, "LT saurida: no Vilnius stations"
    await _first_priced(
        prov,
        session,
        stations,
        "LT saurida: no priced station among first 5 Vilnius results",
    )
    # The marked-diesel (Dž) column must never surface as premium diesel.
    data = await prov.async_fetch(session, stations[0][0])
    assert "premium_diesel" not in data, f"LT saurida: premium_diesel back ({data})"


# ── SE: bensinpriser.se — Stockholm ─────────────────────────────────────────
async def test_se_bensinpriser_stockholm(session) -> None:
    prov = SEBensinpriserProvider(
        "", latitude=59.3293, longitude=18.0686, radius_km=10.0
    )
    stations = await prov.async_list_stations(
        session, lat=59.3293, lng=18.0686, radius_km=10.0
    )
    assert stations, "SE bensinpriser: no Stockholm stations"
    # Prices are crowd-sourced per station detail page (fresh only if reported
    # in the last 3 days); the list is nearest-first, so walk the closest few.
    await _first_priced(
        prov,
        session,
        stations,
        "SE bensinpriser: no priced station among nearest 5 Stockholm",
    )


# ── MX: CRE — Mexico City ────────────────────────────────────────────────────
async def test_mx_cre_mexico_city(session) -> None:
    prov = MxCreProvider("", latitude=19.4326, longitude=-99.1332, radius_km=10.0)
    stations = await prov.async_list_stations(
        session, lat=19.4326, lng=-99.1332, radius_km=10.0
    )
    assert stations, "MX CRE: no Mexico City stations"
    # Fetch the first station and confirm at least one fuel price came through.
    sid = stations[0][0]
    data = await prov.async_fetch(session, sid)
    assert any(
        data.get(k) is not None for k in ("unleaded", "premium_unleaded", "diesel")
    ), "MX CRE: station has no prices"


# ── CL: Copec station feed — Santiago ────────────────────────────────────────
async def test_cl_copec_santiago(session) -> None:
    prov = ClCopecProvider("")
    stations = await prov.async_list_stations(
        session, lat=-33.4489, lng=-70.6693, radius_km=5.0
    )
    assert stations, "CL Copec: no Santiago stations"
    for sid, _ in stations[:10]:
        data = await prov.async_fetch(session, sid)
        if data.get("unleaded") or data.get("diesel"):
            # Whole pesos per litre; reject a cents/thousands mix-up.
            assert 500 < (data.get("unleaded") or data["diesel"]) < 5000
            return
    pytest.fail("CL Copec: no priced station among nearest 10 in Santiago")


# ── AD: Govern d'Andorra — national list ─────────────────────────────────────
async def test_ad_govern_national(session) -> None:
    prov = AdGovernProvider("")
    stations = await prov.async_list_stations(session)
    assert stations, "AD govern: no stations"
    sid = stations[0][0]
    data = await prov.async_fetch(session, sid)
    assert any(
        data.get(k) is not None
        for k in ("unleaded", "premium_unleaded", "diesel", "kerosene")
    ), "AD govern: station has no prices"


# ── SI: goriva.si — Ljubljana ────────────────────────────────────────────────
async def test_si_goriva_ljubljana(session) -> None:
    prov = SiGorivaProvider("", latitude=46.0569, longitude=14.5058, radius_km=5.0)
    stations = await prov.async_list_stations(
        session, lat=46.0569, lng=14.5058, radius_km=5.0
    )
    assert stations, "SI goriva: no Ljubljana stations"
    await _first_priced(
        prov,
        session,
        stations,
        "SI goriva: no priced station among first 5 Ljubljana results",
    )


# ── PT: DGEG — Lisbon ───────────────────────────────────────────────────────
async def test_pt_dgeg_lisbon(session) -> None:
    from custom_components.fuelcompare_ie.providers.base import ProviderError

    prov = PtDgegProvider("", latitude=38.7223, longitude=-9.1393, radius_km=5.0)
    stations = await prov.async_list_stations(
        session, lat=38.7223, lng=-9.1393, radius_km=5.0
    )
    # Unfiltered PesquisarPostos returns only 50 GPL rows nationwide, leaving
    # Lisbon (hundreds of stations) near-empty; the fuel filter + page size
    # must surface the full list.
    assert len(stations) >= 20, f"PT DGEG: only {len(stations)} Lisbon stations"
    for sid, _label in stations[:5]:
        try:
            data = await prov.async_fetch(session, sid)
        except ProviderError:
            continue  # no mapped price at this station: now raises, not empty
        if data.get("diesel") or data.get("unleaded"):
            break
    else:
        pytest.fail("PT DGEG: no priced station among first 5 Lisbon results")
    assert 0.5 < (data["diesel"] or data["unleaded"]) < 5.0, data
    # Known station (Calços-Martingança, Leiria).
    known = await prov.async_fetch(session, "79063")
    assert known["diesel"] is not None, f"PT DGEG: 79063 has no diesel ({known})"


# ── national / global_list providers (single national record per country) ──────
#
# These have STATION_LOOKUP_MODE='global_list': no per-station spatial search.
# The smoke fetches the fixed national station_id directly and asserts at least
# one fuel price came through. The _PRICE_KEYS set is a superset — a provider
# need only populate one of them.
_PRICE_KEYS = ("unleaded", "premium_unleaded", "diesel", "lpg", "kerosene", "cng")


async def _first_priced(prov, session, stations, msg: str) -> dict:
    """Return the data of the first priced station among the first 5, else fail."""
    for sid, _label in stations[:5]:
        data = await prov.async_fetch(session, sid)
        if any(data.get(k) is not None for k in _PRICE_KEYS):
            return data
    pytest.fail(msg)


async def _assert_hours(prov, session, stations, msg: str) -> None:
    """Lock in Working Hours / Is Open: some station has OSM hours that
    today_hours() resolves (window, "closed" or "00:00-24:00")."""
    for sid, _label in stations[:10]:
        osm = (await prov.async_fetch(session, sid)).get("opening_hours")
        if osm and any(today_hours(osm, d) is not None for d in range(7)):
            return
    pytest.fail(msg)


# ── AL: cargopedia/tolls.eu — national average ──────────────────────────────
async def test_al_fuel_national(session) -> None:
    prov = AlFuelProvider()
    data = await prov.async_fetch(session, "AL")
    assert any(data.get(k) is not None for k in _PRICE_KEYS), (
        f"AL fuel: no national prices ({data})"
    )


# ── CZ: CCS government-capped maximum — national ────────────────────────────
async def test_cz_ccs_national(session) -> None:
    prov = CzCcsProvider()
    data = await prov.async_fetch(session, "CZ")
    assert any(data.get(k) is not None for k in _PRICE_KEYS), (
        f"CZ CCS: no national prices ({data})"
    )
    # Ministry page, not the frozen mirror: caps are plausible Kč/l values and
    # the validity period started recently (a frozen source fails here).
    for key in ("unleaded", "diesel"):
        assert 20 < data[key] < 80, f"CZ CCS: implausible {key} cap {data[key]}"
    _assert_recent(data["lastupdated"], days=14, label="CZ CCS")


# ── MD: national average ────────────────────────────────────────────────────
async def test_md_fuel_national(session) -> None:
    prov = MdFuelProvider()
    data = await prov.async_fetch(session, "MD")
    assert any(data.get(k) is not None for k in _PRICE_KEYS), (
        f"MD fuel: no national prices ({data})"
    )
    _assert_recent(data["lastupdated"], days=14, label="MD fuel")


# ── MT: government-set national prices ──────────────────────────────────────
async def test_mt_fuel_national(session) -> None:
    import threading
    from unittest.mock import patch

    from custom_components.fuelcompare_ie.providers import mt_fuel

    # The real bulletin's lazy read_only row parse must run off the loop thread.
    row_threads: set[int] = set()
    real_parse = mt_fuel._parse_price_cell

    def _parse(value):
        row_threads.add(threading.get_ident())
        return real_parse(value)

    prov = MtFuelProvider()
    with patch.object(mt_fuel, "_parse_price_cell", _parse):
        data = await prov.async_fetch(session, "MT")
    assert any(data.get(k) is not None for k in _PRICE_KEYS), (
        f"MT fuel: no national prices ({data})"
    )
    # Weekly EC bulletin: allow for a skipped week or a holiday break.
    _assert_recent(data["lastupdated"], days=21, label="MT fuel")
    assert row_threads and threading.get_ident() not in row_threads, (
        "MT fuel: XLSX row parse ran on the event loop thread"
    )


# ── MY: data.gov.my MOF weekly level prices, Peninsular + East ──────────────
@pytest.mark.parametrize("station_id", ["MY", "MY-EAST"])
async def test_my_datagovmy_national(session, station_id) -> None:
    from datetime import UTC, datetime, timedelta

    data = await MyDatagovmyProvider().async_fetch(session, station_id)
    for key in ("unleaded", "premium_unleaded", "diesel"):
        assert 1 < (data[key] or 0) < 10, f"MY {station_id}: bad {key} ({data})"
    # Weekly Thursday publication: the newest level row is < 14 days old.
    age = datetime.now(UTC) - datetime.fromisoformat(data["lastupdated"])
    assert timedelta(0) <= age < timedelta(days=14), f"MY stale ({data})"


# ── PL: benzyna.pl national average ─────────────────────────────────────────
async def test_pl_benzyna_national(session) -> None:
    prov = PlBenzynaProvider()
    data = await prov.async_fetch(session, "PL")
    assert any(data.get(k) is not None for k in _PRICE_KEYS), (
        f"PL benzyna: no national prices ({data})"
    )


# ── EU: EC Weekly Oil Bulletin — EU-27 average (XLSX download) ──────────────
async def test_eu_oil_bulletin_eu27(session) -> None:
    # The EC bulletin is a weekly XLSX download; the host occasionally 5xxs or
    # times out. Skip (don't fail) on an upstream outage; the fixture-based unit
    # test is the green gate for parse regressions.
    from custom_components.fuelcompare_ie.providers.base import ProviderError

    prov = EuOilBulletinProvider()
    try:
        # The EC bulletin's EU-wide aggregate row is keyed "EURO" (not "EU27").
        data = await prov.async_fetch(session, "EURO")
    except ProviderError as err:
        msg = str(err).lower()
        if "http 5" in msg or "could not reach" in msg or "timed out" in msg:
            pytest.skip(f"EC Oil Bulletin unreachable (upstream outage): {err}")
        raise
    assert any(data.get(k) is not None for k in _PRICE_KEYS), (
        f"EU Oil Bulletin: no EU-27 prices ({data})"
    )


# ── NL: ANWB (EC Oil Bulletin NL row) — national average (XLSX download) ────
async def test_nl_anwb_national(session) -> None:
    # Shares the EC bulletin XLSX source with eu_oil_bulletin; same outage guard.
    from custom_components.fuelcompare_ie.providers.base import ProviderError

    prov = NlAnwbProvider()
    try:
        data = await prov.async_fetch(session, "NL")
    except ProviderError as err:
        msg = str(err).lower()
        if "http 5" in msg or "could not reach" in msg or "timed out" in msg:
            pytest.skip(f"EC Oil Bulletin unreachable (upstream outage): {err}")
        raise
    assert any(data.get(k) is not None for k in _PRICE_KEYS), (
        f"NL ANWB: no national prices ({data})"
    )


# ── county_search providers ─────────────────────────────────────────────────


# ── HR: MINGOR — national dump (county='croatia' = all stations) ────────────
async def test_hr_mzoe_national(session) -> None:
    prov = HRMzoeProvider("", county="croatia")
    stations = await prov.async_list_stations(session, county="croatia")
    assert stations, "HR MINGOR: no stations in national dump"
    sid = stations[0][0]
    data = await prov.async_fetch(session, sid)
    assert any(data.get(k) is not None for k in _PRICE_KEYS), (
        f"HR MINGOR: no prices for station {sid} ({data})"
    )
    # A county list is an exact-match subset of the national dump, not
    # (nearly) all of it as a substring match could produce.
    zagreb = await prov.async_list_stations(session, county="grad_zagreb")
    assert zagreb, "HR MINGOR: no Grad Zagreb stations"
    assert len(zagreb) < len(stations) / 2, (
        f"HR MINGOR: county filter too broad ({len(zagreb)}/{len(stations)})"
    )


# ── IE: FuelFinder — Dublin (county-scoped) ─────────────────────────────────
async def test_ie_fuelfinder_dublin(session) -> None:
    prov = IEFuelFinderProvider("", county="dublin")
    stations = await prov.async_list_stations(session, county="dublin")
    assert stations, "IE FuelFinder: no Dublin stations"
    # The first station in the list may legitimately carry no price yet, so
    # walk the first few until one returns a fuel price (proves the fetch +
    # price path works end-to-end). Only fail if none of them do.
    await _first_priced(
        prov,
        session,
        stations,
        "IE FuelFinder: no priced station among first 5 Dublin results",
    )
    await _assert_hours(
        prov,
        session,
        stations,
        "IE FuelFinder: no Dublin station with resolvable opening hours",
    )


# ── RO: Monitorul Prețurilor — Bucharest (locality-scoped) ──────────────────
async def test_ro_monitorulpreturilor_bucharest(session) -> None:
    # The server sends the wrong Sectigo intermediate; the provider pins the
    # missing one (_SSL_CONTEXT). A TLS failure here is a real regression.
    prov = RoMonitorulPreturilorProvider("", county="Bucuresti")
    stations = await prov.async_list_stations(session, county="Bucuresti")
    assert stations, "RO Monitorul Prețurilor: no Bucharest stations"
    await _first_priced(
        prov,
        session,
        stations,
        "RO Monitorul Prețurilor: no priced station among first 5 results",
    )
