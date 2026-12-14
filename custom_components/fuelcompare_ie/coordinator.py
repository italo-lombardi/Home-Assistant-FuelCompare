"""DataUpdateCoordinator for Fuel Compare integration."""

from __future__ import annotations

import logging
from datetime import timedelta
from typing import TYPE_CHECKING

import homeassistant.util.dt as dt_util
from aiohttp import ClientError
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.issue_registry import (
    IssueSeverity,
    async_create_issue,
    async_delete_issue,
)
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .const import (
    DOMAIN,
    EVENT_PRICE_CHANGED,
    HOLD_PRICE_POLLS,
    STALE_FETCH_INTERVAL_MULTIPLIER,
)
from .providers._hours import station_timezone
from .providers.base import (
    FUEL_PRICE_KEYS,
    BaseProvider,
    ProviderError,
    StationData,
)

if TYPE_CHECKING:  # pragma: no cover
    from datetime import datetime

_LOGGER = logging.getLogger(__name__)


def held_store(hass: HomeAssistant, entry_id: str) -> Store:
    """Per-entry store of the values held across partial failures."""
    return Store(hass, 1, f"{DOMAIN}.held.{entry_id}")


class FuelCompareIECoordinator(DataUpdateCoordinator[StationData]):
    """Coordinator that delegates data fetching to a BaseProvider."""

    def __init__(
        self,
        hass: HomeAssistant,
        provider: BaseProvider,
        station_id: str = "",
        config_entry: ConfigEntry | None = None,
    ) -> None:
        super().__init__(
            hass,
            _LOGGER,
            name=f"Fuel Compare [{provider.PROVIDER_KEY}] Station {station_id}",
            update_interval=timedelta(seconds=provider.POLL_INTERVAL_SECONDS),
            config_entry=config_entry,
        )
        self.station_id = station_id
        self._provider = provider
        self.last_successful_fetch: datetime | None = None
        # Consecutive failed polls, for the "provider stale" repairs nudge. A
        # repairs issue is raised once this crosses STALE_FETCH_INTERVAL_
        # MULTIPLIER and cleared on the next success, so a transient blip stays
        # quiet but a provider that is persistently broken in the field prompts
        # the user to report it.
        self._fail_streak = 0
        # Last non-empty value per StationData key + when it was last seen
        # (epoch seconds), persisted per entry so it survives restarts. See
        # _hold_missing for the rule.
        self._held: dict[str, tuple[object, float]] = {}
        self._store: Store | None = (
            held_store(hass, config_entry.entry_id) if config_entry else None
        )

    @property
    def provider_capabilities(self) -> frozenset[str]:
        return self._provider.CAPABILITIES

    @property
    def provider_label(self) -> str:
        return self._provider.LABEL

    @property
    def provider_key(self) -> str:
        return self._provider.PROVIDER_KEY

    @property
    def provider_country(self) -> str:
        return self._provider.COUNTRY

    @property
    def provider_currency(self) -> str:
        return self._provider.CURRENCY

    @property
    def provider_timezone(self) -> str | None:
        return station_timezone(self._provider)

    def get_provider_station_page_url(self, station_id: str) -> str | None:
        """Return station page URL from provider — per-station or homepage fallback."""
        return self._provider.get_station_page_url(station_id)

    # ---- Update cycle -----------------------------------------------------------

    async def _async_setup(self) -> None:
        """Load the values held from before the last restart."""
        if self._store is None:
            return
        stored = await self._store.async_load()
        if not isinstance(stored, dict):
            return
        held = stored.get("held")
        if isinstance(held, dict):
            self._held = {
                key: (item[0], float(item[1]))
                for key, item in held.items()
                if isinstance(item, list) and len(item) == 2
            }
        last = stored.get("last_successful_fetch")
        if isinstance(last, (int, float)):
            self.last_successful_fetch = dt_util.utc_from_timestamp(last)

    def _stored(self) -> dict:
        """Payload persisted to the Store (read at save time)."""
        last = self.last_successful_fetch
        return {
            "held": {key: [value, seen] for key, (value, seen) in self._held.items()},
            "last_successful_fetch": last.timestamp() if last else None,
        }

    def held_data(self) -> StationData:
        """The last known values, for when the first poll after a restart fails
        entirely: the entry loads with them instead of every entity going
        unavailable (expired prices are dropped, as for a partial failure)."""
        return self._hold_missing({})

    def _hold_missing(self, data: StationData) -> StationData:
        """Fill fields a partially failed poll left empty with their last value.

        A provider returns None (or omits the key) for a part of the poll that
        failed. The last non-empty value is kept instead of the entity going
        unavailable: prices (FUEL_PRICE_KEYS and ``products``) for at most
        HOLD_PRICE_POLLS poll intervals since last seen, every other field until
        a poll provides a new value. Held values survive restarts (Store).
        """
        now = dt_util.utcnow().timestamp()
        merged: dict = dict(data)
        for key, value in data.items():
            if value is not None:
                self._held[key] = (value, now)
        max_age = HOLD_PRICE_POLLS * self._provider.POLL_INTERVAL_SECONDS
        for key, (value, seen) in list(self._held.items()):
            if merged.get(key) is not None:
                continue
            if (key in FUEL_PRICE_KEYS or key == "products") and now - seen > max_age:
                del self._held[key]
                continue
            merged[key] = value
        if self._store is not None:
            self._store.async_delay_save(self._stored, 10)
        return merged  # type: ignore[return-value]

    async def async_shutdown(self) -> None:
        """Cancel pending tasks and release resources."""
        await super().async_shutdown()

    async def _async_update_data(self) -> StationData:
        """Fetch once; track the consecutive-failure streak for the stale nudge."""
        try:
            return await self._do_update()
        except UpdateFailed:
            self._note_failure()
            raise

    async def _do_update(self) -> StationData:
        try:
            session = async_get_clientsession(self.hass)
            _LOGGER.debug("Starting data update for station %s", self.station_id)
            data = self._hold_missing(
                await self._provider.async_fetch(session, self.station_id)
            )
            self.last_successful_fetch = dt_util.utcnow()
            self._note_success()
            # self.data still holds the prior poll's result here (the base class
            # assigns the return value afterwards). Fire a price-changed event
            # per fuel whose value actually moved.
            previous = self.data
            if previous is not None:
                self._fire_price_changes(previous, data)
            return data
        except ClientError as err:
            _LOGGER.warning(
                "HTTP error fetching station %s: %s",
                self.station_id,
                err,
            )
            raise UpdateFailed(
                f"Error communicating with API: {type(err).__name__}"
            ) from err
        except ProviderError as err:
            # Surface the provider's own error text — providers raise ProviderError
            # with messages we author (e.g. "Country code 'IE' not found in EC Oil
            # Bulletin data"), so they are safe to show in repairs / diagnostics
            # and far more actionable than the bare class name.  We cap the length
            # to prevent rare upstream HTTP-library text from flooding the UI.
            err_text = str(err) or type(err).__name__
            if len(err_text) > 240:
                err_text = err_text[:237] + "..."
            _LOGGER.warning("Provider error for station %s: %s", self.station_id, err)
            raise UpdateFailed(f"Provider error: {err_text}") from err
        except UpdateFailed:
            raise
        except Exception as err:
            _LOGGER.exception(
                "Unexpected error fetching station %s: %s", self.station_id, err
            )
            raise UpdateFailed(f"Unexpected error: {type(err).__name__}") from err

    # ---- Price-change events & staleness ----------------------------------------

    def _issue_id(self) -> str:
        entry_id = self.config_entry.entry_id if self.config_entry else self.station_id
        return f"provider_stale_{entry_id}"

    def _note_success(self) -> None:
        """A good poll: reset the streak and clear any stale-provider nudge."""
        if self._fail_streak:
            self._fail_streak = 0
        async_delete_issue(self.hass, DOMAIN, self._issue_id())

    def _note_failure(self) -> None:
        """A failed poll: once the streak crosses the threshold, raise a repairs
        issue inviting the user to report the persistently-broken provider."""
        self._fail_streak += 1
        if self._fail_streak < STALE_FETCH_INTERVAL_MULTIPLIER:
            return
        async_create_issue(
            self.hass,
            DOMAIN,
            self._issue_id(),
            is_fixable=False,
            severity=IssueSeverity.WARNING,
            translation_key="provider_stale",
            translation_placeholders={
                "provider": self.provider_label,
                "entry_title": (
                    self.config_entry.title if self.config_entry else self.station_id
                ),
            },
        )

    def _fire_price_changes(self, previous: StationData, current: StationData) -> None:
        """Fire one bus event per fuel whose price changed between polls.

        Only fuels present in both polls with a differing, non-None price fire
        an event — a fuel appearing/disappearing or a None value is not a
        "price change". Keeps the HA bus quiet on the common unchanged poll.
        """
        for key in FUEL_PRICE_KEYS:
            old = previous.get(key)
            new = current.get(key)
            if old is None or new is None or old == new:
                continue
            self.hass.bus.async_fire(
                EVENT_PRICE_CHANGED,
                {
                    "station_id": self.station_id,
                    "station_name": current.get("name"),
                    "fuel_type": key,
                    "old_price": old,
                    "new_price": new,
                },
            )

    @property
    def is_stale(self) -> bool:
        """True when the last successful fetch is older than the stale window.

        The window is STALE_FETCH_INTERVAL_MULTIPLIER × the poll interval, so a
        single missed cycle does not flag staleness. False until the first
        successful fetch.
        """
        if self.last_successful_fetch is None:
            return False
        if self.update_interval is None:
            return False
        window = self.update_interval * STALE_FETCH_INTERVAL_MULTIPLIER
        return dt_util.utcnow() - self.last_successful_fetch > window
