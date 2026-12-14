"""Tests for FuelCompareIECoordinator.

The coordinator is provider-agnostic — it delegates fetching to a BaseProvider
and normalizes errors into UpdateFailed. These tests drive it with a minimal
stub/mocked provider rather than any concrete (now-removed) scraper.
"""

from __future__ import annotations

import datetime
import logging
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from aiohttp import ClientError
from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import UpdateFailed

from custom_components.fuelcompare_ie.coordinator import FuelCompareIECoordinator
from custom_components.fuelcompare_ie.providers.base import (
    BaseProvider,
    ProviderError,
    StationData,
)


class _StubProvider(BaseProvider):
    """Minimal provider whose async_fetch returns canned data or raises."""

    COUNTRY = "XX"
    PROVIDER_KEY = "xx_stub"
    LABEL = "Stub Provider"
    CAPABILITIES: frozenset = frozenset({"unleaded", "diesel"})

    def __init__(
        self,
        station_id: str = "s1",
        *,
        data: StationData | None = None,
        error: Exception | None = None,
    ) -> None:
        self._station_id = station_id
        self._data = data if data is not None else {"unleaded": 1.85, "diesel": 1.75}
        self._error = error

    async def async_fetch(self, session, station_id) -> StationData:
        if self._error is not None:
            raise self._error
        return self._data

    async def async_fetch_station_name(self, session, station_id):
        return None


def _coordinator(
    hass: HomeAssistant, provider: BaseProvider
) -> FuelCompareIECoordinator:
    return FuelCompareIECoordinator(hass, provider, provider._station_id)


def _patched_session():
    return patch(
        "custom_components.fuelcompare_ie.coordinator.async_get_clientsession",
        return_value=MagicMock(),
    )


# ---------------------------------------------------------------------------
# Update cycle — success
# ---------------------------------------------------------------------------


async def test_update_returns_provider_data(hass: HomeAssistant) -> None:
    """A successful fetch returns the provider's StationData verbatim."""
    expected = {"unleaded": 1.85, "diesel": 1.75}
    coordinator = _coordinator(hass, _StubProvider("12345", data=expected))
    with _patched_session():
        data = await coordinator._async_update_data()
    assert data == expected


async def test_station_id_attribute(hass: HomeAssistant) -> None:
    """The coordinator exposes the station_id it was constructed with."""
    coordinator = _coordinator(hass, _StubProvider("12345"))
    assert coordinator.station_id == "12345"


async def test_last_successful_fetch_starts_none(hass: HomeAssistant) -> None:
    """Coordinator starts with last_successful_fetch = None."""
    coordinator = _coordinator(hass, _StubProvider("12345"))
    assert coordinator.last_successful_fetch is None


async def test_last_successful_fetch_stamped_on_success(hass: HomeAssistant) -> None:
    """A successful fetch stamps last_successful_fetch with the current UTC time."""
    coordinator = _coordinator(hass, _StubProvider("12345"))
    fixed_now = datetime.datetime(2026, 6, 8, 12, 0, 0, tzinfo=datetime.timezone.utc)
    with (
        _patched_session(),
        patch(
            "custom_components.fuelcompare_ie.coordinator.dt_util.utcnow",
            return_value=fixed_now,
        ),
    ):
        await coordinator._async_update_data()
    assert coordinator.last_successful_fetch == fixed_now


async def test_last_successful_fetch_unchanged_on_failure(
    hass: HomeAssistant,
) -> None:
    """A failed fetch does not advance last_successful_fetch."""
    coordinator = _coordinator(
        hass, _StubProvider("12345", error=ClientError("network error"))
    )
    prior = datetime.datetime(2026, 1, 1, 0, 0, 0, tzinfo=datetime.timezone.utc)
    coordinator.last_successful_fetch = prior
    with _patched_session(), pytest.raises(UpdateFailed):
        await coordinator._async_update_data()
    assert coordinator.last_successful_fetch is prior


# ---------------------------------------------------------------------------
# Update cycle — error normalization
# ---------------------------------------------------------------------------


async def test_client_error_becomes_update_failed(hass: HomeAssistant) -> None:
    """A ClientError from the provider is normalized to UpdateFailed."""
    coordinator = _coordinator(hass, _StubProvider("12345", error=ClientError("boom")))
    with _patched_session(), pytest.raises(UpdateFailed, match="Error communicating"):
        await coordinator._async_update_data()


async def test_update_failed_is_reraised(hass: HomeAssistant) -> None:
    """An UpdateFailed raised by the provider propagates unchanged."""
    coordinator = _coordinator(
        hass, _StubProvider("12345", error=UpdateFailed("already failed"))
    )
    with _patched_session(), pytest.raises(UpdateFailed, match="already failed"):
        await coordinator._async_update_data()


async def test_generic_exception_becomes_update_failed(hass: HomeAssistant) -> None:
    """Any other exception is normalized to UpdateFailed with the class name."""
    coordinator = _coordinator(hass, _StubProvider("12345", error=ValueError("weird")))
    with (
        _patched_session(),
        pytest.raises(UpdateFailed, match="Unexpected error: ValueError"),
    ):
        await coordinator._async_update_data()


# ---------------------------------------------------------------------------
# Metadata properties
# ---------------------------------------------------------------------------


async def test_metadata_properties(hass: HomeAssistant) -> None:
    """provider_* properties and the station-page URL delegate to the provider."""
    provider = MagicMock()
    provider.PROVIDER_KEY = "meta_test"
    provider.POLL_INTERVAL_SECONDS = 300
    provider.CAPABILITIES = frozenset({"unleaded"})
    provider.LABEL = "Meta Label"
    provider.COUNTRY = "XX"
    provider.CURRENCY = "£"
    provider.TIMEZONE = "Australia/Perth"
    provider.get_station_page_url = MagicMock(return_value="https://example.com/s1")

    coordinator = FuelCompareIECoordinator(hass, provider, "s1")
    assert coordinator.provider_capabilities == frozenset({"unleaded"})
    assert coordinator.provider_label == "Meta Label"
    assert coordinator.provider_key == "meta_test"
    assert coordinator.provider_country == "XX"
    assert coordinator.provider_currency == "£"
    assert coordinator.provider_timezone == "Australia/Perth"
    assert coordinator.get_provider_station_page_url("s1") == "https://example.com/s1"


async def test_async_shutdown(hass: HomeAssistant) -> None:
    """async_shutdown chains to the base implementation without error."""
    coordinator = _coordinator(hass, _StubProvider("12345"))
    await coordinator.async_shutdown()


# ---------------------------------------------------------------------------
# providers/__init__.py — get_provider_or_default RuntimeError (lines 95-100)
# ---------------------------------------------------------------------------


def test_get_provider_or_default_raises_when_both_missing() -> None:
    """get_provider_or_default raises RuntimeError when both keys are absent."""
    from custom_components.fuelcompare_ie.providers import get_provider_or_default

    with pytest.raises(RuntimeError, match="No provider found"):
        get_provider_or_default("nonexistent_key_xyz", "also_nonexistent_xyz")


# ---------------------------------------------------------------------------
# base.py — __init_subclass__ enforcement (lines 303, 312) and
#           async_list_stations default (line 372)
# ---------------------------------------------------------------------------


def test_base_provider_subclass_missing_attr_raises() -> None:
    """Defining a concrete BaseProvider without COUNTRY raises TypeError."""
    from custom_components.fuelcompare_ie.providers.base import BaseProvider

    with pytest.raises(TypeError, match="must define class attribute"):

        class _BadProvider(BaseProvider):
            # Missing COUNTRY, PROVIDER_KEY, LABEL
            CAPABILITIES: frozenset = frozenset()

            async def async_fetch(self, session, station_id):
                return {}

            async def async_fetch_station_name(self, session, station_id):
                return None


def test_base_provider_unknown_capability_raises() -> None:
    """Defining a BaseProvider with unknown CAPABILITIES key raises TypeError."""
    from custom_components.fuelcompare_ie.providers.base import BaseProvider

    with pytest.raises(TypeError, match="unknown keys"):

        class _BadCapProvider(BaseProvider):
            COUNTRY = "XX"
            PROVIDER_KEY = "xx_bad_cap"
            LABEL = "Bad Cap Test"
            CAPABILITIES: frozenset = frozenset({"nonexistent_capability_xyz_abc"})

            async def async_fetch(self, session, station_id):
                return {}

            async def async_fetch_station_name(self, session, station_id):
                return None


async def test_base_provider_async_list_stations_default_returns_empty() -> None:
    """Default async_list_stations implementation returns []."""
    from custom_components.fuelcompare_ie.providers.base import BaseProvider

    class _MinimalProvider(BaseProvider):
        COUNTRY = "XX"
        PROVIDER_KEY = "xx_minimal_test"
        LABEL = "Minimal Test"
        CAPABILITIES: frozenset = frozenset()

        def __init__(self, station_id: str) -> None:
            self._station_id = station_id

        async def async_fetch(self, session, station_id):
            return {}

        async def async_fetch_station_name(self, session, station_id):
            return None

    provider = _MinimalProvider("123")
    result = await provider.async_list_stations(MagicMock())
    assert result == []


def test_base_provider_forbidden_capability_raises() -> None:
    """Defining a BaseProvider with a forbidden CAPABILITIES key raises TypeError."""
    from custom_components.fuelcompare_ie.providers.base import BaseProvider

    with pytest.raises(TypeError, match="forbidden keys"):

        class _ForbiddenCapProvider(BaseProvider):
            COUNTRY = "XX"
            PROVIDER_KEY = "xx_forbidden_cap"
            LABEL = "Forbidden Cap Test"
            CAPABILITIES: frozenset = frozenset({"source_station_id"})

            async def async_fetch(self, session, station_id):
                return {}

            async def async_fetch_station_name(self, session, station_id):
                return None


def test_base_provider_location_search_without_async_list_stations_raises() -> None:
    """Non-manual_id provider that omits async_list_stations raises TypeError."""
    from custom_components.fuelcompare_ie.providers.base import BaseProvider

    with pytest.raises(TypeError, match="must override async_list_stations"):

        class _MissingListProvider(BaseProvider):
            COUNTRY = "XX"
            PROVIDER_KEY = "xx_missing_list"
            LABEL = "Missing List Test"
            STATION_LOOKUP_MODE = "location_search"
            CAPABILITIES: frozenset = frozenset()

            async def async_fetch(self, session, station_id):
                return {}

            async def async_fetch_station_name(self, session, station_id):
                return None


# ---------------------------------------------------------------------------
# CURRENCY ClassVar enforcement — non-EUR providers must override the default
# ---------------------------------------------------------------------------


def test_get_provider_or_default_returns_cls_when_primary_key_found() -> None:
    """get_provider_or_default returns the provider class when the primary key exists."""
    from custom_components.fuelcompare_ie.providers import (
        PROVIDER_REGISTRY,
        get_provider_or_default,
    )

    primary_key = next(iter(PROVIDER_REGISTRY))
    result = get_provider_or_default(primary_key, "also_nonexistent_xyz")

    assert result is PROVIDER_REGISTRY[primary_key]


def test_get_provider_or_default_returns_cls_when_only_default_key_found() -> None:
    """get_provider_or_default falls back to default_key and returns that provider class."""
    from custom_components.fuelcompare_ie.providers import (
        PROVIDER_REGISTRY,
        get_provider_or_default,
    )

    default_key = next(iter(PROVIDER_REGISTRY))
    result = get_provider_or_default("nonexistent_key_xyz", default_key)

    assert result is PROVIDER_REGISTRY[default_key]


def test_non_eur_providers_override_currency() -> None:
    """All non-EUR providers declare a CURRENCY override (not the '€' default)."""
    from custom_components.fuelcompare_ie.providers import PROVIDER_REGISTRY

    # Countries that use EUR as their official currency (CURRENCY should be "€").
    # AL is included: al_fuel.py reports prices in EUR/litre (cargopedia.net source),
    # though Albania's national currency is ALL (lek).
    _EUR_COUNTRIES = {
        "AD",
        "AL",
        "AT",
        "BE",
        "DE",
        "EU",
        "FI",
        "FR",
        "GR",
        "HR",
        "IE",
        "IT",
        "LT",
        "LU",
        "MD",
        "ME",
        "MT",
        "NL",
        "PT",
        "SI",
        "ES",
    }

    for key, cls in PROVIDER_REGISTRY.items():
        currency = getattr(cls, "CURRENCY", "€")
        if cls.COUNTRY not in _EUR_COUNTRIES:
            assert currency != "€", (
                f"Provider {key} (COUNTRY={cls.COUNTRY}) appears to be non-EUR "
                f"but uses the default '€' CURRENCY. Override CURRENCY ClassVar."
            )


# ---------------------------------------------------------------------------
# M-25: ProviderError propagation and full lifecycle tests
# ---------------------------------------------------------------------------


async def test_provider_error_raises_update_failed(hass: HomeAssistant) -> None:
    """ProviderError raised by the provider results in UpdateFailed from the coordinator.

    The UpdateFailed message intentionally carries only the exception class
    name — the original error text is logged at WARNING level so operators
    can still see it, but it is not surfaced to HA's repairs UI where it
    could leak provider-supplied content (URLs, payload snippets, etc.).
    """

    provider = MagicMock()
    provider.PROVIDER_KEY = "test_provider"
    provider.POLL_INTERVAL_SECONDS = 300
    provider.async_fetch = AsyncMock(side_effect=ProviderError("station not found"))

    coordinator = FuelCompareIECoordinator(hass, provider, "12345")

    with (
        patch(
            "custom_components.fuelcompare_ie.coordinator.async_get_clientsession",
            return_value=MagicMock(),
        ),
        pytest.raises(UpdateFailed, match="Provider error: "),
    ):
        await coordinator._async_update_data()


async def test_provider_error_message_is_surfaced(
    hass: HomeAssistant, caplog: pytest.LogCaptureFixture
) -> None:
    """ProviderError text is surfaced to UpdateFailed for actionable repairs UI.

    Providers are responsible for keeping ProviderError messages free of
    secrets (API keys, tokens) — they may include endpoint URLs, parameter
    names, and human-readable causes. The coordinator caps very long messages
    to prevent UI flooding but otherwise passes the text through verbatim.
    """

    msg = "Country code 'XX' not found in EC Oil Bulletin data"
    provider = MagicMock()
    provider.PROVIDER_KEY = "test_provider"
    provider.POLL_INTERVAL_SECONDS = 300
    provider.async_fetch = AsyncMock(side_effect=ProviderError(msg))

    coordinator = FuelCompareIECoordinator(hass, provider, "12345")

    with (
        patch(
            "custom_components.fuelcompare_ie.coordinator.async_get_clientsession",
            return_value=MagicMock(),
        ),
        caplog.at_level(logging.WARNING),
        pytest.raises(UpdateFailed) as exc_info,
    ):
        await coordinator._async_update_data()

    assert str(exc_info.value) == f"Provider error: {msg}"
    assert msg in caplog.text


async def test_provider_error_message_truncated_if_too_long(
    hass: HomeAssistant,
) -> None:
    """Very long ProviderError text is truncated to keep UI usable."""

    msg = "x" * 500
    provider = MagicMock()
    provider.PROVIDER_KEY = "test_provider"
    provider.POLL_INTERVAL_SECONDS = 300
    provider.async_fetch = AsyncMock(side_effect=ProviderError(msg))

    coordinator = FuelCompareIECoordinator(hass, provider, "12345")

    with (
        patch(
            "custom_components.fuelcompare_ie.coordinator.async_get_clientsession",
            return_value=MagicMock(),
        ),
        pytest.raises(UpdateFailed) as exc_info,
    ):
        await coordinator._async_update_data()

    surfaced = str(exc_info.value)
    assert surfaced.startswith("Provider error: ")
    assert surfaced.endswith("...")
    assert len(surfaced) <= 260


async def test_full_lifecycle_async_refresh(hass: HomeAssistant) -> None:
    """_async_update_data() returns StationData and coordinator.data is updated on refresh."""
    expected: dict = {
        "unleaded": 1.85,
        "diesel": 1.75,
        "tablename": "circle_k",
        "county": "Dublin",
    }

    provider = MagicMock()
    provider.PROVIDER_KEY = "test_provider"
    provider.POLL_INTERVAL_SECONDS = 300
    provider.async_fetch = AsyncMock(return_value=expected)

    coordinator = FuelCompareIECoordinator(hass, provider, "12345")

    with patch(
        "custom_components.fuelcompare_ie.coordinator.async_get_clientsession",
        return_value=MagicMock(),
    ):
        # Call _async_update_data directly to avoid scheduling a recurring timer
        # that would leave a lingering handle in the event loop.
        data = await coordinator._async_update_data()

    assert data == expected


def test_base_provider_bad_station_page_url_template_raises() -> None:
    """Defining a provider with STATION_PAGE_URL_TEMPLATE missing {station_id} raises TypeError."""
    from custom_components.fuelcompare_ie.providers.base import BaseProvider

    with pytest.raises(TypeError, match="must contain.*station_id"):

        class _BadTemplateProvider(BaseProvider):
            COUNTRY = "XX"
            PROVIDER_KEY = "xx_bad_template_test"
            LABEL = "Bad Template Test"
            CAPABILITIES: frozenset = frozenset()
            STATION_PAGE_URL_TEMPLATE: str = "https://example.com/station/{id}"

            async def async_fetch(self, session, station_id):
                return {}

            async def async_fetch_station_name(self, session, station_id):
                return None


# ---------------------------------------------------------------------------
# Price-change events + staleness
# ---------------------------------------------------------------------------


async def test_price_change_fires_event(hass: HomeAssistant) -> None:
    """A changed fuel price between polls fires one price-changed event."""
    from pytest_homeassistant.common import async_capture_events

    from custom_components.fuelcompare_ie.const import EVENT_PRICE_CHANGED

    coordinator = _coordinator(
        hass,
        _StubProvider("1", data={"unleaded": 1.90, "diesel": 1.75, "name": "Shell X"}),
    )
    coordinator.data = {"unleaded": 1.85, "diesel": 1.75}  # prior poll
    events = async_capture_events(hass, EVENT_PRICE_CHANGED)
    with _patched_session():
        await coordinator._async_update_data()
    await hass.async_block_till_done()
    assert len(events) == 1
    payload = events[0].data
    assert payload["fuel_type"] == "unleaded"
    assert payload["station_name"] == "Shell X"
    assert payload["old_price"] == 1.85
    assert payload["new_price"] == 1.90


async def test_no_event_when_prices_unchanged(hass: HomeAssistant) -> None:
    from pytest_homeassistant.common import async_capture_events

    from custom_components.fuelcompare_ie.const import EVENT_PRICE_CHANGED

    coordinator = _coordinator(
        hass, _StubProvider("1", data={"unleaded": 1.85, "diesel": 1.75})
    )
    coordinator.data = {"unleaded": 1.85, "diesel": 1.75}
    events = async_capture_events(hass, EVENT_PRICE_CHANGED)
    with _patched_session():
        await coordinator._async_update_data()
    await hass.async_block_till_done()
    assert events == []


async def test_no_event_on_none_prices(hass: HomeAssistant) -> None:
    """A fuel going to/from None is not treated as a price change."""
    from pytest_homeassistant.common import async_capture_events

    from custom_components.fuelcompare_ie.const import EVENT_PRICE_CHANGED

    coordinator = _coordinator(
        hass, _StubProvider("1", data={"unleaded": None, "diesel": 1.75})
    )
    coordinator.data = {"unleaded": 1.85, "diesel": 1.75}
    events = async_capture_events(hass, EVENT_PRICE_CHANGED)
    with _patched_session():
        await coordinator._async_update_data()
    await hass.async_block_till_done()
    assert events == []


async def test_no_event_on_first_poll(hass: HomeAssistant) -> None:
    """With no prior data, the first poll fires nothing."""
    from pytest_homeassistant.common import async_capture_events

    from custom_components.fuelcompare_ie.const import EVENT_PRICE_CHANGED

    coordinator = _coordinator(hass, _StubProvider("1", data={"unleaded": 1.85}))
    events = async_capture_events(hass, EVENT_PRICE_CHANGED)
    with _patched_session():
        await coordinator._async_update_data()
    await hass.async_block_till_done()
    assert events == []


async def test_is_stale_false_before_first_fetch(hass: HomeAssistant) -> None:
    coordinator = _coordinator(hass, _StubProvider("1"))
    assert coordinator.is_stale is False


async def test_is_stale_false_when_recent(hass: HomeAssistant) -> None:
    import homeassistant.util.dt as dt_util

    coordinator = _coordinator(hass, _StubProvider("1"))
    coordinator.last_successful_fetch = dt_util.utcnow()
    assert coordinator.is_stale is False


async def test_is_stale_true_when_old(hass: HomeAssistant) -> None:
    import homeassistant.util.dt as dt_util

    coordinator = _coordinator(hass, _StubProvider("1"))
    coordinator.last_successful_fetch = dt_util.utcnow() - datetime.timedelta(days=30)
    assert coordinator.is_stale is True


async def test_is_stale_false_when_no_interval(hass: HomeAssistant) -> None:
    import homeassistant.util.dt as dt_util

    coordinator = _coordinator(hass, _StubProvider("1"))
    coordinator.update_interval = None
    coordinator.last_successful_fetch = dt_util.utcnow() - datetime.timedelta(days=30)
    assert coordinator.is_stale is False


# ── stale-provider repairs nudge ─────────────────────────────────────────────


def _failing_coordinator(hass):
    """Coordinator whose provider always raises → every poll fails."""
    provider = MagicMock()
    provider.PROVIDER_KEY = "test_provider"
    provider.LABEL = "Test Provider"
    provider.POLL_INTERVAL_SECONDS = 300
    provider.async_fetch = AsyncMock(side_effect=ProviderError("upstream down"))
    entry = MagicMock()
    entry.entry_id = "entry1"
    entry.title = "Test Station"
    return FuelCompareIECoordinator(hass, provider, "s1", config_entry=entry)


async def _poll_fail(coordinator):
    with (
        patch(
            "custom_components.fuelcompare_ie.coordinator.async_get_clientsession",
            return_value=MagicMock(),
        ),
        pytest.raises(UpdateFailed),
    ):
        await coordinator._async_update_data()


async def test_stale_nudge_raised_after_threshold_failures(hass: HomeAssistant) -> None:
    """A repairs issue is raised only once the failure streak reaches the
    STALE_FETCH_INTERVAL_MULTIPLIER threshold (3), not before."""
    coordinator = _failing_coordinator(hass)
    with (
        patch(
            "custom_components.fuelcompare_ie.coordinator.async_create_issue"
        ) as create,
        patch("custom_components.fuelcompare_ie.coordinator.async_delete_issue"),
    ):
        await _poll_fail(coordinator)  # 1
        await _poll_fail(coordinator)  # 2
        assert create.call_count == 0  # below threshold → no nudge
        await _poll_fail(coordinator)  # 3 → threshold
        assert create.call_count == 1
        assert create.call_args.args[2] == "provider_stale_entry1"
        ph = create.call_args.kwargs["translation_placeholders"]
        assert ph["provider"] == "Test Provider"
        assert ph["entry_title"] == "Test Station"


async def test_stale_nudge_cleared_on_recovery(hass: HomeAssistant) -> None:
    """A successful poll resets the streak and deletes the nudge."""
    coordinator = _failing_coordinator(hass)
    with (
        patch("custom_components.fuelcompare_ie.coordinator.async_create_issue"),
        patch(
            "custom_components.fuelcompare_ie.coordinator.async_delete_issue"
        ) as delete,
    ):
        await _poll_fail(coordinator)
        await _poll_fail(coordinator)
        await _poll_fail(coordinator)  # issue raised, streak=3
        coordinator._provider.async_fetch = AsyncMock(return_value={"unleaded": 1.5})
        with patch(
            "custom_components.fuelcompare_ie.coordinator.async_get_clientsession",
            return_value=MagicMock(),
        ):
            await coordinator._async_update_data()
        assert coordinator._fail_streak == 0
        assert any(c.args[2] == "provider_stale_entry1" for c in delete.call_args_list)


# ---------------------------------------------------------------------------
# Partial failures: hold the last value (prices ≤ HOLD_PRICE_POLLS, rest kept)
# ---------------------------------------------------------------------------


def _at(seconds: float):
    return patch(
        "custom_components.fuelcompare_ie.coordinator.dt_util.utcnow",
        return_value=datetime.datetime(2026, 12, 14, tzinfo=datetime.timezone.utc)
        + datetime.timedelta(seconds=seconds),
    )


async def test_partial_failure_holds_price_up_to_five_polls(
    hass: HomeAssistant,
) -> None:
    """A price missing from a successful poll keeps its last value for at most
    HOLD_PRICE_POLLS poll intervals, then goes unavailable (None)."""
    from custom_components.fuelcompare_ie.const import HOLD_PRICE_POLLS

    provider = _StubProvider(data={"unleaded": 1.85, "diesel": 1.75})
    coordinator = _coordinator(hass, provider)
    interval = provider.POLL_INTERVAL_SECONDS
    with _patched_session(), _at(0):
        await coordinator._async_update_data()
    provider._data = {"unleaded": 1.86, "diesel": None}
    with _patched_session(), _at(HOLD_PRICE_POLLS * interval):
        data = await coordinator._async_update_data()
    assert data == {"unleaded": 1.86, "diesel": 1.75}
    with _patched_session(), _at(HOLD_PRICE_POLLS * interval + 1):
        data = await coordinator._async_update_data()
    assert data["diesel"] is None


async def test_partial_failure_holds_missing_key_too(hass: HomeAssistant) -> None:
    """A key the provider omits entirely is held the same as a None value."""
    provider = _StubProvider(data={"unleaded": 1.85, "diesel": 1.75})
    coordinator = _coordinator(hass, provider)
    with _patched_session(), _at(0):
        await coordinator._async_update_data()
    provider._data = {"unleaded": 1.85}
    with _patched_session(), _at(60):
        data = await coordinator._async_update_data()
    assert data["diesel"] == 1.75


async def test_partial_failure_holds_other_fields_without_expiry(
    hass: HomeAssistant,
) -> None:
    """Non-price fields (phone, amenities, …) are held until replaced."""
    provider = _StubProvider(data={"unleaded": 1.85, "phone": "123"})
    coordinator = _coordinator(hass, provider)
    with _patched_session(), _at(0):
        await coordinator._async_update_data()
    provider._data = {"unleaded": 1.85, "phone": None}
    with _patched_session(), _at(365 * 24 * 3600):
        data = await coordinator._async_update_data()
    assert data["phone"] == "123"
    provider._data = {"unleaded": 1.85, "phone": "456"}
    with _patched_session(), _at(365 * 24 * 3600 + 1):
        data = await coordinator._async_update_data()
    assert data["phone"] == "456"


async def test_products_expire_like_prices(hass: HomeAssistant) -> None:
    """The per-product price dict follows the price expiry, not "kept forever"."""
    from custom_components.fuelcompare_ie.const import HOLD_PRICE_POLLS

    provider = _StubProvider(data={"products": {"HVO": 2.1}})
    coordinator = _coordinator(hass, provider)
    with _patched_session(), _at(0):
        await coordinator._async_update_data()
    provider._data = {}
    late = HOLD_PRICE_POLLS * provider.POLL_INTERVAL_SECONDS + 1
    with _patched_session(), _at(late):
        data = await coordinator._async_update_data()
    assert "products" not in data


async def test_held_price_fires_no_price_changed_event(hass: HomeAssistant) -> None:
    """A held (unchanged) price is not a price change."""
    provider = _StubProvider(data={"unleaded": 1.85, "diesel": 1.75})
    coordinator = _coordinator(hass, provider)
    with _patched_session():
        coordinator.data = await coordinator._async_update_data()
    events: list = []
    hass.bus.async_listen("fuelcompare_ie_price_changed", events.append)
    provider._data = {"unleaded": 1.85, "diesel": None}
    with _patched_session():
        await coordinator._async_update_data()
    await hass.async_block_till_done()
    assert events == []


async def test_held_values_persist_across_restart(
    hass: HomeAssistant, hass_storage
) -> None:
    """Held values are stored per entry and restored by the next coordinator, so
    a partial failure on the first poll after a restart still holds them."""
    from pytest_homeassistant.common import MockConfigEntry

    entry = MockConfigEntry(domain="fuelcompare_ie", entry_id="held1")
    first = FuelCompareIECoordinator(
        hass, _StubProvider(data={"diesel": 1.75, "phone": "123"}), "s1", entry
    )
    with _patched_session():
        await first._async_update_data()
    await first._store.async_save(first._stored())

    second = FuelCompareIECoordinator(
        hass, _StubProvider(data={"diesel": None}), "s1", entry
    )
    await second._async_setup()
    assert second.last_successful_fetch == first.last_successful_fetch
    assert second.held_data() == {"diesel": 1.75, "phone": "123"}
    with _patched_session():
        data = await second._async_update_data()
    assert data == {"diesel": 1.75, "phone": "123"}


async def test_async_setup_ignores_bad_store_and_no_entry(
    hass: HomeAssistant, hass_storage
) -> None:
    """Malformed stored items are skipped; no config entry means no store."""
    from pytest_homeassistant.common import MockConfigEntry

    hass_storage["fuelcompare_ie.held.bad1"] = {
        "version": 1,
        "key": "fuelcompare_ie.held.bad1",
        "data": {
            "held": {"diesel": [1.75, 0], "broken": "x", "short": [1]},
            "last_successful_fetch": "bad",
        },
    }
    entry = MockConfigEntry(domain="fuelcompare_ie", entry_id="bad1")
    coordinator = FuelCompareIECoordinator(hass, _StubProvider(), "s1", entry)
    await coordinator._async_setup()
    assert coordinator._held == {"diesel": (1.75, 0.0)}
    assert coordinator.last_successful_fetch is None
    assert coordinator._stored() == {
        "held": {"diesel": [1.75, 0.0]},
        "last_successful_fetch": None,
    }

    empty = FuelCompareIECoordinator(
        hass, _StubProvider(), "s1", MockConfigEntry(domain="fuelcompare_ie")
    )
    await empty._async_setup()  # nothing stored yet
    assert empty._held == {}

    hass_storage["fuelcompare_ie.held.ts1"] = {
        "version": 1,
        "key": "fuelcompare_ie.held.ts1",
        "data": {"last_successful_fetch": 100},
    }
    ts_only = FuelCompareIECoordinator(
        hass,
        _StubProvider(),
        "s1",
        MockConfigEntry(domain="fuelcompare_ie", entry_id="ts1"),
    )
    await ts_only._async_setup()
    assert ts_only._held == {}
    assert ts_only.last_successful_fetch.timestamp() == 100

    no_entry = _coordinator(hass, _StubProvider())
    await no_entry._async_setup()
    assert no_entry._held == {}
