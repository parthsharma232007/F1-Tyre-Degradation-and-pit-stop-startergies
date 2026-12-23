"""Build ApexTyre calibration data from historical OpenF1 sessions.

Calibration currently feeds one runtime parameter: the circuit pit-loss
estimate (fixed pit-lane transit plus the session's median stationary time).
Observed compound stint lengths and median lap times are also stored so the
assumptions can be audited and improved later.  All fields are clearly
labelled as OpenF1-derived reference data.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

from config import settings
from src.data import data_processor

CALIBRATION_SCHEMA_VERSION = 1


def estimate_pit_loss_s(pit_summary: dict, fallback_s: float | None = None) -> float:
    """Median full pit-lane time from OpenF1, used directly as pit loss.

    ``pit_duration``/``lane_duration`` already spans pit entry to pit exit, so
    no transit constant is added.  Bounds exclude unusual repairs.
    """
    if not pit_summary or not pit_summary.get("median_s"):
        return float(fallback_s if fallback_s is not None else settings.DEFAULT_PIT_LOSS_S)
    estimate = float(pit_summary["median_s"])
    return round(
        max(settings.PIT_LOSS_MIN_S, min(settings.PIT_LOSS_MAX_S, estimate)), 2
    )


def compound_lap_time_summary(laps: list[dict], stints: list[dict]) -> dict:
    """Median green-ish lap time per compound, joined via driver + stint.

    Laps from the first two laps of a stint are excluded to reduce the effect
    of out-lap traffic and tyre warm-up.  Fuel load still varies across the
    race, so these figures are reference data, not pure compound deltas.
    """
    laps_df = data_processor.laps_dataframe(laps)
    stints_df = data_processor.stints_dataframe(stints)
    if laps_df.empty or stints_df.empty:
        return {}
    if "stint_number" not in laps_df:
        return {}
    merged = laps_df.merge(
        stints_df[["driver_number", "stint_number", "compound_key", "lap_start"]],
        on=["driver_number", "stint_number"],
        how="inner",
    )
    if merged.empty:
        return {}
    merged["laps_into_stint"] = merged["lap_number"] - merged["lap_start"]
    clean = merged[merged["laps_into_stint"] >= 2]
    summary = {}
    for compound, group in clean.groupby("compound_key"):
        if len(group) < 5:
            continue
        summary[compound] = {
            "laps": int(len(group)),
            "median_lap_s": round(float(group["lap_duration"].median()), 3),
        }
    return summary


def build_circuit_calibration(
    circuit: dict,
    session: dict,
    stints: list[dict],
    pits: list[dict],
    weather: list[dict],
    laps: list[dict] | None = None,
) -> dict:
    pit_summary = data_processor.pit_stop_summary(pits)
    return {
        "circuit_id": circuit["id"],
        "circuit_name": circuit["name"],
        "openf1_name": circuit.get("openf1_name"),
        "sessions": [
            {
                "year": session.get("year"),
                "session_key": session.get("session_key"),
                "date_start": session.get("date_start"),
            }
        ],
        "pit_loss_s": estimate_pit_loss_s(pit_summary, circuit.get("pit_loss_s")),
        "pit_stationary": pit_summary,
        "compound_stint_lengths": data_processor.compound_stint_summary(stints),
        "observed_compound_lap_times": compound_lap_time_summary(laps or [], stints),
        "weather": data_processor.weather_summary(weather),
    }


def assemble_calibration(circuits: list[dict]) -> dict:
    return {
        "schema_version": CALIBRATION_SCHEMA_VERSION,
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "source": "OpenF1 API (https://openf1.org)",
        "notes": (
            "OpenF1-derived reference data. pit_loss_s is the median full pit-lane "
            "time (entry to exit) from the selected race session. Compound stint "
            "lengths and observed lap times are reference statistics only; they are "
            "not a historical replay and are not used as hardcoded simulation results."
        ),
        "circuits": {entry["circuit_id"]: entry for entry in circuits},
    }


def save_calibration(payload: dict, path: Path | None = None) -> Path:
    path = Path(path or settings.CALIBRATION_FILE)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(payload, handle, indent=2)
    return path


def load_calibration(path: Path | None = None) -> dict | None:
    path = Path(path or settings.CALIBRATION_FILE)
    if not path.exists():
        return None
    try:
        with open(path, "r", encoding="utf-8") as handle:
            return json.load(handle)
    except (OSError, json.JSONDecodeError):
        return None
