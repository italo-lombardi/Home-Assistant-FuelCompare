"""Tests for the bundled Lovelace card registration in __init__.py."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from custom_components.fuelcompare_ie import (
    _CARD_INSTALLED_KEY,
    CARD_FILENAME,
    CARD_URL,
    _async_install_card,
    _async_install_card_impl,
    _async_register_lovelace_resource,
    _card_version,
)
from custom_components.fuelcompare_ie.const import DOMAIN

_MOD = "custom_components.fuelcompare_ie"


# ── _card_version ─────────────────────────────────────────────────────────


def test_card_version_includes_manifest_and_hash() -> None:
    """Real component dir: version is `<manifest version>-<8 hex>`."""
    v = _card_version()
    assert "-" in v
    base, digest = v.rsplit("-", 1)
    assert base and len(digest) == 8
    int(digest, 16)  # hex


def test_card_version_missing_file_returns_bare_version(tmp_path) -> None:
    """When the JS file is absent, no hash suffix is appended."""
    manifest = tmp_path / "manifest.json"
    manifest.write_text('{"version": "9.9.9"}')
    with patch(f"{_MOD}.Path") as path_cls:
        comp = MagicMock()
        path_cls.return_value.parent = comp
        comp.__truediv__.side_effect = lambda n: (
            manifest if n == "manifest.json" else _missing(tmp_path / "frontend" / n)
        )
        assert _card_version() == "9.9.9"


def test_card_version_bad_manifest_defaults(tmp_path) -> None:
    """A manifest that can't be parsed falls back to 0.0.0 (then + hash)."""
    manifest = tmp_path / "manifest.json"
    manifest.write_text("not json{")
    card = tmp_path / "frontend" / CARD_FILENAME
    card.parent.mkdir(parents=True)
    card.write_text("// card")
    with patch(f"{_MOD}.Path") as path_cls:
        comp = MagicMock()
        path_cls.return_value.parent = comp
        comp.__truediv__.side_effect = lambda n: (
            manifest if n == "manifest.json" else (tmp_path / "frontend")
        )
        # frontend / CARD_FILENAME
        (tmp_path / "frontend").__class__  # noqa: B018
        v = _card_version()
    assert v.startswith("0.0.0-")


def _missing(p):
    return p  # a Path that does not exist


# ── _async_register_lovelace_resource ───────────────────────────────────────


def _resources(items=None, loaded=True):
    res = MagicMock()
    res.loaded = loaded
    res.async_load = AsyncMock()
    res.async_items = MagicMock(return_value=items or [])
    res.async_create_item = AsyncMock()
    res.async_update_item = AsyncMock()
    return res


def _hass_with_resources(res):
    hass = MagicMock()
    hass.data = {"lovelace": MagicMock(resources=res)}
    return hass


async def test_resource_created_when_absent() -> None:
    res = _resources(items=[])
    await _async_register_lovelace_resource(_hass_with_resources(res), "1.0-abcd1234")
    res.async_create_item.assert_awaited_once()
    args = res.async_create_item.await_args.args[0]
    assert args["res_type"] == "module"
    assert CARD_FILENAME in args["url"]


async def test_resource_loads_when_not_loaded() -> None:
    res = _resources(items=[], loaded=False)
    await _async_register_lovelace_resource(_hass_with_resources(res), "1.0-abcd1234")
    res.async_load.assert_awaited_once()


async def test_resource_updated_when_version_changed() -> None:
    old = {"id": "r1", "url": f"{CARD_URL}?old"}
    res = _resources(items=[old])
    await _async_register_lovelace_resource(_hass_with_resources(res), "2.0-ffff0000")
    res.async_update_item.assert_awaited_once()
    assert res.async_update_item.await_args.args[0] == "r1"


async def test_resource_noop_when_url_matches() -> None:
    url = f"{CARD_URL}?1.0-abcd1234"
    res = _resources(items=[{"id": "r1", "url": url}])
    await _async_register_lovelace_resource(_hass_with_resources(res), "1.0-abcd1234")
    res.async_update_item.assert_not_awaited()
    res.async_create_item.assert_not_awaited()


# ── _async_install_card_impl ─────────────────────────────────────────────────


def _hass_install(version="1.0-abcd1234", exists=True, static_exc=None):
    hass = MagicMock()
    hass.data = {}

    async def _exec(fn, *a):
        if fn is _card_version:
            return version
        return exists  # source.exists

    hass.async_add_executor_job = AsyncMock(side_effect=_exec)
    hass.http.async_register_static_paths = AsyncMock(side_effect=static_exc)
    res = _resources(items=[])
    hass.data["lovelace"] = MagicMock(resources=res)
    hass._res = res  # for assertions
    return hass


async def test_install_impl_happy_path() -> None:
    hass = _hass_install()
    await _async_install_card_impl(hass)
    hass.http.async_register_static_paths.assert_awaited_once()
    hass._res.async_create_item.assert_awaited_once()
    assert hass.data[DOMAIN][_CARD_INSTALLED_KEY] == "1.0-abcd1234"


async def test_install_impl_version_gated_skips() -> None:
    hass = _hass_install()
    hass.data[DOMAIN] = {_CARD_INSTALLED_KEY: "1.0-abcd1234"}
    await _async_install_card_impl(hass)
    hass.http.async_register_static_paths.assert_not_awaited()


async def test_install_impl_missing_file_clears_marker() -> None:
    hass = _hass_install(exists=False)
    await _async_install_card_impl(hass)
    hass.http.async_register_static_paths.assert_not_awaited()
    assert _CARD_INSTALLED_KEY not in hass.data[DOMAIN]


async def test_install_impl_static_path_already_registered_is_ok() -> None:
    hass = _hass_install(static_exc=RuntimeError("dup"))
    await _async_install_card_impl(hass)
    # Static-path dup swallowed; resource still registered.
    hass._res.async_create_item.assert_awaited_once()


async def test_install_impl_marker_unset_when_resource_step_raises() -> None:
    """If a step after the gate raises, the marker must NOT be set, so the
    next entry setup retries instead of skipping as already-installed."""
    hass = _hass_install()
    hass.data["lovelace"].resources.async_create_item = AsyncMock(
        side_effect=RuntimeError("boom")
    )
    with pytest.raises(RuntimeError):
        await _async_install_card_impl(hass)
    assert _CARD_INSTALLED_KEY not in hass.data[DOMAIN]


async def test_install_impl_lovelace_unavailable_returns_cleanly() -> None:
    """YAML-mode / lovelace not initialised: no resources attr → early return,
    no crash, marker still set (static path + file succeeded)."""
    hass = _hass_install()
    hass.data["lovelace"] = object()  # no `.resources`
    await _async_install_card_impl(hass)
    hass.http.async_register_static_paths.assert_awaited_once()
    assert hass.data[DOMAIN][_CARD_INSTALLED_KEY] == "1.0-abcd1234"


async def test_install_impl_lovelace_key_absent_returns_cleanly() -> None:
    """hass.data has no 'lovelace' key at all → get() None → early return."""
    hass = _hass_install()
    del hass.data["lovelace"]
    await _async_install_card_impl(hass)
    assert hass.data[DOMAIN][_CARD_INSTALLED_KEY] == "1.0-abcd1234"


# ── _async_install_card (the broad guard) ────────────────────────────────────


async def test_install_card_swallows_errors() -> None:
    """Any failure inside the impl is caught and logged, never raised."""
    hass = MagicMock()
    with patch(
        f"{_MOD}._async_install_card_impl",
        AsyncMock(side_effect=RuntimeError("boom")),
    ):
        await _async_install_card(hass)  # must not raise


async def test_install_card_delegates_on_success() -> None:
    hass = MagicMock()
    with patch(f"{_MOD}._async_install_card_impl", AsyncMock()) as impl:
        await _async_install_card(hass)
        impl.assert_awaited_once_with(hass)
