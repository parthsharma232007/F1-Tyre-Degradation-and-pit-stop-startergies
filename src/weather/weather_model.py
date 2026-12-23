"""Weather model.

Weather is an input to the simulation, not a label.  A condition determines:

* the estimated track temperature (which scales thermal degradation),
* the degradation multiplier (a wet track cools the tyres),
* each compound's grip penalty in those conditions.

Changing the weather therefore changes tyre state, lap times and strategy
predictions immediately.  The race never restarts.
"""

from __future__ import annotations

from config import settings
from src.models.weather_state import WeatherState
from src.tyre.tyre_model import TyreModel


def create_weather(condition: str, circuit_temp_offset_c: float = 0.0) -> WeatherState:
    return WeatherState(condition=condition, circuit_temp_offset_c=circuit_temp_offset_c)


def change_weather(weather: WeatherState, condition: str) -> bool:
    """Change conditions in place. Returns True if the condition actually changed."""
    if condition == weather.condition:
        return False
    weather.set_condition(condition)
    return True


def condition_effects(model: TyreModel, weather: WeatherState) -> dict:
    """Summarise what the current weather does to the tyre model."""
    effects = {
        "track_temp_c": round(weather.track_temp_c, 1),
        "track_wear_factor": round(weather.wear_factor, 2),
        "combined_wear_factor": round(model.wear_factor(weather), 2),
        "label": weather.label,
    }
    return effects


def tyre_suitability(
    model: TyreModel, compounds: list[str], weather: WeatherState
) -> list[dict]:
    """Rank enabled compounds for the current weather.

    Suitability is the fresh-tyre time penalty: compound offset plus wet grip
    penalty.  This is an ApexTyre estimate derived from the tyre parameters.
    """
    rows = []
    for compound in compounds:
        params = model.parameters_for(compound)
        dry_offset = params["base_offset_s"]
        wet_penalty = params.get("wet_grip_penalty_s", {}).get(weather.condition, 0.0)
        rows.append(
            {
                "compound": compound,
                "name": params.get("name", compound.title()),
                "colour": params.get("colour", "#9AA0A6"),
                "fresh_penalty_s": dry_offset + wet_penalty,
                "dry_offset_s": dry_offset,
                "wet_penalty_s": wet_penalty,
            }
        )
    rows.sort(key=lambda row: row["fresh_penalty_s"])
    return rows


def weather_options() -> dict[str, str]:
    return dict(settings.WEATHER_LABELS)
