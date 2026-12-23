"""Turn raw OpenF1 payloads into calibration summaries.

Only aggregate statistics are kept (median stint lengths, pit-stop stationary
times).  They inform documented model assumptions; they are never used to
replay a historical race.
"""

from __future__ import annotations

from collections import defaultdict
from statistics import median

import pandas as pd

COMPOUND_NAMES = {
    "SOFT": "soft",
    "MEDIUM": "medium",
    "HARD": "hard",
    "INTERMEDIATE": "intermediate",
    "WET": "wet",
}


def stints_dataframe(raw: list[dict]) -> pd.DataFrame:
    if not raw:
        return pd.DataFrame(columns=["driver_number", "stint_number", "compound", "lap_start", "lap_end", "tyre_age_at_start"])
    df = pd.DataFrame(raw)
    df["compound_key"] = df["compound"].str.upper().map(COMPOUND_NAMES).fillna(df["compound"].str.lower())
    return df


def laps_dataframe(raw: list[dict]) -> pd.DataFrame:
    if not raw:
        return pd.DataFrame(columns=["driver_number", "lap_number", "lap_duration", "stint_number"])
    df = pd.DataFrame(raw)
    if "lap_duration" in df:
        df = df[pd.to_numeric(df["lap_duration"], errors="coerce").notna()]
        df["lap_duration"] = df["lap_duration"].astype(float)
    return df


def pit_dataframe(raw: list[dict]) -> pd.DataFrame:
    """Normalise pit data, preferring the current ``lane_duration`` field.

    OpenF1's ``pit_duration``/``lane_duration`` is the full pit-lane time
    (entry to exit), *not* just the stationary stop.  ``stop_duration`` (where
    published, 2024 US GP onwards) is kept separately as reference.
    """
    if not raw:
        return pd.DataFrame(columns=["driver_number", "lap_number", "lane_duration_s"])
    df = pd.DataFrame(raw)
    if "lane_duration" in df and df["lane_duration"].notna().any():
        lane = pd.to_numeric(df["lane_duration"], errors="coerce")
    else:
        lane = pd.to_numeric(df.get("pit_duration"), errors="coerce")
    df = df.assign(lane_duration_s=lane)
    df = df[df["lane_duration_s"].notna()]
    if "stop_duration" in df:
        df["stop_duration_s"] = pd.to_numeric(df["stop_duration"], errors="coerce")
    return df


def weather_summary(raw: list[dict]) -> dict:
    """Aggregate weather readings from a session."""
    if not raw:
        return {"samples": 0}
    df = pd.DataFrame(raw)
    summary = {"samples": len(df)}
    for column in ("air_temperature", "track_temperature", "humidity", "rainfall", "wind_speed"):
        if column in df:
            values = pd.to_numeric(df[column], errors="coerce").dropna()
            if not values.empty:
                summary[f"{column}_median"] = round(float(values.median()), 2)
    return summary


def compound_stint_summary(stints: list[dict]) -> dict[str, dict]:
    """Median completed stint length per compound.

    Stints still running at the flag are included because their recorded
    ``lap_end`` is the final lap.  This is a coarse calibration aid, not an
    official statistic.
    """
    lengths: dict[str, list[int]] = defaultdict(list)
    df = stints_dataframe(stints)
    if df.empty:
        return {}
    for _, row in df.iterrows():
        try:
            start = int(row["lap_start"])
            end = int(row["lap_end"])
        except (TypeError, ValueError):
            continue
        if end >= start:
            lengths[row["compound_key"]].append(end - start + 1)
    return {
        compound: {
            "stints": len(values),
            "median_laps": round(float(median(values)), 1),
            "max_laps": max(values),
        }
        for compound, values in lengths.items()
        if values
    }


def pit_stop_summary(pits: list[dict]) -> dict:
    """Pit-lane and stationary time statistics for a session.

    ``median_s`` is the median full pit-lane time (the pit-loss input).
    ``median_stationary_s`` is reported separately when OpenF1 publishes it.
    """
    df = pit_dataframe(pits)
    if df.empty:
        return {"stops": 0}
    durations = df["lane_duration_s"].tolist()
    summary = {
        "stops": len(durations),
        "median_s": round(float(median(durations)), 2),
        "min_s": round(min(durations), 2),
        "max_s": round(max(durations), 2),
    }
    if "stop_duration_s" in df:
        stationary = df["stop_duration_s"].dropna()
        if not stationary.empty:
            summary["median_stationary_s"] = round(float(stationary.median()), 2)
    return summary
