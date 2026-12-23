"""User-selected race configuration, validated before simulation."""

from __future__ import annotations

from dataclasses import dataclass, field

from config import settings
from src.utils.validation import ValidationResult, validate_race_configuration


@dataclass
class RaceConfig:
    circuit_id: str
    total_laps: int
    available_compounds: list[str]
    starting_compound: str
    initial_weather: str = "dry"
    sim_speed: str = settings.DEFAULT_SIM_SPEED
    tyre_parameters: dict = field(default_factory=dict)

    def validate(self) -> ValidationResult:
        result = validate_race_configuration(
            circuit_id=self.circuit_id,
            total_laps=self.total_laps,
            available_compounds=self.available_compounds,
            starting_compound=self.starting_compound,
            starting_weather=self.initial_weather,
            tyre_parameters=self.tyre_parameters,
        )
        if self.sim_speed not in settings.SIM_SPEEDS:
            result.errors.append(f"Unknown simulation speed '{self.sim_speed}'.")
            result.ok = False
        return result

    def validate_or_raise(self) -> None:
        self.validate().raise_if_invalid()
