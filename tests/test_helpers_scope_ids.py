"""Tests for scope_entity_ids (provider-scoped entity/device IDs, new entries only)."""

from __future__ import annotations

from types import SimpleNamespace

from custom_components.fuelcompare_ie.const import (
    CONF_ENTITY_ID_SCHEME,
    CONF_PROVIDER,
    DOMAIN,
    ENTITY_ID_SCHEME_PROVIDER_SCOPED,
)
from custom_components.fuelcompare_ie.helpers import _device_info, scope_entity_ids

_MANUFACTURER = "in4fuels"


def _entity(uid: str | None, with_device: bool = True) -> SimpleNamespace:
    ent = SimpleNamespace(_attr_unique_id=uid)
    if with_device:
        ent._attr_device_info = _device_info("BE", "Belgium", _MANUFACTURER)
    return ent


def _entry(**data) -> SimpleNamespace:
    return SimpleNamespace(data=data, title="Belgium")


def _scoped_entry(provider: str = "be_mazout") -> SimpleNamespace:
    return _entry(
        **{
            CONF_PROVIDER: provider,
            CONF_ENTITY_ID_SCHEME: ENTITY_ID_SCHEME_PROVIDER_SCOPED,
        }
    )


def test_legacy_entry_ids_untouched() -> None:
    ent = _entity(f"{DOMAIN}_BE_kerosene")
    original = ent._attr_device_info
    scope_entity_ids([ent], _entry(**{CONF_PROVIDER: "be_mazout"}), "BE", _MANUFACTURER)
    assert ent._attr_unique_id == f"{DOMAIN}_BE_kerosene"
    assert ent._attr_device_info is original
    assert ent._attr_device_info["identifiers"] == {(DOMAIN, "BE")}


def test_scheme2_scopes_unique_id_and_device() -> None:
    ent = _entity(f"{DOMAIN}_BE_kerosene")
    scope_entity_ids([ent], _scoped_entry(), "BE", _MANUFACTURER)
    assert ent._attr_unique_id == f"{DOMAIN}_be_mazout_BE_kerosene"
    assert ent._attr_device_info == _device_info(
        "be_mazout_BE", "Belgium", _MANUFACTURER
    )


def test_scheme2_rebuilds_device_info_without_mutating_original() -> None:
    """Item-assigning DeviceInfo is deprecated (breaks in HA 2027.12)."""
    ent = _entity(f"{DOMAIN}_BE_kerosene")
    original = ent._attr_device_info
    scope_entity_ids([ent], _scoped_entry(), "BE", _MANUFACTURER)
    assert ent._attr_device_info is not original
    assert original["identifiers"] == {(DOMAIN, "BE")}


def test_scheme2_two_providers_same_station_id_do_not_collide() -> None:
    a, b = _entity(f"{DOMAIN}_BE_kerosene"), _entity(f"{DOMAIN}_BE_kerosene")
    scope_entity_ids([a], _scoped_entry("be_mazout"), "BE", _MANUFACTURER)
    scope_entity_ids([b], _scoped_entry("eu_oil_bulletin"), "BE", _MANUFACTURER)
    assert a._attr_unique_id != b._attr_unique_id
    assert a._attr_device_info["identifiers"] != b._attr_device_info["identifiers"]


def test_scheme2_leaves_unprefixed_uid_and_handles_no_device() -> None:
    odd = _entity("something_else", with_device=False)
    none_uid = _entity(None, with_device=False)
    scope_entity_ids([odd, none_uid], _scoped_entry(), "BE", _MANUFACTURER)
    assert odd._attr_unique_id == "something_else"
    assert none_uid._attr_unique_id is None
    assert not hasattr(odd, "_attr_device_info")
