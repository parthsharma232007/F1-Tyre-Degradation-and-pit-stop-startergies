"""Focused tests for the lap-time model."""

from __future__ import annotations

import pytest

from config import settings
from src.models.weather_state import WeatherState
from src.simulation.fuel_model import FuelModel
from src.simulation.lap_simulator import LapSimulator
from src.tyre.tyre_model import TyreModel


@pytest.fixture()
def simulator() -> LapSimulator:
    parameters = settings.load_tyre_parameters()["compounds"]
    model = TyreModel(parameters, 1.0)
    fuel = FuelModel.for_race(5793.0, 53)
    return LapSimulator(82.5, model, fuel)


def test_lap_time_is_sum_of_components(simulator: LapSimulator):
    weather = WeatherState("dry")
    breakdown = simulator.lap_time(10, "medium", 6, weather)
    total = (
        breakdown.base_s
        + breakdown.compound_offset_s
        + breakdown.degradation_s
        + breakdown.wet_penalty_s
        + breakdown.fuel_effect_s
    )
    assert breakdown.lap_time_s == pytest.approx(total)


def test_fresh_tyres_are_faster(simulator: LapSimulator):
    weather = WeatherState("dry")
    fresh = simulator.lap_time(10, "medium", 0, weather)
    worn = simulator.lap_time(10, "medium", 15, weather)
    assert worn.lap_time_s > fresh.lap_time_s


def test_soft_is_faster_than_hard_when_fresh(simulator: LapSimulator):
    weather = WeatherState("dry")
    soft = simulator.lap_time(5, "soft", 0, weather)
    hard = simulator.lap_time(5, "hard", 0, weather)
    assert soft.lap_time_s < hard.lap_time_s


def test_rain_penalises_slicks(simulator: LapSimulator):
    dry = simulator.lap_time(5, "medium", 3, WeatherState("dry"))
    wet = simulator.lap_time(5, "medium", 3, WeatherState("heavy_rain"))
    assert wet.wet_penalty_s > 0.0
    assert wet.lap_time_s > dry.lap_time_s


def test_fuel_burn_lowers_fuel_effect(simulator: LapSimulator):
    early = simulator.lap_time(2, "medium", 0, WeatherState("dry"))
    late = simulator.lap_time(40, "medium", 0, WeatherState("dry"))
    assert late.fuel_kg < early.fuel_kg
    assert late.fuel_effect_s < early.fuel_effect_s
