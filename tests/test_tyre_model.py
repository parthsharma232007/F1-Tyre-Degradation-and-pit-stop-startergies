"""Focused tests for the tyre degradation model."""

from __future__ import annotations

import pytest

from config import settings
from src.models.tyre_state import TyreState
from src.models.weather_state import WeatherState
from src.tyre.tyre_model import TyreModel


def build_model(track_wear: float = 1.0) -> TyreModel:
    return TyreModel(settings.load_tyre_parameters()["compounds"], track_wear)


def test_loss_grows_with_age():
    model = build_model()
    weather = WeatherState("dry")
    losses = [model.degradation_loss_s("medium", age, weather) for age in (0, 5, 10, 20)]
    assert losses[0] == 0.0
    assert losses == sorted(losses)
    assert losses[-1] > losses[1]


def test_track_severity_scales_loss():
    weather = WeatherState("dry")
    low = build_model(track_wear=0.8).degradation_loss_s("medium", 15, weather)
    high = build_model(track_wear=1.6).degradation_loss_s("medium", 15, weather)
    assert high > low > 0
    # Severity scales alpha_base; the track-temperature term is added on top,
    # so the ratio is close to, but not exactly, 2.0.
    assert 1.5 < high / low < 2.0


def test_wet_weather_wears_less():
    model = build_model()
    dry = model.degradation_loss_s("medium", 12, WeatherState("dry"))
    wet = model.degradation_loss_s("medium", 12, WeatherState("heavy_rain"))
    assert wet < dry


def test_remaining_performance_falls_and_cliff_is_flagged():
    model = build_model()
    weather = WeatherState("dry")
    tyre = TyreState(compound="soft")
    model.update_live_state(tyre, weather, age_laps=0)
    assert tyre.remaining_performance_pct == 100.0

    model.update_live_state(tyre, weather, age_laps=10)
    assert tyre.remaining_performance_pct < 100.0
    assert tyre.degradation_s > 0.0
    assert tyre.in_cliff is False

    model.update_live_state(tyre, weather, age_laps=30)
    assert tyre.in_cliff is True


def test_compound_order_matches_parameters():
    model = build_model()
    weather = WeatherState("dry")
    soft = model.degradation_loss_s("soft", 10, weather)
    hard = model.degradation_loss_s("hard", 10, weather)
    assert soft > hard
