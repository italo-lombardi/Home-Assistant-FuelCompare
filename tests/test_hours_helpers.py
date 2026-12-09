"""Tests for providers/_hours.py — OSM week compression and station time zones."""

from __future__ import annotations

from zoneinfo import ZoneInfo

import pytest

from custom_components.fuelcompare_ie.providers import PROVIDER_REGISTRY
from custom_components.fuelcompare_ie.providers._hours import (
    COUNTRY_TIMEZONES,
    compress_week,
    station_timezone,
)

_HOURS_CAPS = {"opening_hours", "working_hours"}


def test_compress_week_none_when_no_data() -> None:
    """A week without any day data gives None."""
    assert compress_week([None] * 7) is None


@pytest.mark.parametrize("zone", sorted(set(COUNTRY_TIMEZONES.values())))
def test_country_timezones_are_valid_iana_zones(zone) -> None:
    """Every mapped zone exists in the tz database."""
    ZoneInfo(zone)


@pytest.mark.parametrize(
    "provider",
    [p for p in PROVIDER_REGISTRY.values() if p.TIMEZONE],
    ids=lambda p: p.PROVIDER_KEY,
)
def test_provider_timezone_overrides_are_valid(provider) -> None:
    """Every TIMEZONE override is a valid IANA zone."""
    ZoneInfo(provider.TIMEZONE)


@pytest.mark.parametrize(
    "provider",
    [p for p in PROVIDER_REGISTRY.values() if p.CAPABILITIES & _HOURS_CAPS],
    ids=lambda p: p.PROVIDER_KEY,
)
def test_every_provider_with_opening_hours_has_a_time_zone(provider) -> None:
    """Opening hours are station-local, so each such provider must resolve a zone
    (TIMEZONE for multi-zone countries, else its COUNTRY must be mapped)."""
    assert station_timezone(provider) is not None


def test_station_timezone_override_beats_country() -> None:
    """A provider's TIMEZONE wins over its COUNTRY mapping."""

    class _Prov:
        COUNTRY = "AU"
        TIMEZONE = "Australia/Perth"

    assert station_timezone(_Prov) == "Australia/Perth"


def test_station_timezone_from_country_and_unknown() -> None:
    """Without TIMEZONE the country decides; multi-zone or unmapped → None."""

    class _Ireland:
        COUNTRY = "IE"
        TIMEZONE = None

    class _Mexico:
        COUNTRY = "MX"
        TIMEZONE = None

    assert station_timezone(_Ireland) == "Europe/Dublin"
    assert station_timezone(_Mexico) is None
