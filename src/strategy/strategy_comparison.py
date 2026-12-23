"""Presentation helpers for the strategy engine's results.

Kept separate so the optimiser stays free of pandas/formatting concerns.
"""

from __future__ import annotations

import pandas as pd

from src.models.strategy_result import StrategyAnalysis, StrategyResult
from src.utils.time_utils import format_gap, format_lap_time


def strategies_dataframe(strategies: list[StrategyResult]) -> pd.DataFrame:
    rows = []
    for plan in strategies:
        rows.append(
            {
                "Strategy": ("★ " if plan.is_fastest else "") + plan.sequence_label(),
                "Stops": plan.stops,
                "Pit laps": plan.pit_laps_label(),
                "Predicted time": format_lap_time(plan.predicted_total_time_s),
                "Gap to fastest": "fastest" if plan.is_fastest else format_gap(plan.predicted_gap_s),
                "Tyre loss": f"{plan.tyre_loss_s:.1f}s",
                "Note": plan.note or "—",
            }
        )
    return pd.DataFrame(rows)


def best_by_stop_count(analysis: StrategyAnalysis) -> dict[int, StrategyResult | None]:
    result: dict[int, StrategyResult | None] = {}
    for stops in range(0, 4):
        options = [p for p in analysis.strategies if p.stops == stops]
        result[stops] = options[0] if options else None
    return result


def decision_alternatives_dataframe(analysis: StrategyAnalysis) -> pd.DataFrame:
    rows = analysis.decision.alternatives
    if not rows:
        return pd.DataFrame(columns=["Option", "Predicted remaining time", "Gap to stay out"])
    return pd.DataFrame(
        [
            {
                "Option": row["option"],
                "Predicted remaining time": format_lap_time(row["predicted_time_s"]),
                "Gap to stay out": format_gap(row["gap_s"]),
            }
            for row in rows
        ]
    )


def plan_sequence_text(plan: StrategyResult | None) -> str:
    if plan is None:
        return "—"
    return " → ".join(plan.compound_names)


def pit_stop_suggestions(
    analysis: StrategyAnalysis | None, limit: int = 3
) -> list[StrategyResult]:
    """The fastest distinct pit-stop plans, best first.

    Plans are grouped by the compounds fitted at the stops, so the list shows
    different choices (for example Soft → Medium, Soft → Hard, two stops)
    instead of the same sequence at three nearby pit laps.
    """
    if analysis is None:
        return []
    plans = [plan for plan in analysis.strategies if plan.stops > 0]
    plans.sort(key=lambda plan: plan.predicted_total_time_s)
    suggestions: list[StrategyResult] = []
    seen: set[tuple[str, ...]] = set()
    for plan in plans:
        key = tuple(plan.compounds[1:])
        if key in seen:
            continue
        seen.add(key)
        suggestions.append(plan)
        if len(suggestions) >= limit:
            break
    return suggestions


def pit_suggestion_rows(suggestions: list[StrategyResult]) -> pd.DataFrame:
    if not suggestions:
        return pd.DataFrame(columns=["Suggestion", "Stops", "Pit lap(s)", "Predicted time"])
    best_time = suggestions[0].predicted_total_time_s
    rows = []
    for index, plan in enumerate(suggestions):
        rows.append(
            {
                "Suggestion": ("★ Best · " if index == 0 else "") + plan.sequence_label(),
                "Stops": plan.stops,
                "Pit lap(s)": plan.pit_laps_label(),
                "Predicted time": format_lap_time(plan.predicted_total_time_s),
                "Vs best": "best" if index == 0 else format_gap(
                    plan.predicted_total_time_s - best_time
                ),
            }
        )
    return pd.DataFrame(rows)
