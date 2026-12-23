"""Checks for the calculation rules: degradation, warnings and strategy.

Each test names the behaviour it proves.  A few of them encode the sanity
ranges from the model documentation, so they fail loudly if a parameter change
pushes the physics out of the F1 range.
"""

from __future__ import annotations

import json

import pytest

from config import settings
from src.circuits.circuit_loader import CircuitDatabase
from src.config.race_config import RaceConfig
from src.models.tyre_state import TyreState
from src.simulation.race_engine import RaceEngine
from src.strategy import tyre_warnings
from src.visualization.track_preview import build_track_html


def build_engine(circuit_id: str, laps: int, compound: str = "medium") -> RaceEngine:
    config = RaceConfig(
        circuit_id=circuit_id,
        total_laps=laps,
        available_compounds=["soft", "medium", "hard"],
        starting_compound=compound,
        initial_weather="dry",
    )
    return RaceEngine(config)


def tyre_at(engine: RaceEngine, compound: str, age: int) -> TyreState:
    tyre = TyreState(compound=compound)
    engine.tyre_model.update_live_state(
        tyre, engine.weather, age_laps=age, current_lap=age
    )
    return tyre


# 1 -------------------------------------------------------------------------
def test_degradation_is_positive_after_fuel_correction():
    engine = build_engine("monza", 53)
    fresh = engine.lap_simulator.lap_time(30, "medium", 2, engine.weather)
    worn = engine.lap_simulator.lap_time(30, "medium", 12, engine.weather)
    assert worn.degradation_s > 0
    # Fuel burn hides wear in raw lap times: remove it and the loss is clear.
    fresh_no_fuel = fresh.lap_time_s - fresh.fuel_effect_s
    worn_no_fuel = worn.lap_time_s - worn.fuel_effect_s
    assert worn_no_fuel > fresh_no_fuel + 0.3


# 2 -------------------------------------------------------------------------
def test_monaco_soft_is_not_critical_by_lap_15_but_bahrain_is():
    monaco = build_engine("monaco", 78)
    bahrain = build_engine("bahrain", 57)

    monaco_warning = tyre_warnings.assess(
        tyre_at(monaco, "soft", 15), laps_remaining=40, two_compound_rule_met=True
    )
    bahrain_warning = tyre_warnings.assess(
        tyre_at(bahrain, "soft", 15), laps_remaining=40, two_compound_rule_met=True
    )

    assert monaco_warning["state"] != "critical"
    assert settings.STATE_RANK[bahrain_warning["state"]] > settings.STATE_RANK[
        monaco_warning["state"]
    ]


# 3 -------------------------------------------------------------------------
def test_two_compound_rule_is_enforced_in_a_dry_race():
    engine = build_engine("monza", 40)
    analysis = engine.analysis
    dry = {"soft", "medium", "hard"}
    best = analysis.fastest
    used = set(best.compounds) | {"medium"}
    assert len(used & dry) >= 2, "Fastest plan breaks the two-compound rule"

    # A plan that never changes compound must not be offered as a legal plan.
    one_compound = [
        plan
        for plan in analysis.strategies
        if len(set(plan.compounds) & dry) < 2
    ]
    assert not one_compound


# 4 -------------------------------------------------------------------------
def test_pit_cost_is_the_total_pit_lane_loss():
    engine = build_engine("monza", 30)
    assert 19.0 <= engine.pit_loss_s <= 28.0
    assert engine.pit_loss_s > 5.0, "Pit cost must not be the 2.5s tyre change"
    engine.advance_laps(10)
    before = engine.state.race_time_s
    engine.pit_stop("hard")
    assert engine.state.race_time_s - before == pytest.approx(engine.pit_loss_s)


# 5 -------------------------------------------------------------------------
def test_strategy_flips_from_one_stop_to_two_stops_with_severity():
    low = build_engine("monaco", 50)
    high = build_engine("bahrain", 50)
    assert low.circuit.tyre_severity < high.circuit.tyre_severity
    assert low.analysis.fastest.stops == 1
    assert high.analysis.fastest.stops == 2


# 6 -------------------------------------------------------------------------
def test_finish_override_suppresses_box_now():
    engine = build_engine("monaco", 30)
    worn = tyre_at(engine, "soft", 20)
    assert worn.remaining_useful_laps >= 2
    warning = tyre_warnings.assess(
        worn, laps_remaining=2, two_compound_rule_met=True
    )
    assert warning["state"] == "finish"
    assert warning["wants_stop"] is False

    # Without the rule being met, the same tyre still calls for a stop.
    not_legal = tyre_warnings.assess(
        worn, laps_remaining=2, two_compound_rule_met=False
    )
    assert not_legal["wants_stop"] is True


# 7 -------------------------------------------------------------------------
def test_warning_state_never_flickers_inside_a_stint():
    engine = build_engine("bahrain", 40, compound="soft")
    seen: list[str] = []
    previous_rank = 0
    for _ in range(25):
        engine.advance_lap()
        state = engine.tyre_warning()["state"]
        if state not in seen:
            seen.append(state)
        rank = settings.STATE_RANK[state]
        assert rank >= previous_rank, f"Warning went backwards: {seen}"
        previous_rank = rank

    engine.pit_stop("hard")
    assert engine.tyre_warning()["state"] == "green"


# 8 -------------------------------------------------------------------------
def test_car_dot_stays_on_the_track_line_and_animates_in_the_browser():
    database = CircuitDatabase.load()
    geometry = database.require("monza").load_geometry()
    assert geometry is not None

    worst = max(
        geometry.distance_to_track(*geometry.position_at_time_share(index / 400.0))
        for index in range(400)
    )
    assert worst < 0.01, f"Dot leaves the line by {worst:.3f} m"

    html = build_track_html(geometry, lap_duration_s=12.0, epoch_ms=1000)
    assert "requestAnimationFrame" in html
    assert "animateMotion" not in html
    assert html.count("<circle") == 2
    assert len(geometry.speed_share) == geometry.point_count
    assert min(geometry.speed_share) < max(geometry.speed_share)


# 9 -------------------------------------------------------------------------
def test_circuits_carry_severity_and_pit_loss_fields():
    payload = json.loads(
        (settings.CONFIG_DIR / "circuits.json").read_text(encoding="utf-8")
    )
    for circuit in payload["circuits"]:
        assert 0.4 <= circuit["tyre_severity"] <= 1.6
        assert 19.0 <= circuit["pit_loss_green_s"] <= 28.0
        assert circuit["pit_loss_sc_s"] < circuit["pit_loss_vsc_s"] < circuit["pit_loss_green_s"]
        assert payload["default_laps"][circuit["id"]] > 0


def test_severity_changes_useful_life():
    low = build_engine("monaco", 50)
    high = build_engine("bahrain", 50)
    assert low.tyre_model.useful_life_laps(
        "medium", low.weather
    ) > high.tyre_model.useful_life_laps("medium", high.weather)
