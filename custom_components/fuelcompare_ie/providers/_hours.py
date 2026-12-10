"""Shared opening-hours helpers for providers.

Providers that publish per-day open/close times build the OSM
``opening_hours`` string (StationData key) with ``compress_week``.
Opening hours are station-local; ``station_timezone`` says which zone.
"""

from __future__ import annotations

import re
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


_OSM_DAY_INDEX = {"mo": 0, "tu": 1, "we": 2, "th": 3, "fr": 4, "sa": 5, "su": 6}


def day_matches(day_spec: str, today_idx: int) -> bool:
    """Return True if today_idx (0=Mon..6=Sun) is in the OSM day spec."""
    if not day_spec:
        return True  # no day spec → applies all days
    # Handle comma-separated lists like 'Tu-Th,Sa'
    for segment in day_spec.lower().split(","):
        segment = segment.strip()
        if not segment:
            continue
        # L-06: segment looks like a time token (e.g. "07:30") → no day restriction
        if re.match(r"^\d{1,2}:\d{2}", segment):
            return True
        # Handle ranges like 'mo-su', 'mo-fr'
        parts = segment.split("-")
        if len(parts) == 2:
            start = _OSM_DAY_INDEX.get(parts[0][:2])
            end = _OSM_DAY_INDEX.get(parts[1][:2])
            if start is not None and end is not None:
                if start <= end:
                    if start <= today_idx <= end:
                        return True
                else:
                    # wraps: e.g. 'fr-mo'
                    if today_idx >= start or today_idx <= end:
                        return True
        elif len(parts) == 1:
            day = _OSM_DAY_INDEX.get(parts[0][:2])
            if day is not None and today_idx == day:
                return True
    return False  # unparseable or no matching segment


def today_hours(opening_hours: str | None, today_idx: int) -> str | None:
    """Return today's slice of an OSM opening_hours string.

    "Mo-Sa 06:30-19:30; Su 07:00-19:30" on a Sunday → "07:00-19:30";
    "24/7" → "00:00-24:00"; a closed/off day → "closed"; no rule for
    today (or no string) → None. As in OSM, a later rule that covers today
    replaces an earlier one ("Mo-Su 06:00-22:00; Su off" → Sunday closed).
    """
    if not opening_hours or not opening_hours.strip():
        return None
    if (
        "24/7" in opening_hours
        and ";" not in opening_hours
        and not re.match(r"[A-Za-z]{2}[ ,-]", opening_hours.strip())
    ):
        return "00:00-24:00"  # also free text like "Open 24/7"
    today: str | None = None
    for rule in opening_hours.split(";"):
        rule = rule.strip()
        if rule.lower() in ("closed", "off"):
            today = "closed"
            continue
        head, _, rest = rule.partition(" ")
        # A rule that starts with a time ("07:00-23:00") applies to every day.
        day_spec, body = ("", rule) if head[:1].isdigit() else (head, rest.strip())
        if body and day_matches(day_spec, today_idx):
            if body.lower() in ("closed", "off"):
                today = "closed"
            elif body == "24/7":
                today = "00:00-24:00"
            else:
                today = body
    return today
