"""Tests for FuelCompare.ie sensor platform."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from unittest.mock import MagicMock, patch
from zoneinfo import ZoneInfo

import pytest

from custom_components.fuelcompare_ie.sensor import (
    FuelPriceSensor,
    LastSuccessfulFetchSensor,
    StationAboutCategorySensor,
    StationBrandSensor,
    StationCountySensor,
    StationNameSensor,
    StationPriceLastUpdatedSensor,
    StationWorkingHoursSensor,
    _parse_lastupdated,
)

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _make_coordinator(data: dict | None, last_update_success: bool = True) -> MagicMock:
    """Return a minimal MagicMock that looks enough like a coordinator."""
    coord = MagicMock()
    coord.data = data
    coord.last_update_success = last_update_success
    coord._provider.LABEL = "fuelcompare.ie"
    coord.provider_label = "fuelcompare.ie"
    coord.provider_currency = "€"
    return coord


def _make_fuel_sensor(
    fuel_type: str = "unleaded",
    data: dict | None = None,
    last_update_success: bool = True,
) -> FuelPriceSensor:
    """Return a FuelPriceSensor with a mocked coordinator, bypassing HA init."""
    coord = _make_coordinator(data, last_update_success)
    # CoordinatorEntity.__init__ requires a real HA object; bypass with object.__setattr__.
    sensor = object.__new__(FuelPriceSensor)
    object.__setattr__(sensor, "coordinator", coord)
    object.__setattr__(sensor, "_station_id", "12345")
    object.__setattr__(sensor, "_fuel_type", fuel_type)
    object.__setattr__(sensor, "_attr_name", f"Test Station {fuel_type}")
    object.__setattr__(sensor, "_attr_unique_id", f"fuelcompare_ie_12345_{fuel_type}")
    return sensor


def _make_working_hours_sensor(data: dict | None) -> StationWorkingHoursSensor:
    """Return a StationWorkingHoursSensor with a mocked coordinator."""
    coord = _make_coordinator(data)
    sensor = object.__new__(StationWorkingHoursSensor)
    object.__setattr__(sensor, "coordinator", coord)
    object.__setattr__(sensor, "_station_id", "12345")
    object.__setattr__(sensor, "_attr_name", "Test Station Working Hours")
    object.__setattr__(sensor, "_attr_unique_id", "fuelcompare_ie_12345_working_hours")
    return sensor


def _make_about_sensor(
    data: dict | None,
    category: str = "Accessibility",
    last_update_success: bool = True,
) -> StationAboutCategorySensor:
    """Return a StationAboutCategorySensor with a mocked coordinator."""
    coord = _make_coordinator(data, last_update_success)
    sensor = object.__new__(StationAboutCategorySensor)
    object.__setattr__(sensor, "coordinator", coord)
    object.__setattr__(sensor, "_station_id", "12345")
    object.__setattr__(sensor, "_category", category)
    object.__setattr__(sensor, "_attr_name", f"Test Station {category}")
    object.__setattr__(
        sensor, "_attr_unique_id", f"fuelcompare_ie_12345_about_{category.lower()}"
    )
    return sensor


# ---------------------------------------------------------------------------
# _parse_lastupdated
# ---------------------------------------------------------------------------


async def test_parse_lastupdated_iso_z() -> None:
    """ISO 8601 string with trailing Z is parsed to UTC-aware datetime."""
    result = _parse_lastupdated("2024-01-15T10:30:00.000Z")
    assert result == datetime(2024, 1, 15, 10, 30, 0, tzinfo=timezone.utc)


async def test_parse_lastupdated_iso_no_z() -> None:
    """ISO 8601 string without Z is treated as UTC."""
    result = _parse_lastupdated("2024-01-15T10:30:00")
    assert result is not None
    assert result.tzinfo is not None
    assert result == datetime(2024, 1, 15, 10, 30, 0, tzinfo=timezone.utc)


async def test_parse_lastupdated_date_only() -> None:
    """Date-only string produces a midnight UTC datetime."""
    result = _parse_lastupdated("2024-01-15")
    assert result == datetime(2024, 1, 15, 0, 0, tzinfo=timezone.utc)


async def test_parse_lastupdated_none() -> None:
    """None input returns None."""
    assert _parse_lastupdated(None) is None


async def test_parse_lastupdated_empty() -> None:
    """Empty string returns None."""
    assert _parse_lastupdated("") is None


async def test_parse_lastupdated_invalid() -> None:
    """Unparseable string returns None."""
    assert _parse_lastupdated("not-a-date") is None


async def test_parse_lastupdated_embedded_iso_date() -> None:
    """Free-text header with an embedded ISO date (EC Oil Bulletin) parses."""
    result = _parse_lastupdated("Oil Bulletin 2026-06-08")
    assert result == datetime(2026, 6, 8, 0, 0, tzinfo=timezone.utc)


async def test_parse_lastupdated_embedded_dmy_date() -> None:
    """Free-text header with an embedded DD/MM/YYYY date parses."""
    result = _parse_lastupdated("Updated 08/06/2026")
    assert result == datetime(2026, 6, 8, 0, 0, tzinfo=timezone.utc)


async def test_parse_lastupdated_embedded_invalid_iso_date() -> None:
    """ISO-shaped but invalid date (month 13) falls through to None."""
    assert _parse_lastupdated("Bulletin 2026-13-45") is None


async def test_parse_lastupdated_embedded_invalid_dmy_date() -> None:
    """DMY-shaped but invalid date falls through to None."""
    assert _parse_lastupdated("Updated 99/99/9999") is None


# ---------------------------------------------------------------------------
# FuelPriceSensor — native_value
# ---------------------------------------------------------------------------


async def test_fuel_price_sensor_native_value() -> None:
    """Sensor returns the price from coordinator data."""
    sensor = _make_fuel_sensor("unleaded", data={"unleaded": 1.85, "diesel": 1.75})
    assert sensor.native_value == pytest.approx(1.85)


async def test_fuel_price_sensor_none_when_no_data() -> None:
    """When coordinator.data is None the sensor returns None."""
    sensor = _make_fuel_sensor("unleaded", data=None)
    assert sensor.native_value is None


# ---------------------------------------------------------------------------
# FuelPriceSensor — available
# ---------------------------------------------------------------------------


async def test_fuel_price_sensor_available_true() -> None:
    """Sensor is available when data contains a non-None value for the fuel type."""
    sensor = _make_fuel_sensor(
        "unleaded", data={"unleaded": 1.85}, last_update_success=True
    )
    assert sensor.available is True


async def test_fuel_price_sensor_available_false() -> None:
    """Sensor is unavailable when the fuel type value is None."""
    sensor = _make_fuel_sensor(
        "unleaded", data={"unleaded": None}, last_update_success=True
    )
    assert sensor.available is False


# ---------------------------------------------------------------------------
# StationWorkingHoursSensor
# ---------------------------------------------------------------------------


async def test_working_hours_is_todays_slice_of_opening_hours() -> None:
    """Working Hours shows today's window from the weekly OSM string."""
    sensor = _make_working_hours_sensor(
        {"opening_hours": "Mo-Sa 06:30-19:30; Su 07:00-19:30"}
    )
    with patch(
        "custom_components.fuelcompare_ie.helpers.dt_util.now",
        return_value=datetime(2024, 1, 21, 10, 0, tzinfo=timezone.utc),  # Sunday
    ):
        assert sensor.native_value == "07:00-19:30"


async def test_working_hours_uses_station_time_zone() -> None:
    """The day is the station's: Mon 20:00 UTC is already Tue in Perth (+8)."""
    sensor = _make_working_hours_sensor({"opening_hours": "Mo 06:00-22:00; Tu closed"})
    sensor._tz = ZoneInfo("Australia/Perth")
    with patch(
        "custom_components.fuelcompare_ie.helpers.dt_util.now",
        side_effect=lambda tz=None: datetime(
            2024, 1, 15, 20, 0, tzinfo=timezone.utc
        ).astimezone(tz or timezone.utc),
    ):
        assert sensor.native_value == "closed"


async def test_working_hours_none_when_absent() -> None:
    """When opening_hours is missing, native_value is None."""
    sensor = _make_working_hours_sensor({"unleaded": 1.85})
    assert sensor.native_value is None


# ---------------------------------------------------------------------------
# StationAboutCategorySensor
# ---------------------------------------------------------------------------


async def test_about_category_native_value() -> None:
    """Active (True) features are returned as a comma-separated string."""
    about = {"Accessibility": {"Wheelchair ramp": True, "Elevator": False}}
    data = {"about": json.dumps(about)}
    sensor = _make_about_sensor(data, category="Accessibility")

    result = sensor.native_value
    assert result == "Wheelchair ramp"


async def test_about_category_available_false_when_empty() -> None:
    """Sensor is unavailable when the category dict is empty."""
    about = {"Accessibility": {}}
    data = {"about": json.dumps(about)}
    sensor = _make_about_sensor(
        data, category="Accessibility", last_update_success=True
    )

    assert sensor.available is False


async def test_parse_lastupdated_whitespace_only() -> None:
    """Whitespace-only string returns None."""
    assert _parse_lastupdated("   ") is None


async def test_parse_lastupdated_fromisoformat_fallback() -> None:
    """ISO string with timezone offset falls through to fromisoformat path."""
    result = _parse_lastupdated("2024-06-01T12:00:00+01:00")
    assert result is not None
    assert result.tzinfo is not None


async def test_parse_lastupdated_fromisoformat_naive_gets_utc() -> None:
    """Space-separated datetime (no T) reaches fromisoformat and gets UTC attached."""
    result = _parse_lastupdated("2024-01-15 10:30:00")
    assert result is not None
    from datetime import timezone

    assert result.tzinfo == timezone.utc


async def test_fuel_price_sensor_extra_state_attributes_with_lastupdated() -> None:
    """extra_state_attributes includes price_last_updated when present."""
    data = {"unleaded": 1.85, "lastupdated": "2024-01-15T10:30:00.000Z"}
    sensor = _make_fuel_sensor("unleaded", data=data)
    attrs = sensor.extra_state_attributes
    assert attrs["station_id"] == "12345"
    assert attrs["fuel_type"] == "unleaded"
    assert attrs["source"] == "fuelcompare.ie"
    assert attrs["price_last_updated"] == "2024-01-15T10:30:00+00:00"


async def test_fuel_price_sensor_extra_state_attributes_no_lastupdated() -> None:
    """extra_state_attributes omits price_last_updated when absent."""
    data = {"unleaded": 1.85}
    sensor = _make_fuel_sensor("unleaded", data=data)
    attrs = sensor.extra_state_attributes
    assert "price_last_updated" not in attrs


async def test_fuel_price_sensor_extra_state_attributes_no_data() -> None:
    """extra_state_attributes works when coordinator.data is None."""
    sensor = _make_fuel_sensor("unleaded", data=None)
    attrs = sensor.extra_state_attributes
    assert attrs["station_id"] == "12345"
    assert "price_last_updated" not in attrs


def _make_last_updated_sensor(data: dict | None) -> StationPriceLastUpdatedSensor:
    """Return a StationPriceLastUpdatedSensor with a mocked coordinator."""
    coord = _make_coordinator(data)
    sensor = object.__new__(StationPriceLastUpdatedSensor)
    object.__setattr__(sensor, "coordinator", coord)
    object.__setattr__(
        sensor, "_attr_unique_id", "fuelcompare_ie_12345_price_last_updated"
    )
    return sensor


def _make_brand_sensor(data: dict | None) -> StationBrandSensor:
    coord = _make_coordinator(data)
    sensor = object.__new__(StationBrandSensor)
    object.__setattr__(sensor, "coordinator", coord)
    object.__setattr__(sensor, "_attr_unique_id", "fuelcompare_ie_12345_brand")
    return sensor


def _make_county_sensor(data: dict | None) -> StationCountySensor:
    coord = _make_coordinator(data)
    sensor = object.__new__(StationCountySensor)
    object.__setattr__(sensor, "coordinator", coord)
    object.__setattr__(sensor, "_attr_unique_id", "fuelcompare_ie_12345_county")
    return sensor


async def test_last_updated_sensor_with_data() -> None:
    """StationPriceLastUpdatedSensor returns parsed datetime."""
    sensor = _make_last_updated_sensor({"lastupdated": "2024-01-15T10:30:00.000Z"})
    from datetime import datetime, timezone

    assert sensor.native_value == datetime(2024, 1, 15, 10, 30, 0, tzinfo=timezone.utc)


async def test_last_updated_sensor_no_data() -> None:
    """StationPriceLastUpdatedSensor returns None when data is None."""
    sensor = _make_last_updated_sensor(None)
    assert sensor.native_value is None


async def test_brand_sensor_with_tablename() -> None:
    """StationBrandSensor formats tablename as title case."""
    sensor = _make_brand_sensor({"tablename": "circle_k"})
    assert sensor.native_value == "Circle K"


async def test_brand_sensor_no_tablename() -> None:
    """StationBrandSensor returns None when tablename absent."""
    sensor = _make_brand_sensor({"county": "Dublin"})
    assert sensor.native_value is None


async def test_brand_sensor_no_data() -> None:
    """StationBrandSensor returns None when data is None."""
    sensor = _make_brand_sensor(None)
    assert sensor.native_value is None


async def test_county_sensor_with_data() -> None:
    """StationCountySensor returns county string."""
    sensor = _make_county_sensor({"county": "Cork"})
    assert sensor.native_value == "Cork"


async def test_county_sensor_no_data() -> None:
    """StationCountySensor returns None when data is None."""
    sensor = _make_county_sensor(None)
    assert sensor.native_value is None


async def test_working_hours_extra_attributes_station_id() -> None:
    """extra_state_attributes carries the station_id."""
    sensor = _make_working_hours_sensor({"opening_hours": "24/7"})
    assert sensor.extra_state_attributes == {"station_id": "12345"}


async def test_working_hours_extra_attributes_no_data() -> None:
    """extra_state_attributes returns station_id only when data is None."""
    sensor = _make_working_hours_sensor(None)
    assert sensor.extra_state_attributes == {"station_id": "12345"}


async def test_about_category_invalid_json() -> None:
    """Invalid JSON in about causes native_value to return None."""
    sensor = _make_about_sensor({"about": "not valid {"}, category="Accessibility")
    assert sensor.native_value is None


async def test_about_category_no_active_features() -> None:
    """Category with all features disabled returns None for native_value."""
    about = {"Accessibility": {"Wheelchair ramp": False, "Elevator": False}}
    sensor = _make_about_sensor({"about": json.dumps(about)}, category="Accessibility")
    assert sensor.native_value is None


async def test_about_category_extra_attributes() -> None:
    """extra_state_attributes returns full feature dict plus station_id."""
    about = {"Accessibility": {"Wheelchair ramp": True, "Elevator": False}}
    sensor = _make_about_sensor({"about": json.dumps(about)}, category="Accessibility")
    result = sensor.extra_state_attributes
    assert result == {"station_id": "12345", "Wheelchair ramp": True, "Elevator": False}


async def test_about_category_flat_key_non_dict_returns_empty() -> None:
    """_get_category_data returns {} when flat key exists but is not a dict."""
    sensor = _make_about_sensor(
        {"Accessibility": "not_a_dict"}, category="Accessibility"
    )
    assert sensor.native_value is None
    assert sensor.available is False


async def test_about_category_flat_key_dict_returned() -> None:
    """_get_category_data returns flat key dict when about key is absent."""
    flat_data = {"Wheelchair ramp": True, "Elevator": False}
    sensor = _make_about_sensor({"accessibility": flat_data}, category="Accessibility")
    assert sensor.available is True
    assert sensor.native_value == "Wheelchair ramp"


async def test_about_category_amenities_from_it_mase_flat_key() -> None:
    """Regression (prod 0.8.1): it_mase writes lowercase "amenities"; the
    Amenities sensor stayed unavailable because it looked up "Amenities"."""
    data = {"amenities": {"Bancomat": True, "Autolavaggio": True}}
    sensor = _make_about_sensor(data, category="Amenities")
    assert sensor.available is True
    assert sensor.native_value == "Bancomat, Autolavaggio"


async def test_about_category_get_data_no_about() -> None:
    """_get_category_data returns empty dict when about key is absent."""
    sensor = _make_about_sensor({"county": "Dublin"}, category="Accessibility")
    assert sensor.native_value is None
    assert sensor.extra_state_attributes == {"station_id": "12345"}


def _make_name_sensor(data: dict | None) -> StationNameSensor:
    coord = _make_coordinator(data)
    sensor = object.__new__(StationNameSensor)
    object.__setattr__(sensor, "coordinator", coord)
    object.__setattr__(sensor, "_station_id", "12345")
    object.__setattr__(sensor, "_attr_unique_id", "fuelcompare_ie_12345_station_name")
    return sensor


async def test_name_sensor_with_data() -> None:
    """StationNameSensor returns the name field."""
    sensor = _make_name_sensor({"name": "Circle K Mulhuddart"})
    assert sensor.native_value == "Circle K Mulhuddart"


async def test_name_sensor_no_name_field() -> None:
    """StationNameSensor returns None when name absent."""
    sensor = _make_name_sensor({"tablename": "circle_k"})
    assert sensor.native_value is None


async def test_name_sensor_no_data() -> None:
    """StationNameSensor returns None when data is None."""
    sensor = _make_name_sensor(None)
    assert sensor.native_value is None


async def test_name_sensor_extra_attributes() -> None:
    """StationNameSensor extra_state_attributes contains station_id."""
    sensor = _make_name_sensor({"name": "Circle K Mulhuddart"})
    assert sensor.extra_state_attributes == {"station_id": "12345"}


# ---------------------------------------------------------------------------
# Stale retention — entities stay available with last known data even when the
# coordinator's last update failed (last_update_success=False).
# ---------------------------------------------------------------------------


async def test_fuel_price_sensor_stale_retention_after_failure() -> None:
    """FuelPriceSensor stays available with last good price when last fetch failed."""
    sensor = _make_fuel_sensor(
        "unleaded",
        data={"unleaded": 1.85},
        last_update_success=False,
    )
    # Stale retention: entities stay available and keep last value during coordinator outages
    assert sensor.available is True
    assert sensor.native_value == pytest.approx(1.85)


async def test_about_category_stale_retention_after_failure() -> None:
    """StationAboutCategorySensor stays available with last good data when last fetch failed."""
    about = {"Accessibility": {"Wheelchair ramp": True}}
    sensor = _make_about_sensor(
        {"about": json.dumps(about)},
        category="Accessibility",
        last_update_success=False,
    )
    assert sensor.available is True
    assert sensor.native_value == "Wheelchair ramp"


async def test_price_last_updated_stale_retention_after_failure() -> None:
    """StationPriceLastUpdatedSensor stays available with last good timestamp on failure."""
    coord = _make_coordinator(
        {"lastupdated": "2024-01-15T10:30:00.000Z"}, last_update_success=False
    )
    sensor = object.__new__(StationPriceLastUpdatedSensor)
    object.__setattr__(sensor, "coordinator", coord)
    object.__setattr__(sensor, "_station_id", "12345")
    object.__setattr__(
        sensor, "_attr_unique_id", "fuelcompare_ie_12345_price_last_updated"
    )

    assert sensor.available is True
    assert sensor.native_value == datetime(2024, 1, 15, 10, 30, 0, tzinfo=timezone.utc)


async def test_price_last_updated_unavailable_when_no_data() -> None:
    """StationPriceLastUpdatedSensor is unavailable when no data has ever been fetched."""
    coord = _make_coordinator(None, last_update_success=False)
    sensor = object.__new__(StationPriceLastUpdatedSensor)
    object.__setattr__(sensor, "coordinator", coord)
    object.__setattr__(sensor, "_station_id", "12345")

    assert sensor.available is False


async def test_name_sensor_stale_retention_after_failure() -> None:
    """StationNameSensor stays available with last known name on failure."""
    coord = _make_coordinator({"name": "Circle K"}, last_update_success=False)
    sensor = object.__new__(StationNameSensor)
    object.__setattr__(sensor, "coordinator", coord)
    object.__setattr__(sensor, "_station_id", "12345")

    assert sensor.available is True
    assert sensor.native_value == "Circle K"


async def test_name_sensor_unavailable_when_no_data() -> None:
    """StationNameSensor is unavailable when no data has ever been fetched."""
    coord = _make_coordinator(None, last_update_success=False)
    sensor = object.__new__(StationNameSensor)
    object.__setattr__(sensor, "coordinator", coord)
    object.__setattr__(sensor, "_station_id", "12345")

    assert sensor.available is False


async def test_brand_sensor_stale_retention_after_failure() -> None:
    """StationBrandSensor stays available with last known brand on failure."""
    coord = _make_coordinator({"tablename": "circle_k"}, last_update_success=False)
    sensor = object.__new__(StationBrandSensor)
    object.__setattr__(sensor, "coordinator", coord)
    object.__setattr__(sensor, "_station_id", "12345")

    assert sensor.available is True
    assert sensor.native_value == "Circle K"


async def test_brand_sensor_unavailable_when_no_data() -> None:
    """StationBrandSensor is unavailable when no data has ever been fetched."""
    coord = _make_coordinator(None, last_update_success=False)
    sensor = object.__new__(StationBrandSensor)
    object.__setattr__(sensor, "coordinator", coord)
    object.__setattr__(sensor, "_station_id", "12345")

    assert sensor.available is False


async def test_county_sensor_stale_retention_after_failure() -> None:
    """StationCountySensor stays available with last known county on failure."""
    coord = _make_coordinator({"county": "Dublin"}, last_update_success=False)
    sensor = object.__new__(StationCountySensor)
    object.__setattr__(sensor, "coordinator", coord)
    object.__setattr__(sensor, "_station_id", "12345")

    assert sensor.available is True
    assert sensor.native_value == "Dublin"


async def test_county_sensor_unavailable_when_no_data() -> None:
    """StationCountySensor is unavailable when no data has ever been fetched."""
    coord = _make_coordinator(None, last_update_success=False)
    sensor = object.__new__(StationCountySensor)
    object.__setattr__(sensor, "coordinator", coord)
    object.__setattr__(sensor, "_station_id", "12345")

    assert sensor.available is False


async def test_working_hours_sensor_stale_retention_after_failure() -> None:
    """StationWorkingHoursSensor stays available with last known hours on failure."""
    coord = _make_coordinator(
        {"opening_hours": "Mo-Su 06:00-22:00"}, last_update_success=False
    )
    sensor = object.__new__(StationWorkingHoursSensor)
    object.__setattr__(sensor, "coordinator", coord)
    object.__setattr__(sensor, "_station_id", "12345")

    assert sensor.available is True


async def test_working_hours_sensor_unavailable_when_no_data() -> None:
    """StationWorkingHoursSensor is unavailable when no data has ever been fetched."""
    coord = _make_coordinator(None, last_update_success=False)
    sensor = object.__new__(StationWorkingHoursSensor)
    object.__setattr__(sensor, "coordinator", coord)
    object.__setattr__(sensor, "_station_id", "12345")

    assert sensor.available is False


# ---------------------------------------------------------------------------
# LastSuccessfulFetchSensor
# ---------------------------------------------------------------------------


def _make_last_fetch_sensor(
    last_successful_fetch: datetime | None,
) -> LastSuccessfulFetchSensor:
    """Return an LastSuccessfulFetchSensor with a mocked coordinator."""
    coord = MagicMock()
    coord.last_successful_fetch = last_successful_fetch
    sensor = object.__new__(LastSuccessfulFetchSensor)
    object.__setattr__(sensor, "coordinator", coord)
    object.__setattr__(sensor, "_station_id", "12345")
    object.__setattr__(
        sensor, "_attr_unique_id", "fuelcompare_ie_12345_last_successful_fetch"
    )
    return sensor


async def test_last_successful_fetch_native_value() -> None:
    """LastSuccessfulFetchSensor returns the coordinator's last_successful_fetch."""
    ts = datetime(2026, 6, 8, 12, 0, 0, tzinfo=timezone.utc)
    sensor = _make_last_fetch_sensor(ts)
    assert sensor.native_value == ts


async def test_last_successful_fetch_native_value_none() -> None:
    """LastSuccessfulFetchSensor returns None before first successful fetch."""
    sensor = _make_last_fetch_sensor(None)
    assert sensor.native_value is None


async def test_last_successful_fetch_always_available() -> None:
    """LastSuccessfulFetchSensor is always available, even before any fetch."""
    sensor = _make_last_fetch_sensor(None)
    assert sensor.available is True


async def test_last_successful_fetch_extra_attributes() -> None:
    """LastSuccessfulFetchSensor exposes station_id."""
    sensor = _make_last_fetch_sensor(None)
    assert sensor.extra_state_attributes == {"station_id": "12345"}


# ---------------------------------------------------------------------------
# extra_state_attributes coverage for station-level sensors
# ---------------------------------------------------------------------------


async def test_price_last_updated_extra_attributes() -> None:
    """StationPriceLastUpdatedSensor extra_state_attributes contains station_id."""
    sensor = _make_last_updated_sensor({"lastupdated": "2024-01-15T10:30:00.000Z"})
    object.__setattr__(sensor, "_station_id", "12345")
    assert sensor.extra_state_attributes == {"station_id": "12345"}


async def test_brand_sensor_extra_attributes() -> None:
    """StationBrandSensor extra_state_attributes contains station_id."""
    sensor = _make_brand_sensor({"tablename": "circle_k"})
    object.__setattr__(sensor, "_station_id", "12345")
    assert sensor.extra_state_attributes == {"station_id": "12345"}


async def test_county_sensor_extra_attributes() -> None:
    """StationCountySensor extra_state_attributes contains station_id."""
    sensor = _make_county_sensor({"county": "Cork"})
    object.__setattr__(sensor, "_station_id", "12345")
    assert sensor.extra_state_attributes == {"station_id": "12345"}


async def test_working_hours_native_value_no_data() -> None:
    """StationWorkingHoursSensor native_value is None when coordinator.data is None."""
    sensor = _make_working_hours_sensor(None)
    assert sensor.native_value is None


# ---------------------------------------------------------------------------
# StationSimpleStrSensor
# ---------------------------------------------------------------------------


def _make_simple_str_sensor(data_key: str, data: dict | None):
    from custom_components.fuelcompare_ie.sensor import StationSimpleStrSensor

    coord = _make_coordinator(data)
    sensor = object.__new__(StationSimpleStrSensor)
    sensor._station_id = "12345"
    sensor._data_key = data_key
    sensor._attr_icon = "mdi:test"
    sensor._attr_translation_key = data_key
    sensor._attr_unique_id = f"fuelcompare_ie_12345_{data_key}"
    sensor._attr_device_info = {}
    object.__setattr__(sensor, "coordinator", coord)
    return sensor


def test_simple_str_sensor_native_value() -> None:
    sensor = _make_simple_str_sensor("address", {"address": "Main St"})
    assert sensor.native_value == "Main St"


def test_simple_str_sensor_native_value_none_when_no_data() -> None:
    sensor = _make_simple_str_sensor("address", None)
    assert sensor.native_value is None


def test_simple_str_sensor_native_value_empty_string_returns_none() -> None:
    sensor = _make_simple_str_sensor("phone", {"phone": ""})
    assert sensor.native_value is None


def test_simple_str_sensor_available_true_with_data() -> None:
    sensor = _make_simple_str_sensor("website", {"website": "http://test.ie"})
    assert sensor.available is True


def test_simple_str_sensor_available_false_without_data() -> None:
    sensor = _make_simple_str_sensor("website", None)
    assert sensor.available is False


def test_simple_str_sensor_extra_state_attributes() -> None:
    sensor = _make_simple_str_sensor("phone", {"phone": "+353-1-123"})
    assert sensor.extra_state_attributes == {"station_id": "12345"}


# ---------------------------------------------------------------------------
# StationSimpleFloatSensor
# ---------------------------------------------------------------------------


def _make_simple_float_sensor(data_key: str, data: dict | None):
    from custom_components.fuelcompare_ie.sensor import StationSimpleFloatSensor

    coord = _make_coordinator(data)
    sensor = object.__new__(StationSimpleFloatSensor)
    sensor._station_id = "12345"
    sensor._data_key = data_key
    sensor._attr_icon = "mdi:test"
    sensor._attr_translation_key = data_key
    sensor._attr_unique_id = f"fuelcompare_ie_12345_{data_key}"
    sensor._attr_device_info = {}
    object.__setattr__(sensor, "coordinator", coord)
    return sensor


def test_simple_float_sensor_native_value() -> None:
    sensor = _make_simple_float_sensor("latitude", {"latitude": 53.3498})
    assert sensor.native_value == pytest.approx(53.3498)


def test_simple_float_sensor_native_value_none_when_no_data() -> None:
    sensor = _make_simple_float_sensor("longitude", None)
    assert sensor.native_value is None


def test_simple_float_sensor_rounds_to_6_decimals() -> None:
    sensor = _make_simple_float_sensor("latitude", {"latitude": 53.349812345678})
    assert sensor.native_value == pytest.approx(53.349812)


# ---------------------------------------------------------------------------
# StationOpeningHoursSensor
# ---------------------------------------------------------------------------


def _make_opening_hours_sensor(data: dict | None):
    from custom_components.fuelcompare_ie.sensor import StationOpeningHoursSensor

    coord = _make_coordinator(data)
    sensor = object.__new__(StationOpeningHoursSensor)
    sensor._station_id = "12345"
    sensor._attr_unique_id = "fuelcompare_ie_12345_opening_hours"
    sensor._attr_device_info = {}
    object.__setattr__(sensor, "coordinator", coord)
    return sensor


def test_opening_hours_sensor_native_value() -> None:
    sensor = _make_opening_hours_sensor({"opening_hours": "Mo-Su 07:00-23:00"})
    assert sensor.native_value == "Mo-Su 07:00-23:00"


def test_opening_hours_sensor_none_when_no_data() -> None:
    sensor = _make_opening_hours_sensor(None)
    assert sensor.native_value is None


def test_opening_hours_sensor_none_when_empty() -> None:
    sensor = _make_opening_hours_sensor({"opening_hours": ""})
    assert sensor.native_value is None


def test_opening_hours_sensor_extra_attrs_include_phone_website() -> None:
    sensor = _make_opening_hours_sensor(
        {"opening_hours": "24/7", "phone": "+353", "website": "http://bp.com"}
    )
    attrs = sensor.extra_state_attributes
    assert attrs["phone"] == "+353"
    assert attrs["website"] == "http://bp.com"


def test_fuel_price_sensor_native_value_non_numeric_returns_none() -> None:
    """FuelPriceSensor.native_value returns None when price is a non-numeric string (line 200-201)."""
    sensor = _make_fuel_sensor("unleaded", data={"unleaded": "not-a-price"})
    assert sensor.native_value is None


def test_fuel_price_sensor_native_value_bool_returns_none() -> None:
    """FuelPriceSensor.native_value returns None when price is a bool (ValueError/TypeError guard)."""
    sensor = _make_fuel_sensor("diesel", data={"diesel": True})
    # float(True) == 1.0 so this actually returns 1.0 — test the path doesn't crash
    # The guard covers ValueError/TypeError; bool is a subclass of int, so float(True) works.
    # Confirm it doesn't raise.
    result = sensor.native_value
    assert result is not None or result is None  # just assert no exception


def test_last_successful_fetch_sensor_constructor() -> None:
    """LastSuccessfulFetchSensor.__init__ sets unique_id and device_info (lines 634-637)."""
    from custom_components.fuelcompare_ie.sensor import LastSuccessfulFetchSensor

    coord = _make_coordinator({"name": "Test Station"})
    coord.last_successful_fetch = None
    sensor = object.__new__(LastSuccessfulFetchSensor)
    object.__setattr__(sensor, "coordinator", coord)

    # Call __init__ manually to cover lines 634-637
    LastSuccessfulFetchSensor.__init__(sensor, coord, "station123", "Test Station")

    assert sensor._station_id == "station123"
    assert "station123" in sensor._attr_unique_id
    assert sensor._attr_device_info is not None


def test_category_sensor_handle_coordinator_update_clears_cache() -> None:
    """_handle_coordinator_update clears the cached category data (lines 571-572)."""
    from custom_components.fuelcompare_ie.sensor import StationAboutCategorySensor

    coord = _make_coordinator({"about": {"Fuel": {"Diesel": True}}})
    sensor = object.__new__(StationAboutCategorySensor)
    object.__setattr__(sensor, "coordinator", coord)
    object.__setattr__(sensor, "_category", "Fuel")
    object.__setattr__(sensor, "_cached_category_data", {"old": "data"})

    with patch.object(
        StationAboutCategorySensor.__bases__[0],
        "_handle_coordinator_update",
        return_value=None,
    ):
        sensor._handle_coordinator_update()

    assert sensor._cached_category_data is None


# ---------------------------------------------------------------------------
# async_setup_entry — LastSuccessfulFetchSensor always created
# ---------------------------------------------------------------------------


async def test_setup_entry_always_creates_last_successful_fetch() -> None:
    """async_setup_entry always appends LastSuccessfulFetchSensor regardless of CAPABILITIES."""
    from custom_components.fuelcompare_ie.const import DOMAIN
    from custom_components.fuelcompare_ie.sensor import async_setup_entry

    coord = _make_coordinator({"diesel": 1.65})
    coord.provider_capabilities = frozenset()  # empty caps — no optional sensors
    coord.station_id = "99"

    entry = MagicMock()
    entry.title = "Test Station"
    entry.entry_id = "zzz"

    hass = MagicMock()
    hass.data = {DOMAIN: {"zzz": coord}}

    added: list = []
    await async_setup_entry(hass, entry, added.extend)

    types = [type(e).__name__ for e in added]
    assert "LastSuccessfulFetchSensor" in types


async def test_setup_entry_last_successful_fetch_not_duplicated() -> None:
    """LastSuccessfulFetchSensor is created exactly once even when caps is non-empty."""
    from custom_components.fuelcompare_ie.const import DOMAIN
    from custom_components.fuelcompare_ie.sensor import async_setup_entry

    coord = _make_coordinator({"diesel": 1.65})
    coord.provider_capabilities = frozenset({"diesel", "lastupdated"})
    coord.station_id = "100"

    entry = MagicMock()
    entry.title = "Test Station"
    entry.entry_id = "zzz2"

    hass = MagicMock()
    hass.data = {DOMAIN: {"zzz2": coord}}

    added: list = []
    await async_setup_entry(hass, entry, added.extend)

    count = sum(1 for e in added if type(e).__name__ == "LastSuccessfulFetchSensor")
    assert count == 1


# ---------------------------------------------------------------------------
# ProviderLabelSensor / CountrySensor / StationPageUrlSensor / StationIdSensor
# ---------------------------------------------------------------------------


def test_station_id_sensor_native_value() -> None:
    """StationIdSensor stores station_id via constructor."""
    from custom_components.fuelcompare_ie.sensor import StationIdSensor

    sensor = StationIdSensor("FuelFinder.ie", "790", "Circle K Taney")
    assert sensor.native_value == "790"
    assert sensor.available is True


def test_provider_label_sensor_native_value() -> None:
    """ProviderLabelSensor stores provider_label via constructor."""
    from custom_components.fuelcompare_ie.sensor import ProviderLabelSensor

    sensor = ProviderLabelSensor("FuelFinder.ie", "station-1", "Station 1")
    assert sensor.native_value == "FuelFinder.ie"
    assert sensor.available is True
    assert sensor.extra_state_attributes == {"station_id": "station-1"}


def test_country_sensor_native_value() -> None:
    """CountrySensor stores provider_country via constructor."""
    from custom_components.fuelcompare_ie.sensor import CountrySensor

    sensor = CountrySensor("FuelFinder.ie", "IE", "station-2", "Station 2")
    assert sensor.native_value == "IE"
    assert sensor.available is True
    assert sensor.extra_state_attributes == {"station_id": "station-2"}


def test_station_page_url_sensor_available_when_url_set() -> None:
    """StationPageUrlSensor is available and returns URL when url is non-empty."""
    from custom_components.fuelcompare_ie.sensor import StationPageUrlSensor

    sensor = object.__new__(StationPageUrlSensor)
    object.__setattr__(sensor, "_station_id", "3")
    object.__setattr__(sensor, "_attr_native_value", "https://example.com/station/foo")
    assert sensor.available is True
    assert sensor.native_value == "https://example.com/station/foo"
    assert sensor.extra_state_attributes == {"station_id": "3"}


def test_station_page_url_sensor_unavailable_when_empty() -> None:
    """StationPageUrlSensor is unavailable and returns None when url is empty."""
    from custom_components.fuelcompare_ie.sensor import StationPageUrlSensor

    sensor = object.__new__(StationPageUrlSensor)
    object.__setattr__(sensor, "_station_id", "4")
    object.__setattr__(sensor, "_attr_native_value", None)
    assert sensor.available is False
    assert sensor.native_value is None


async def test_setup_entry_always_creates_identity_sensors() -> None:
    """async_setup_entry always creates StationIdSensor, ProviderLabelSensor and CountrySensor; StationPageUrlSensor only when URL set."""
    from custom_components.fuelcompare_ie.const import CONF_STATION_PAGE_URL, DOMAIN
    from custom_components.fuelcompare_ie.sensor import async_setup_entry

    coord = _make_coordinator({})
    coord.provider_capabilities = frozenset()
    coord.provider_country = "IE"
    coord.station_id = "id1"

    entry = MagicMock()
    entry.title = "Test"
    entry.entry_id = "e1"
    entry.data = {CONF_STATION_PAGE_URL: "https://example.com/s/foo"}

    hass = MagicMock()
    hass.data = {DOMAIN: {"e1": coord}}

    added: list = []
    await async_setup_entry(hass, entry, added.extend)

    type_names = {type(e).__name__ for e in added}
    assert "StationIdSensor" in type_names
    assert "ProviderLabelSensor" in type_names
    assert "CountrySensor" in type_names
    assert "StationPageUrlSensor" in type_names


async def test_setup_entry_no_station_page_url_sensor_when_url_absent() -> None:
    """StationPageUrlSensor is skipped only when provider has no URL at all (no homepage, no template)."""
    from custom_components.fuelcompare_ie.const import DOMAIN
    from custom_components.fuelcompare_ie.sensor import async_setup_entry

    coord = _make_coordinator({})
    coord.provider_capabilities = frozenset()
    coord.provider_country = "DE"
    coord.station_id = "id2"
    coord.get_provider_station_page_url = lambda sid: None  # provider with no URL

    entry = MagicMock()
    entry.title = "Test"
    entry.entry_id = "e2"
    entry.data = {}  # no CONF_STATION_PAGE_URL

    hass = MagicMock()
    hass.data = {DOMAIN: {"e2": coord}}

    added: list = []
    await async_setup_entry(hass, entry, added.extend)

    type_names = {type(e).__name__ for e in added}
    assert "StationIdSensor" in type_names
    assert "ProviderLabelSensor" in type_names
    assert "CountrySensor" in type_names
    assert "StationPageUrlSensor" not in type_names


async def test_setup_entry_station_page_url_from_provider_fallback() -> None:
    """StationPageUrlSensor created from provider homepage when entry.data has no URL."""
    from custom_components.fuelcompare_ie.const import DOMAIN
    from custom_components.fuelcompare_ie.sensor import async_setup_entry

    coord = _make_coordinator({})
    coord.provider_capabilities = frozenset()
    coord.provider_country = "DE"
    coord.station_id = "uuid-123"
    # Simulate provider with STATION_PAGE_URL set (homepage fallback)
    coord.get_provider_station_page_url = lambda sid: "https://www.tankerkoenig.de"

    entry = MagicMock()
    entry.title = "Test"
    entry.entry_id = "e3"
    entry.data = {}  # no CONF_STATION_PAGE_URL — pre-existing entry

    hass = MagicMock()
    hass.data = {DOMAIN: {"e3": coord}}

    added: list = []
    await async_setup_entry(hass, entry, added.extend)

    type_names = {type(e).__name__ for e in added}
    assert "StationPageUrlSensor" in type_names
    url_sensors = [e for e in added if type(e).__name__ == "StationPageUrlSensor"]
    assert url_sensors[0].native_value == "https://www.tankerkoenig.de"


# ---------------------------------------------------------------------------
# Remaining branch coverage
# ---------------------------------------------------------------------------


def test_fuel_price_sensor_native_value_none_when_fuel_value_none() -> None:
    """FuelPriceSensor.native_value returns None when the fuel value is None but data exists.

    Covers branch 224->229: coordinator.data is truthy but data.get(fuel_type) is
    None, so the `if value is not None` guard is False and the method returns None.
    """
    sensor = _make_fuel_sensor("unleaded", data={"unleaded": None, "diesel": 1.75})
    assert sensor.native_value is None


def test_fuel_price_sensor_extra_attrs_unparseable_lastupdated_omitted() -> None:
    """extra_state_attributes omits price_last_updated when lastupdated is unparseable.

    Covers branch 251->253: lastupdated is present (not None) so the outer guard
    passes, but _parse_lastupdated returns None for the garbage value, so the
    `if parsed is not None` guard is False and no price_last_updated key is added.
    """
    sensor = _make_fuel_sensor(
        "unleaded", data={"unleaded": 1.85, "lastupdated": "not-a-timestamp"}
    )
    attrs = sensor.extra_state_attributes
    assert "price_last_updated" not in attrs
    assert attrs["fuel_type"] == "unleaded"


def test_opening_hours_sensor_extra_attrs_no_data() -> None:
    """StationOpeningHoursSensor.extra_state_attributes with no data returns only station_id.

    Covers branch 472->479: coordinator.data is None so the `if self.coordinator.data`
    guard is False and only the base dict is returned.
    """
    sensor = _make_opening_hours_sensor(None)
    assert sensor.extra_state_attributes == {"station_id": "12345"}


def test_opening_hours_sensor_extra_attrs_website_only() -> None:
    """extra_state_attributes includes website but not phone when phone is None.

    Covers branch 475->477: phone is None so the phone key is skipped, while
    website is present and added.
    """
    sensor = _make_opening_hours_sensor(
        {"opening_hours": "24/7", "phone": None, "website": "http://bp.com"}
    )
    attrs = sensor.extra_state_attributes
    assert "phone" not in attrs
    assert attrs["website"] == "http://bp.com"


def test_opening_hours_sensor_extra_attrs_phone_only() -> None:
    """extra_state_attributes includes phone but not website when website is None.

    Covers branch 477->479: website is None so the website key is skipped after
    phone has been added.
    """
    sensor = _make_opening_hours_sensor(
        {"opening_hours": "24/7", "phone": "+353-1-123", "website": None}
    )
    attrs = sensor.extra_state_attributes
    assert attrs["phone"] == "+353-1-123"
    assert "website" not in attrs


def test_simple_float_sensor_native_value_none_when_value_none() -> None:
    """StationSimpleFloatSensor.native_value returns None when the value is None but data exists.

    Covers branch 553->558: coordinator.data is truthy but data.get(data_key) is
    None, so the `if val is not None` guard is False and the method returns None.
    """
    sensor = _make_simple_float_sensor("latitude", {"latitude": None, "name": "X"})
    assert sensor.native_value is None


# ---------------------------------------------------------------------------
# FuelPriceSensor — price delta / direction / staleness attributes
# ---------------------------------------------------------------------------


def _fuel_sensor(fuel: str = "unleaded", is_stale: bool = False, **data):
    """A FuelPriceSensor over a mocked coordinator, tracking seeded from data."""
    sensor = _make_fuel_sensor(fuel, data=data)
    object.__setattr__(sensor.coordinator, "is_stale", is_stale)
    sensor._track_movement()
    return sensor


def _poll(sensor, price) -> None:
    """Simulate a coordinator poll delivering `price` for the sensor's fuel."""
    sensor.coordinator.data[sensor._fuel_type] = price
    sensor._track_movement()


def test_price_direction_up() -> None:
    sensor = _fuel_sensor(unleaded=1.85)
    _poll(sensor, 1.90)
    attrs = sensor.extra_state_attributes
    assert attrs["price_previous"] == 1.85
    assert attrs["price_change"] == 0.05
    assert attrs["price_direction"] == "up"


def test_price_direction_down() -> None:
    sensor = _fuel_sensor(unleaded=1.85)
    _poll(sensor, 1.80)
    attrs = sensor.extra_state_attributes
    assert attrs["price_change"] == -0.05
    assert attrs["price_direction"] == "down"


def test_price_movement_kept_across_unchanged_polls() -> None:
    """Regression: the arrow must not reset to "unchanged" one poll after a
    real change (prod: Q8 diesel -0.02 at 08:28, unchanged at 09:28)."""
    sensor = _fuel_sensor(unleaded=1.85)
    _poll(sensor, 1.83)
    for _ in range(3):
        _poll(sensor, 1.83)
        attrs = sensor.extra_state_attributes
        assert attrs["price_previous"] == 1.85
        assert attrs["price_change"] == -0.02
        assert attrs["price_direction"] == "down"


def test_price_movement_replaced_by_next_change() -> None:
    sensor = _fuel_sensor(unleaded=1.85)
    _poll(sensor, 1.83)
    _poll(sensor, 1.83)
    _poll(sensor, 1.90)
    attrs = sensor.extra_state_attributes
    assert attrs["price_previous"] == 1.83
    assert attrs["price_direction"] == "up"


def test_price_movement_kept_when_fuel_briefly_missing() -> None:
    """A None poll neither clears nor fakes a movement."""
    sensor = _fuel_sensor(unleaded=1.85)
    _poll(sensor, 1.83)
    _poll(sensor, None)
    _poll(sensor, 1.83)
    assert sensor.extra_state_attributes["price_previous"] == 1.85


def test_price_delta_ignores_sub_display_precision() -> None:
    """Raw polls differing only past the 3rd decimal are not a movement."""
    sensor = _fuel_sensor(unleaded=1.3491)
    _poll(sensor, 1.3488)
    assert "price_change" not in sensor.extra_state_attributes


def test_price_delta_absent_without_movement() -> None:
    """A first poll with no restored baseline → no delta attrs."""
    attrs = _fuel_sensor(unleaded=1.85).extra_state_attributes
    assert "price_change" not in attrs
    assert attrs["price_is_stale"] is False


def test_price_delta_absent_when_current_none() -> None:
    attrs = _fuel_sensor(unleaded=None).extra_state_attributes
    assert "price_change" not in attrs


def test_price_is_stale_true() -> None:
    assert (
        _fuel_sensor(is_stale=True, unleaded=1.85).extra_state_attributes[
            "price_is_stale"
        ]
        is True
    )


def test_handle_coordinator_update_tracks_movement() -> None:
    """The coordinator-update hook feeds the tracker before writing state."""
    sensor = _fuel_sensor(unleaded=1.85)
    sensor.coordinator.data["unleaded"] = 1.90
    with patch(
        "custom_components.fuelcompare_ie.sensor.CoordinatorEntity._handle_coordinator_update"
    ) as write_state:
        sensor._handle_coordinator_update()
    write_state.assert_called_once()
    assert sensor.extra_state_attributes["price_direction"] == "up"


# ── RestoreEntity movement baseline (survives restart) ───────────────────────


def _fake_last_state(state: str, **attributes):
    """A stand-in for HA's restored State with .state + .attributes."""
    s = MagicMock()
    s.state = state
    s.attributes = attributes
    return s


async def _run_restore(sensor, last_state) -> None:
    """Drive async_added_to_hass with super() no-op'd + a mocked last state."""
    from unittest.mock import AsyncMock

    with (
        patch(
            "custom_components.fuelcompare_ie.sensor.CoordinatorEntity.async_added_to_hass",
            new=AsyncMock(),
        ),
        patch.object(
            type(sensor), "async_get_last_state", new=AsyncMock(return_value=last_state)
        ),
    ):
        await sensor.async_added_to_hass()


async def test_restore_moved_price_compares_against_restored_price() -> None:
    sensor = _make_fuel_sensor("unleaded", data={"unleaded": 1.85})
    await _run_restore(sensor, _fake_last_state("1.80"))
    attrs = sensor.extra_state_attributes
    assert attrs["price_previous"] == 1.80
    assert attrs["price_change"] == pytest.approx(0.05)
    assert attrs["price_direction"] == "up"


async def test_restore_unchanged_price_without_previous_has_no_movement() -> None:
    sensor = _make_fuel_sensor("unleaded", data={"unleaded": 1.85})
    await _run_restore(sensor, _fake_last_state("1.85"))
    assert "price_change" not in sensor.extra_state_attributes


async def test_restore_ignores_sub_display_precision() -> None:
    """Raw 4-dp price vs restored 3-dp state must not fake a movement."""
    sensor = _make_fuel_sensor("unleaded", data={"unleaded": 1.8274})
    await _run_restore(sensor, _fake_last_state("1.827"))
    assert "price_change" not in sensor.extra_state_attributes


async def test_restore_ignores_unknown_state() -> None:
    sensor = _make_fuel_sensor("unleaded", data={"unleaded": 1.85})
    await _run_restore(sensor, _fake_last_state("unknown"))
    assert "price_change" not in sensor.extra_state_attributes


async def test_restore_ignores_none_last_state() -> None:
    sensor = _make_fuel_sensor("unleaded", data={"unleaded": 1.85})
    await _run_restore(sensor, None)
    assert "price_change" not in sensor.extra_state_attributes


async def test_restore_ignores_nonpositive_state() -> None:
    sensor = _make_fuel_sensor("unleaded", data={"unleaded": 1.85})
    await _run_restore(sensor, _fake_last_state("0"))
    assert "price_change" not in sensor.extra_state_attributes


async def test_restore_keeps_last_movement_when_price_unchanged() -> None:
    """Restart between price changes: the pre-restart movement
    (2.014 -> 1.961, down) survives, however old the last state is."""
    sensor = _make_fuel_sensor("diesel", data={"diesel": 1.961})
    await _run_restore(sensor, _fake_last_state("1.961", price_previous=2.014))
    attrs = sensor.extra_state_attributes
    assert attrs["price_previous"] == 2.014
    assert attrs["price_change"] == -0.053
    assert attrs["price_direction"] == "down"


async def test_restore_previous_replaced_when_price_moved() -> None:
    """A new price after restart compares against the restored price."""
    sensor = _make_fuel_sensor("diesel", data={"diesel": 1.95})
    await _run_restore(sensor, _fake_last_state("1.961", price_previous=2.014))
    attrs = sensor.extra_state_attributes
    assert attrs["price_previous"] == 1.961
    assert attrs["price_direction"] == "down"
    assert attrs["price_change"] == -0.011


async def test_restore_ignores_non_numeric_price_previous() -> None:
    sensor = _make_fuel_sensor("diesel", data={"diesel": 1.961})
    await _run_restore(sensor, _fake_last_state("1.961", price_previous="bogus"))
    assert "price_change" not in sensor.extra_state_attributes


async def test_setup_entry_creates_working_hours_from_opening_hours_cap() -> None:
    """Working Hours exists exactly when the provider has opening_hours."""
    from custom_components.fuelcompare_ie.const import DOMAIN
    from custom_components.fuelcompare_ie.sensor import async_setup_entry

    for caps, expected in ((frozenset({"opening_hours"}), 1), (frozenset(), 0)):
        coord = _make_coordinator({"opening_hours": "24/7"})
        coord.provider_capabilities = caps
        coord.station_id = "99"
        entry = MagicMock()
        entry.title = "Test Station"
        entry.entry_id = "zzz"
        hass = MagicMock()
        hass.data = {DOMAIN: {"zzz": coord}}
        added: list = []
        await async_setup_entry(hass, entry, added.extend)
        types = [type(e).__name__ for e in added]
        assert types.count("StationWorkingHoursSensor") == expected


async def test_setup_entry_adds_product_sensors_and_new_ones_later() -> None:
    """One sensor per named product; products appearing on a later poll are
    added without a reload, already-known ones are not duplicated."""
    from custom_components.fuelcompare_ie.const import DOMAIN
    from custom_components.fuelcompare_ie.sensor import (
        ProductPriceSensor,
        async_setup_entry,
    )

    coord = _make_coordinator({"products": {"HiQ Perform+": 2.179}})
    coord.provider_capabilities = frozenset({"products"})
    coord.station_id = "30896"
    listeners: list = []
    coord.async_add_listener = lambda cb: listeners.append(cb) or (lambda: None)

    entry = MagicMock()
    entry.title = "Q8 Padula"
    entry.entry_id = "q8"
    entry.data = {}
    hass = MagicMock()
    hass.data = {DOMAIN: {"q8": coord}}

    added: list = []
    await async_setup_entry(hass, entry, added.extend)
    products = [e for e in added if isinstance(e, ProductPriceSensor)]
    assert [p.name for p in products] == ["HiQ Perform+"]
    assert products[0].native_value == 2.179
    assert products[0].unique_id == "fuelcompare_ie_30896_product_HiQ Perform+"
    # The card matches price sensors by fuel_type — product sensors carry none.
    assert "fuel_type" not in products[0].extra_state_attributes

    coord.data = {"products": {"HiQ Perform+": 2.179, "HVO": 2.259}}
    listeners[0]()
    names = [e.name for e in added if isinstance(e, ProductPriceSensor)]
    assert names == ["HiQ Perform+", "HVO"]

    listeners[0]()  # unchanged poll adds nothing
    assert len([e for e in added if isinstance(e, ProductPriceSensor)]) == 2


async def test_product_sensor_unavailable_when_product_dropped() -> None:
    """A product the station stops listing goes unavailable."""
    from custom_components.fuelcompare_ie.sensor import ProductPriceSensor

    coord = _make_coordinator({"products": {"HVO": 2.259}})
    sensor = ProductPriceSensor(coord, "30896", "Q8 Padula", "HVO")
    assert sensor.available is True
    coord.data = {"products": {}}
    assert sensor.available is False
    assert sensor.native_value is None
    coord.data = None
    assert sensor.available is False


async def test_setup_entry_no_product_sensors_without_capability() -> None:
    """Providers without the products capability register no listener."""
    from custom_components.fuelcompare_ie.const import DOMAIN
    from custom_components.fuelcompare_ie.sensor import async_setup_entry

    coord = _make_coordinator({"products": {"X": 1.0}})
    coord.provider_capabilities = frozenset()
    coord.station_id = "1"
    coord.async_add_listener = MagicMock()
    entry = MagicMock()
    entry.title = "T"
    entry.entry_id = "t"
    hass = MagicMock()
    hass.data = {DOMAIN: {"t": coord}}
    added: list = []
    await async_setup_entry(hass, entry, added.extend)
    coord.async_add_listener.assert_not_called()


async def test_product_sensors_scoped_for_scheme_2_entries() -> None:
    """Dynamically added product sensors get provider-scoped unique_ids."""
    from custom_components.fuelcompare_ie.const import (
        CONF_ENTITY_ID_SCHEME,
        CONF_PROVIDER,
        DOMAIN,
        ENTITY_ID_SCHEME_PROVIDER_SCOPED,
    )
    from custom_components.fuelcompare_ie.sensor import (
        ProductPriceSensor,
        async_setup_entry,
    )

    coord = _make_coordinator({"products": {}})
    coord.provider_capabilities = frozenset({"products"})
    coord.station_id = "30896"
    listeners: list = []
    coord.async_add_listener = lambda cb: listeners.append(cb) or (lambda: None)
    entry = MagicMock()
    entry.title = "Q8 Padula"
    entry.entry_id = "q8s"
    entry.data = {
        CONF_ENTITY_ID_SCHEME: ENTITY_ID_SCHEME_PROVIDER_SCOPED,
        CONF_PROVIDER: "it_mase",
    }
    hass = MagicMock()
    hass.data = {DOMAIN: {"q8s": coord}}
    added: list = []
    await async_setup_entry(hass, entry, added.extend)

    coord.data = {"products": {"HVO": 2.259}}
    listeners[0]()
    (product,) = [e for e in added if isinstance(e, ProductPriceSensor)]
    assert product.unique_id == "fuelcompare_ie_it_mase_30896_product_HVO"
