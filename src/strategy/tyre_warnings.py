"""Tyre warning state machine.

The old dashboard opened the pit window on two fixed numbers (70 % remaining
performance, 3 laps).  This module replaces that with a state machine driven
by useful life and pace loss, with three guarantees:

1. Every state carries the numbers behind it (health %, useful laps left,
   pace loss, optimal pit lap), so the message can never disagree with the
   panel.
2. Within one stint the state may only escalate.  A driver who enters WATCH
   cannot drop back to GREEN on the same set; the state resets after a pit
   stop.
3. The FINISH override wins over CRITICAL: if the set can legally reach the
   flag, the dashboard does not call for a stop it does not need.

Thresholds live in ``config/settings.py`` so they are editable in one place.
"""

from __future__ import annotations

from config import settings

STATE_COLOURS = {
    "green": "#3DDC97",
    "watch": "#FFD400",
    "warning": "#FFB020",
    "critical": "#E10600",
    "finish": "#8AB4FF",
}

STATE_LABELS = {
    "green": "GREEN · TYRES OK",
    "watch": "WATCH · DEGRADATION WINDOW",
    "warning": "WARNING · HIGH DEGRADATION",
    "critical": "CRITICAL · BOX NOW",
    "finish": "FINISH · NO STOP NEEDED",
}


def _rank(state: str) -> int:
    return settings.STATE_RANK.get(state, 0)


def _base_state(health_pct: float, remaining_laps: int, pace_loss_s: float) -> str:
    """Raw state from the thresholds, before hysteresis and the FINISH override."""
    if (
        health_pct < settings.CRITICAL_HEALTH_PCT
        or remaining_laps <= settings.CRITICAL_RUL_LAPS - 1
        or pace_loss_s >= settings.CRITICAL_PACE_LOSS_S
    ):
        return "critical"
    if (
        health_pct < settings.WARNING_HEALTH_PCT
        or remaining_laps <= settings.WARNING_RUL_LAPS - 1
        or pace_loss_s >= settings.WARNING_PACE_LOSS_S
    ):
        return "warning"
    if (
        health_pct < settings.WATCH_HEALTH_PCT
        or remaining_laps <= settings.WATCH_RUL_LAPS
        or pace_loss_s >= settings.WATCH_PACE_LOSS_S
    ):
        return "watch"
    return "green"


def _message(
    state: str,
    health_pct: float,
    remaining_laps: int,
    pace_loss_s: float,
    projected_loss_s: float,
) -> str:
    if state == "critical":
        return (
            f"BOX NOW - tyre past its useful life. Pace loss {pace_loss_s:.2f} s/lap "
            f"and rising."
        )
    if state == "warning":
        return (
            f"High degradation. Box within the next {remaining_laps} laps. Staying "
            f"out 3 more laps costs about {projected_loss_s:.1f} s."
        )
    if state == "watch":
        return (
            f"Tyre entering the degradation window. About {remaining_laps} useful "
            f"laps left. Prepare the pit window."
        )
    if state == "finish":
        return (
            "Degraded but sufficient to reach the flag. Manage the tyres, no "
            "further stop required."
        )
    return f"Tyres in the operating window. Pace loss {pace_loss_s:.2f} s/lap."


def assess(
    tyre,
    laps_remaining: int,
    two_compound_rule_met: bool,
    previous_state: str = "green",
) -> dict:
    """Evaluate the warning for the set on the car.

    ``laps_remaining`` is the race distance still to run, ``two_compound_rule_met``
    says whether the dry-race rule is already satisfied.
    """
    health = float(tyre.health_pct)
    remaining = int(tyre.remaining_useful_laps)
    pace = float(tyre.degradation_s)
    projected = float(tyre.projected_loss_next3_s)

    base = _base_state(health, remaining, pace)

    # The override only replaces a pit call, so it is evaluated when the raw
    # state would already ask for a stop.
    finish_override = (
        two_compound_rule_met
        and remaining >= max(0, laps_remaining)
        and _rank(base) >= _rank("warning")
    )
    if finish_override:
        state = "finish"
    else:
        # Hysteresis: inside one stint the state only escalates.
        state = base if _rank(base) >= _rank(previous_state) else previous_state
        if previous_state == "finish":
            # A set that was already declared good to the flag keeps that
            # reading unless it drops below the hard limit.
            state = "finish" if remaining > settings.CRITICAL_RUL_LAPS - 1 else base

    return {
        "state": state,
        "label": STATE_LABELS[state],
        "colour": STATE_COLOURS[state],
        "message": _message(state, health, remaining, pace, projected),
        "health_pct": round(health, 1),
        "remaining_laps": remaining,
        "useful_life_laps": int(tyre.useful_life_laps),
        "pace_loss_s": round(pace, 2),
        "projected_loss_s": round(projected, 2),
        "optimal_pit_lap": tyre.optimal_pit_lap,
        "wants_stop": state in ("warning", "critical"),
        "urgent": state == "critical",
        "finish_override": state == "finish",
    }
