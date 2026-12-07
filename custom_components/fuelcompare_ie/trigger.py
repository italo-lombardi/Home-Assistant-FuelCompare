"""Automation triggers for Fuel Compare.

Surfaces the integration's ``fuelcompare_ie_price_changed`` bus event as a
named, UI-discoverable trigger in the automation editor's Triggers tab. The raw
event keeps firing regardless, so existing ``platform: event`` automations are
unaffected.

Requires the HA Trigger platform (``async_attach_runner`` surface), which
landed in HA Core 2025.11 — matching the integration's min-HA floor in
hacs.json.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import override

import voluptuous as vol
from homeassistant.const import CONF_OPTIONS
from homeassistant.core import CALLBACK_TYPE, Event, HomeAssistant, callback
from homeassistant.helpers.automation import move_top_level_schema_fields_to_options
from homeassistant.helpers.trigger import Trigger, TriggerActionRunner, TriggerConfig
from homeassistant.helpers.typing import ConfigType

from .const import CONF_STATION_ID, DOMAIN, EVENT_PRICE_CHANGED

CONF_CONFIG_ENTRY_ID = "config_entry_id"

# Raw {marker: type} — reused by move_top_level_schema_fields_to_options and
# wrapped for validation.
_OPTIONS_SCHEMA_DICT = {vol.Optional(CONF_CONFIG_ENTRY_ID): str}
_OPTIONS_SCHEMA = vol.Schema(_OPTIONS_SCHEMA_DICT)


class _PriceChangedTrigger(Trigger):
    """Fire when a tracked fuel price changes, optionally scoped to one station."""

    @classmethod
    @override
    async def async_validate_complete_config(
        cls, hass: HomeAssistant, complete_config: ConfigType
    ) -> ConfigType:
        """Move a top-level config_entry_id into the options block (editor/YAML
        put trigger fields at the top level; the Trigger base wants options)."""
        complete_config = move_top_level_schema_fields_to_options(
            complete_config, _OPTIONS_SCHEMA_DICT
        )
        return await super().async_validate_complete_config(hass, complete_config)

    @classmethod
    @override
    async def async_validate_config(
        cls, hass: HomeAssistant, config: ConfigType
    ) -> ConfigType:
        """Validate the optional station scope.

        A named config_entry_id is checked for existence + that it belongs to
        this integration, so a typo'd/removed/wrong id is loud at validation
        time rather than silently matching no event.
        """
        options = _OPTIONS_SCHEMA(config.get(CONF_OPTIONS) or {})
        entry_id = options.get(CONF_CONFIG_ENTRY_ID)
        if entry_id is not None:
            entry = hass.config_entries.async_get_entry(entry_id)
            if entry is None or entry.domain != DOMAIN:
                raise vol.Invalid(f"'{entry_id}' is not a Fuel Compare station")
        return {CONF_OPTIONS: options} if options else {}

    @override
    def __init__(self, hass: HomeAssistant, config: TriggerConfig) -> None:
        """Capture the optional station-scoping config entry id."""
        super().__init__(hass, config)
        self._entry_id = (config.options or {}).get(CONF_CONFIG_ENTRY_ID)

    @override
    async def async_attach_runner(
        self,
        run_action: TriggerActionRunner,
        _did_not_trigger: Callable[..., None] | None = None,
    ) -> CALLBACK_TYPE:
        """Forward each price-changed event to the action.

        When scoped to one station (config_entry_id), the entry's station_id is
        resolved once and events for other stations are skipped. The event
        payload carries station_id (not entry_id), so scoping maps the chosen
        entry to its station_id.
        """
        scope_station_id: str | None = None
        if self._entry_id:
            entry = self._hass.config_entries.async_get_entry(self._entry_id)
            if entry is not None:
                scope_station_id = entry.data.get(CONF_STATION_ID)

        @callback
        def _handle(event: Event) -> None:
            if scope_station_id and event.data.get("station_id") != scope_station_id:
                return
            run_action(dict(event.data), "price changed", event.context)

        return self._hass.bus.async_listen(EVENT_PRICE_CHANGED, _handle)


_TRIGGERS: dict[str, type[Trigger]] = {
    "price_changed": _PriceChangedTrigger,
}


async def async_get_triggers(hass: HomeAssistant) -> dict[str, type[Trigger]]:
    """Return the triggers provided by Fuel Compare."""
    return dict(_TRIGGERS)
