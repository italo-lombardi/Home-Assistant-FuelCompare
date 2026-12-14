"""Sensor platform for Fuel Compare integration."""

from __future__ import annotations

import json as json_lib
import logging
import re
from datetime import datetime, timezone
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity import EntityCategory
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.restore_state import RestoreEntity
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import CONF_STATION_PAGE_URL, DOMAIN
from .coordinator import FuelCompareIECoordinator
from .helpers import StationClockMixin, _device_info, scope_entity_ids
from .providers._hours import today_hours
from .providers.base import FUEL_PRICE_KEYS

_LOGGER = logging.getLogger(__name__)

# ── Price sensor registry ─────────────────────────────────────────────────────
#
# Maps StationData capability key → (translation_key, icon).
# async_setup_entry iterates this and creates a FuelPriceSensor for every key
# present in coordinator._provider.CAPABILITIES. All existing unique_ids are
# preserved because the translation_key matches the old sensor name.

_PRICE_SENSOR_REGISTRY: dict[str, tuple[str, str]] = {
    "unleaded": ("unleaded", "mdi:gas-station"),
    "petrol": ("petrol", "mdi:gas-station"),
    "diesel": ("diesel", "mdi:gas-station-outline"),
    "kerosene": ("kerosene", "mdi:fire"),
    "cng": ("cng", "mdi:gas-cylinder"),
    "lpg": ("lpg", "mdi:propane-tank"),
    "e10": ("e10", "mdi:leaf"),
    "e85": ("e85", "mdi:leaf"),
    "premium_unleaded": ("premium_unleaded", "mdi:gas-station"),
    "premium_unleaded_98": ("premium_unleaded_98", "mdi:gas-station"),
    "premium_diesel": ("premium_diesel", "mdi:gas-station-outline"),
    "unleaded_servito": ("unleaded_servito", "mdi:gas-station"),
    "diesel_servito": ("diesel_servito", "mdi:gas-station-outline"),
    "adblue": ("adblue", "mdi:water"),
}

# The price-sensor registry and the shared FUEL_PRICE_KEYS set (used by the
# coordinator for price-changed events + deltas) must list exactly the same
# fuels — guard against drift at import time.
assert set(_PRICE_SENSOR_REGISTRY) == FUEL_PRICE_KEYS, (
    "sensor._PRICE_SENSOR_REGISTRY and base.FUEL_PRICE_KEYS disagree: "
    f"{set(_PRICE_SENSOR_REGISTRY) ^ FUEL_PRICE_KEYS}"
)

# ── Info sensor registry ──────────────────────────────────────────────────────
#
# Maps StationData capability key → factory: (coordinator, station_id, station_name) → SensorEntity.

_INFO_SENSOR_REGISTRY: dict[str, Any] = {
    "lastupdated": lambda c, s, n: StationPriceLastUpdatedSensor(c, s, n),
    "name": lambda c, s, n: StationNameSensor(c, s, n),
    "brand": lambda c, s, n: StationBrandSensor(c, s, n),
    "county": lambda c, s, n: StationCountySensor(c, s, n),
    "opening_hours": lambda c, s, n: StationOpeningHoursSensor(c, s, n),
    "address": lambda c, s, n: StationSimpleStrSensor(
        c, s, n, "address", "mdi:map-marker", "address"
    ),
    "latitude": lambda c, s, n: StationSimpleFloatSensor(
        c, s, n, "latitude", "mdi:crosshairs-gps", "latitude"
    ),
    "longitude": lambda c, s, n: StationSimpleFloatSensor(
        c, s, n, "longitude", "mdi:crosshairs-gps", "longitude"
    ),
    "phone": lambda c, s, n: StationSimpleStrSensor(
        c, s, n, "phone", "mdi:phone", "phone"
    ),
    "website": lambda c, s, n: StationSimpleStrSensor(
        c, s, n, "website", "mdi:web", "website"
    ),
    "location": lambda c, s, n: StationSimpleStrSensor(
        c, s, n, "location", "mdi:map-marker-radius", "location"
    ),
    "price_confidence": lambda c, s, n: StationSimpleStrSensor(
        c, s, n, "price_confidence", "mdi:shield-check-outline", "price_confidence"
    ),
    "accessibility": lambda c, s, n: StationAboutCategorySensor(
        c, s, n, "Accessibility", "accessibility", "mdi:wheelchair-accessibility"
    ),
    "offerings": lambda c, s, n: StationAboutCategorySensor(
        c, s, n, "Offerings", "offerings", "mdi:store"
    ),
    "amenities": lambda c, s, n: StationAboutCategorySensor(
        c, s, n, "Amenities", "amenities", "mdi:toilet"
    ),
    "payments": lambda c, s, n: StationAboutCategorySensor(
        c, s, n, "Payments", "payments", "mdi:credit-card"
    ),
}


def _parse_lastupdated(raw: str | None) -> datetime | None:
    """Parse lastupdated string into an aware datetime, or None on failure."""
    if not raw or not isinstance(raw, str):
        return None
    value = raw.strip()
    if not value:
        return None
    for fmt in (
        "%Y-%m-%dT%H:%M:%S.%fZ",
        "%Y-%m-%dT%H:%M:%SZ",
        "%Y-%m-%dT%H:%M:%S.%f",
        "%Y-%m-%dT%H:%M:%S",
        "%Y-%m-%d",
    ):
        try:
            dt = datetime.strptime(value, fmt)
            return dt.replace(tzinfo=timezone.utc)
        except ValueError:
            continue
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt
    except (ValueError, AttributeError):
        pass
    # Fallback: extract a date embedded in a free-text header, e.g. the EC Oil
    # Bulletin's "Oil Bulletin 2026-06-08". Try ISO (YYYY-MM-DD) then DD/MM/YYYY.
    iso_match = re.search(r"\d{4}-\d{2}-\d{2}", value)
    if iso_match:
        try:
            return datetime.strptime(iso_match.group(), "%Y-%m-%d").replace(
                tzinfo=timezone.utc
            )
        except ValueError:
            pass
    dmy_match = re.search(r"\d{2}/\d{2}/\d{4}", value)
    if dmy_match:
        try:
            # Slash format is assumed day-first (European); correct for the EC
            # Oil Bulletin. A future MM/DD source would need its own branch.
            return datetime.strptime(dmy_match.group(), "%d/%m/%Y").replace(
                tzinfo=timezone.utc
            )
        except ValueError:
            pass
    _LOGGER.debug("Could not parse lastupdated value: %r", raw)
    return None


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up Fuel Compare sensor based on a config entry."""
    coordinator: FuelCompareIECoordinator = hass.data[DOMAIN][entry.entry_id]
    station_id = coordinator.station_id
    station_name = entry.title
    caps = coordinator.provider_capabilities

    entities: list[SensorEntity] = []

    # Price sensors — one per fuel type declared in CAPABILITIES
    for fuel_key, (trans_key, icon) in _PRICE_SENSOR_REGISTRY.items():
        if fuel_key in caps:
            entities.append(
                FuelPriceSensor(
                    coordinator=coordinator,
                    station_id=station_id,
                    station_name=station_name,
                    fuel_type=fuel_key,
                    translation_key=trans_key,
                    icon=icon,
                )
            )

    # Info sensors — one per capability key declared in CAPABILITIES
    for cap_key, factory in _INFO_SENSOR_REGISTRY.items():
        if cap_key in caps:
            entities.append(factory(coordinator, station_id, station_name))
    # Today's hours are derived from the weekly OSM opening_hours string.
    if "opening_hours" in caps:
        entities.append(
            StationWorkingHoursSensor(coordinator, station_id, station_name)
        )

    # Always-on diagnostic sensor (no CAPABILITIES gate, mirrors data_fetch_problem)
    entities.append(LastSuccessfulFetchSensor(coordinator, station_id, station_name))

    # Always-on identity sensors
    entities.append(
        StationIdSensor(coordinator.provider_label, station_id, station_name)
    )
    entities.append(
        ProviderLabelSensor(coordinator.provider_label, station_id, station_name)
    )
    entities.append(
        CountrySensor(
            coordinator.provider_label,
            coordinator.provider_country,
            station_id,
            station_name,
        )
    )
    station_page_url = entry.data.get(
        CONF_STATION_PAGE_URL
    ) or coordinator.get_provider_station_page_url(station_id)
    if station_page_url:
        entities.append(
            StationPageUrlSensor(
                coordinator, station_id, station_name, station_page_url
            )
        )

    scope_entity_ids(entities, entry, station_id, coordinator.provider_label)
    async_add_entities(entities)

    # One price sensor per named product (Italy: HiQ Perform+, HVO, …). The
    # product set is only known from data and can grow, so new products are
    # added on any later poll without a reload.
    if "products" in caps:
        known: set[str] = set()

        @callback
        def _add_new_products() -> None:
            products = (coordinator.data or {}).get("products") or {}
            new = [
                ProductPriceSensor(coordinator, station_id, station_name, name)
                for name in products
                if name not in known
            ]
            if not new:
                return
            known.update(sensor.product for sensor in new)
            scope_entity_ids(new, entry, station_id, coordinator.provider_label)
            async_add_entities(new)

        _add_new_products()
        entry.async_on_unload(coordinator.async_add_listener(_add_new_products))


# ── Fuel price sensors ────────────────────────────────────────────────────────


class FuelPriceSensor(
    CoordinatorEntity[FuelCompareIECoordinator], RestoreEntity, SensorEntity
):
    """Representation of a Fuel Compare fuel price sensor."""

    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_has_entity_name = True
    # Movement tracking (class defaults so the attributes always exist even if
    # a test constructs without __init__): the last price seen, and the price
    # before the most recent real change.
    _last_price: float | None = None
    _move_previous: float | None = None

    def __init__(
        self,
        coordinator: FuelCompareIECoordinator,
        station_id: str,
        station_name: str,
        fuel_type: str,
        translation_key: str | None = None,
        icon: str = "mdi:gas-station",
    ) -> None:
        """Initialize the sensor."""
        super().__init__(coordinator)
        # Last price seen + the price before its most recent real change. The
        # movement attrs keep showing that change until the price moves again,
        # across polls and (via RestoreEntity) restarts.
        self._last_price: float | None = None
        self._move_previous: float | None = None
        self._attr_native_unit_of_measurement = coordinator.provider_currency
        self._station_id = station_id
        self._fuel_type = fuel_type
        self._attr_unique_id = f"{DOMAIN}_{station_id}_{fuel_type}"
        self._attr_translation_key = translation_key or fuel_type
        self._attr_icon = icon
        self._attr_device_info = _device_info(
            station_id, station_name, coordinator.provider_label
        )

    async def async_added_to_hass(self) -> None:
        """Restore the last price + its previous price, then seed from live data.

        The movement baseline lives in memory, so it is restored from the last
        HA state after every restart/reload: an unchanged price keeps its last
        real movement, a price that moved while HA was down compares against the
        restored price.
        """
        await super().async_added_to_hass()
        last = await self.async_get_last_state()
        if last is not None:
            # A non-numeric restored state ("unknown"/"unavailable"/"") must
            # not become a bogus baseline.
            try:
                price = round(float(last.state), 3)
            except (ValueError, TypeError):
                price = 0
            if price > 0:
                self._last_price = price
                prev = last.attributes.get("price_previous")
                if isinstance(prev, (int, float)) and prev > 0:
                    self._move_previous = round(float(prev), 3)
        self._track_movement()

    def _track_movement(self) -> None:
        """Remember the price before the latest real change (3-dp, as displayed)."""
        current = self.native_value
        if current is None:
            return
        if self._last_price is not None and current != self._last_price:
            self._move_previous = self._last_price
        self._last_price = current

    @callback
    def _handle_coordinator_update(self) -> None:
        self._track_movement()
        super()._handle_coordinator_update()

    @property
    def native_value(self) -> float | None:
        """Return the current fuel price."""
        if self.coordinator.data:
            value = self.coordinator.data.get(self._fuel_type)
            if value is not None:
                try:
                    return round(float(value), 3)
                except (ValueError, TypeError):
                    return None
        return None

    @property
    def available(self) -> bool:
        """Stale-retention: stay available as long as we have any data."""
        return (
            self.coordinator.data is not None
            and self._fuel_type in self.coordinator.data
            and self.coordinator.data[self._fuel_type] is not None
        )

    @property
    def extra_state_attributes(self) -> dict:
        """Return additional attributes."""
        attrs: dict = {
            "station_id": self._station_id,
            "fuel_type": self._fuel_type,
            "source": self.coordinator.provider_label,
        }
        if self.coordinator.data:
            if self.coordinator.data.get("lastupdated") is not None:
                parsed = _parse_lastupdated(self.coordinator.data.get("lastupdated"))
                if parsed is not None:
                    attrs["price_last_updated"] = parsed.isoformat()

        # Last real price movement (kept until the price moves again).
        current = self.native_value
        if current is not None and self._move_previous is not None:
            delta = round(current - self._move_previous, 3)
            attrs["price_previous"] = self._move_previous
            attrs["price_change"] = delta
            attrs["price_direction"] = (
                "up" if delta > 0 else "down" if delta < 0 else "unchanged"
            )
        attrs["price_is_stale"] = self.coordinator.is_stale
        return attrs


# ── Station-level sensors ─────────────────────────────────────────────────────


class StationPriceLastUpdatedSensor(
    CoordinatorEntity[FuelCompareIECoordinator], SensorEntity
):
    """Sensor exposing when fuel prices were last updated on the data source."""

    _attr_device_class = SensorDeviceClass.TIMESTAMP
    _attr_icon = "mdi:clock-check-outline"
    _attr_has_entity_name = True
    _attr_translation_key = "price_last_updated"

    def __init__(self, coordinator, station_id, station_name) -> None:
        super().__init__(coordinator)
        self._station_id = station_id
        self._attr_unique_id = f"{DOMAIN}_{station_id}_price_last_updated"
        self._attr_device_info = _device_info(
            station_id, station_name, coordinator.provider_label
        )

    @property
    def native_value(self) -> datetime | None:
        if not self.coordinator.data:
            return None
        return _parse_lastupdated(self.coordinator.data.get("lastupdated"))

    @property
    def available(self) -> bool:
        return self.coordinator.data is not None

    @property
    def extra_state_attributes(self) -> dict:
        return {"station_id": self._station_id}


class StationNameSensor(CoordinatorEntity[FuelCompareIECoordinator], SensorEntity):
    """Sensor exposing the full station name."""

    _attr_icon = "mdi:gas-station"
    _attr_has_entity_name = True
    _attr_translation_key = "station_name"

    def __init__(self, coordinator, station_id, station_name) -> None:
        super().__init__(coordinator)
        self._station_id = station_id
        self._attr_unique_id = f"{DOMAIN}_{station_id}_station_name"
        self._attr_device_info = _device_info(
            station_id, station_name, coordinator.provider_label
        )

    @property
    def native_value(self) -> str | None:
        if self.coordinator.data:
            return self.coordinator.data.get("name")
        return None

    @property
    def available(self) -> bool:
        return self.coordinator.data is not None

    @property
    def extra_state_attributes(self) -> dict:
        return {"station_id": self._station_id}


class StationBrandSensor(CoordinatorEntity[FuelCompareIECoordinator], SensorEntity):
    """Sensor exposing the station brand/chain name."""

    _attr_icon = "mdi:domain"
    _attr_has_entity_name = True
    _attr_translation_key = "brand"

    def __init__(self, coordinator, station_id, station_name) -> None:
        super().__init__(coordinator)
        self._station_id = station_id
        self._attr_unique_id = f"{DOMAIN}_{station_id}_brand"
        self._attr_device_info = _device_info(
            station_id, station_name, coordinator.provider_label
        )

    @property
    def native_value(self) -> str | None:
        if not self.coordinator.data:
            return None
        # Prefer "brand" (FuelFinder.ie), fall back to "tablename" (fuelcompare.ie)
        brand = self.coordinator.data.get("brand")
        if brand:
            return brand
        tablename = self.coordinator.data.get("tablename")
        if tablename:
            return tablename.replace("_", " ").title()
        return None

    @property
    def available(self) -> bool:
        return self.coordinator.data is not None

    @property
    def extra_state_attributes(self) -> dict:
        return {"station_id": self._station_id}


class StationCountySensor(CoordinatorEntity[FuelCompareIECoordinator], SensorEntity):
    """Sensor exposing the station county/location."""

    _attr_icon = "mdi:map-marker"
    _attr_has_entity_name = True
    _attr_translation_key = "county"

    def __init__(self, coordinator, station_id, station_name) -> None:
        super().__init__(coordinator)
        self._station_id = station_id
        self._attr_unique_id = f"{DOMAIN}_{station_id}_county"
        self._attr_device_info = _device_info(
            station_id, station_name, coordinator.provider_label
        )

    @property
    def native_value(self) -> str | None:
        if self.coordinator.data:
            return self.coordinator.data.get("county")
        return None

    @property
    def available(self) -> bool:
        return self.coordinator.data is not None

    @property
    def extra_state_attributes(self) -> dict:
        return {"station_id": self._station_id}


class StationWorkingHoursSensor(
    StationClockMixin, CoordinatorEntity[FuelCompareIECoordinator], SensorEntity
):
    """Today's opening hours at the station (e.g. "06:30-19:30", "closed").

    Derived from the weekly OSM opening_hours string, in the station's own
    time zone, and refreshed every minute so it rolls over at the station's
    midnight rather than at the next poll.
    """

    _attr_icon = "mdi:clock-outline"
    _attr_has_entity_name = True
    _attr_translation_key = "working_hours"

    def __init__(self, coordinator, station_id, station_name) -> None:
        super().__init__(coordinator)
        self._station_id = station_id
        self._attr_unique_id = f"{DOMAIN}_{station_id}_working_hours"
        self._attr_device_info = _device_info(
            station_id, station_name, coordinator.provider_label
        )

    @property
    def available(self) -> bool:
        return self.coordinator.data is not None

    @property
    def native_value(self) -> str | None:
        if not self.coordinator.data:
            return None
        return today_hours(
            self.coordinator.data.get("opening_hours"),
            self._station_now().weekday(),
        )

    @property
    def extra_state_attributes(self) -> dict:
        return {"station_id": self._station_id}


class StationOpeningHoursSensor(
    CoordinatorEntity[FuelCompareIECoordinator], SensorEntity
):
    """Sensor exposing opening hours in OSM format (FuelFinder.ie string format)."""

    _attr_icon = "mdi:clock-outline"
    _attr_has_entity_name = True
    _attr_translation_key = "opening_hours"

    def __init__(self, coordinator, station_id, station_name) -> None:
        super().__init__(coordinator)
        self._station_id = station_id
        self._attr_unique_id = f"{DOMAIN}_{station_id}_opening_hours"
        self._attr_device_info = _device_info(
            station_id, station_name, coordinator.provider_label
        )

    @property
    def available(self) -> bool:
        return self.coordinator.data is not None

    @property
    def native_value(self) -> str | None:
        if not self.coordinator.data:
            return None
        return self.coordinator.data.get("opening_hours") or None

    @property
    def extra_state_attributes(self) -> dict:
        base = {"station_id": self._station_id}
        if self.coordinator.data:
            phone = self.coordinator.data.get("phone")
            website = self.coordinator.data.get("website")
            if phone is not None:
                base["phone"] = phone
            if website is not None:
                base["website"] = website
        return base


class StationSimpleStrSensor(CoordinatorEntity[FuelCompareIECoordinator], SensorEntity):
    """Generic string sensor reading one StationData key."""

    _attr_has_entity_name = True

    def __init__(
        self,
        coordinator,
        station_id: str,
        station_name: str,
        data_key: str,
        icon: str,
        translation_key: str,
    ) -> None:
        super().__init__(coordinator)
        self._station_id = station_id
        self._data_key = data_key
        self._attr_icon = icon
        self._attr_translation_key = translation_key
        self._attr_unique_id = f"{DOMAIN}_{station_id}_{data_key}"
        self._attr_device_info = _device_info(
            station_id, station_name, coordinator.provider_label
        )

    @property
    def native_value(self) -> str | None:
        if self.coordinator.data:
            return self.coordinator.data.get(self._data_key) or None
        return None

    @property
    def available(self) -> bool:
        return self.coordinator.data is not None and bool(
            self.coordinator.data.get(self._data_key)
        )

    @property
    def extra_state_attributes(self) -> dict:
        return {"station_id": self._station_id}


class StationSimpleFloatSensor(
    CoordinatorEntity[FuelCompareIECoordinator], SensorEntity
):
    """Generic float sensor reading one StationData key (e.g. latitude, longitude)."""

    _attr_has_entity_name = True

    def __init__(
        self,
        coordinator,
        station_id: str,
        station_name: str,
        data_key: str,
        icon: str,
        translation_key: str,
    ) -> None:
        super().__init__(coordinator)
        self._station_id = station_id
        self._data_key = data_key
        self._attr_icon = icon
        self._attr_translation_key = translation_key
        self._attr_unique_id = f"{DOMAIN}_{station_id}_{data_key}"
        self._attr_device_info = _device_info(
            station_id, station_name, coordinator.provider_label
        )

    @property
    def native_value(self) -> float | None:
        if self.coordinator.data:
            val = self.coordinator.data.get(self._data_key)
            if val is not None:
                try:
                    return round(float(val), 6)
                except (ValueError, TypeError):
                    pass
        return None

    @property
    def available(self) -> bool:
        return self.coordinator.data is not None

    @property
    def extra_state_attributes(self) -> dict:
        return {"station_id": self._station_id}


class StationAboutCategorySensor(
    CoordinatorEntity[FuelCompareIECoordinator], SensorEntity
):
    """Sensor exposing one category of station facilities (legacy fuelcompare.ie format)."""

    _attr_has_entity_name = True

    def __init__(
        self,
        coordinator,
        station_id: str,
        station_name: str,
        category: str,
        translation_key: str,
        icon: str,
    ) -> None:
        super().__init__(coordinator)
        self._station_id = station_id
        self._category = category
        self._attr_icon = icon
        self._attr_unique_id = f"{DOMAIN}_{station_id}_about_{category.lower()}"
        self._attr_translation_key = translation_key
        self._attr_device_info = _device_info(
            station_id, station_name, coordinator.provider_label
        )
        self._cached_category_data: dict | None = None

    def _handle_coordinator_update(self) -> None:
        """Invalidate the category-data cache on each coordinator update."""
        self._cached_category_data = None
        super()._handle_coordinator_update()

    def _get_category_data(self) -> dict:
        cached = getattr(self, "_cached_category_data", None)
        if cached is not None:
            return cached
        if not self.coordinator.data:
            return {}
        raw = self.coordinator.data.get("about")
        if raw:
            try:
                about = json_lib.loads(raw) if isinstance(raw, str) else raw
                cat = about.get(self._category)
                if cat:
                    self._cached_category_data = cat
                    return cat
            except (ValueError, TypeError) as err:
                _LOGGER.debug(
                    "Failed to parse about data for category %s: %s",
                    self._category,
                    err,
                )
        # Fall back to the provider's flat capability key ("amenities"), which
        # is lowercase — not the legacy capitalised about-category ("Amenities").
        flat = self.coordinator.data.get(self._category.lower())
        if isinstance(flat, dict):
            self._cached_category_data = flat
            return flat
        self._cached_category_data = {}
        return {}

    @property
    def available(self) -> bool:
        return bool(self._get_category_data())

    @property
    def native_value(self) -> str | None:
        data = self._get_category_data()
        if not data:
            return None
        active = [feature for feature, enabled in data.items() if enabled]
        return ", ".join(active) if active else None

    @property
    def extra_state_attributes(self) -> dict:
        return {"station_id": self._station_id, **self._get_category_data()}


class ProductPriceSensor(CoordinatorEntity[FuelCompareIECoordinator], SensorEntity):
    """Price of one named product, e.g. "HiQ Perform+" (Italy, MIMIT).

    Named verbatim from the source (brand/product names, not translated).
    Carries no ``fuel_type`` attribute, so the card — which matches price
    sensors by fuel_type — keeps showing only the canonical fuels.
    """

    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_has_entity_name = True
    _attr_icon = "mdi:gas-station-outline"

    def __init__(self, coordinator, station_id, station_name, product: str) -> None:
        super().__init__(coordinator)
        self.product = product
        self._station_id = station_id
        self._attr_name = product
        self._attr_native_unit_of_measurement = coordinator.provider_currency
        # Raw name, not a slug: "HiQ Perform+" and "HiQ Perform" must not collide.
        self._attr_unique_id = f"{DOMAIN}_{station_id}_product_{product}"
        self._attr_device_info = _device_info(
            station_id, station_name, coordinator.provider_label
        )

    @property
    def native_value(self) -> float | None:
        products = (self.coordinator.data or {}).get("products") or {}
        return products.get(self.product)

    @property
    def available(self) -> bool:
        """Unavailable once the station stops listing the product."""
        return self.native_value is not None

    @property
    def extra_state_attributes(self) -> dict:
        return {
            "station_id": self._station_id,
            "source": self.coordinator.provider_label,
        }


# ── Diagnostic sensors ────────────────────────────────────────────────────────


class LastSuccessfulFetchSensor(
    CoordinatorEntity[FuelCompareIECoordinator], SensorEntity
):
    """Diagnostic sensor: timestamp of last successful integration fetch."""

    _attr_device_class = SensorDeviceClass.TIMESTAMP
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_icon = "mdi:cloud-check"
    _attr_has_entity_name = True
    _attr_translation_key = "last_successful_fetch"

    def __init__(self, coordinator, station_id, station_name) -> None:
        super().__init__(coordinator)
        self._station_id = station_id
        self._attr_unique_id = f"{DOMAIN}_{station_id}_last_successful_fetch"
        self._attr_device_info = _device_info(
            station_id, station_name, coordinator.provider_label
        )

    @property
    def available(self) -> bool:
        return True

    @property
    def native_value(self) -> datetime | None:
        return self.coordinator.last_successful_fetch

    @property
    def extra_state_attributes(self) -> dict:
        return {"station_id": self._station_id}


# ── Identity / diagnostic sensors ─────────────────────────────────────────────


class StationIdSensor(SensorEntity):
    """Diagnostic sensor: provider station ID (static, set at setup)."""

    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_icon = "mdi:identifier"
    _attr_has_entity_name = True
    _attr_translation_key = "station_id"
    _attr_should_poll = False

    def __init__(self, provider_label: str, station_id: str, station_name: str) -> None:
        self._attr_unique_id = f"{DOMAIN}_{station_id}_station_id"
        self._attr_native_value = station_id
        self._attr_device_info = _device_info(station_id, station_name, provider_label)

    @property
    def available(self) -> bool:
        return True


class ProviderLabelSensor(SensorEntity):
    """Diagnostic sensor: name of the data provider (static, set at setup)."""

    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_icon = "mdi:database"
    _attr_has_entity_name = True
    _attr_translation_key = "provider_label"
    _attr_should_poll = False

    def __init__(self, provider_label: str, station_id: str, station_name: str) -> None:
        self._station_id = station_id
        self._attr_unique_id = f"{DOMAIN}_{station_id}_provider_label"
        self._attr_native_value = provider_label
        self._attr_device_info = _device_info(station_id, station_name, provider_label)

    @property
    def available(self) -> bool:
        return True

    @property
    def extra_state_attributes(self) -> dict:
        return {"station_id": self._station_id}


class CountrySensor(SensorEntity):
    """Diagnostic sensor: ISO country code of the data provider (static, set at setup)."""

    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_icon = "mdi:earth"
    _attr_has_entity_name = True
    _attr_translation_key = "country_code"
    _attr_should_poll = False

    def __init__(
        self,
        provider_label: str,
        provider_country: str,
        station_id: str,
        station_name: str,
    ) -> None:
        self._station_id = station_id
        self._attr_unique_id = f"{DOMAIN}_{station_id}_country_code"
        self._attr_native_value = provider_country
        self._attr_device_info = _device_info(station_id, station_name, provider_label)

    @property
    def available(self) -> bool:
        return True

    @property
    def extra_state_attributes(self) -> dict:
        return {"station_id": self._station_id}


class StationPageUrlSensor(SensorEntity):
    """Diagnostic sensor: URL to the station page on the provider website (static, set at setup)."""

    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_icon = "mdi:open-in-new"
    _attr_has_entity_name = True
    _attr_translation_key = "station_page_url"
    _attr_should_poll = False

    def __init__(
        self,
        coordinator: FuelCompareIECoordinator,
        station_id: str,
        station_name: str,
        station_page_url: str,
    ) -> None:
        self._station_id = station_id
        self._attr_unique_id = f"{DOMAIN}_{station_id}_station_page_url"
        self._attr_native_value = station_page_url or None
        self._attr_device_info = _device_info(
            station_id, station_name, coordinator.provider_label
        )

    @property
    def available(self) -> bool:
        return bool(self._attr_native_value)

    @property
    def extra_state_attributes(self) -> dict:
        return {"station_id": self._station_id}
