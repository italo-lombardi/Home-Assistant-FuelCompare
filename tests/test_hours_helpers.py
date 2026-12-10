"""Tests for providers/_hours.py — OSM week compression and station time zones."""

from __future__ import annotations

from zoneinfo import ZoneInfo

import pytest

from custom_components.fuelcompare_ie.providers import PROVIDER_REGISTRY
from custom_components.fuelcompare_ie.providers._hours import (
    COUNTRY_TIMEZONES,
    compress_week,
    day_matches,
    station_timezone,
    today_hours,
)

_HOURS_CAPS = {"opening_hours", "is_open"}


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


@pytest.mark.parametrize(
    ("osm", "weekday", "expected"),
    [
        ("Mo-Sa 06:30-19:30; Su 07:00-19:30", 0, "06:30-19:30"),
        ("Mo-Sa 06:30-19:30; Su 07:00-19:30", 6, "07:00-19:30"),
        ("Mo-Fr 08:00-17:30; Sa,Su 00:00-24:00", 5, "00:00-24:00"),
        ("Mo-Fr 08:00-12:00,14:00-18:00", 2, "08:00-12:00,14:00-18:00"),
        ("Mo-Sa 07:00-21:00; Su closed", 6, "closed"),
        ("Mo-Sa 07:00-21:00; Su off", 6, "closed"),
        ("07:00-23:00", 3, "07:00-23:00"),  # no day spec → every day
        ("24/7", 4, "00:00-24:00"),
        ("Open 24/7", 2, "00:00-24:00"),  # free text, no day spec
        ("Mo-Fr 24/7", 5, None),  # day-spec 24/7 still day-scoped
        ("Mo-Fr 24/7", 1, "00:00-24:00"),
        ("Mo-Fr 08:00-17:00", 5, None),  # no rule for Saturday
        ("Mo; Tu 08:00-17:00", 0, None),  # day without a body is skipped
        ("Mo-Su 06:00-22:00; Su off", 6, "closed"),  # later rule overrides
        ("Mo-Su 06:00-22:00; Su 08:00-12:00", 6, "08:00-12:00"),
        ("Mo-Su 06:00-22:00; Su 08:00-12:00", 0, "06:00-22:00"),
        ("closed", 2, "closed"),
        ("24/7; Su off", 6, "closed"),  # 24/7 is a rule, not a shortcut
        ("24/7; Su off", 0, "00:00-24:00"),
        ("Mo-Fr 24/7", 2, "00:00-24:00"),
        ("", 0, None),
        (None, 0, None),
    ],
)
def test_today_hours(osm, weekday, expected) -> None:
    """today_hours returns today's slice of the weekly OSM string."""
    assert today_hours(osm, weekday) == expected


def test_day_matches_wrapping_range_and_list() -> None:
    """Fr-Mo wraps the week; comma lists match any segment."""
    assert day_matches("Fr-Mo", 0) and day_matches("Fr-Mo", 5)
    assert not day_matches("Fr-Mo", 2)
    assert day_matches("Tu-Th,Sa", 5) and not day_matches("Tu-Th,Sa", 0)
