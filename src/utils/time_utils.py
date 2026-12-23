"""Small helpers for formatting race times."""

from __future__ import annotations

import math


def format_lap_time(seconds: float | None) -> str:
    """Format seconds as ``m:ss.mmm`` (or ``h:mm:ss.mmm`` for long totals)."""
    if seconds is None or not math.isfinite(seconds):
        return "—"
    if seconds < 0:
        return f"-{format_lap_time(-seconds)}"

    hours, remainder = divmod(seconds, 3600)
    minutes, secs = divmod(remainder, 60)
    if hours >= 1:
        return f"{int(hours)}:{int(minutes):02d}:{secs:06.3f}"
    return f"{int(minutes)}:{secs:06.3f}"


def format_gap(seconds: float | None, signed: bool = True) -> str:
    """Format a time difference, e.g. ``+0.412s`` or ``-1.20s``."""
    if seconds is None or not math.isfinite(seconds):
        return "—"
    if signed and seconds > 0:
        return f"+{seconds:.3f}s"
    return f"{seconds:.3f}s"


def format_speed_kmh(lap_time_s: float, length_m: float) -> str:
    """Average speed for a lap, derived from its duration."""
    if lap_time_s <= 0:
        return "—"
    return f"{length_m / lap_time_s * 3.6:.0f} km/h"


def format_duration_minutes(seconds: float) -> str:
    """Format an estimated race duration as ``m:ss``."""
    minutes, secs = divmod(max(0.0, seconds), 60)
    return f"{int(minutes)}:{int(secs):02d}"
