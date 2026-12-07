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
from homeassistant.core import HomeAssistant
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


async def test_validate_config_rejects_foreign_entry(hass: HomeAssistant) -> None:

    cls = (await fc_trigger.async_get_triggers(hass))["price_changed"]
    with pytest.raises(vol.Invalid):
        await cls.async_validate_config(
            hass, {CONF_OPTIONS: {fc_trigger.CONF_CONFIG_ENTRY_ID: "does-not-exist"}}
        )


async def test_unscoped_trigger_fires_on_any_station(hass: HomeAssistant) -> None:

    cls = (await fc_trigger.async_get_triggers(hass))["price_changed"]
    trig = cls(hass, TriggerConfig(key="price_changed", options={}))
    fired: list[dict] = []
    remove = await trig.async_attach_runner(lambda data, desc, ctx: fired.append(data))
    hass.bus.async_fire(
        EVENT_PRICE_CHANGED,
        {
            "station_id": "any",
            "fuel_type": "diesel",
            "old_price": 1.7,
            "new_price": 1.6,
        },
    )
    await hass.async_block_till_done()
    remove()
    assert len(fired) == 1
    assert fired[0]["fuel_type"] == "diesel"


async def test_scoped_trigger_only_fires_for_its_station(hass: HomeAssistant) -> None:

    entry = MockConfigEntry(
        domain=DOMAIN,
        data={CONF_STATION_ID: "station-A"},
        title="A",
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
