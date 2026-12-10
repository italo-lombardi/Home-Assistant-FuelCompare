"""Shared helper utilities for the Fuel Compare integration."""

from __future__ import annotations

from collections.abc import Iterable
from datetime import datetime
from zoneinfo import ZoneInfo

import homeassistant.util.dt as dt_util
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import callback
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.entity import Entity
from homeassistant.helpers.event import async_track_time_change

from .const import (
    CONF_ENTITY_ID_SCHEME,
    CONF_PROVIDER,
    DOMAIN,
    ENTITY_ID_SCHEME_PROVIDER_SCOPED,
)


def _device_info(station_id: str, station_name: str, manufacturer: str) -> DeviceInfo:
    """Return shared device info for all sensors of a station."""
    return DeviceInfo(
        identifiers={(DOMAIN, station_id)},
        name=station_name,
        manufacturer=manufacturer,
        entry_type=DeviceEntryType.SERVICE,
    )


def scope_entity_ids(
    entities: Iterable[Entity],
    entry: ConfigEntry,
    station_id: str,
    manufacturer: str,
) -> None:
    """Scope entity unique_ids and device identifiers by provider (new entries).

    Legacy IDs "<domain>_<station_id>_<suffix>" collide when two providers share
    a station_id, and Home Assistant then silently drops the second entry's
    entities. Entries created with scheme 2 get "<domain>_<provider>_<station_id>
    _<suffix>" instead. Entries without the marker are left untouched, so no
    existing user's entity IDs, history or automations change.

    Device info is rebuilt (same name/manufacturer every platform passes to
    _device_info), never mutated: item-assigning DeviceInfo is deprecated and
    stops working in Home Assistant 2027.12.
    """
    if entry.data.get(CONF_ENTITY_ID_SCHEME) != ENTITY_ID_SCHEME_PROVIDER_SCOPED:
        return
    provider = entry.data[CONF_PROVIDER]
    legacy = f"{DOMAIN}_{station_id}_"
    scoped = f"{DOMAIN}_{provider}_{station_id}_"
    for entity in entities:
        uid = entity._attr_unique_id
        if uid and uid.startswith(legacy):
            entity._attr_unique_id = scoped + uid[len(legacy) :]
        if getattr(entity, "_attr_device_info", None):
            entity._attr_device_info = _device_info(
                f"{provider}_{station_id}", entry.title, manufacturer
            )


class StationClockMixin:
    """Station-local clock for entities derived from opening hours.

    Resolves the station's time zone once (off the event loop) and
    re-writes state every minute, so values that depend on the time of day
    (Is Open, today's hours) stay current between coordinator polls, which
    can be a day apart (au_vic). Mix in before CoordinatorEntity.
    """

    # Station-local zone, resolved once in async_added_to_hass (None = HA zone).
    _tz: ZoneInfo | None = None

    async def async_added_to_hass(self) -> None:
        """Resolve the station zone and start the per-minute refresh."""
        await super().async_added_to_hass()  # type: ignore[misc]
        # Loading a zone not yet cached reads tzdata from disk: do it off-loop.
        name = self.coordinator.provider_timezone  # type: ignore[attr-defined]
        self._tz = await dt_util.async_get_time_zone(name) if name else None
        self.async_on_remove(  # type: ignore[attr-defined]
            async_track_time_change(self.hass, self._async_minute_tick, second=0)  # type: ignore[attr-defined]
        )

    def _station_now(self) -> datetime:
        """Current time in the station's zone — opening hours are station-local."""
        return dt_util.now(self._tz)

    @callback
    def _async_minute_tick(self, _now: datetime) -> None:
        """Write state on the event loop (must be a callback, not an executor job)."""
        self.async_write_ha_state()  # type: ignore[attr-defined]
