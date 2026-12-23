"""Lap-time model.

One transparent equation drives both the live simulation and the strategy
forecasts:

    lap_time = base_pace
             + compound_offset          (dry pace of Soft/Medium/Hard/...,
                                          scaled by circuit severity)
             + fuel_penalty             (k_fuel * fuel above/below half tank)
             + degradation_loss         (fuel-corrected tyre loss, s/lap)
             + wet_grip_penalty         (compound suitability for the weather)
             + warmup_penalty           (first laps on a new set)

No stage introduces randomness, so a strategy's predicted time can be checked
against the laps the simulator actually produces.  Assumptions are documented
in ``config/settings.py`` and the tyre parameter file.
"""

from __future__ import annotations

from dataclasses import dataclass

from src.simulation.fuel_model import FuelModel
from src.tyre import degradation
from src.tyre.tyre_model import TyreModel


@dataclass
class LapBreakdown:
    lap_number: int
    compound: str
    tyre_age: int
    base_s: float
    compound_offset_s: float
    degradation_s: float
    wet_penalty_s: float
    fuel_effect_s: float
    lap_time_s: float
    fuel_kg: float
    warmup_s: float = 0.0

    def as_dict(self) -> dict:
        return {
            "lap_number": self.lap_number,
            "compound": self.compound,
            "tyre_age": self.tyre_age,
            "base_s": round(self.base_s, 3),
            "compound_offset_s": round(self.compound_offset_s, 3),
            "degradation_s": round(self.degradation_s, 3),
            "wet_penalty_s": round(self.wet_penalty_s, 3),
            "fuel_effect_s": round(self.fuel_effect_s, 3),
            "warmup_s": round(self.warmup_s, 3),
            "lap_time_s": round(self.lap_time_s, 3),
            "fuel_kg": round(self.fuel_kg, 1),
        }


class LapSimulator:
    def __init__(
        self,
        base_lap_time_s: float,
        tyre_model: TyreModel,
        fuel_model: FuelModel,
    ):
        self.base_lap_time_s = base_lap_time_s
        self.tyre_model = tyre_model
        self.fuel_model = fuel_model

    def lap_time(self, lap_number: int, compound: str, tyre_age: int, weather) -> LapBreakdown:
        """Estimate one lap. ``tyre_age`` is laps already completed on the set."""
        params = self.tyre_model.parameters_for(compound)
        fuel_kg = self.fuel_model.fuel_kg_at_lap(lap_number)

        compound_offset = self.tyre_model.compound_offset_s(compound)
        deg_loss = self.tyre_model.degradation_loss_s(compound, tyre_age, weather)
        wet_penalty = degradation.wet_grip_penalty_s(params, weather.condition)
        fuel_effect = FuelModel.lap_time_effect_s(fuel_kg)
        warmup = self.tyre_model.warmup_penalty_s(compound, tyre_age)

        total = (
            self.base_lap_time_s
            + compound_offset
            + fuel_effect
            + deg_loss
            + wet_penalty
            + warmup
        )
        return LapBreakdown(
            lap_number=lap_number,
            compound=compound,
            tyre_age=tyre_age,
            base_s=self.base_lap_time_s,
            compound_offset_s=compound_offset,
            degradation_s=deg_loss,
            wet_penalty_s=wet_penalty,
            fuel_effect_s=fuel_effect,
            lap_time_s=total,
            fuel_kg=fuel_kg,
            warmup_s=warmup,
        )

    def stint_times(
        self,
        start_lap: int,
        stint_laps: int,
        compound: str,
        start_age: int,
        weather,
    ) -> list[LapBreakdown]:
        """Predict a whole stint, one entry per lap."""
        return [
            self.lap_time(
                lap_number=start_lap + offset,
                compound=compound,
                tyre_age=start_age + offset,
                weather=weather,
            )
            for offset in range(stint_laps)
        ]
