"""Shared opening-hours helpers for providers.

Providers that publish per-day open/close times build the OSM
``opening_hours`` string (StationData key) with ``compress_week``.
"""

from __future__ import annotations

from collections.abc import Sequence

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
