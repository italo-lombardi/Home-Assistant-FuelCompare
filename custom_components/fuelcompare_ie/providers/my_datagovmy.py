"""MyDatagovmyProvider — Malaysian national weekly fuel prices (data.gov.my / MOF).

Source: Ministry of Finance Malaysia (MOF), published on the official open-data
portal data.gov.my as the ``fuelprice`` catalogue.  Licence: Creative Commons
Attribution 4.0 International (CC BY 4.0), as stated on
https://data.gov.my/data-catalogue/fuelprice and the developer.data.gov.my
footer.  Attribution: "Data: Ministry of Finance Malaysia via data.gov.my".

Endpoint (JSON, keyless; the trailing slash matters, the bare path 301s):
  https://api.data.gov.my/data-catalogue/?id=fuelprice&filter=level@series_type&sort=-date&limit=1&meta=true

Every effective date has two rows: ``series_type=level`` (the price) and
``series_type=change_weekly`` (the delta).  The filter keeps only ``level``.
Prices are set weekly and take effect on Thursday (the row ``date``).

Coverage
--------
- Country:        MY (Malaysia)
- Station level:  No, two national pseudo-stations:
    ``MY``       Peninsular Malaysia: ron95, ron97, diesel
    ``MY-EAST``  East Malaysia (Sabah, Sarawak, Labuan): ron95, ron97,
                 diesel_eastmsia
- Fuel mapping:   ron95 → ``unleaded``, ron97 → ``premium_unleaded``,
                  diesel / diesel_eastmsia → ``diesel``
- Currency:       RM (Malaysian ringgit) per litre
- Subsidy tiers (ron95_budi95, ron95_skps, diesel_budi, diesel_skds) apply only
  to eligible people and are deliberately ignored.
- lastupdated:    the row ``date`` as Asia/Kuala_Lumpur midnight, in UTC.
"""

from __future__ import annotations

from datetime import UTC, date, datetime
from typing import Any, ClassVar
from zoneinfo import ZoneInfo

from aiohttp import ClientSession, ClientTimeout

from ..const import API_TIMEOUT, UA_HEADER
from .base import BaseProvider, ProviderError, StationData

SOURCE_URL = (
    "https://api.data.gov.my/data-catalogue/"
    "?id=fuelprice&filter=level@series_type&sort=-date&limit=1&meta=true"
)

_TIMEOUT = ClientTimeout(total=API_TIMEOUT)
_HEADERS: dict[str, str] = {"User-Agent": UA_HEADER, "Accept": "application/json"}
_KL_TZ = ZoneInfo("Asia/Kuala_Lumpur")

_NATIONAL_STATION_ID = "MY"
# station_id → (display name, feed column for diesel)
_STATIONS: dict[str, tuple[str, str]] = {
    "MY": ("Malaysia — Peninsular (MOF weekly price)", "diesel"),
    "MY-EAST": (
        "Malaysia — East: Sabah, Sarawak, Labuan (MOF weekly price)",
        "diesel_eastmsia",
    ),
}


def _price(row: dict[str, Any], key: str) -> float | None:
    value = row.get(key)
    if isinstance(value, bool) or not isinstance(value, int | float) or value <= 0:
        return None
    return round(float(value), 3)


def _lastupdated(raw: Any) -> str | None:
    try:
        day = date.fromisoformat(str(raw))
    except ValueError:
        return None
    midnight = datetime(day.year, day.month, day.day, tzinfo=_KL_TZ)
    return midnight.astimezone(UTC).isoformat()


def _parse_station_data(body: Any, station_id: str) -> StationData:
    if station_id not in _STATIONS:
        raise ProviderError(f"my_datagovmy: unknown station id {station_id!r}")
    rows = body.get("data") if isinstance(body, dict) else None
    row = rows[0] if rows else None
    # Guard the URL filter: a change_weekly row holds deltas, not prices.
    if not isinstance(row, dict) or row.get("series_type") != "level":
        raise ProviderError("my_datagovmy: no level fuelprice row in response")
    name, diesel_key = _STATIONS[station_id]
    data: StationData = {
        "unleaded": _price(row, "ron95"),
        "premium_unleaded": _price(row, "ron97"),
        "diesel": _price(row, diesel_key),
        "name": name,
        "lastupdated": _lastupdated(row.get("date")),
    }
    if all(data[k] is None for k in ("unleaded", "premium_unleaded", "diesel")):
        raise ProviderError("my_datagovmy: no usable prices in latest row")
    return data


class MyDatagovmyProvider(BaseProvider):
    """Fetch Malaysian national weekly fuel prices from data.gov.my (MOF).

    Two national pseudo-stations (``MY`` Peninsular, ``MY-EAST`` East
    Malaysia); STATION_LOOKUP_MODE='global_list' so the config flow lists
    both without a location step.
    """

    COUNTRY = "MY"
    PROVIDER_KEY = "my_datagovmy"
    LABEL = "data.gov.my (Malaysia, MOF)"
    CONFIG_MODE = "station_id"
    STATION_LOOKUP_MODE = "global_list"
    STATION_PAGE_URL: ClassVar[str] = "https://data.gov.my/data-catalogue/fuelprice"
    POLL_INTERVAL_SECONDS = 43200  # weekly publication; 12 h catches it same day
    CURRENCY: ClassVar[str] = "RM"

    CAPABILITIES: ClassVar[frozenset[str]] = frozenset(
        {"unleaded", "premium_unleaded", "diesel", "name", "lastupdated"}
    )

    STATION_ID_HINT = (
        "Malaysia publishes national weekly prices only.  Use 'MY' for "
        "Peninsular Malaysia or 'MY-EAST' for Sabah, Sarawak and Labuan."
    )

    def __init__(self, station_id: str = _NATIONAL_STATION_ID, **_: object) -> None:
        self._station_id = station_id or _NATIONAL_STATION_ID

    async def async_fetch(self, session: ClientSession, station_id: str) -> StationData:
        """Fetch the newest weekly price row for the given pseudo-station."""
        return _parse_station_data(await self._get(session), station_id)

    async def async_fetch_station_name(
        self, session: ClientSession, station_id: str
    ) -> str | None:
        entry = _STATIONS.get(station_id)
        return entry[0] if entry else None

    async def async_list_stations(
        self, session: ClientSession, **_: object
    ) -> list[tuple[str, str]]:
        """Return both national pseudo-stations (no network call needed)."""
        return [(sid, name) for sid, (name, _key) in _STATIONS.items()]

    async def _get(self, session: ClientSession) -> Any:
        async with session.get(SOURCE_URL, headers=_HEADERS, timeout=_TIMEOUT) as resp:
            resp.raise_for_status()
            return await resp.json(content_type=None)
