"""Tests for fuelcompare_ie __init__.py — platform loading logic."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from custom_components.fuelcompare_ie.const import (
    CONF_LATITUDE,
    CONF_LONGITUDE,
    CONF_PROVIDER,
    CONF_SHOW_ON_MAP,
    CONF_STATION_ID,
)


def _make_entry(
    provider_key: str = "ie_pumps",
    station_id: str = "123",
    options: dict | None = None,
    data_extra: dict | None = None,
) -> MagicMock:
    entry = MagicMock()
    entry.entry_id = "test_entry"
    entry.title = "Test Station"
    data = {CONF_PROVIDER: provider_key, CONF_STATION_ID: station_id}
    if data_extra:
        data.update(data_extra)
    entry.data = data
    entry.options = options or {}
    entry.async_on_unload = MagicMock()
    entry.add_update_listener = MagicMock(return_value=lambda: None)
    return entry


# ---------------------------------------------------------------------------
# async_setup_entry — platform list
# ---------------------------------------------------------------------------


async def test_setup_entry_device_tracker_loaded_when_show_on_map_and_lat_lon() -> None:
    """Platform.DEVICE_TRACKER included when show_on_map=True and provider has lat/lon."""
    from homeassistant.const import Platform

    from custom_components.fuelcompare_ie import async_setup_entry
    from custom_components.fuelcompare_ie.providers import PROVIDER_REGISTRY

    # Use at_econtrol — has latitude + longitude in CAPABILITIES
    provider_key = "at_econtrol"
    assert {"latitude", "longitude"} <= PROVIDER_REGISTRY[provider_key].CAPABILITIES

    entry = _make_entry(
        provider_key=provider_key,
        station_id="1354901",
        options={CONF_SHOW_ON_MAP: True},
    )

    hass = MagicMock()
    hass.config = MagicMock()
    hass.data = {}

    coordinator_mock = MagicMock()
    coordinator_mock.held_data.return_value = {}
    coordinator_mock.async_config_entry_first_refresh = AsyncMock()

    forwarded_platforms: list = []

    async def capture_forward(e, platforms):
        forwarded_platforms.extend(platforms)

    hass.config_entries = MagicMock()
    hass.config_entries.async_forward_entry_setups = capture_forward

    with patch(
        "custom_components.fuelcompare_ie.FuelCompareIECoordinator",
        return_value=coordinator_mock,
    ):
        await async_setup_entry(hass, entry)

    assert Platform.DEVICE_TRACKER in forwarded_platforms


async def test_setup_entry_device_tracker_not_loaded_when_show_on_map_false() -> None:
    """Platform.DEVICE_TRACKER NOT included when show_on_map=False."""
    from homeassistant.const import Platform

    from custom_components.fuelcompare_ie import async_setup_entry
    from custom_components.fuelcompare_ie.providers import PROVIDER_REGISTRY

    provider_key = "at_econtrol"
    assert {"latitude", "longitude"} <= PROVIDER_REGISTRY[provider_key].CAPABILITIES

    entry = _make_entry(
        provider_key=provider_key,
        station_id="1354901",
        options={CONF_SHOW_ON_MAP: False},
    )

    hass = MagicMock()
    hass.config = MagicMock()
    hass.data = {}

    coordinator_mock = MagicMock()
    coordinator_mock.held_data.return_value = {}
    coordinator_mock.async_config_entry_first_refresh = AsyncMock()

    forwarded_platforms: list = []

    async def capture_forward(e, platforms):
        forwarded_platforms.extend(platforms)

    hass.config_entries = MagicMock()
    hass.config_entries.async_forward_entry_setups = capture_forward

    with patch(
        "custom_components.fuelcompare_ie.FuelCompareIECoordinator",
        return_value=coordinator_mock,
    ):
        await async_setup_entry(hass, entry)

    assert Platform.DEVICE_TRACKER not in forwarded_platforms


async def test_setup_entry_device_tracker_not_loaded_without_lat_lon_caps() -> None:
    """Platform.DEVICE_TRACKER NOT included when provider lacks lat/lon CAPABILITIES."""
    from homeassistant.const import Platform

    from custom_components.fuelcompare_ie import async_setup_entry
    from custom_components.fuelcompare_ie.providers import PROVIDER_REGISTRY

    # gr_fuelgov has no latitude/longitude in CAPABILITIES
    provider_key = "gr_fuelgov"
    assert "latitude" not in PROVIDER_REGISTRY[provider_key].CAPABILITIES

    entry = _make_entry(
        provider_key=provider_key,
        station_id="790",
        options={CONF_SHOW_ON_MAP: True},
    )

    hass = MagicMock()
    hass.config = MagicMock()
    hass.data = {}

    coordinator_mock = MagicMock()
    coordinator_mock.held_data.return_value = {}
    coordinator_mock.async_config_entry_first_refresh = AsyncMock()

    forwarded_platforms: list = []

    async def capture_forward(e, platforms):
        forwarded_platforms.extend(platforms)

    hass.config_entries = MagicMock()
    hass.config_entries.async_forward_entry_setups = capture_forward

    with patch(
        "custom_components.fuelcompare_ie.FuelCompareIECoordinator",
        return_value=coordinator_mock,
    ):
        await async_setup_entry(hass, entry)

    assert Platform.DEVICE_TRACKER not in forwarded_platforms


async def test_unload_entry_device_tracker_unloaded_when_show_on_map() -> None:
    """async_unload_entry includes DEVICE_TRACKER when show_on_map=True + lat/lon caps."""
    from homeassistant.const import Platform

    from custom_components.fuelcompare_ie import async_unload_entry
    from custom_components.fuelcompare_ie.const import CONF_SHOW_ON_MAP, DOMAIN
    from custom_components.fuelcompare_ie.providers import PROVIDER_REGISTRY

    provider_key = "at_econtrol"
    entry = _make_entry(
        provider_key=provider_key,
        station_id="1354901",
        options={CONF_SHOW_ON_MAP: True},
    )

    coordinator_mock = MagicMock()
    coordinator_mock.provider_capabilities = PROVIDER_REGISTRY[
        provider_key
    ].CAPABILITIES

    hass = MagicMock()
    hass.data = {DOMAIN: {entry.entry_id: coordinator_mock}}

    unloaded_platforms: list = []

    async def capture_unload(e, platforms):
        unloaded_platforms.extend(platforms)
        return True

    hass.config_entries = MagicMock()
    hass.config_entries.async_unload_platforms = capture_unload

    await async_unload_entry(hass, entry)

    assert Platform.DEVICE_TRACKER in unloaded_platforms


async def test_unload_entry_coordinator_none_fallback() -> None:
    """async_unload_entry falls back to provider class caps when coordinator absent."""
    from homeassistant.const import Platform

    from custom_components.fuelcompare_ie import async_unload_entry
    from custom_components.fuelcompare_ie.const import CONF_SHOW_ON_MAP, DOMAIN

    entry = _make_entry(
        provider_key="at_econtrol",
        station_id="1354901",
        options={CONF_SHOW_ON_MAP: True},
    )

    hass = MagicMock()
    hass.data = {
        DOMAIN: {}
    }  # coordinator absent — triggers fallback to class CAPABILITIES

    unloaded_platforms: list = []

    async def capture_unload(e, platforms):
        unloaded_platforms.extend(platforms)
        return True

    hass.config_entries = MagicMock()
    hass.config_entries.async_unload_platforms = capture_unload

    await async_unload_entry(hass, entry)

    assert Platform.DEVICE_TRACKER in unloaded_platforms


async def test_unload_entry_failed_unload_skips_cleanup() -> None:
    """When async_unload_platforms returns False, cleanup is skipped (branch 241->248).

    The entry stays loaded, so hass.data is NOT popped, repair issues are NOT
    deleted, and async_unload_entry returns False.
    """
    from custom_components.fuelcompare_ie import async_unload_entry
    from custom_components.fuelcompare_ie.const import DOMAIN

    entry = _make_entry(provider_key="ie_pumps", station_id="123")

    hass = MagicMock()
    hass.data = {DOMAIN: {entry.entry_id: MagicMock()}}

    async def failed_unload(e, platforms):
        return False

    hass.config_entries = MagicMock()
    hass.config_entries.async_unload_platforms = failed_unload

    with patch(
        "custom_components.fuelcompare_ie.async_delete_issue"
    ) as mock_delete_issue:
        result = await async_unload_entry(hass, entry)

    assert result is False
    # Entry data retained because unload failed.
    assert entry.entry_id in hass.data[DOMAIN]
    # Repair issues left in place.
    mock_delete_issue.assert_not_called()


# ---------------------------------------------------------------------------
# Location-mode station_id derivation — collision avoidance
# ---------------------------------------------------------------------------


async def _run_setup_capturing_station_id(entry: MagicMock) -> tuple[MagicMock, str]:
    """Drive async_setup_entry far enough to capture the station_id passed to coordinator.

    Returns (hass, station_id_seen_by_coordinator).
    """
    from custom_components.fuelcompare_ie import async_setup_entry

    hass = MagicMock()
    hass.config = MagicMock()
    hass.data = {}

    coordinator_mock = MagicMock()
    coordinator_mock.held_data.return_value = {}
    coordinator_mock.async_config_entry_first_refresh = AsyncMock()

    async def capture_forward(e, platforms):
        return None

    hass.config_entries = MagicMock()
    hass.config_entries.async_forward_entry_setups = capture_forward
    hass.config_entries.async_update_entry = MagicMock()

    captured: dict[str, str] = {}

    def _factory(_hass, _provider, station_id="", config_entry=None):
        captured["station_id"] = station_id
        return coordinator_mock

    with patch(
        "custom_components.fuelcompare_ie.FuelCompareIECoordinator",
        side_effect=_factory,
    ):
        await async_setup_entry(hass, entry)

    return hass, captured["station_id"]


async def test_location_mode_persisted_station_id_short_circuits_at_outer_guard() -> (
    None
):
    """An entry with any truthy persisted station_id (legacy .4f, .5f, manual ID) must keep it byte-for-byte.

    Backward compatibility is provided by the outer ``if not station_id:``
    guard, which short-circuits the whole derivation branch. The precision
    widening only ever applies to entries that have never persisted a
    station_id — for existing entries the persisted value is preserved
    without modification, regardless of its precision.
    """
    provider_key = "at_econtrol"
    persisted_id = f"{provider_key}_53.3454_-6.2480"

    entry = _make_entry(
        provider_key=provider_key,
        station_id=persisted_id,
        data_extra={CONF_LATITUDE: 53.34540123, CONF_LONGITUDE: -6.24801234},
    )

    hass, seen_station_id = await _run_setup_capturing_station_id(entry)

    assert seen_station_id == persisted_id
    # Outer guard short-circuited — no update_entry call.
    hass.config_entries.async_update_entry.assert_not_called()


async def test_location_mode_new_entry_uses_5f_precision_and_persists() -> None:
    """A fresh entry with no persisted station_id must be assigned a .5f-precision id.

    The computed value must be written back into entry.data via
    async_update_entry so subsequent restarts see the same id.
    """
    provider_key = "at_econtrol"

    entry = _make_entry(
        provider_key=provider_key,
        station_id="",
        data_extra={CONF_LATITUDE: 53.34540123, CONF_LONGITUDE: -6.24801234},
    )
    # Strip CONF_STATION_ID entirely so the precision-widening guard fires.
    entry.data = {
        CONF_PROVIDER: provider_key,
        CONF_LATITUDE: 53.34540123,
        CONF_LONGITUDE: -6.24801234,
    }

    hass, seen_station_id = await _run_setup_capturing_station_id(entry)

    expected = f"{provider_key}_53.34540_-6.24801"
    assert seen_station_id == expected
    # Persisted back into entry.data.
    hass.config_entries.async_update_entry.assert_called_once()
    _, kwargs = hass.config_entries.async_update_entry.call_args
    assert kwargs["data"][CONF_STATION_ID] == expected


async def test_location_mode_two_close_stations_get_distinct_ids() -> None:
    """Two new entries within ≈11 m of each other must produce distinct station_ids.

    Pre-fix .4f rounding (≈11 m) collided here; .5f (≈1.1 m) keeps them apart.
    """
    provider_key = "at_econtrol"

    entry_a = _make_entry(provider_key=provider_key, station_id="")
    entry_a.data = {
        CONF_PROVIDER: provider_key,
        CONF_LATITUDE: 53.34541,
        CONF_LONGITUDE: -6.24800,
    }
    entry_b = _make_entry(provider_key=provider_key, station_id="")
    entry_b.data = {
        CONF_PROVIDER: provider_key,
        CONF_LATITUDE: 53.34549,
        CONF_LONGITUDE: -6.24800,
    }

    _, id_a = await _run_setup_capturing_station_id(entry_a)
    _, id_b = await _run_setup_capturing_station_id(entry_b)

    assert id_a != id_b


# ---------------------------------------------------------------------------
# Dead provider (ie_fuelcompare) — removed scraper, loads inert + raises repair
# ---------------------------------------------------------------------------


async def _run_setup(entry):
    """Run async_setup_entry with mocked hass + issue registry; return result.

    Returns (result, created_issues, forwarded) where created_issues captures
    async_create_issue calls and forwarded records async_forward_entry_setups.
    """
    from custom_components.fuelcompare_ie import async_setup_entry

    hass = MagicMock()
    hass.config = MagicMock()
    hass.data = {}
    forwarded: list = []

    async def capture_forward(e, platforms):
        forwarded.append(platforms)

    hass.config_entries = MagicMock()
    hass.config_entries.async_forward_entry_setups = capture_forward

    created_issues: list = []

    def capture_issue(_hass, _domain, issue_id, **kwargs):
        created_issues.append((issue_id, kwargs))

    with patch(
        "custom_components.fuelcompare_ie.async_create_issue",
        side_effect=capture_issue,
    ):
        result = await async_setup_entry(hass, entry)
    return result, created_issues, forwarded, hass


async def test_dead_provider_entry_loads_inert_and_raises_repair() -> None:
    """An ie_fuelcompare entry loads (True), raises the deprecation repair, stays inert."""
    entry = _make_entry(provider_key="ie_fuelcompare", station_id="123")
    result, created_issues, forwarded, hass = await _run_setup(entry)

    assert result is True
    assert len(created_issues) == 1
    issue_id, kwargs = created_issues[0]
    assert issue_id == f"fuelcompare_ie_deprecation_{entry.entry_id}"
    assert kwargs["translation_key"] == "fuelcompare_ie_deprecation"
    # Inert: no coordinator stored, no platforms forwarded.
    assert hass.data.get(
        "fuelcompare_ie", {}
    ) == {} or entry.entry_id not in hass.data.get("fuelcompare_ie", {})
    assert forwarded == []


async def test_keyless_entry_routes_to_dead_path() -> None:
    """A legacy entry with no CONF_PROVIDER resolves to the dead path."""
    entry = MagicMock()
    entry.entry_id = "legacy_entry"
    entry.title = "Legacy Station"
    entry.data = {CONF_STATION_ID: "123"}  # no CONF_PROVIDER key
    entry.options = {}
    entry.async_on_unload = MagicMock()
    entry.add_update_listener = MagicMock(return_value=lambda: None)

    result, created_issues, forwarded, _hass = await _run_setup(entry)

    assert result is True
    assert len(created_issues) == 1
    assert created_issues[0][0] == f"fuelcompare_ie_deprecation_{entry.entry_id}"
    assert forwarded == []


async def test_unknown_provider_raises_config_entry_not_ready() -> None:
    """An unknown provider key fails cleanly with ConfigEntryNotReady."""
    from homeassistant.exceptions import ConfigEntryNotReady

    from custom_components.fuelcompare_ie import async_setup_entry

    entry = _make_entry(provider_key="__nonexistent__", station_id="123")
    hass = MagicMock()
    hass.config = MagicMock()
    hass.data = {}
    hass.config_entries = MagicMock()

    with pytest.raises(ConfigEntryNotReady):
        await async_setup_entry(hass, entry)


async def test_dead_only_entry_unloads_without_keyerror() -> None:
    """A dead-key entry as the sole install unloads cleanly (no KeyError).

    Regression: the dead-key path returns before the live-path setdefault, so
    hass.data[DOMAIN] must still be created at setup top — otherwise
    async_unload_entry's hass.data[DOMAIN].pop(...) raises KeyError for an
    install whose only entry is the dead/legacy one.
    """
    from custom_components.fuelcompare_ie import (
        async_setup_entry,
        async_unload_entry,
    )

    entry = _make_entry(provider_key="ie_fuelcompare", station_id="123")

    hass = MagicMock()
    hass.config = MagicMock()
    hass.data = {}
    hass.config_entries = MagicMock()
    hass.config_entries.async_unload_platforms = AsyncMock(return_value=True)

    deleted: list = []
    with patch(
        "custom_components.fuelcompare_ie.async_create_issue",
        side_effect=lambda *a, **k: None,
    ):
        assert await async_setup_entry(hass, entry) is True
    # hass.data[DOMAIN] must exist even though no coordinator was stored.
    assert "fuelcompare_ie" in hass.data

    with patch(
        "custom_components.fuelcompare_ie.async_delete_issue",
        side_effect=lambda _hass, _domain, issue_id: deleted.append(issue_id),
    ):
        # Must NOT raise KeyError.
        result = await async_unload_entry(hass, entry)

    assert result is True
    assert f"fuelcompare_ie_deprecation_{entry.entry_id}" in deleted


# ---------------------------------------------------------------------------
# Setup-failure repairs nudge (#103): a broken-from-boot entry gets a fresh
# coordinator each ConfigEntryNotReady retry, so the coordinator's own streak
# resets. The hass.data counter survives the retries and raises a repair once
# it crosses STALE_FETCH_INTERVAL_MULTIPLIER.
# ---------------------------------------------------------------------------


def _setup_fail_hass() -> MagicMock:
    """A mock hass whose data dict persists across repeated setup calls."""
    hass = MagicMock()
    hass.config = MagicMock()
    hass.data = {}
    hass.config_entries = MagicMock()
    return hass


async def test_unknown_provider_raises_setup_repair_after_threshold() -> None:
    """Repeated unknown-provider setup failures raise the setup_failed repair
    on the STALE_FETCH_INTERVAL_MULTIPLIER-th attempt, not before."""
    from homeassistant.exceptions import ConfigEntryNotReady

    from custom_components.fuelcompare_ie import async_setup_entry
    from custom_components.fuelcompare_ie.const import STALE_FETCH_INTERVAL_MULTIPLIER

    entry = _make_entry(provider_key="__nonexistent__", station_id="123")
    hass = _setup_fail_hass()

    created: list = []
    with patch(
        "custom_components.fuelcompare_ie.async_create_issue",
        side_effect=lambda _h, _d, issue_id, **k: created.append((issue_id, k)),
    ):
        for attempt in range(1, STALE_FETCH_INTERVAL_MULTIPLIER + 1):
            with pytest.raises(ConfigEntryNotReady):
                await async_setup_entry(hass, entry)
            if attempt < STALE_FETCH_INTERVAL_MULTIPLIER:
                assert created == []  # below threshold: no repair yet

    assert len(created) == 1
    issue_id, kwargs = created[0]
    assert issue_id == f"setup_failed_{entry.entry_id}"
    assert kwargs["translation_key"] == "setup_failed"
    # Unknown key → label falls back to the raw provider key.
    assert kwargs["translation_placeholders"]["provider"] == "__nonexistent__"


async def test_first_refresh_failure_raises_setup_repair_after_threshold() -> None:
    """A provider that resolves but fails its first refresh every retry raises
    the setup_failed repair once the streak crosses the threshold."""
    from homeassistant.exceptions import ConfigEntryNotReady

    from custom_components.fuelcompare_ie import async_setup_entry
    from custom_components.fuelcompare_ie.const import STALE_FETCH_INTERVAL_MULTIPLIER

    entry = _make_entry(provider_key="ie_pumps", station_id="123")
    hass = _setup_fail_hass()

    coordinator_mock = MagicMock()
    coordinator_mock.held_data.return_value = {}
    coordinator_mock.async_config_entry_first_refresh = AsyncMock(
        side_effect=ConfigEntryNotReady("boom")
    )

    created: list = []
    with (
        patch(
            "custom_components.fuelcompare_ie.FuelCompareIECoordinator",
            return_value=coordinator_mock,
        ),
        patch(
            "custom_components.fuelcompare_ie.async_create_issue",
            side_effect=lambda _h, _d, issue_id, **k: created.append((issue_id, k)),
        ),
    ):
        for _ in range(STALE_FETCH_INTERVAL_MULTIPLIER):
            with pytest.raises(ConfigEntryNotReady):
                await async_setup_entry(hass, entry)

    assert [c[0] for c in created] == [f"setup_failed_{entry.entry_id}"]
    assert created[0][1]["translation_key"] == "setup_failed"


async def test_first_refresh_failure_with_held_values_loads_entry() -> None:
    """First poll after a restart fails entirely but values are known from
    before: the entry loads with them instead of staying not-ready, and no
    setup failure is counted."""
    from homeassistant.exceptions import ConfigEntryNotReady

    from custom_components.fuelcompare_ie import async_setup_entry

    entry = _make_entry(provider_key="ie_pumps", station_id="123")
    hass = _setup_fail_hass()

    async def capture_forward(e, platforms):
        return None

    hass.config_entries.async_forward_entry_setups = capture_forward

    coordinator_mock = MagicMock()
    coordinator_mock.held_data.return_value = {"diesel": 1.75}
    coordinator_mock.async_config_entry_first_refresh = AsyncMock(
        side_effect=ConfigEntryNotReady("boom")
    )
    coordinator_mock.provider_capabilities = frozenset()

    with (
        patch(
            "custom_components.fuelcompare_ie.FuelCompareIECoordinator",
            return_value=coordinator_mock,
        ),
        patch("custom_components.fuelcompare_ie._note_setup_failure") as noted,
        patch("custom_components.fuelcompare_ie.async_delete_issue"),
        patch("custom_components.fuelcompare_ie._async_install_card", AsyncMock()),
    ):
        assert await async_setup_entry(hass, entry) is True
    assert coordinator_mock.data == {"diesel": 1.75}
    noted.assert_not_called()


async def test_successful_setup_clears_setup_failure_streak() -> None:
    """After earlier setup failures, a successful load resets the counter and
    deletes the setup_failed repair so a recovered entry goes quiet."""
    from homeassistant.exceptions import ConfigEntryNotReady

    from custom_components.fuelcompare_ie import async_setup_entry
    from custom_components.fuelcompare_ie.const import STALE_FETCH_INTERVAL_MULTIPLIER

    entry = _make_entry(provider_key="ie_pumps", station_id="123")
    hass = _setup_fail_hass()

    async def capture_forward(e, platforms):
        return None

    hass.config_entries.async_forward_entry_setups = capture_forward

    coordinator_mock = MagicMock()
    coordinator_mock.held_data.return_value = {}
    # Fail the threshold times, then succeed.
    coordinator_mock.async_config_entry_first_refresh = AsyncMock(
        side_effect=[ConfigEntryNotReady("boom")] * STALE_FETCH_INTERVAL_MULTIPLIER
        + [None]
    )
    coordinator_mock.provider_capabilities = frozenset()

    deleted: list = []
    with (
        patch(
            "custom_components.fuelcompare_ie.FuelCompareIECoordinator",
            return_value=coordinator_mock,
        ),
        patch(
            "custom_components.fuelcompare_ie.async_create_issue",
            side_effect=lambda *a, **k: None,
        ),
        patch(
            "custom_components.fuelcompare_ie.async_delete_issue",
            side_effect=lambda _h, _d, issue_id: deleted.append(issue_id),
        ),
        patch("custom_components.fuelcompare_ie._async_install_card", AsyncMock()),
    ):
        for _ in range(STALE_FETCH_INTERVAL_MULTIPLIER):
            with pytest.raises(ConfigEntryNotReady):
                await async_setup_entry(hass, entry)
        # The counter is at the threshold now.
        from custom_components.fuelcompare_ie import _SETUP_FAIL_COUNTS_KEY

        counts = hass.data["fuelcompare_ie"][_SETUP_FAIL_COUNTS_KEY]
        assert counts[entry.entry_id] == STALE_FETCH_INTERVAL_MULTIPLIER

        # Next attempt succeeds.
        assert await async_setup_entry(hass, entry) is True
        assert entry.entry_id not in counts  # streak forgotten
        assert f"setup_failed_{entry.entry_id}" in deleted  # repair cleared


async def test_async_remove_entry_clears_orphan_setup_repair() -> None:
    """Removing a broken-from-boot entry clears its setup_failed streak + repair.

    HA does not dispatch async_unload_entry for a never-loaded (SETUP_RETRY)
    entry, so without async_remove_entry the repair would orphan. This drives
    the removal path directly: a counter + issue exist, removal clears both.
    """
    from custom_components.fuelcompare_ie import (
        _SETUP_FAIL_COUNTS_KEY,
        async_remove_entry,
    )

    entry = _make_entry(provider_key="ie_pumps", station_id="123")
    hass = _setup_fail_hass()
    hass.data["fuelcompare_ie"] = {_SETUP_FAIL_COUNTS_KEY: {entry.entry_id: 3}}

    deleted: list = []
    store = MagicMock(async_remove=AsyncMock())
    with (
        patch(
            "custom_components.fuelcompare_ie.async_delete_issue",
            side_effect=lambda _h, _d, issue_id: deleted.append(issue_id),
        ),
        patch("custom_components.fuelcompare_ie.held_store", return_value=store),
    ):
        await async_remove_entry(hass, entry)
    store.async_remove.assert_awaited_once()

    assert entry.entry_id not in hass.data["fuelcompare_ie"][_SETUP_FAIL_COUNTS_KEY]
    assert f"setup_failed_{entry.entry_id}" in deleted


async def test_async_remove_entry_no_domain_bucket_is_safe() -> None:
    """Removal before any setup (no domain bucket) must not raise."""
    from custom_components.fuelcompare_ie import async_remove_entry

    entry = _make_entry(provider_key="ie_pumps", station_id="123")
    hass = _setup_fail_hass()  # hass.data = {} (no DOMAIN key)

    # Must be a no-op, not a KeyError.
    with patch(
        "custom_components.fuelcompare_ie.held_store",
        return_value=MagicMock(async_remove=AsyncMock()),
    ):
        await async_remove_entry(hass, entry)
