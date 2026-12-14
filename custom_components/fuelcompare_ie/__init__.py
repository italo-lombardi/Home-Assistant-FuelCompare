"""The Fuel Compare integration."""

from __future__ import annotations

import hashlib
import inspect
import json
import logging
import re
from pathlib import Path
from typing import Any

from homeassistant.components.http import StaticPathConfig
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryNotReady
from homeassistant.helpers.issue_registry import (
    IssueSeverity,
    async_create_issue,
    async_delete_issue,
)

from .const import (
    CONF_API_KEY,
    CONF_LATITUDE,
    CONF_LONGITUDE,
    CONF_POSTAL_CODE,
    CONF_PROVIDER,
    CONF_RADIUS_KM,
    CONF_SHOW_ON_MAP,
    CONF_STATION_COUNTY,
    CONF_STATION_ID,
    DOMAIN,
    LEGACY_DEAD_PROVIDER,
    STALE_FETCH_INTERVAL_MULTIPLIER,
)
from .coordinator import FuelCompareIECoordinator, held_store
from .providers import PROVIDER_REGISTRY

_LOGGER = logging.getLogger(__name__)

PLATFORMS: list[Platform] = [Platform.SENSOR, Platform.BINARY_SENSOR]

CARD_FILENAME = "fuelcompare-card.js"
CARD_URL = f"/{DOMAIN}/{CARD_FILENAME}"
_CARD_INSTALLED_KEY = "_card_installed"
# Per-entry consecutive setup-failure counts, keyed by entry_id. A config entry
# that is broken from boot gets a fresh coordinator on every ConfigEntryNotReady
# retry, so the coordinator's own _fail_streak resets each time and its stale
# nudge never fires. This counter lives in hass.data (survives the retries) so a
# never-loaded entry still surfaces a repair once it has failed
# STALE_FETCH_INTERVAL_MULTIPLIER times — the same threshold as the live-poll
# nudge. Reset + issue cleared on the first successful setup.
_SETUP_FAIL_COUNTS_KEY = "_setup_fail_counts"


def _setup_issue_id(entry: ConfigEntry) -> str:
    return f"setup_failed_{entry.entry_id}"


def _note_setup_failure(hass: HomeAssistant, entry: ConfigEntry, label: str) -> None:
    """Count a setup failure; raise the repair once it crosses the threshold.

    The counter survives the coordinator rebuild that happens on each
    ConfigEntryNotReady retry (it lives in hass.data, not on the coordinator),
    so an entry broken from boot still gets a visible nudge.
    """
    counts: dict[str, int] = hass.data[DOMAIN].setdefault(_SETUP_FAIL_COUNTS_KEY, {})
    counts[entry.entry_id] = counts.get(entry.entry_id, 0) + 1
    if counts[entry.entry_id] < STALE_FETCH_INTERVAL_MULTIPLIER:
        return
    async_create_issue(
        hass,
        DOMAIN,
        _setup_issue_id(entry),
        is_fixable=False,
        severity=IssueSeverity.WARNING,
        translation_key="setup_failed",
        translation_placeholders={"provider": label, "entry_title": entry.title},
    )


def _clear_setup_failure(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """A successful setup: forget the streak and clear any setup-failed nudge."""
    counts: dict[str, int] = hass.data[DOMAIN].get(_SETUP_FAIL_COUNTS_KEY, {})
    counts.pop(entry.entry_id, None)
    async_delete_issue(hass, DOMAIN, _setup_issue_id(entry))


def _card_version() -> str:
    """Cache-bust key: manifest version + a hash of the card JS content.

    Hashing the JS makes the resource URL change whenever the card file is
    edited, even at the same integration version, so browsers refetch it.
    """
    component = Path(__file__).parent
    version = "0.0.0"
    try:
        with (component / "manifest.json").open() as f:
            version = json.load(f).get("version", "0.0.0")
    except (OSError, ValueError):  # pragma: no cover - manifest always present
        pass
    card = component / "frontend" / CARD_FILENAME
    if card.exists():
        digest = hashlib.md5(card.read_bytes(), usedforsecurity=False).hexdigest()
        return f"{version}-{digest[:8]}"
    return version


async def _async_install_card(hass: HomeAssistant) -> None:
    """Serve the card JS from the component dir and register it as a resource.

    Idempotent and version-gated so concurrent entry setups do not re-run it.
    Wholly best-effort: the bundled card is a convenience, never required for
    the integration to work, so ANY failure here is caught and logged rather
    than allowed to fail entry setup (a user can always add the resource by
    hand). Catching broadly is deliberate for that reason.
    """
    try:
        await _async_install_card_impl(hass)
    except Exception as err:
        _LOGGER.warning(
            "Fuel Compare card could not be installed (%s); add the resource "
            "manually if you want the dashboard card: url %s, type module",
            err,
            CARD_URL,
        )


async def _async_install_card_impl(hass: HomeAssistant) -> None:
    """Register the card static path + Lovelace resource (version-gated)."""
    domain_data = hass.data.setdefault(DOMAIN, {})
    version = await hass.async_add_executor_job(_card_version)
    if domain_data.get(_CARD_INSTALLED_KEY) == version:
        return

    source = Path(__file__).parent / "frontend" / CARD_FILENAME
    if not await hass.async_add_executor_job(source.exists):
        _LOGGER.warning("Fuel Compare card JS not found at %s", source)
        return

    try:
        await hass.http.async_register_static_paths(
            [StaticPathConfig(CARD_URL, str(source), True)]
        )
    except (RuntimeError, ValueError):
        # Already registered (e.g. integration reload) — harmless.
        _LOGGER.debug("Static path %s already registered", CARD_URL)

    await _async_register_lovelace_resource(hass, version)

    # Claim the slot only after every step succeeded, so a failure mid-way
    # (caught by the outer guard) leaves the marker unset and the next entry
    # setup this session retries instead of skipping as "installed".
    domain_data[_CARD_INSTALLED_KEY] = version


async def _async_register_lovelace_resource(hass: HomeAssistant, version: str) -> None:
    """Add or update the card's Lovelace resource (storage-mode dashboards)."""
    resource_url = f"{CARD_URL}?{version}"
    lovelace = hass.data.get("lovelace")
    resources = getattr(lovelace, "resources", None)
    if resources is None:
        # Lovelace not initialised (e.g. YAML-mode dashboards) — nothing to
        # register against; the user adds the resource manually.
        _LOGGER.info(
            "Lovelace resources unavailable; add the card manually: "
            "url %s, type module",
            resource_url,
        )
        return
    if not resources.loaded:
        await resources.async_load()

    existing = [r for r in resources.async_items() if CARD_FILENAME in r.get("url", "")]
    if not existing:
        await resources.async_create_item({"res_type": "module", "url": resource_url})
        _LOGGER.info("Registered %s as a Lovelace resource", resource_url)
        return

    first = existing[0]
    if first.get("url") != resource_url:
        await resources.async_update_item(
            first["id"], {"res_type": "module", "url": resource_url}
        )


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up Fuel Compare from a config entry."""
    # Ensure the domain bucket exists for EVERY entry, including the dead-key
    # early-return path below — otherwise async_unload_entry's
    # hass.data[DOMAIN].pop(...) raises KeyError for an install whose only
    # entry is a dead/legacy ie_fuelcompare one.
    hass.data.setdefault(DOMAIN, {})

    station_id = entry.data.get(CONF_STATION_ID, "")

    # Legacy pre-abstraction entries have no CONF_PROVIDER key; they belong to
    # the now-dead fuelcompare.ie scraper. Resolve them to the dead sentinel so
    # they hit the deprecation path below — never a live provider.
    provider_key = entry.data.get(CONF_PROVIDER, LEGACY_DEAD_PROVIDER)

    # Dead provider (fuelcompare.ie, offline 2026-06-30): the scraper has been
    # removed. Load the entry so it stays visible, surface an ERROR repairs
    # issue telling the user to switch to ie_fuelfinder / ie_pumps, and return
    # without a coordinator or platforms (inert). Return True (not
    # ConfigEntryNotReady) so HA does not retry a permanently-dead provider and
    # the repair stays visible on a loaded entry.
    if provider_key == LEGACY_DEAD_PROVIDER:
        async_create_issue(
            hass,
            DOMAIN,
            f"fuelcompare_ie_deprecation_{entry.entry_id}",
            is_fixable=False,
            severity=IssueSeverity.ERROR,
            translation_key="fuelcompare_ie_deprecation",
            translation_placeholders={"entry_title": entry.title},
        )
        await _async_install_card(hass)
        return True

    # Location-mode providers (DE, FR, ES, PT, AT, IT, SI, GB, AU) have no
    # station picker in config_flow, so station_id is always "".  An empty
    # station_id produces an invalid HA entity unique_id.  Generate a stable
    # substitute from the rounded lat/lng stored in entry.data so the device
    # registry entry is stable across restarts.  Include provider_key to
    # prevent ID collisions when two providers share the same coordinates.
    #
    # Backward compatibility for ``.4f``-rounded IDs (≈11 m) written by
    # earlier versions: such entries have a truthy persisted CONF_STATION_ID,
    # so the outer ``if not station_id:`` guard short-circuits and their id
    # is preserved byte-for-byte (no migration).  Only entries that have
    # never persisted a station_id reach this branch — for them we use ``.5f``
    # (≈1.1 m) precision so two distinct nearby stations using the same
    # provider do not collide, then write the computed value back into
    # entry.data so subsequent restarts reuse the same id.
    if not station_id:
        _lat = entry.data.get(CONF_LATITUDE)
        _lng = entry.data.get(CONF_LONGITUDE)
        if _lat is not None and _lng is not None:
            station_id = f"{provider_key}_{_lat:.5f}_{_lng:.5f}"
            # Safe to mutate entry.data here: async_setup_entry runs before
            # any update listeners are registered for this entry, so the
            # async_update_entry call cannot re-enter setup.
            hass.config_entries.async_update_entry(
                entry,
                data={**entry.data, CONF_STATION_ID: station_id},
            )
    if not station_id:
        station_id = entry.entry_id

    provider_cls = PROVIDER_REGISTRY.get(provider_key)
    if provider_cls is None:
        # No silent default: an unknown provider key fails cleanly rather than
        # being substituted for another provider the user never chose. Count it
        # toward the setup-failed nudge (label falls back to the raw key since
        # no provider class resolved) and re-raise so HA retries.
        _note_setup_failure(hass, entry, provider_key)
        raise ConfigEntryNotReady(f"Unknown provider {provider_key!r}")

    # Pass county to providers that support county_search mode.
    # Pass api_key to providers that require authentication (key or login).
    # Pass lat/lng/radius to providers that support geo-filtering.
    # Use inspect to avoid TypeError on providers whose __init__ doesn't accept these params.
    county = entry.data.get(CONF_STATION_COUNTY)
    # API key is stored in entry.options (not entry.data) for security; fall back
    # to entry.data for entries created before this change was introduced.
    # Use is-not-None check — empty string ("") is a deliberate key clear and must NOT
    # fall back to entry.data.  A truthy check would revert a cleared key to the old value.
    _api_key_options = entry.options.get(CONF_API_KEY)
    api_key = (
        _api_key_options
        if _api_key_options is not None
        else entry.data.get(CONF_API_KEY)
    )
    latitude = entry.data.get(CONF_LATITUDE)
    longitude = entry.data.get(CONF_LONGITUDE)
    _radius_options = entry.options.get(CONF_RADIUS_KM)
    radius_km = (
        _radius_options
        if _radius_options is not None
        else entry.data.get(CONF_RADIUS_KM)
    )
    sig = inspect.signature(provider_cls.__init__)
    kwargs: dict[str, Any] = {}
    has_var_kwargs = any(
        p.kind == inspect.Parameter.VAR_KEYWORD for p in sig.parameters.values()
    )
    if county and (has_var_kwargs or "county" in sig.parameters):
        kwargs["county"] = county
    # postal_code: use NEEDS_POSTAL_CODE ClassVar (inspect.signature breaks for **kwargs).
    if getattr(provider_cls, "NEEDS_POSTAL_CODE", False):
        postal_code = entry.data.get(CONF_POSTAL_CODE)
        if (
            not postal_code
            and county
            and bool(re.fullmatch(r"\d+", str(county)))
            and CONF_POSTAL_CODE
            not in entry.data  # county key holds a numeric postal code (old entries pre-CONF_POSTAL_CODE); don't double-treat it
        ):
            postal_code = county
        if postal_code:
            kwargs["postal_code"] = postal_code
    # prefecture_id: for gr_fuelgov — station_id stores the prefecture numeric id.
    # Capture the raw entry value BEFORE any lat/lng fallback overwrites station_id.
    raw_station_id = entry.data.get(CONF_STATION_ID, "")
    if ("prefecture_id" in sig.parameters or has_var_kwargs) and raw_station_id:
        try:
            kwargs["prefecture_id"] = int(raw_station_id)
        except (ValueError, TypeError):
            # Only a provider that declares prefecture_id (gr_fuelgov) expects
            # a numeric station_id; for **kwargs providers (e.g. be_mazout's
            # "BE") a non-numeric id is normal, so stay quiet.
            if "prefecture_id" in sig.parameters:
                _LOGGER.warning(
                    "Could not parse prefecture_id from station_id %r for provider %r",
                    raw_station_id,
                    provider_key,
                )
    # Use is-not-None check: empty string ("") is a deliberate key clear and
    # must still be passed through rather than silently skipped.
    if api_key is not None and (
        getattr(provider_cls, "REQUIRES_API_KEY", False)
        or getattr(provider_cls, "REQUIRES_LOGIN", False)
    ):
        kwargs["api_key"] = api_key
    if latitude is not None and (has_var_kwargs or "latitude" in sig.parameters):
        kwargs["latitude"] = latitude
    if longitude is not None and (has_var_kwargs or "longitude" in sig.parameters):
        kwargs["longitude"] = longitude
    if radius_km is not None and (has_var_kwargs or "radius_km" in sig.parameters):
        kwargs["radius_km"] = radius_km
    if kwargs:
        provider = provider_cls(station_id, **kwargs)
    else:
        provider = provider_cls(station_id)
    coordinator = FuelCompareIECoordinator(
        hass, provider, station_id, config_entry=entry
    )

    try:
        await coordinator.async_config_entry_first_refresh()
    except ConfigEntryNotReady:
        held = coordinator.held_data()
        if not held:
            # First poll failed and nothing is known yet: the entry will not
            # load this cycle. Count it so a persistently broken-from-boot
            # entry (each retry rebuilds the coordinator and resets its streak)
            # still surfaces a repair.
            _note_setup_failure(hass, entry, provider.LABEL)
            raise
        # First poll after a restart failed, but values are known from before:
        # load with them (Data Fetch Problem stays on, last_update_success is
        # False) and keep polling on the normal interval, like any failed poll.
        _LOGGER.warning(
            "First poll for %s failed; showing the last known values", entry.title
        )
        coordinator.data = held

    hass.data[DOMAIN][entry.entry_id] = coordinator
    # Loaded cleanly — drop any setup-failure streak/repair from earlier retries.
    _clear_setup_failure(hass, entry)

    # Warn users of ie_pumps that TLS certificate verification is disabled.
    if provider_key == "ie_pumps":
        async_create_issue(
            hass,
            DOMAIN,
            f"ie_pumps_tls_disabled_{entry.entry_id}",
            is_fixable=False,
            severity=IssueSeverity.WARNING,
            translation_key="ie_pumps_tls_disabled",
            translation_placeholders={"entry_title": entry.title},
        )

    # Build platform list — always sensor + binary_sensor; add device_tracker
    # when show_on_map is enabled and the provider exposes lat/lon data.
    caps = provider.CAPABILITIES
    platforms = list(PLATFORMS)
    if (
        entry.options.get(CONF_SHOW_ON_MAP)
        and "latitude" in caps
        and "longitude" in caps
    ):
        platforms.append(Platform.DEVICE_TRACKER)

    await hass.config_entries.async_forward_entry_setups(entry, platforms)

    # Reload when options change (e.g. radius, api_key) so the new values take effect.
    async def _reload_entry(h: HomeAssistant, e: ConfigEntry) -> None:
        e.async_schedule_reload()

    entry.async_on_unload(entry.add_update_listener(_reload_entry))

    await _async_install_card(hass)

    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload a config entry."""
    platforms_to_unload = list(PLATFORMS)
    # Use the live coordinator's caps — same source as async_setup_entry used,
    # avoids a stale re-lookup when provider_key is unknown/removed.
    coordinator = hass.data.get(DOMAIN, {}).get(entry.entry_id)
    if coordinator is not None:
        live_caps = coordinator.provider_capabilities
    else:
        provider_key = entry.data.get(CONF_PROVIDER, LEGACY_DEAD_PROVIDER)
        provider_cls = PROVIDER_REGISTRY.get(provider_key)
        live_caps = provider_cls.CAPABILITIES if provider_cls else frozenset()
    if (
        entry.options.get(CONF_SHOW_ON_MAP)
        and "latitude" in live_caps
        and "longitude" in live_caps
    ):
        platforms_to_unload.append(Platform.DEVICE_TRACKER)
    unload_ok = await hass.config_entries.async_unload_platforms(
        entry, platforms_to_unload
    )
    if unload_ok:
        hass.data[DOMAIN].pop(entry.entry_id, None)
        # Only delete repair issues when the entry actually unloaded; if unload
        # failed the entry stays loaded and the issue should remain visible.
        async_delete_issue(hass, DOMAIN, f"fuelcompare_ie_deprecation_{entry.entry_id}")
        async_delete_issue(hass, DOMAIN, f"ie_pumps_tls_disabled_{entry.entry_id}")
        async_delete_issue(hass, DOMAIN, f"provider_stale_{entry.entry_id}")
        _clear_setup_failure(hass, entry)
        # When the last config entry is gone, forget the card-install marker so
        # a future entry re-registers the resource (version may have changed).
        remaining = [
            e
            for e in hass.config_entries.async_entries(DOMAIN)
            if e.entry_id != entry.entry_id
        ]
        if not remaining:
            hass.data[DOMAIN].pop(_CARD_INSTALLED_KEY, None)

    return unload_ok


async def async_remove_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Clean up when a config entry is removed.

    HA's async_unload_entry is NOT dispatched for an entry that never reached
    LOADED (e.g. one stuck in SETUP_RETRY — broken from boot): the core cancels
    the retry and returns early. So a user who removes such a station would
    leave its setup_failed repair orphaned (pointing at a station that no longer
    exists) until the next restart. async_remove_entry runs on removal
    regardless of load state, so clear the setup-failure streak + repair here.
    """
    if DOMAIN in hass.data:
        _clear_setup_failure(hass, entry)
    # Values held across partial failures are persisted per entry; drop them.
    await held_store(hass, entry.entry_id).async_remove()
