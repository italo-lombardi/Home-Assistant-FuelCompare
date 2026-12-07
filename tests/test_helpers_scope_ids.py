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


def _entity(uid: str | None, with_device: bool = True) -> SimpleNamespace:
    ent = SimpleNamespace(_attr_unique_id=uid)
    if with_device:
        ent._attr_device_info = _device_info("BE", "Belgium", "in4fuels")
    return ent


def _entry(**data) -> SimpleNamespace:
    return SimpleNamespace(data=data)


def test_legacy_entry_ids_untouched() -> None:
    ent = _entity(f"{DOMAIN}_BE_kerosene")
    scope_entity_ids([ent], _entry(**{CONF_PROVIDER: "be_mazout"}), "BE")
    assert ent._attr_unique_id == f"{DOMAIN}_BE_kerosene"
    assert ent._attr_device_info["identifiers"] == {(DOMAIN, "BE")}


def test_scheme2_scopes_unique_id_and_device() -> None:
    ent = _entity(f"{DOMAIN}_BE_kerosene")
    entry = _entry(
        **{
            CONF_PROVIDER: "be_mazout",
            CONF_ENTITY_ID_SCHEME: ENTITY_ID_SCHEME_PROVIDER_SCOPED,
        }
    )
    scope_entity_ids([ent], entry, "BE")
    assert ent._attr_unique_id == f"{DOMAIN}_be_mazout_BE_kerosene"
    assert ent._attr_device_info["identifiers"] == {(DOMAIN, "be_mazout_BE")}


def test_scheme2_two_providers_same_station_id_do_not_collide() -> None:
    a, b = _entity(f"{DOMAIN}_BE_kerosene"), _entity(f"{DOMAIN}_BE_kerosene")
    for ent, provider in ((a, "be_mazout"), (b, "eu_oil_bulletin")):
        scope_entity_ids(
            [ent],
            _entry(
                **{
                    CONF_PROVIDER: provider,
                    CONF_ENTITY_ID_SCHEME: ENTITY_ID_SCHEME_PROVIDER_SCOPED,
                }
            ),
            "BE",
        )
    assert a._attr_unique_id != b._attr_unique_id
    assert a._attr_device_info["identifiers"] != b._attr_device_info["identifiers"]


def test_scheme2_leaves_unprefixed_uid_and_handles_no_device() -> None:
    odd = _entity("something_else", with_device=False)
    none_uid = _entity(None, with_device=False)
    entry = _entry(
        **{
            CONF_PROVIDER: "be_mazout",
            CONF_ENTITY_ID_SCHEME: ENTITY_ID_SCHEME_PROVIDER_SCOPED,
        }
    )
    scope_entity_ids([odd, none_uid], entry, "BE")
    assert odd._attr_unique_id == "something_else"
    assert none_uid._attr_unique_id is None
    assert not hasattr(odd, "_attr_device_info")
