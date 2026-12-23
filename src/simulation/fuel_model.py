"""Lightweight fuel model.

F1 teams do not publish fuel loads, so these are explicit ApexTyre model
assumptions:

* the car starts with ``FUEL_START_KG`` (M0, assumed 100 kg),
* fuel burns linearly with race distance,
* each kilogram adds ``FUEL_TIME_PENALTY_S_PER_KG`` (assumed 0.03 s/kg).

The burn law is the one used throughout the project:

    fuel_kg(L) = M0 * (1 - (L - 0.5) / total_laps)

so lap ``L`` is driven with the average of the fuel at its start and end.
Circuit base lap times are defined at half tank (``REFERENCE_FUEL_KG``), so the
fuel term is zero at mid-race, positive early and negative late.

Fuel burn makes the car faster, so it hides tyre wear in raw lap times.  The
degradation model is therefore computed separately and is fuel-corrected by
construction: ``alpha`` is a s/lap loss with the fuel effect removed.

Every value here is an estimate, never official data.
"""

from __future__ import annotations

from dataclasses import dataclass

from config import settings


@dataclass
class FuelModel:
    starting_fuel_kg: float
    total_laps: int
    fuel_per_lap_kg: float = 0.0

    def __post_init__(self) -> None:
        if self.fuel_per_lap_kg <= 0 and self.total_laps > 0:
            self.fuel_per_lap_kg = self.starting_fuel_kg / self.total_laps

    @classmethod
    def for_race(cls, track_length_m: float, total_laps: int) -> "FuelModel":
        """M0 fixed by the assumed race fuel limit, not by track length."""
        total = max(1, int(total_laps))
        start = min(settings.MAX_FUEL_KG, settings.FUEL_START_KG)
        return cls(starting_fuel_kg=start, total_laps=total)

    def fuel_at_lap_start(self, lap_number: int) -> float:
        """Fuel onboard when starting lap ``lap_number`` (1-indexed)."""
        total = max(1, self.total_laps)
        fraction = (max(0, lap_number - 1)) / total
        return max(0.0, self.starting_fuel_kg * (1.0 - fraction))

    def fuel_kg_at_lap(self, lap_number: int) -> float:
        """Fuel onboard during lap ``L``: M0 * (1 - (L - 0.5) / total_laps)."""
        total = max(1, self.total_laps)
        fraction = (lap_number - 0.5) / total
        return max(0.0, self.starting_fuel_kg * (1.0 - fraction))

    def fuel_after_lap(self, lap_number: int) -> float:
        burned = self.fuel_per_lap_kg * max(0, lap_number)
        return max(0.0, self.starting_fuel_kg - burned)

    @staticmethod
    def lap_time_effect_s(fuel_kg: float) -> float:
        """Estimated seconds added by running this fuel load w.r.t. half tank."""
        return settings.FUEL_TIME_PENALTY_S_PER_KG * (
            fuel_kg - settings.REFERENCE_FUEL_KG
        )

    def fuel_effect_at_lap(self, lap_number: int) -> float:
        return self.lap_time_effect_s(self.fuel_kg_at_lap(lap_number))

    @property
    def reference_kg(self) -> float:
        return settings.REFERENCE_FUEL_KG
