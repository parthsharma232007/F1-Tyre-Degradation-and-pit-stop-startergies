"""Dynamic pit-stop recommendation.

The decision is purely comparative: it takes the best predicted plan that
involves stopping at the end of the current lap and the best predicted plan
that does not, and recommends a stop only when the pit-now plan is faster.
No degradation threshold triggers a pit stop on its own.

The explanation is generated from the same numbers used for the comparison so
it can never contradict the table.
"""

from __future__ import annotations

from src.models.strategy_result import PitDecision, StrategyResult


def _format_compound_list(compounds: list[str]) -> str:
    return " → ".join(compounds)


def build_decision(
    current_lap: int,
    current_compound: str,
    current_compound_name: str,
    current_age: int,
    current_loss_s: float,
    weather_label: str,
    best_now: StrategyResult | None,
    best_stay: StrategyResult | None,
    best_now_by_compound: dict[str, StrategyResult],
    total_laps: int,
    min_gain_s: float = 0.05,
    pit_loss_s: float = 22.5,
    minimum_pit_lap: int | None = None,
) -> PitDecision:
    """Choose between pitting now and staying out, and explain why."""
    if best_stay is None:
        # Degenerate case (e.g. no laps remain); nothing to optimise.
        return PitDecision(
            action="stay_out",
            recommended_lap=None,
            recommended_compound=None,
            time_gain_s=0.0,
            explanation="No remaining race distance to evaluate.",
        )

    alternatives = []
    for compound, plan in best_now_by_compound.items():
        alternatives.append(
            {
                "option": f"Pit now · {plan.compound_names[0]}",
                "compound": compound,
                "predicted_time_s": plan.predicted_total_time_s,
                "gap_s": plan.predicted_total_time_s - best_stay.predicted_total_time_s,
            }
        )
    alternatives.sort(key=lambda row: row["predicted_time_s"])
    alternatives.append(
        {
            "option": "Stay out",
            "compound": None,
            "predicted_time_s": best_stay.predicted_total_time_s,
            "gap_s": 0.0,
        }
    )

    pit_now_is_better = (
        best_now is not None
        and best_now.predicted_total_time_s < best_stay.predicted_total_time_s - min_gain_s
    )

    if pit_now_is_better:
        gain = best_stay.predicted_total_time_s - best_now.predicted_total_time_s
        new_compound = best_now.compound_names[0]
        explanation = (
            f"Pitting now for {new_compound} is predicted to be {gain:.1f}s faster "
            f"over the remaining distance than staying out. The current "
            f"{current_compound_name} set is {current_age} laps old with about "
            f"{current_loss_s:.1f}s of estimated pace loss. The stop costs "
            f"{pit_loss_s:.1f}s of total race time in the pit lane, which the "
            f"fresher tyres pay back before the flag. Predicted with "
            f"{weather_label.lower()} conditions for the rest of the race."
        )
        return PitDecision(
            action="pit_now",
            recommended_lap=current_lap,
            recommended_compound=best_now.compounds[0],
            time_gain_s=gain,
            explanation=explanation,
            alternatives=alternatives,
        )

    # Staying out wins.  If the best remaining plan still contains a stop,
    # report the window for it rather than declaring "no more stops".
    if best_stay.pit_laps:
        next_stop_lap = best_stay.pit_laps[0]
        next_compound = best_stay.compound_names[1] if len(best_stay.compound_names) > 1 else best_stay.compound_names[0]
        margin = (
            "Staying out is predicted to be "
            f"{best_now.predicted_total_time_s - best_stay.predicted_total_time_s:.1f}s "
            f"faster than stopping now. "
            if best_now is not None
            else ""
        )
        explanation = (
            f"The current {current_compound_name} tyres are {current_age} laps old "
            f"with about {current_loss_s:.1f}s of estimated pace loss. "
            f"{margin}Continuing now and stopping on lap {next_stop_lap} for "
            f"{next_compound} gives the lowest predicted total race time; its "
            f"predicted gain over the best immediate stop does not clear the "
            f"{pit_loss_s:.1f}s total pit loss. Predicted with "
            f"{weather_label.lower()} conditions."
        )
        return PitDecision(
            action="pit_later",
            recommended_lap=next_stop_lap,
            recommended_compound=best_stay.compounds[1] if len(best_stay.compounds) > 1 else None,
            time_gain_s=best_stay.predicted_total_time_s - (
                best_now.predicted_total_time_s if best_now else best_stay.predicted_total_time_s
            ),
            explanation=explanation,
            alternatives=alternatives,
        )

    explanation = (
        f"No further pit stops are predicted to be quicker. The {current_compound_name} "
        f"set is {current_age} laps old with about {current_loss_s:.1f}s of estimated "
        f"pace loss, but the {weather_label.lower()} conditions and the remaining "
        f"{max(0, total_laps - current_lap)} laps mean the {pit_loss_s:.1f}s total pit "
        f"loss is not recovered by fresher tyres."
    )
    return PitDecision(
        action="stay_out",
        recommended_lap=None,
        recommended_compound=None,
        time_gain_s=0.0,
        explanation=explanation,
        alternatives=alternatives,
    )
