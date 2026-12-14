"""Provider registry for Fuel Compare integration."""

from __future__ import annotations

from .ad_govern import AdGovernProvider
from .al_fuel import AlFuelProvider
from .at_econtrol import AtEcontrolProvider
from .au_fuelwatch import AuFuelwatchProvider
from .au_nsw import AuNswProvider
from .au_qld import AuQldProvider
from .au_sa import AuSaProvider
from .au_tas import AuTasProvider
from .au_vic import AuVicProvider
from .ba_fuel import BaFuelProvider
from .base import ALL_SENSOR_KEYS, BaseProvider, ProviderError, StationData
from .be_carbu import BeCarbuProvider
from .be_mazout import BeMazoutProvider
from .ca_qc import CaQcProvider
from .ch_tcs import ChTcsProvider
from .cl_cne import ClCneProvider
from .cl_copec import ClCopecProvider
from .cz_ccs import CzCcsProvider
from .cz_mbenzin import CzMbenzinProvider
from .de_tankerkoenig import DeTankerkoenigProvider
from .dk_fuelfinder import DkFuelFinderProvider
from .es_minetur import EsMineturProvider
from .eu_oil_bulletin import EuOilBulletinProvider
from .fi_tankille import FiTankilleProvider
from .fr_carburants import FrCarburantsProvider
from .gb_fuelfinder import GbFuelfinderProvider
from .gr_fuelgov import GrFuelgovProvider
from .hr_mzoe import HRMzoeProvider
from .ie_fuelfinder import IEFuelFinderProvider
from .ie_pumps import IePumpsProvider
from .is_fuel import IsFuelProvider
from .it_mase import ItMaseProvider
from .kr_opinet import KrOpinetProvider
from .lt_saurida import LtSauridaProvider
from .lu_carbu import LuCarbuProvider
from .lu_petrol import LuPetrolProvider
from .md_fuel import MdFuelProvider
from .me_fuel import MeFuelProvider
from .mt_fuel import MtFuelProvider
from .mx_cre import MxCreProvider
from .my_datagovmy import MyDatagovmyProvider
from .nl_anwb import NlAnwbProvider
from .nl_pompwijzer import NlPompwijzerProvider
from .no_drivstoff import NoDrivstoffProvider
from .pl_benzyna import PlBenzynaProvider
from .pt_dgeg import PtDgegProvider
from .ro_monitorulpreturilor import RoMonitorulPreturilorProvider
from .se_bensinpriser import SEBensinpriserProvider
from .si_goriva import SiGorivaProvider

PROVIDER_REGISTRY: dict[str, type[BaseProvider]] = {
    # ── Ireland ───────────────────────────────────────────────────────────────
    IEFuelFinderProvider.PROVIDER_KEY: IEFuelFinderProvider,
    IePumpsProvider.PROVIDER_KEY: IePumpsProvider,
    # ── Europe ────────────────────────────────────────────────────────────────
    AdGovernProvider.PROVIDER_KEY: AdGovernProvider,
    AlFuelProvider.PROVIDER_KEY: AlFuelProvider,
    AtEcontrolProvider.PROVIDER_KEY: AtEcontrolProvider,
    BaFuelProvider.PROVIDER_KEY: BaFuelProvider,
    BeCarbuProvider.PROVIDER_KEY: BeCarbuProvider,
    BeMazoutProvider.PROVIDER_KEY: BeMazoutProvider,
    HRMzoeProvider.PROVIDER_KEY: HRMzoeProvider,
    CzCcsProvider.PROVIDER_KEY: CzCcsProvider,
    CzMbenzinProvider.PROVIDER_KEY: CzMbenzinProvider,
    DkFuelFinderProvider.PROVIDER_KEY: DkFuelFinderProvider,
    FiTankilleProvider.PROVIDER_KEY: FiTankilleProvider,
    FrCarburantsProvider.PROVIDER_KEY: FrCarburantsProvider,
    DeTankerkoenigProvider.PROVIDER_KEY: DeTankerkoenigProvider,
    GrFuelgovProvider.PROVIDER_KEY: GrFuelgovProvider,
    IsFuelProvider.PROVIDER_KEY: IsFuelProvider,
    ItMaseProvider.PROVIDER_KEY: ItMaseProvider,
    LtSauridaProvider.PROVIDER_KEY: LtSauridaProvider,
    LuCarbuProvider.PROVIDER_KEY: LuCarbuProvider,
    LuPetrolProvider.PROVIDER_KEY: LuPetrolProvider,
    MtFuelProvider.PROVIDER_KEY: MtFuelProvider,
    MdFuelProvider.PROVIDER_KEY: MdFuelProvider,
    MeFuelProvider.PROVIDER_KEY: MeFuelProvider,
    MxCreProvider.PROVIDER_KEY: MxCreProvider,
    NlAnwbProvider.PROVIDER_KEY: NlAnwbProvider,
    NlPompwijzerProvider.PROVIDER_KEY: NlPompwijzerProvider,
    NoDrivstoffProvider.PROVIDER_KEY: NoDrivstoffProvider,
    PlBenzynaProvider.PROVIDER_KEY: PlBenzynaProvider,
    PtDgegProvider.PROVIDER_KEY: PtDgegProvider,
    RoMonitorulPreturilorProvider.PROVIDER_KEY: RoMonitorulPreturilorProvider,
    SiGorivaProvider.PROVIDER_KEY: SiGorivaProvider,
    EsMineturProvider.PROVIDER_KEY: EsMineturProvider,
    SEBensinpriserProvider.PROVIDER_KEY: SEBensinpriserProvider,
    ChTcsProvider.PROVIDER_KEY: ChTcsProvider,
    GbFuelfinderProvider.PROVIDER_KEY: GbFuelfinderProvider,
    # ── Oceania ───────────────────────────────────────────────────────────────
    AuFuelwatchProvider.PROVIDER_KEY: AuFuelwatchProvider,
    AuNswProvider.PROVIDER_KEY: AuNswProvider,
    AuQldProvider.PROVIDER_KEY: AuQldProvider,
    AuSaProvider.PROVIDER_KEY: AuSaProvider,
    AuTasProvider.PROVIDER_KEY: AuTasProvider,
    AuVicProvider.PROVIDER_KEY: AuVicProvider,
    # ── Americas ──────────────────────────────────────────────────────────────
    CaQcProvider.PROVIDER_KEY: CaQcProvider,
    ClCneProvider.PROVIDER_KEY: ClCneProvider,
    ClCopecProvider.PROVIDER_KEY: ClCopecProvider,
    # ── Asia ──────────────────────────────────────────────────────────────────
    KrOpinetProvider.PROVIDER_KEY: KrOpinetProvider,
    MyDatagovmyProvider.PROVIDER_KEY: MyDatagovmyProvider,
    # ── Cross-country / aggregated ────────────────────────────────────────────
    EuOilBulletinProvider.PROVIDER_KEY: EuOilBulletinProvider,
}

# Duplicate PROVIDER_KEY detection — if two providers share the same key, the
# second entry silently overwrites the first in the dict literal above, making
# the registry smaller than the number of registered providers.  Assert early
# so the error surfaces at import time rather than as a hard-to-diagnose bug.
_all_provider_keys = [
    IEFuelFinderProvider.PROVIDER_KEY,
    IePumpsProvider.PROVIDER_KEY,
    AdGovernProvider.PROVIDER_KEY,
    AlFuelProvider.PROVIDER_KEY,
    AtEcontrolProvider.PROVIDER_KEY,
    BaFuelProvider.PROVIDER_KEY,
    BeCarbuProvider.PROVIDER_KEY,
    BeMazoutProvider.PROVIDER_KEY,
    HRMzoeProvider.PROVIDER_KEY,
    CzCcsProvider.PROVIDER_KEY,
    CzMbenzinProvider.PROVIDER_KEY,
    DkFuelFinderProvider.PROVIDER_KEY,
    FiTankilleProvider.PROVIDER_KEY,
    FrCarburantsProvider.PROVIDER_KEY,
    DeTankerkoenigProvider.PROVIDER_KEY,
    GrFuelgovProvider.PROVIDER_KEY,
    IsFuelProvider.PROVIDER_KEY,
    ItMaseProvider.PROVIDER_KEY,
    LtSauridaProvider.PROVIDER_KEY,
    LuCarbuProvider.PROVIDER_KEY,
    LuPetrolProvider.PROVIDER_KEY,
    MtFuelProvider.PROVIDER_KEY,
    MdFuelProvider.PROVIDER_KEY,
    MeFuelProvider.PROVIDER_KEY,
    MxCreProvider.PROVIDER_KEY,
    NlAnwbProvider.PROVIDER_KEY,
    NlPompwijzerProvider.PROVIDER_KEY,
    NoDrivstoffProvider.PROVIDER_KEY,
    PlBenzynaProvider.PROVIDER_KEY,
    PtDgegProvider.PROVIDER_KEY,
    RoMonitorulPreturilorProvider.PROVIDER_KEY,
    SiGorivaProvider.PROVIDER_KEY,
    EsMineturProvider.PROVIDER_KEY,
    SEBensinpriserProvider.PROVIDER_KEY,
    ChTcsProvider.PROVIDER_KEY,
    GbFuelfinderProvider.PROVIDER_KEY,
    AuFuelwatchProvider.PROVIDER_KEY,
    AuNswProvider.PROVIDER_KEY,
    AuQldProvider.PROVIDER_KEY,
    AuSaProvider.PROVIDER_KEY,
    AuTasProvider.PROVIDER_KEY,
    AuVicProvider.PROVIDER_KEY,
    CaQcProvider.PROVIDER_KEY,
    ClCneProvider.PROVIDER_KEY,
    ClCopecProvider.PROVIDER_KEY,
    EuOilBulletinProvider.PROVIDER_KEY,
    KrOpinetProvider.PROVIDER_KEY,
    MyDatagovmyProvider.PROVIDER_KEY,
]
assert len(_all_provider_keys) == len(set(_all_provider_keys)), (
    f"Duplicate PROVIDER_KEY detected: "
    f"{[k for k in _all_provider_keys if _all_provider_keys.count(k) > 1]}"
)
assert len(PROVIDER_REGISTRY) == len(_all_provider_keys), (
    "PROVIDER_REGISTRY size mismatch — duplicate PROVIDER_KEY silently overwrote an entry"
)
del _all_provider_keys


def get_provider_class(key: str) -> type[BaseProvider] | None:
    """Look up a provider class by key. Returns None if not found."""
    return PROVIDER_REGISTRY.get(key)


def get_provider_or_default(key: str, default_key: str) -> type[BaseProvider]:
    """Look up provider by key, fall back to default_key."""
    cls = PROVIDER_REGISTRY.get(key) or PROVIDER_REGISTRY.get(default_key)
    if cls is None:
        raise RuntimeError(
            f"No provider found for key '{key}' and default '{default_key}'"
        )
    return cls


__all__ = [
    "ALL_SENSOR_KEYS",
    "PROVIDER_REGISTRY",
    "BaseProvider",
    "ProviderError",
    "StationData",
    "get_provider_class",
    "get_provider_or_default",
]
