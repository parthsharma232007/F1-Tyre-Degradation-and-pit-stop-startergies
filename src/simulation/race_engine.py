"""Race engine: the update cycle that ties every module together.

One lap tick performs the documented sequence:

    1. read the shared race state
    2. estimate the next lap (fuel → compound → degradation → weather)
    3. add the lap time, burn fuel, age the tyres
    4. recompute tyre condition for the *new* age
    5. record history
    6. refresh the strategy analysis and recommendation
    7. finish the race if the last lap is complete

Weather changes and pit stops call the same recomputation path, so the tyre
model, lap-time model, strategy engine and dashboard always agree.
"""

from __future__ import annotations

import time

from config import settings
from src.circuits.circuit_loader import CircuitDatabase
from src.config.race_config import RaceConfig
from src.models.race_state import (
    STATUS_FINISHED,
    STATUS_IDLE,
    STATUS_PAUSED,
    STATUS_RUNNING,
    RaceState,
)
from src.models.strategy_result import StrategyAnalysis
from src.models.tyre_state import TyreState
from src.simulation.fuel_model import FuelModel
from src.simulation.lap_simulator import LapSimulator
from src.strategy import tyre_warnings
from src.strategy.strategy_optimizer import StrategyOptimizer
from src.tyre.tyre_model import TyreModel
from src.weather.weather_model import change_weather, create_weather


class RaceEngine:
    def __init__(
        self,
        config: RaceConfig,
        tyre_parameters: dict | None = None,
        calibration: dict | None = None,
        circuit_database: CircuitDatabase | None = None,
    ):
        self.config = config
        self.tyre_parameters = tyre_parameters or settings.load_tyre_parameters()["compounds"]
        config.tyre_parameters = self.tyre_parameters
        config.validate_or_raise()

        self.database = circuit_database or CircuitDatabase.load()
        self.circuit = self.database.require(config.circuit_id)

        calibration = calibration if calibration is not None else settings.load_calibration()
        self.pit_loss_s = self._resolve_pit_loss(calibration)
        self.tyre_model = TyreModel(self.tyre_parameters, self.circuit.tyre_severity)
        self.fuel_model = FuelModel.for_race(self.circuit.length_m, config.total_laps)
        self.lap_simulator = LapSimulator(
            self.circuit.base_lap_time_s, self.tyre_model, self.fuel_model
        )
        self.optimizer = StrategyOptimizer(
            tyre_model=self.tyre_model,
            lap_simulator=self.lap_simulator,
            available_compounds=config.available_compounds,
            total_laps=config.total_laps,
            pit_loss_s=self.pit_loss_s,
        )

        # Load the real circuit outline once; the UI shows an explicit warning
        # if it is unavailable rather than drawing an invented layout.
        self.geometry = self.circuit.load_geometry()

        # Warning state machine memory: the last shown state and the stint it
        # belongs to.  The state may only escalate inside one stint.
        self._warning_state = "green"
        self._warning_stint = 1
        self.warning: dict = {}

        self.state = self._build_state()
        self.analysis: StrategyAnalysis | None = None
        self.initial_prediction_s: float | None = None
        self.refresh_strategy()
        if self.analysis and self.analysis.fastest:
            self.initial_prediction_s = self.analysis.fastest.predicted_total_time_s

    # ------------------------------------------------------------------ setup
    def _resolve_pit_loss(self, calibration: dict | None) -> float:
        """Circuit pit loss, optionally calibrated from OpenF1 pit durations."""
        pit_loss = self.circuit.pit_loss_green_s
        if calibration:
            circuit_cal = (calibration.get("circuits") or {}).get(self.circuit.id)
            if circuit_cal and circuit_cal.get("pit_loss_s"):
                pit_loss = float(circuit_cal["pit_loss_s"])
        return pit_loss

    def _build_state(self) -> RaceState:
        state = RaceState(
            circuit_id=self.circuit.id,
            circuit_name=self.circuit.name,
            circuit_short_name=self.circuit.short_name,
            country=self.circuit.country,
            track_length_m=self.circuit.length_m,
            total_laps=self.config.total_laps,
            available_compounds=list(self.config.available_compounds),
            starting_compound=self.config.starting_compound,
            base_lap_time_s=self.circuit.base_lap_time_s,
            track_wear_factor=self.circuit.tyre_severity,
            pit_loss_s=self.pit_loss_s,
            sim_speed=self.config.sim_speed,
            initial_weather=self.config.initial_weather,
            status=STATUS_IDLE,
            weather=create_weather(
                self.config.initial_weather, self.circuit.track_temp_offset_c
            ),
            tyre=TyreState(
                compound=self.config.starting_compound, age_laps=0, stint_number=1
            ),
            fuel_start_kg=self.fuel_model.starting_fuel_kg,
            fuel_kg=self.fuel_model.starting_fuel_kg,
            fuel_per_lap_kg=self.fuel_model.fuel_per_lap_kg,
            stints=[
                {
                    "stint": 1,
                    "compound": self.config.starting_compound,
                    "start_lap": 1,
                    "end_lap": None,
                    "laps": 0,
                }
            ],
            weather_log=[{"lap": 0, "condition": self.config.initial_weather}],
        )
        self.tyre_model.update_live_state(state.tyre, state.weather, current_lap=0)
        return state

    @property
    def used_compounds(self) -> list[str]:
        """Every compound fitted so far, oldest first (for the two-compound rule)."""
        used = [self.state.starting_compound]
        used.extend(stop["to"] for stop in self.state.pit_stops)
        return used

    # ------------------------------------------------------------- properties
    @property
    def tyre(self) -> TyreState:
        assert self.state.tyre is not None
        return self.state.tyre

    @property
    def weather(self):
        assert self.state.weather is not None
        return self.state.weather

    @property
    def current_loss_s(self) -> float:
        return self.tyre.degradation_s

    @property
    def lap_wall_seconds(self) -> float:
        """Wall-clock seconds one simulated lap takes at the current speed."""
        return float(settings.SIM_SPEEDS.get(self.state.sim_speed, 0.7))

    @property
    def map_lap_seconds(self) -> float:
        """Wall-clock seconds the car takes to cross the map once.

        The map has its own slow clock so the car stays readable at every
        simulation speed.
        """
        scaled = self.circuit.base_lap_time_s * settings.MAP_LAP_SCALE
        return max(
            settings.MAP_LAP_MIN_S, min(settings.MAP_LAP_MAX_S, scaled)
        )

    def map_fraction(self) -> float:
        """0..1 position of the car icon on the circuit map."""
        return self.state.map_fraction(lap_seconds=self.map_lap_seconds)

    def map_epoch_ms(self) -> int:
        """Wall-clock epoch (ms) at which the map dot was at the start line.

        The browser computes the dot position from this epoch, so a page
        refresh or a Streamlit rerun does not restart the animation.
        """
        duration = self.map_lap_seconds
        anchor_fraction = self.state.map_anchor_fraction
        anchor_wall = self.state.map_anchor_wall
        return int(round((anchor_wall - anchor_fraction * duration) * 1000.0))

    # ------------------------------------------------------------- controls
    def start(self) -> None:
        if self.state.is_finished:
            self.restart()
        if self.state.status in (STATUS_IDLE, STATUS_PAUSED):
            self.state.status = STATUS_RUNNING
            # Restart the lap and map clocks; the map keeps the fraction it
            # had, so the car does not snap back to the start line.
            self.state.lap_started_at = time.monotonic()
            self.state.map_anchor_at = time.monotonic()
            self.state.map_anchor_wall = time.time()

    def pause(self) -> None:
        if self.state.status == STATUS_RUNNING:
            self.state.map_anchor_fraction = self.map_fraction()
            self.state.map_anchor_at = time.monotonic()
            self.state.map_anchor_wall = time.time()
            self.state.status = STATUS_PAUSED

    def resume(self) -> None:
        if self.state.status == STATUS_PAUSED and not self.state.is_finished:
            self.start()

    def restart(self) -> None:
        """Reset everything to lap 0, keeping the same configuration."""
        self.state = self._build_state()
        self._warning_state = "green"
        self._warning_stint = 1
        self.analysis = None
        self.initial_prediction_s = None
        self.refresh_strategy()
        if self.analysis and self.analysis.fastest:
            self.initial_prediction_s = self.analysis.fastest.predicted_total_time_s

    def set_speed(self, speed: str) -> None:
        if speed not in settings.SIM_SPEEDS:
            raise ValueError(f"Unknown simulation speed: {speed}")
        self.config.sim_speed = speed
        self.state.sim_speed = speed

    # --------------------------------------------------------------- updates
    def advance_lap(self) -> dict | None:
        """Simulate the next lap and return its record."""
        if self.state.is_finished:
            return None
        state = self.state
        lap_number = state.current_lap + 1

        breakdown = self.lap_simulator.lap_time(
            lap_number=lap_number,
            compound=self.tyre.compound,
            tyre_age=self.tyre.age_laps,
            weather=self.weather,
        )

        state.race_time_s += breakdown.lap_time_s
        state.current_lap = lap_number
        state.laps_completed = lap_number
        state.fuel_kg = self.fuel_model.fuel_after_lap(lap_number)

        # The lap just completed adds one lap of age to the set.
        self.tyre.age_laps += 1
        self.tyre_model.update_live_state(self.tyre, self.weather, current_lap=lap_number)
        self.tyre_model.record_stint_lap(self.tyre, lap_number)

        stint = state.current_stint()
        if stint:
            stint["laps"] = stint.get("laps", 0) + 1
            stint["end_lap"] = lap_number

        record = {
            **breakdown.as_dict(),
            "tyre_age": breakdown.tyre_age,
            "degradation_after_s": round(self.tyre.degradation_s, 3),
            "remaining_pct": round(self.tyre.remaining_performance_pct, 1),
            "weather": self.weather.condition,
            "pit_loss_s": 0.0,
            "cumulative_time_s": round(state.race_time_s, 3),
            "stint": self.tyre.stint_number,
        }
        state.lap_history.append(record)
        state.last_lap = record
        state.lap_started_at = time.monotonic()
        # Keep the map clock running across the lap boundary: the car does not
        # jump back to the start line when a lap is simulated.
        state.map_anchor_fraction = self.map_fraction()
        state.map_anchor_at = time.monotonic()
        state.map_anchor_wall = time.time()

        if self.state.status == STATUS_IDLE:
            self.state.status = STATUS_PAUSED
            state.map_anchor_fraction = 0.0
            state.map_anchor_wall = time.time()

        if state.current_lap >= state.total_laps:
            state.status = STATUS_FINISHED

        self.refresh_strategy()
        return record

    def advance_laps(self, count: int) -> None:
        for _ in range(max(0, count)):
            if self.state.is_finished:
                break
            self.advance_lap()

    def pit_stop(self, compound: str) -> None:
        """Box at the end of the current lap and fit a fresh set."""
        if self.state.is_finished:
            raise ValueError("The race is finished.")
        if self.state.current_lap <= 0:
            raise ValueError("Complete a lap before pitting.")
        if compound not in self.state.available_compounds:
            raise ValueError(f"{compound} is not an available compound.")
        if self.state.pit_stops and self.state.pit_stops[-1]["lap"] == self.state.current_lap:
            raise ValueError("The car has already stopped this lap.")

        state = self.state
        previous_compound = self.tyre.compound
        state.race_time_s += self.pit_loss_s

        stint = state.current_stint()
        if stint:
            stint["end_lap"] = state.current_lap
        new_stint_number = self.tyre.stint_number + 1

        state.pit_stops.append(
            {
                "lap": state.current_lap,
                "from": previous_compound,
                "to": compound,
                "time_loss_s": round(self.pit_loss_s, 3),
                "race_time_s": round(state.race_time_s, 3),
            }
        )
        state.stints.append(
            {
                "stint": new_stint_number,
                "compound": compound,
                "start_lap": state.current_lap + 1,
                "end_lap": None,
                "laps": 0,
            }
        )

        self.tyre.fit_new_set(compound, stint_number=new_stint_number)
        self.tyre_model.update_live_state(
            self.tyre, self.weather, age_laps=0, current_lap=state.current_lap
        )
        # A new set starts a new warning sequence.
        self._warning_state = "green"
        self._warning_stint = new_stint_number

        # Annotate the lap that included the stop for the history table.
        if state.lap_history:
            state.lap_history[-1]["pit_loss_s"] = round(self.pit_loss_s, 3)
            state.lap_history[-1]["pit_to"] = compound
            state.lap_history[-1]["cumulative_time_s"] = round(state.race_time_s, 3)

        self.refresh_strategy()

    def set_weather(self, condition: str) -> bool:
        """Change weather without restarting; recompute all affected models."""
        changed = change_weather(self.weather, condition)
        if not changed:
            return False
        self.state.weather_log.append(
            {"lap": self.state.current_lap, "condition": condition}
        )
        self.tyre_model.update_live_state(
            self.tyre, self.weather, current_lap=self.state.current_lap
        )
        self.refresh_strategy()
        return True

    def set_available_compounds(self, compounds: list[str]) -> None:
        """Not allowed mid-race; configuration is locked once a race starts."""
        raise ValueError("Available compounds are fixed when the race starts.")

    def refresh_strategy(self) -> StrategyAnalysis:
        self.analysis = self.optimizer.analyse(
            current_lap=self.state.current_lap,
            current_compound=self.tyre.compound,
            current_age=self.tyre.age_laps,
            weather=self.weather,
            used_compounds=self.used_compounds,
        )
        self.warning = self._assess_warning()
        self.tyre.warning_state = self.warning["state"]
        return self.analysis

    def _assess_warning(self) -> dict:
        """Run the tyre warning state machine for the current lap.

        The state only escalates inside one stint; it resets after a pit stop.
        """
        if self.state.current_lap <= 0:
            previous = "green"
        elif self.tyre.stint_number != self._warning_stint:
            previous = "green"
        else:
            previous = self._warning_state

        rule_met = (
            self.analysis.two_compound_rule_met if self.analysis else False
        )
        result = tyre_warnings.assess(
            self.tyre,
            laps_remaining=self.state.remaining_laps,
            two_compound_rule_met=rule_met,
            previous_state=previous,
        )
        self._warning_state = result["state"]
        self._warning_stint = self.tyre.stint_number
        return result

    def tyre_warning(self) -> dict:
        """Warning state for the set on the car (always current, cheap)."""
        if not self.warning:
            self.warning = self._assess_warning()
        return self.warning

    def pit_window(self) -> dict:
        """Is the current set due for a pit stop?

        Built on the warning state machine (useful life + pace loss), not on a
        fixed percentage.  Cheap to call, so the dashboard can show it on every
        redraw.
        """
        state = self.state
        tyre = self.tyre
        warning = self._assess_warning()
        is_open = (
            state.current_lap > 0 and not state.is_finished and warning["wants_stop"]
        )
        return {
            "open": is_open,
            "urgent": warning["urgent"],
            "state": warning["state"],
            "label": warning["label"],
            "message": warning["message"],
            "colour": warning["colour"],
            "reasons": [warning["message"]],
            "remaining_pct": tyre.health_pct,
            "laps_left": tyre.remaining_useful_laps,
        }

    # --------------------------------------------------------------- insights
    def current_lap_prediction(self) -> dict | None:
        """Estimate of the next lap under current conditions (for display)."""
        if self.state.is_finished:
            return None
        return self.lap_simulator.lap_time(
            lap_number=self.state.next_lap_number,
            compound=self.tyre.compound,
            tyre_age=self.tyre.age_laps,
            weather=self.weather,
        ).as_dict()

    def snapshot(self) -> dict:
        return {
            "state": self.state.summary(),
            "tyre": self.tyre.as_dict(),
            "weather": self.weather.as_dict(),
            "fuel": {
                "remaining_kg": round(self.state.fuel_kg, 1),
                "start_kg": round(self.state.fuel_start_kg, 1),
                "per_lap_kg": round(self.state.fuel_per_lap_kg, 2),
                "lap_time_effect_s": round(
                    FuelModel.lap_time_effect_s(self.state.fuel_kg), 2
                ),
            },
            "strategy": (
                {
                    "headline": self.analysis.decision.headline,
                    "gain_s": round(self.analysis.decision.time_gain_s, 2),
                }
                if self.analysis
                else None
            ),
        }
