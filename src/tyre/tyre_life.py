"""Tyre life helpers built on the degradation model.

These functions answer strategic questions: how long is this set still
competitive, which compound suits the current weather, and how much pace a
fresh set is expected to gain.
"""

from __future__ import annotations

from config import settings
from src.tyre.tyre_model import TyreModel


def competitive_life_remaining(
    model: TyreModel, compound: str, age_laps: int, weather
) -> int:
    """Laps remaining before the pace loss reaches the useful-life limit."""
    return model.remaining_laps(compound, age_laps, weather)


def compound_fresh_penalty(model: TyreModel, compound: str, weather) -> float:
    """Fresh-tyre disadvantage in this weather (before degradation).

    Combines the compound's dry pace offset with its wet-weather grip penalty,
    which is how the strategy engine decides between, e.g., a slick and an
    intermediate in the rain.
    """
    params = model.parameters_for(compound)
    wet = params.get("wet_grip_penalty_s", {}).get(weather.condition, 0.0)
    return model.compound_offset_s(compound) + wet


def rank_compounds_for_weather(
    model: TyreModel, compounds: list[str], weather
) -> list[tuple[str, float]]:
    """Order compounds by fresh-set pace in current conditions.

    Returns ``[(compound, penalty_seconds), ...]`` fastest first.  Used for the
    "best compound for these conditions" hint and as a sanity check on the
    strategy results.
    """
    ranked = [(c, compound_fresh_penalty(model, c, weather)) for c in compounds]
    return sorted(ranked, key=lambda item: item[1])


def projected_loss_at_life(
    model: TyreModel, compound: str, life_laps: int, weather
) -> float:
    """Estimated loss (s) at the end of a given stint length."""
    return model.degradation_loss_s(compound, life_laps, weather)


def stint_is_viable(
    model: TyreModel, compound: str, stint_laps: int, weather, max_loss_s: float | None = None
) -> bool:
    """A stint is viable if projected loss stays inside the useful-life limit."""
    if stint_laps <= 0:
        return False
    limit = settings.DEG_LOSS_LIMIT_S if max_loss_s is None else max_loss_s
    return model.degradation_loss_s(compound, stint_laps, weather) <= limit


