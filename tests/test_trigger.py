"""Tests for the Fuel Compare automation-trigger relay.

Requires the HA Trigger platform (``homeassistant.helpers.trigger.Trigger``),
which landed in HA Core 2025.11 — the integration's hacs.json floor mandates
it, so these run unconditionally in CI (which installs a current HA) and cover
trigger.py to 100%. Same posture as the sibling integrations.
"""

from __future__ import annotations

import pytest
import voluptuous as vol
from homeassistant.const import CONF_OPTIONS
from homeassistant.core import Context, HomeAssistant
from homeassistant.helpers.trigger import Trigger, TriggerConfig
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.fuelcompare_ie import trigger as fc_trigger
from custom_components.fuelcompare_ie.const import (
    CONF_STATION_ID,
    DOMAIN,
    EVENT_PRICE_CHANGED,
)


async def test_get_triggers_exposes_price_changed(hass: HomeAssistant) -> None:
    triggers = await fc_trigger.async_get_triggers(hass)
    assert "price_changed" in triggers
    assert issubclass(triggers["price_changed"], Trigger)


async def test_validate_config_drops_empty_options(hass: HomeAssistant) -> None:
    """Unset scoping leaves no options block, keeping the stored YAML clean."""
    cls = (await fc_trigger.async_get_triggers(hass))["price_changed"]
    assert await cls.async_validate_config(hass, {}) == {}


async def test_validate_config_round_trips_scope(hass: HomeAssistant) -> None:
    """A configured, existing config_entry_id survives validation inside options."""
    entry = MockConfigEntry(domain=DOMAIN, data={CONF_STATION_ID: "s1"}, title="A")
    entry.add_to_hass(hass)
    cls = (await fc_trigger.async_get_triggers(hass))["price_changed"]
    validated = await cls.async_validate_config(
        hass, {CONF_OPTIONS: {fc_trigger.CONF_CONFIG_ENTRY_ID: entry.entry_id}}
    )
    assert validated == {
        CONF_OPTIONS: {fc_trigger.CONF_CONFIG_ENTRY_ID: entry.entry_id}
    }


async def test_validate_config_rejects_unknown_entry(hass: HomeAssistant) -> None:
    """A typo'd/removed config_entry_id is rejected loudly, not silently dead."""
    cls = (await fc_trigger.async_get_triggers(hass))["price_changed"]
    with pytest.raises(vol.Invalid):
        await cls.async_validate_config(
            hass, {CONF_OPTIONS: {fc_trigger.CONF_CONFIG_ENTRY_ID: "does-not-exist"}}
        )


async def test_validate_config_rejects_foreign_entry(hass: HomeAssistant) -> None:
    """An entry from another integration is rejected — its events never match."""
    foreign = MockConfigEntry(domain="other", data={}, entry_id="foreign-1")
    foreign.add_to_hass(hass)
    cls = (await fc_trigger.async_get_triggers(hass))["price_changed"]
    with pytest.raises(vol.Invalid):
        await cls.async_validate_config(
            hass, {CONF_OPTIONS: {fc_trigger.CONF_CONFIG_ENTRY_ID: foreign.entry_id}}
        )


async def test_complete_config_migrates_top_level_scope(hass: HomeAssistant) -> None:
    """A top-level config_entry_id (how the UI/YAML write it) lands in options.

    Without the async_validate_complete_config override the base schema rejects
    the top-level key and the automation fails to set up — the regression this
    guards against.
    """
    entry = MockConfigEntry(domain=DOMAIN, data={CONF_STATION_ID: "s1"}, title="A")
    entry.add_to_hass(hass)
    cls = (await fc_trigger.async_get_triggers(hass))["price_changed"]
    validated = await cls.async_validate_complete_config(
        hass,
        {
            "platform": "fuelcompare_ie.price_changed",
            fc_trigger.CONF_CONFIG_ENTRY_ID: entry.entry_id,
        },
    )
    assert validated[CONF_OPTIONS] == {fc_trigger.CONF_CONFIG_ENTRY_ID: entry.entry_id}
    assert fc_trigger.CONF_CONFIG_ENTRY_ID not in validated  # moved, not duplicated


async def test_unscoped_trigger_fires_on_any_station(hass: HomeAssistant) -> None:
    cls = (await fc_trigger.async_get_triggers(hass))["price_changed"]
    trig = cls(hass, TriggerConfig(key="price_changed", options={}))
    fired: list[dict] = []
    ctx = Context()
    remove = await trig.async_attach_runner(lambda data, desc, c: fired.append(data))
    hass.bus.async_fire(
        EVENT_PRICE_CHANGED,
        {
            "station_id": "any",
            "fuel_type": "diesel",
            "old_price": 1.7,
            "new_price": 1.6,
        },
        context=ctx,
    )
    await hass.async_block_till_done()
    remove()
    assert len(fired) == 1
    assert fired[0]["fuel_type"] == "diesel"


async def test_scoped_trigger_only_fires_for_its_station(hass: HomeAssistant) -> None:
    entry = MockConfigEntry(
        domain=DOMAIN, data={CONF_STATION_ID: "station-A"}, title="A"
    )
    entry.add_to_hass(hass)
    cls = (await fc_trigger.async_get_triggers(hass))["price_changed"]
    trig = cls(
        hass,
        TriggerConfig(
            key="price_changed",
            options={fc_trigger.CONF_CONFIG_ENTRY_ID: entry.entry_id},
        ),
    )
    fired: list[dict] = []
    remove = await trig.async_attach_runner(lambda data, desc, ctx: fired.append(data))
    # event for a different station → ignored
    hass.bus.async_fire(
        EVENT_PRICE_CHANGED, {"station_id": "station-B", "fuel_type": "diesel"}
    )
    # event for the scoped station → fires
    hass.bus.async_fire(
        EVENT_PRICE_CHANGED, {"station_id": "station-A", "fuel_type": "unleaded"}
    )
    await hass.async_block_till_done()
    remove()
    assert [f["station_id"] for f in fired] == ["station-A"]


async def test_scoped_trigger_with_removed_entry_fires_for_all(
    hass: HomeAssistant,
) -> None:
    """If the scoped entry is gone by attach time, it cannot resolve a station
    id, so the trigger degrades to unscoped rather than silently never firing."""
    cls = (await fc_trigger.async_get_triggers(hass))["price_changed"]
    # Build directly with a config_entry_id that does not exist in hass.
    trig = cls(
        hass,
        TriggerConfig(
            key="price_changed",
            options={fc_trigger.CONF_CONFIG_ENTRY_ID: "ghost-entry"},
        ),
    )
    fired: list[dict] = []
    remove = await trig.async_attach_runner(lambda data, desc, ctx: fired.append(data))
    hass.bus.async_fire(EVENT_PRICE_CHANGED, {"station_id": "whatever"})
    await hass.async_block_till_done()
    remove()
    assert len(fired) == 1
