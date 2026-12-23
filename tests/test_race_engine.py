"""Focused tests for the race engine's lap and pit-stop cycle."""

from __future__ import annotations

import pytest

from src.config.race_config import RaceConfig
from src.models.race_state import STATUS_FINISHED
from src.simulation.race_engine import RaceEngine


def build_engine(total_laps: int = 10) -> RaceEngine:
    config = RaceConfig(
        circuit_id="monza",
        total_laps=total_laps,
        available_compounds=["soft", "medium", "hard"],
        starting_compound="medium",
        initial_weather="dry",
    )
    return RaceEngine(config)


def test_advance_lap_updates_state():
    engine = build_engine()
    record = engine.advance_lap()
    assert record is not None
    assert engine.state.current_lap == 1
    assert engine.tyre.age_laps == 1
    assert len(engine.state.lap_history) == 1
    # The stored record rounds to milliseconds; the state keeps full precision.
    assert engine.state.race_time_s == pytest.approx(record["lap_time_s"], abs=0.001)


def test_pit_stop_resets_tyre_and_adds_loss():
    engine = build_engine()
    engine.advance_laps(5)
    time_before = engine.state.race_time_s
    old_time = engine.tyre.degradation_s

    engine.pit_stop("hard")

    assert engine.tyre.compound == "hard"
    assert engine.tyre.age_laps == 0
    assert engine.tyre.stint_number == 2
    assert engine.tyre.degradation_s < old_time
    assert engine.state.race_time_s == pytest.approx(time_before + engine.pit_loss_s)
    assert engine.state.pit_stops[-1]["lap"] == 5
    assert engine.state.lap_history[-1]["pit_loss_s"] == pytest.approx(engine.pit_loss_s)


def test_pit_stop_needs_a_completed_lap():
    engine = build_engine()
    with pytest.raises(ValueError):
        engine.pit_stop("soft")


def test_cannot_stop_twice_on_the_same_lap():
    engine = build_engine()
    engine.advance_laps(3)
    engine.pit_stop("hard")
    with pytest.raises(ValueError):
        engine.pit_stop("soft")


def test_race_finishes_on_the_last_lap():
    engine = build_engine(total_laps=4)
    engine.advance_laps(10)
    assert engine.state.current_lap == 4
    assert engine.state.status == STATUS_FINISHED
    assert engine.advance_lap() is None


def test_weather_change_affects_tyre_loss():
    engine = build_engine()
    engine.advance_laps(8)
    dry_loss = engine.tyre.degradation_s
    engine.set_weather("heavy_rain")
    assert engine.weather.condition == "heavy_rain"
    assert engine.tyre.degradation_s < dry_loss


def test_restart_clears_history():
    engine = build_engine()
    engine.advance_laps(3)
    engine.pit_stop("soft")
    engine.restart()
    assert engine.state.current_lap == 0
    assert engine.state.lap_history == []
    assert engine.state.pit_stops == []
    assert engine.tyre.compound == engine.config.starting_compound


def test_calibration_overrides_pit_loss():
    engine = build_engine()
    calibration = {"circuits": {"monza": {"pit_loss_s": 25.5}}}
    calibrated = RaceEngine(engine.config, calibration=calibration)
    assert calibrated.pit_loss_s == pytest.approx(25.5)
