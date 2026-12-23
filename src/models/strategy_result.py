"""Result objects returned by the pit-stop strategy engine."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class StrategyResult:
    """One fully evaluated race plan from the current lap to the finish."""

    name: str
    compounds: list[str]
    compound_names: list[str]
    pit_laps: list[int]
    stint_lengths: list[int]
    predicted_total_time_s: float
    predicted_gap_s: float = 0.0
    pit_loss_s: float = 0.0
    tyre_loss_s: float = 0.0
    stops: int = 0
    is_fastest: bool = False
    is_feasible: bool = True
    note: str = ""

    def sequence_label(self) -> str:
        return " → ".join(self.compound_names)

    def pit_laps_label(self) -> str:
        if not self.pit_laps:
            return "No stops"
        return ", ".join(str(lap) for lap in self.pit_laps)

    def as_row(self) -> dict:
        return {
            "Strategy": self.name,
            "Compounds": self.sequence_label(),
            "Stops": self.stops,
            "Pit laps": self.pit_laps_label(),
            "Predicted time": f"{self.predicted_total_time_s:.3f}s",
            "Gap": "—" if self.is_fastest else f"+{self.predicted_gap_s:.3f}s",
        }


@dataclass
class PitDecision:
    """The dynamic "what should I do now?" recommendation."""

    action: str  # "stay_out" | "pit_now" | "pit_later"
    recommended_lap: int | None
    recommended_compound: str | None
    time_gain_s: float
    explanation: str
    alternatives: list[dict] = field(default_factory=list)
    evaluated_plans: int = 0

    @property
    def headline(self) -> str:
        if self.action == "pit_now":
            return "PIT THIS LAP"
        if self.action == "pit_later" and self.recommended_lap is not None:
            return f"PIT ON LAP {self.recommended_lap}"
        return "STAY OUT"


@dataclass
class StrategyAnalysis:
    """Everything the strategy engine produces for one league/UI refresh."""

    strategies: list[StrategyResult]
    decision: PitDecision
    fastest: StrategyResult | None
    current_plan: StrategyResult | None
    evaluated_plans: int = 0
    # --- extra numbers the dashboard shows --------------------------------
    # Pit laps (first stop) within 1 s of the optimum plan.
    pit_window_laps: tuple[int, int] | None = None
    # Laps a fresh set needs to repay the pit loss.
    break_even_laps: float | None = None
    fresh_gain_per_lap_s: float | None = None
    best_by_stops: dict[int, StrategyResult | None] = field(default_factory=dict)
    one_stop_time_s: float | None = None
    two_stop_time_s: float | None = None
    two_compound_rule_met: bool = False
