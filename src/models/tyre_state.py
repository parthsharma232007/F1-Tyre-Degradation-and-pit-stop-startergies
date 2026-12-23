"""Tyre state: the live condition of the set currently on the car.

The numbers here are produced by :mod:`src.tyre.tyre_model` after every lap.
The object itself does not contain physics, which keeps the model and the
state separate (and testable).
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class TyreState:
    compound: str = "medium"
    age_laps: int = 0
    stint_number: int = 1

    # Updated by the tyre model each lap.
    # Pace loss is the fuel-corrected lap-time loss from degradation (s/lap).
    degradation_s: float = 0.0
    degradation_rate_s_per_lap: float = 0.0
    # Useful life comes from pace loss (see src/tyre/degradation.py).
    useful_life_laps: int = 0
    health_pct: float = 100.0
    wear_pct: float = 0.0
    remaining_useful_laps: int = 0
    # Extra loss if the driver stays out three more laps (s).
    projected_loss_next3_s: float = 0.0
    # Absolute race lap the model would stop on, if the set runs to its limit.
    optimal_pit_lap: int | None = None
    # Escalation state machine; the engine owns the hysteresis.
    warning_state: str = "green"
    # Legacy aliases kept so older panels/tests keep working.
    degradation_pct: float = 0.0
    remaining_performance_pct: float = 100.0
    lap_time_penalty_s: float = 0.0
    predicted_remaining_laps: int = 0
    in_cliff: bool = False
    # Conditions the last calculation was performed in, for transparency.
    last_track_wear: float = 1.0
    last_weather_label: str = "Dry"
    last_alpha_s_per_lap: float = 0.0

    # Lap-by-lap tyre condition for the current stint, so a new set can start
    # a fresh curve while older stints remain in the race history.
    stint_history: list[dict] = field(default_factory=list)

    def fit_new_set(self, compound: str, stint_number: int | None = None) -> None:
        """Reset the state for a fresh set of tyres."""
        self.compound = compound
        self.age_laps = 0
        self.degradation_s = 0.0
        self.degradation_rate_s_per_lap = 0.0
        self.useful_life_laps = 0
        self.health_pct = 100.0
        self.wear_pct = 0.0
        self.remaining_useful_laps = 0
        self.projected_loss_next3_s = 0.0
        self.optimal_pit_lap = None
        self.warning_state = "green"
        self.degradation_pct = 0.0
        self.remaining_performance_pct = 100.0
        self.lap_time_penalty_s = 0.0
        self.predicted_remaining_laps = 0
        self.in_cliff = False
        self.stint_history = []
        if stint_number is not None:
            self.stint_number = stint_number

    def as_dict(self) -> dict:
        return {
            "compound": self.compound,
            "age_laps": self.age_laps,
            "stint_number": self.stint_number,
            "degradation_s": round(self.degradation_s, 3),
            "degradation_rate_s_per_lap": round(self.degradation_rate_s_per_lap, 4),
            "useful_life_laps": self.useful_life_laps,
            "health_pct": round(self.health_pct, 1),
            "wear_pct": round(self.wear_pct, 1),
            "remaining_useful_laps": self.remaining_useful_laps,
            "projected_loss_next3_s": round(self.projected_loss_next3_s, 2),
            "optimal_pit_lap": self.optimal_pit_lap,
            "warning_state": self.warning_state,
            "degradation_pct": round(self.degradation_pct, 1),
            "remaining_performance_pct": round(self.remaining_performance_pct, 1),
            "lap_time_penalty_s": round(self.lap_time_penalty_s, 3),
            "predicted_remaining_laps": self.predicted_remaining_laps,
            "in_cliff": self.in_cliff,
        }
