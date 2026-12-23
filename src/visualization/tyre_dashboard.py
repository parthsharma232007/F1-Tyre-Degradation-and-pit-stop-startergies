"""Live tyre panel: compound, stint age, health, pace loss and useful life.

The panel is compact so it shares one screen with the circuit map and the pit
strategy panel.  It always shows the compound that is on the car now, so a
pit stop changes the badge immediately.

A single percentage is not enough to judge a tyre, so the panel always shows
the numbers behind the health figure: pace loss in s/lap, laps of useful life
left, the extra loss of staying out three more laps, and the optimal pit lap.
"""

from __future__ import annotations

import streamlit as st

from src.simulation.race_engine import RaceEngine


def _compound_badge(engine: RaceEngine, compound: str) -> str:
    model = engine.tyre_model
    colour = model.compound_colour(compound)
    name = model.compound_name(compound)
    return (
        f'<span style="background:{colour};color:#0B0E13;font-weight:800;'
        f'padding:2px 10px;border-radius:4px;font-size:12.5px;letter-spacing:0.04em;'
        f'white-space:nowrap;">'
        f"{name.upper()}</span>"
    )


def _state_line(engine: RaceEngine, compound: str, stint_text: str) -> str:
    """Badge and stint text on one line, so neither can cross the other."""
    return (
        '<div style="display:flex;align-items:center;gap:10px;flex-wrap:wrap;'
        'padding:0 2px 2px;">'
        f"{_compound_badge(engine, compound)}"
        f'<span style="font-size:12px;color:#9AA4B2;line-height:1.3;">'
        f"{stint_text}</span></div>"
    )


def render_tyre_panel(engine: RaceEngine) -> None:
    state = engine.state
    tyre = engine.tyre

    st.markdown("#### Tyre state")
    st.markdown(
        _state_line(
            engine,
            tyre.compound,
            f"Stint {tyre.stint_number} · age {tyre.age_laps} laps · "
            f"life {tyre.useful_life_laps} laps",
        ),
        unsafe_allow_html=True,
    )
    st.progress(min(1.0, max(0.0, tyre.health_pct / 100.0)))

    col_a, col_b = st.columns(2)
    col_a.metric(
        "Health",
        f"{tyre.health_pct:.0f}%",
        help="Share of the tyre's useful life still left (100% on a fresh set).",
    )
    col_b.metric(
        "Pace loss",
        f"{tyre.degradation_s:.2f} s/lap",
        help="Current fuel-corrected lap-time loss caused by tyre degradation.",
    )
    col_c, col_d = st.columns(2)
    col_c.metric(
        "Useful laps left",
        f"{tyre.remaining_useful_laps}",
        help="Laps before the pace loss reaches the model's useful-life limit.",
    )
    col_d.metric(
        "Optimal pit lap",
        f"L{tyre.optimal_pit_lap}" if tyre.optimal_pit_lap else "—",
        help="Race lap where the set reaches its useful-life limit.",
    )

    if tyre.in_cliff:
        st.warning("Tyre is past its working window (cliff).")
    if state.pit_stops:
        last = state.pit_stops[-1]
        stop_text = (
            f"Last stop: lap {last['lap']} "
            f"{engine.tyre_model.compound_name(last['from'])} → "
            f"{engine.tyre_model.compound_name(last['to'])}"
        )
    else:
        stop_text = "No stop yet this race"
    st.caption(
        f"{stop_text} · 3 more laps cost "
        f"{tyre.projected_loss_next3_s:.1f}s more · rate "
        f"{tyre.degradation_rate_s_per_lap:.3f} s/lap · "
        f"wear {tyre.wear_pct:.0f}% · severity ×{engine.circuit.tyre_severity:.2f} · "
        f"{tyre.last_weather_label.lower()}."
    )
