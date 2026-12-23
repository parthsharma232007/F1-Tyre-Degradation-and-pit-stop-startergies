"""Tyre degradation engine.

``TyreModel`` is the single source of truth for tyre performance.  The race
engine uses it to update the live tyre state after every lap and the strategy
engine uses the same methods (via ``predict``) to forecast alternative stints,
so predictions and actual simulation always agree.

The model is the one documented in :mod:`src.tyre.degradation`:

    alpha     = alpha_base * severity * driver * car
                + 0.0017 * (track_temp - 35)
    loss(age) = alpha * age + beta * age^2 + gamma * max(0, age - cliff)^2

Useful life (``a_limit``) is the first age where the loss reaches
``DEG_LOSS_LIMIT_S`` (1.8 s/lap), capped per compound.  Health, wear and
remaining useful laps are all derived from it.
"""

from __future__ import annotations

from config import settings
from src.models.tyre_state import TyreState
from src.tyre import degradation


class TyreModel:
    def __init__(
        self,
        compound_parameters: dict[str, dict],
        track_wear_factor: float,
        competitive_loss_threshold_s: float | None = None,
        driver_wear_factor: float | None = None,
        car_wear_factor: float | None = None,
    ):
        if not compound_parameters:
            raise ValueError("Tyre model needs at least one compound.")
        self.parameters = compound_parameters
        # ``track_wear_factor`` is the circuit tyre severity (median = 1.0).
        self.track_wear_factor = float(track_wear_factor)
        self.severity = float(track_wear_factor)
        self.driver_wear_factor = (
            settings.DRIVER_WEAR_FACTOR
            if driver_wear_factor is None
            else float(driver_wear_factor)
        )
        self.car_wear_factor = (
            settings.CAR_WEAR_FACTOR if car_wear_factor is None else float(car_wear_factor)
        )
        self.competitive_threshold = (
            competitive_loss_threshold_s
            if competitive_loss_threshold_s is not None
            else settings.DEG_LOSS_LIMIT_S
        )

    # ------------------------------------------------------------- utilities
    @property
    def compounds(self) -> list[str]:
        return list(self.parameters)

    def parameters_for(self, compound: str) -> dict:
        try:
            return self.parameters[compound]
        except KeyError as exc:
            raise ValueError(f"Unknown tyre compound: {compound}") from exc

    def compound_name(self, compound: str) -> str:
        return self.parameters_for(compound).get("name", compound.title())

    def compound_colour(self, compound: str) -> str:
        return self.parameters_for(compound).get("colour", "#9AA0A6")

    def _track_temp(self, weather) -> float:
        return getattr(weather, "track_temp_c", settings.REFERENCE_TRACK_TEMP_C)

    def _weather_wear(self, weather) -> float:
        return getattr(weather, "wear_factor", 1.0)

    def wear_factor(self, weather) -> float:
        """Combined multiplier kept for the panels (severity x weather)."""
        return self.severity * self._weather_wear(weather)

    def compound_offset_s(self, compound: str) -> float:
        """Fresh-tyre pace offset, scaled by circuit severity (0.3-0.8 s steps)."""
        return self.parameters_for(compound)["base_offset_s"] * self.severity

    def alpha_s_per_lap(self, compound: str, weather) -> float:
        """Fuel-corrected degradation slope for this compound and conditions."""
        return degradation.compound_alpha_s_per_lap(
            self.parameters_for(compound),
            self.severity,
            self._track_temp(weather),
            driver_factor=self.driver_wear_factor,
            car_factor=self.car_wear_factor,
            weather_wear_factor=self._weather_wear(weather),
        )

    # ------------------------------------------------------------- estimates
    def degradation_loss_s(self, compound: str, age_laps: float, weather) -> float:
        params = self.parameters_for(compound)
        return degradation.degradation_loss_s(
            age_laps,
            self.alpha_s_per_lap(compound, weather),
            params["beta_s_per_lap2"],
            params["cliff_gamma_s_per_lap2"],
            params["cliff_age_laps"],
        )

    def degradation_rate(self, compound: str, age_laps: float, weather) -> float:
        params = self.parameters_for(compound)
        return degradation.degradation_rate_s_per_lap(
            age_laps,
            self.alpha_s_per_lap(compound, weather),
            params["beta_s_per_lap2"],
            params["cliff_gamma_s_per_lap2"],
            params["cliff_age_laps"],
        )

    def useful_life_laps(self, compound: str, weather) -> int:
        """First age where the pace loss reaches the limit (a_limit)."""
        params = self.parameters_for(compound)
        return degradation.useful_life_laps(
            self.alpha_s_per_lap(compound, weather),
            params["beta_s_per_lap2"],
            params["cliff_gamma_s_per_lap2"],
            params["cliff_age_laps"],
            loss_limit=self.competitive_threshold,
            life_cap=int(params.get("life_cap_laps", 60)),
        )

    def lap_time_penalty_s(self, compound: str, age_laps: float, weather) -> float:
        """Degradation loss plus dry/wet compound suitability penalty."""
        return self.degradation_loss_s(
            compound, age_laps, weather
        ) + degradation.wet_grip_penalty_s(
            self.parameters_for(compound), weather.condition
        )

    def warmup_penalty_s(self, compound: str, age_laps: float) -> float:
        return degradation.warmup_penalty_s(self.parameters_for(compound), age_laps)

    def remaining_laps(self, compound: str, age_laps: float, weather) -> int:
        """Remaining useful laps on this set (never negative)."""
        return degradation.remaining_useful_laps(
            age_laps, self.useful_life_laps(compound, weather)
        )

    def is_cliff(self, compound: str, age_laps: float) -> bool:
        return age_laps > self.parameters_for(compound)["cliff_age_laps"]

    # --------------------------------------------------------------- update
    def update_live_state(
        self,
        tyre: TyreState,
        weather,
        age_laps: int | None = None,
        current_lap: int | None = None,
    ) -> TyreState:
        """Recalculate every displayed tyre metric after a lap or a change.

        This mutates and returns the shared ``TyreState`` so the dashboard,
        history and strategy engine read identical values.
        """
        if age_laps is not None:
            tyre.age_laps = max(0, age_laps)
        params = self.parameters_for(tyre.compound)

        loss = self.degradation_loss_s(tyre.compound, tyre.age_laps, weather)
        life = self.useful_life_laps(tyre.compound, weather)
        health = degradation.health_percentage(tyre.age_laps, life)
        remaining = degradation.remaining_useful_laps(tyre.age_laps, life)
        next3 = (
            self.degradation_loss_s(tyre.compound, tyre.age_laps + 3, weather) - loss
        )

        tyre.degradation_s = loss
        tyre.degradation_rate_s_per_lap = self.degradation_rate(
            tyre.compound, tyre.age_laps, weather
        )
        tyre.useful_life_laps = life
        tyre.health_pct = health
        tyre.wear_pct = 100.0 - health
        tyre.remaining_useful_laps = remaining
        tyre.projected_loss_next3_s = max(0.0, next3)
        tyre.optimal_pit_lap = (
            current_lap + remaining if current_lap is not None else None
        )
        tyre.degradation_pct = tyre.wear_pct
        tyre.remaining_performance_pct = health
        tyre.predicted_remaining_laps = remaining
        tyre.lap_time_penalty_s = loss + degradation.wet_grip_penalty_s(
            params, weather.condition
        )
        tyre.in_cliff = self.is_cliff(tyre.compound, tyre.age_laps)
        tyre.last_track_wear = self.severity * self._weather_wear(weather)
        tyre.last_weather_label = getattr(weather, "label", "Dry")
        tyre.last_alpha_s_per_lap = self.alpha_s_per_lap(tyre.compound, weather)
        return tyre

    def record_stint_lap(self, tyre: TyreState, lap_number: int) -> None:
        """Append the current tyre snapshot for the degradation chart."""
        tyre.stint_history.append(
            {
                "lap": lap_number,
                "age": tyre.age_laps,
                "degradation_s": tyre.degradation_s,
                "degradation_pct": tyre.degradation_pct,
                "remaining_pct": tyre.remaining_performance_pct,
                "compound": tyre.compound,
                "stint": tyre.stint_number,
                "penalty_s": tyre.lap_time_penalty_s,
            }
        )

    # ------------------------------------------------------------ prediction
    def predict_loss(self, compound: str, age_laps: float, weather) -> float:
        """Loss estimate without touching any state (strategy forecasts)."""
        return self.degradation_loss_s(compound, age_laps, weather)

    def predict_penalty(self, compound: str, age_laps: float, weather) -> float:
        return self.lap_time_penalty_s(compound, age_laps, weather)

    def fresh_tyre_gain_per_lap(
        self, compound: str, age_laps: float, weather, horizon_laps: int = 10
    ) -> float:
        """Average lap-time gain per lap from fitting fresh tyres now.

        Compares the mean degradation loss of staying out with the mean loss of
        a fresh set over the next ``horizon_laps`` laps.  This is the number the
        break-even check divides the pit loss by.
        """
        horizon = max(1, int(horizon_laps))
        stay = (
            sum(
                self.degradation_loss_s(compound, age_laps + step, weather)
                for step in range(1, horizon + 1)
            )
            / horizon
        )
        fresh = (
            sum(
                self.degradation_loss_s(compound, step - 1, weather)
                for step in range(1, horizon + 1)
            )
            / horizon
        )
        return stay - fresh
