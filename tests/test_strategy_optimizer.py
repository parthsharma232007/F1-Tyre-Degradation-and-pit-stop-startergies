"""Focused tests for the pit-strategy optimiser and decision logic."""

from __future__ import annotations

import pytest

from src.config.race_config import RaceConfig
from src.simulation.race_engine import RaceEngine


@pytest.fixture(scope="module")
def engine() -> RaceEngine:
    config = RaceConfig(
        circuit_id="monza",
        total_laps=20,
        available_compounds=["soft", "medium", "hard"],
        starting_compound="medium",
        initial_weather="dry",
    )
    return RaceEngine(config)


def test_analysis_returns_plans(engine: RaceEngine):
    analysis = engine.analysis
    assert analysis is not None
    assert analysis.evaluated_plans > 0
    assert analysis.fastest is not None
    assert analysis.strategies
    assert analysis.fastest.is_fastest


def test_fastest_plan_has_lowest_predicted_time(engine: RaceEngine):
    analysis = engine.analysis
    assert analysis is not None
    times = [plan.predicted_total_time_s for plan in analysis.strategies]
    assert analysis.fastest.predicted_total_time_s == pytest.approx(min(times))


def test_pit_laps_are_inside_the_race(engine: RaceEngine):
    analysis = engine.analysis
    assert analysis is not None
    for plan in analysis.strategies:
        assert plan.stops in (0, 1, 2)
        assert all(1 <= lap < engine.state.total_laps for lap in plan.pit_laps)


def test_decision_has_explanation_and_alternatives(engine: RaceEngine):
    decision = engine.analysis.decision
    assert decision.action in ("pit_now", "pit_later", "stay_out")
    assert decision.explanation
    assert any(row["option"] == "Stay out" for row in decision.alternatives)


def test_no_stop_prediction_matches_simulation():
    config = RaceConfig(
        circuit_id="monza",
        total_laps=12,
        available_compounds=["medium"],
        starting_compound="medium",
        initial_weather="dry",
    )
    engine = RaceEngine(config)
    predicted = engine.analysis.current_plan.predicted_total_time_s
    engine.advance_laps(engine.state.total_laps)
    assert engine.state.race_time_s == pytest.approx(predicted, abs=0.05)


def test_rain_changes_the_recommendation(engine: RaceEngine):
    analysis = engine.analysis
    assert analysis is not None
    dry_fastest = analysis.fastest
    engine.set_weather("heavy_rain")
    wet_analysis = engine.analysis
    assert wet_analysis is not None
    if dry_fastest and wet_analysis.fastest:
        assert (
            wet_analysis.fastest.predicted_total_time_s
            != dry_fastest.predicted_total_time_s
        )
    engine.set_weather("dry")
