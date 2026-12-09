"""Shared opening-hours helpers for providers.

Providers that publish per-day open/close times build the OSM
``opening_hours`` string (StationData key) with ``compress_week``.
Opening hours are station-local; ``station_timezone`` says which zone.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

# Single-zone countries served by a provider. Multi-zone countries (AU, CA,
# MX, ES with the Canaries, PT with the Azores) and "EU" are deliberately
# absent: their providers set BaseProvider.TIMEZONE, or fall back to the
# Home Assistant time zone.
COUNTRY_TIMEZONES: dict[str, str] = {
    "AD": "Europe/Andorra",
    "AL": "Europe/Tirane",
    "AT": "Europe/Vienna",
    "BA": "Europe/Sarajevo",
    "BE": "Europe/Brussels",
    "CH": "Europe/Zurich",
    "CZ": "Europe/Prague",
    "DE": "Europe/Berlin",
    "DK": "Europe/Copenhagen",
    "FI": "Europe/Helsinki",
    "FR": "Europe/Paris",
    "GB": "Europe/London",
    "GR": "Europe/Athens",
    "HR": "Europe/Zagreb",
    "IE": "Europe/Dublin",
    "IS": "Atlantic/Reykjavik",
    "IT": "Europe/Rome",
    "KR": "Asia/Seoul",
    "LT": "Europe/Vilnius",
    "LU": "Europe/Luxembourg",
    "MD": "Europe/Chisinau",
    "ME": "Europe/Podgorica",
    "MT": "Europe/Malta",
    "NL": "Europe/Amsterdam",
    "NO": "Europe/Oslo",
    "PL": "Europe/Warsaw",
    "RO": "Europe/Bucharest",
    "SE": "Europe/Stockholm",
    "SI": "Europe/Ljubljana",
}


def station_timezone(provider: Any) -> str | None:
    """Return the IANA zone of a provider's stations, or None if unknown.

    The provider's own TIMEZONE wins (multi-zone countries); otherwise the
    zone is derived from its COUNTRY.
    """
    return getattr(provider, "TIMEZONE", None) or COUNTRY_TIMEZONES.get(
        getattr(provider, "COUNTRY", "")
    )


OSM_DAYS = ("Mo", "Tu", "We", "Th", "Fr", "Sa", "Su")


def compress_week(windows: Sequence[str | None]) -> str | None:
    """Join seven Mon–Sun day windows into an OSM opening_hours string.

    Each window is an OSM time spec ("06:30-19:30", "00:00-24:00", "closed")
    or None when the day has no data (the day is omitted). Consecutive days
    with the same window are compressed into ranges, e.g.
    ``["06:30-19:30"] * 6 + ["07:00-19:30"]`` → "Mo-Sa 06:30-19:30; Su 07:00-19:30".
    Returns None when no day has data.
    """
    rules: list[str] = []
    i = 0
    while i < 7:
        if windows[i] is None:
            i += 1
            continue
        j = i + 1
        while j < 7 and windows[j] == windows[i]:
            j += 1
        days = OSM_DAYS[i] if j == i + 1 else f"{OSM_DAYS[i]}-{OSM_DAYS[j - 1]}"
        rules.append(f"{days} {windows[i]}")
        i = j
    return "; ".join(rules) or None
