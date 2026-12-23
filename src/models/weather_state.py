"""Weather state shared by every engineering module."""

from __future__ import annotations

from dataclasses import dataclass, field

from config import settings


@dataclass
class WeatherState:
    """Current (simulated) weather conditions.

    ``condition`` is the user-facing state; ``track_temp_c`` is an ApexTyre
    model estimate derived from the condition plus a circuit-specific offset.
    The tyre model scales degradation with track temperature, so weather
    genuinely feeds the maths rather than only changing a label.
    """

    condition: str = "dry"
    circuit_temp_offset_c: float = 0.0
    track_temp_c: float = field(init=False, default=0.0)
    # Incremented whenever the condition changes; used to force a strategy
    # recalculation and to annotate the race history.
    change_count: int = 0

    def __post_init__(self) -> None:
        if self.condition not in settings.WEATHER_LABELS:
            raise ValueError(f"Unknown weather condition: {self.condition}")
        self._refresh_track_temp()

    def _refresh_track_temp(self) -> None:
        self.track_temp_c = (
            settings.WEATHER_TRACK_TEMP_C[self.condition] + self.circuit_temp_offset_c
        )

    @property
    def label(self) -> str:
        return settings.WEATHER_LABELS[self.condition]

    @property
    def wear_factor(self) -> float:
        """Weather multiplier applied to thermal tyre degradation."""
        return settings.WEATHER_WEAR_FACTOR[self.condition]

    @property
    def is_wet(self) -> bool:
        return self.condition != "dry"

    def set_condition(self, condition: str) -> None:
        if condition not in settings.WEATHER_LABELS:
            raise ValueError(f"Unknown weather condition: {condition}")
        if condition != self.condition:
            self.condition = condition
            self.change_count += 1
            self._refresh_track_temp()

    def as_dict(self) -> dict:
        return {
            "condition": self.condition,
            "label": self.label,
            "track_temp_c": round(self.track_temp_c, 1),
            "wear_factor": self.wear_factor,
        }
