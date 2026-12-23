"""The single shared race state.

Both engineering engines (tyre degradation and pit strategy) read from and
write to this object, so there is never a second, divergent copy of the race.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field

from src.models.tyre_state import TyreState
from src.models.weather_state import WeatherState

STATUS_IDLE = "idle"
STATUS_RUNNING = "running"
STATUS_PAUSED = "paused"
STATUS_FINISHED = "finished"


@dataclass
class RaceState:
    # --- Static configuration -------------------------------------------------
    circuit_id: str
    circuit_name: str
    circuit_short_name: str
    country: str
    track_length_m: float
    total_laps: int
    available_compounds: list[str]
    starting_compound: str
    base_lap_time_s: float
    track_wear_factor: float
    pit_loss_s: float
    sim_speed: str
    initial_weather: str

    # --- Live state -----------------------------------------------------------
    status: str = STATUS_IDLE
    current_lap: int = 0  # laps completed
    laps_completed: int = 0  # alias kept in sync with current_lap
    race_time_s: float = 0.0
    weather: WeatherState | None = None
    tyre: TyreState | None = None

    # --- Fuel -----------------------------------------------------------------
    fuel_start_kg: float = 0.0
    fuel_kg: float = 0.0
    fuel_per_lap_kg: float = 0.0

    # --- History --------------------------------------------------------------
    lap_history: list[dict] = field(default_factory=list)
    stints: list[dict] = field(default_factory=list)
    pit_stops: list[dict] = field(default_factory=list)
    weather_log: list[dict] = field(default_factory=list)
    last_lap: dict | None = None

    # Wall-clock timestamp used only to animate the marker within a lap.
    lap_started_at: float = field(default_factory=time.monotonic)
    # Map (car icon) anchors: the fraction of the lap already drawn and the
    # wall-clock time it was set.  The map runs on its own slow clock, so the
    # marker stays readable at every simulation speed and freezes on pause.
    map_anchor_fraction: float = 0.0
    map_anchor_at: float = field(default_factory=time.monotonic)
    # Same anchor on the wall clock, because the browser animates the dot.
    map_anchor_wall: float = field(default_factory=time.time)
    # Stint number that already triggered an automatic pause at the pit window.
    autopause_stint: int = 0

    def __post_init__(self) -> None:
        if self.weather is None:
            self.weather = WeatherState(condition=self.initial_weather)
        if self.tyre is None:
            self.tyre = TyreState(compound=self.starting_compound)

    # ------------------------------------------------------------------ views
    @property
    def remaining_laps(self) -> int:
        return max(0, self.total_laps - self.current_lap)

    @property
    def next_lap_number(self) -> int:
        """The lap number that will be driven next (1-indexed)."""
        return min(self.current_lap + 1, self.total_laps)

    @property
    def is_finished(self) -> bool:
        return self.status == STATUS_FINISHED or self.current_lap >= self.total_laps

    @property
    def progress_fraction(self) -> float:
        """Completed-race fraction, 0..1 (used by the strategy engine)."""
        if self.total_laps == 0:
            return 0.0
        return min(1.0, self.current_lap / self.total_laps)

    @property
    def fuel_fraction(self) -> float:
        return 0.0 if self.fuel_start_kg <= 0 else max(0.0, self.fuel_kg / self.fuel_start_kg)

    def map_fraction(self, now: float | None = None, lap_seconds: float = 15.0) -> float:
        """0..1 position of the car icon on the circuit map.

        The map keeps its own clock: one full lap of the map takes
        ``lap_seconds`` of real time, whatever the simulation speed is.  The
        car therefore moves slowly and steadily, and stops where it is when
        the race is paused.
        """
        if self.is_finished:
            return 0.0
        duration = lap_seconds if lap_seconds > 0 else 15.0
        if self.status != STATUS_RUNNING:
            return max(0.0, min(1.0, self.map_anchor_fraction))
        now = time.monotonic() if now is None else now
        elapsed = max(0.0, now - self.map_anchor_at)
        return (self.map_anchor_fraction + elapsed / duration) % 1.0

    def current_stint(self) -> dict | None:
        return self.stints[-1] if self.stints else None

    def summary(self) -> dict:
        return {
            "circuit": self.circuit_short_name,
            "status": self.status,
            "lap": self.current_lap,
            "total_laps": self.total_laps,
            "compound": self.tyre.compound if self.tyre else None,
            "tyre_age": self.tyre.age_laps if self.tyre else None,
            "weather": self.weather.label if self.weather else None,
            "fuel_kg": round(self.fuel_kg, 1),
            "race_time_s": round(self.race_time_s, 3),
        }
