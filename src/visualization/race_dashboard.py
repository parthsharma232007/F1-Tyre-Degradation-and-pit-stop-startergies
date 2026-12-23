"""Race dashboard: header, live circuit, degradation chart and pit alert.

The page is built to fit one screen.  Everything the simulator is for - the
car on the circuit, the tyre degradation and the pit-stop decisions - is on
the first screen, side by side.  Secondary detail sits in a collapsed
expander at the bottom.
"""

from __future__ import annotations

import html as html_lib

import streamlit as st
import streamlit.components.v1 as components

from src.models.race_state import (
    STATUS_FINISHED,
    STATUS_IDLE,
    STATUS_PAUSED,
    STATUS_RUNNING,
)
from src.simulation.race_engine import RaceEngine
from src.strategy.strategy_comparison import pit_stop_suggestions
from src.utils.time_utils import format_gap, format_lap_time
from src.visualization.degradation_graph import build_degradation_figure
from src.visualization.track_preview import build_track_html, empty_track_html

STATUS_LABELS = {
    STATUS_IDLE: ("READY", "#FFD400"),
    STATUS_RUNNING: ("RUNNING", "#3DDC97"),
    STATUS_PAUSED: ("PAUSED", "#FFB020"),
    STATUS_FINISHED: ("FINISHED", "#8AB4FF"),
}

# Map and chart heights: large enough to read the circuit and the degradation
# curve without squinting, while still sharing one screen at 1366 x 768.
MAP_HEIGHT = 400
CHART_HEIGHT = 600

PAGE_CSS = """
<style>
  .block-container {padding: 2.5rem 1.6rem 1rem 1.6rem; max-width: 100%;}
  div[data-testid="stVerticalBlock"] {gap: 0.85rem;}
  div[data-testid="stHorizontalBlock"] {gap: 1.0rem;}
  div[data-testid="stMetric"] {
      background: rgba(255,255,255,0.035);
      border: 1px solid rgba(255,255,255,0.07);
      border-radius: 12px;
      padding: 0.55rem 0.85rem;
      margin: 0.1rem 0;
  }
  div[data-testid="stMetricLabel"] p {
      font-size: 0.74rem; letter-spacing: 0.04em; text-transform: uppercase;
  }
  div[data-testid="stMetricValue"] {font-size: 1.22rem; line-height: 1.25;}
  div[data-testid="stMetricDelta"] {font-size: 0.72rem;}
  h4 {margin: 0.6rem 0 0.45rem 0 !important; font-size: 1.05rem !important;}
  /* Captions and body text: keep them off the panel edges and off each other. */
  div[data-testid="stCaptionContainer"] {
      margin: 6px 0 8px; padding: 0 4px;
  }
  div[data-testid="stCaptionContainer"] p {margin: 0; line-height: 1.5;}
  /* Wrap long text inside its own box so it never spills into a neighbour. */
  div[data-testid="stMarkdownContainer"],
  div[data-testid="stCaptionContainer"],
  div[data-testid="stMetric"] {overflow-wrap: anywhere; word-wrap: break-word;}
  div[data-testid="stMetricValue"], div[data-testid="stMetricLabel"] p {overflow-wrap: anywhere;}
  div[data-testid="stMarkdownContainer"] p {margin-bottom: 0.2rem;}
  section[data-testid="stSidebar"] div[data-testid="stCaptionContainer"] {
      margin: 6px 0 12px;
  }
  div[data-testid="stElementContainer"]:has(div[data-testid="stProgress"]) {margin: 0.2rem 0;}
  section[data-testid="stSidebar"] .block-container {
      padding: 2.5rem 1.0rem 0.8rem 1.0rem;
  }
  /* Short laptop screens: tighter type and spacing so nothing is cut. */
  @media (max-height: 800px) {
      .block-container {padding-top: 2.5rem;}
      div[data-testid="stMetric"] {padding: 0.22rem 0.5rem;}
      div[data-testid="stMetricValue"] {font-size: 1.02rem;}
      div[data-testid="stMetricLabel"] p {font-size: 0.64rem;}
      div[data-testid="stMetricDelta"] {font-size: 0.62rem;}
      h4 {font-size: 0.95rem !important;}
  }
</style>
"""


def apply_page_style() -> None:
    """Tighten the Streamlit spacing so the dashboard fits one screen."""
    st.markdown(PAGE_CSS, unsafe_allow_html=True)


def render_header(engine: RaceEngine) -> None:
    state = engine.state
    label, colour = STATUS_LABELS.get(state.status, (state.status.upper(), "#9AA4B2"))
    circuit = html_lib.escape(f"{state.circuit_short_name} · {state.country}")
    st.markdown(
        '<div style="display:flex;justify-content:space-between;align-items:center;'
        'gap:10px 16px;padding:0 2px 6px;flex-wrap:wrap;">'
        '<div style="display:flex;align-items:baseline;gap:14px;flex-wrap:wrap;">'
        '<span style="font-size:24px;font-weight:900;letter-spacing:0.12em;'
        'color:#F5F7FA;">APEX<span style="color:#E10600;">TYRE</span></span>'
        f'<span style="font-size:12px;color:#7F8A99;letter-spacing:0.06em;'
        f'text-transform:uppercase;">{circuit} · tyre degradation &amp; pit strategy</span>'
        "</div>"
        f'<span style="border:1px solid {colour}55;background:{colour}18;color:{colour};'
        'font-size:12px;font-weight:700;letter-spacing:0.08em;padding:5px 12px;'
        f'border-radius:999px;">● {label}</span></div>',
        unsafe_allow_html=True,
    )


def render_race_info(engine: RaceEngine) -> None:
    state = engine.state
    tyre = engine.tyre
    last_lap = state.last_lap
    stop_count = len(state.pit_stops)
    last_stop = f"{state.pit_stops[-1]['lap']}" if state.pit_stops else "—"

    cols = st.columns(6)
    cols[0].metric(
        "Lap",
        f"{state.current_lap}/{state.total_laps}",
        f"{state.remaining_laps} remaining",
    )
    cols[1].metric(
        "Last lap",
        format_lap_time(last_lap["lap_time_s"]) if last_lap else "—",
        f"lap {last_lap['lap_number']}" if last_lap else "not started",
    )
    cols[2].metric("Race time", format_lap_time(state.race_time_s))
    cols[3].metric(
        "Tyre",
        engine.tyre_model.compound_name(tyre.compound),
        f"age {tyre.age_laps} · {tyre.remaining_performance_pct:.0f}% left",
    )
    cols[4].metric(
        "Pit stops",
        f"{stop_count}",
        f"last: L{last_stop}" if state.pit_stops else "none",
    )
    cols[5].metric(
        "Fuel",
        f"{state.fuel_kg:.0f} kg",
        f"{state.fuel_per_lap_kg:.2f} kg/lap",
    )

    st.progress(min(1.0, max(0.0, state.progress_fraction)))


def render_circuit_panel(engine: RaceEngine) -> None:
    st.markdown("#### Track position")
    if engine.geometry is None:
        components.html(
            empty_track_html(
                "Circuit geometry unavailable - ApexTyre does not invent track layouts.",
                height=MAP_HEIGHT,
            ),
            height=MAP_HEIGHT,
            scrolling=False,
        )
        return

    state = engine.state
    running = state.status == STATUS_RUNNING and not state.is_finished
    # The map has its own slow clock, so the car crosses the circuit in a few
    # readable seconds at every simulation speed.  While the race runs, the
    # dot is animated in the browser from a fixed epoch, so this HTML does not
    # change between Streamlit reruns.
    components.html(
        build_track_html(
            engine.geometry,
            lap_fraction=0.0 if running else engine.map_fraction(),
            lap_duration_s=engine.map_lap_seconds if running else None,
            marker_colour=engine.tyre_model.compound_colour(engine.tyre.compound),
            height=MAP_HEIGHT,
            epoch_ms=engine.map_epoch_ms(),
            current_lap=engine.state.current_lap,
            total_laps=engine.state.total_laps,
        ),
        height=MAP_HEIGHT,
        scrolling=False,
    )
    caption = (
        f"Dot on the real centre line · "
        f"{engine.tyre_model.compound_name(engine.tyre.compound)} fitted · "
        f"lap {state.current_lap}/{state.total_laps}"
    )
    if state.status == STATUS_PAUSED:
        caption += " · paused"
    elif state.is_finished:
        caption += " · finished"
    st.caption(caption)


def render_degradation_chart(engine: RaceEngine) -> None:
    st.markdown("#### Tyre degradation by lap")
    tyre_colours = {
        compound: engine.tyre_model.compound_colour(compound)
        for compound in engine.tyre_model.compounds
    }
    compound_names = {
        compound: engine.tyre_model.compound_name(compound)
        for compound in engine.tyre_model.compounds
    }
    st.plotly_chart(
        build_degradation_figure(
            engine.state.lap_history,
            engine.state.pit_stops,
            engine.state.total_laps,
            tyre_colours=tyre_colours,
            compound_names=compound_names,
            height=CHART_HEIGHT,
        ),
        use_container_width=True,
        config={"displayModeBar": False},
    )


def _suggestion_rows(engine: RaceEngine, suggestions) -> str:
    """Compact rows for the narrow strategy column (no wide table needed)."""
    best = suggestions[0].predicted_total_time_s if suggestions else 0.0
    rows = []
    for index, plan in enumerate(suggestions):
        gap = "" if index == 0 else f" · +{plan.predicted_total_time_s - best:.1f}s"
        mark = "★ " if index == 0 else ""
        rows.append(
            '<div style="padding:6px 2px;border-top:1px solid rgba(255,255,255,0.07);'
            'line-height:1.35;">'
            f'<div style="font-size:12.5px;color:#E7EDF5;">'
            f"{mark}<b>{plan.sequence_label()}</b></div>"
            '<div style="font-size:11.5px;color:#9AA4B2;margin-top:1px;">'
            f"pit lap {plan.pit_laps_label()} · "
            f"{format_lap_time(plan.predicted_total_time_s)}{gap}</div></div>"
        )
    return f'<div style="margin:2px 0 10px;">{"".join(rows)}</div>'


def _strategy_table(engine: RaceEngine, analysis) -> str:
    """Small HTML table: fits the narrow column, unlike st.dataframe."""
    plans = sorted(analysis.strategies, key=lambda p: p.predicted_total_time_s)[:8]
    best = plans[0].predicted_total_time_s if plans else 0.0
    rows = []
    for plan in plans:
        rows.append(
            "<tr>"
            f'<td style="padding:3px 4px;color:#E7EDF5;">'
            f'{("★ " if plan.predicted_total_time_s == best else "")}{plan.sequence_label()}</td>'
            f'<td style="padding:3px 4px;color:#B8C2CF;">{plan.pit_laps_label()}</td>'
            f'<td style="padding:3px 4px;color:#8AB4FF;white-space:nowrap;">'
            f"{format_lap_time(plan.predicted_total_time_s)}</td>"
            "</tr>"
        )
    return (
        '<table style="width:100%;border-collapse:collapse;font-size:11.5px;">'
        '<tr style="color:#7F8A99;text-align:left;">'
        '<th style="padding:3px 4px;">Plan</th>'
        '<th style="padding:3px 4px;">Pit lap</th>'
        '<th style="padding:3px 4px;">Predicted</th></tr>'
        + "".join(rows)
        + "</table>"
    )


def _pit_buttons(engine: RaceEngine, suggestions, limit: int = 3) -> None:
    """Compound buttons: one click fits a new set at that compound."""
    state = engine.state
    already_stopped = bool(
        state.pit_stops and state.pit_stops[-1]["lap"] == state.current_lap
    )
    can_pit = state.current_lap > 0 and not state.is_finished and not already_stopped

    compounds: list[str] = []
    for plan in suggestions:
        compound = plan.compounds[1] if len(plan.compounds) > 1 else None
        if compound and compound not in compounds:
            compounds.append(compound)
    for compound in state.available_compounds:
        if len(compounds) >= limit:
            break
        if compound not in compounds:
            compounds.append(compound)
    compounds = compounds[:limit]
    if not compounds:
        return

    # Full-width buttons: the labels stay readable in the narrow column.
    for index, compound in enumerate(compounds):
        label = f"Box now · {engine.tyre_model.compound_name(compound)}"
        if index == 0:
            label = "★ " + label
        if st.button(
            label,
            key=f"alert_pit_{compound}",
            use_container_width=True,
            type="primary" if index == 0 else "secondary",
            disabled=not can_pit,
            help=(
                "Complete a lap before pitting."
                if state.current_lap == 0
                else "Already stopped this lap."
                if already_stopped
                else f"Fits fresh {engine.tyre_model.compound_name(compound)} "
                f"(+{engine.pit_loss_s:.1f}s pit loss)."
            ),
        ):
            engine.pit_stop(compound)
            st.toast(
                f"Fitted {engine.tyre_model.compound_name(compound)} · "
                f"+{engine.pit_loss_s:.1f}s pit loss"
            )
            st.rerun()
            return
    st.caption(
        f"Total pit loss {engine.pit_loss_s:.1f}s per stop (pit lane, not the "
        f"2.5s tyre change) · fastest option marked ★"
    )


def _render_finish_card(engine: RaceEngine) -> None:
    history = engine.state.lap_history
    if not history:
        st.caption("No laps completed.")
        return
    fastest = min(history, key=lambda row: row["lap_time_s"])
    stops = " · ".join(
        f"L{stop['lap']} "
        f"{engine.tyre_model.compound_name(stop['from'])}→"
        f"{engine.tyre_model.compound_name(stop['to'])}"
        for stop in engine.state.pit_stops
    ) or "none"
    st.markdown(
        '<div style="border:1px solid #8AB4FF55;background:#8AB4FF12;'
        'border-radius:12px;padding:16px 20px;margin:4px 0 10px;">'
        '<div style="font-size:18px;font-weight:900;letter-spacing:0.06em;'
        'color:#8AB4FF;">CHEQUERED FLAG</div>'
        f'<div style="font-size:13px;line-height:1.5;color:#D7DEE8;margin-top:6px;">'
        f"Race time {format_lap_time(engine.state.race_time_s)} · fastest lap "
        f"{format_lap_time(fastest['lap_time_s'])} on lap "
        f"{fastest['lap_number']}.</div></div>",
        unsafe_allow_html=True,
    )
    a, b = st.columns(2)
    a.metric("Pit stops", len(engine.state.pit_stops))
    b.metric("Final tyre", engine.tyre_model.compound_name(engine.tyre.compound))
    st.caption(f"Stops: {stops}. Use Restart this race in the sidebar to run it again.")


def _strategy_facts(engine: RaceEngine) -> str:
    """One compact line with the numbers behind the recommendation."""
    analysis = engine.analysis
    if analysis is None:
        return ""
    parts = []
    if analysis.pit_window_laps:
        low, high = analysis.pit_window_laps
        window = f"L{low}" if low == high else f"L{low}-L{high}"
        parts.append(f"Pit window {window}")
    if analysis.break_even_laps:
        parts.append(f"break-even {analysis.break_even_laps:.0f} laps")
    if analysis.one_stop_time_s and analysis.two_stop_time_s:
        delta = analysis.two_stop_time_s - analysis.one_stop_time_s
        parts.append(f"2-stop vs 1-stop {delta:+.1f}s")
    parts.append(f"pit loss {engine.pit_loss_s:.1f}s")
    return " · ".join(parts)


def render_pit_alert(engine: RaceEngine) -> None:
    """Live warning state and the best stop options."""
    st.markdown("#### Pit strategy")
    state = engine.state
    if state.is_finished:
        _render_finish_card(engine)
        return

    tyre = engine.tyre
    warning = engine.tyre_warning()
    analysis = engine.analysis
    suggestions = pit_stop_suggestions(analysis, limit=3)

    accent = warning["colour"]
    headline = warning["label"]
    detail = (
        f"{warning['message']} Health {warning['health_pct']:.0f}% · "
        f"{warning['remaining_laps']} useful laps left · pace loss "
        f"{warning['pace_loss_s']:.2f} s/lap · optimal pit lap "
        f"{('L' + str(warning['optimal_pit_lap'])) if warning['optimal_pit_lap'] else '—'}."
    )

    st.markdown(
        f'<div style="border:1px solid {accent}77;background:{accent}14;'
        'border-radius:12px;padding:16px 20px;margin:4px 0;">'
        f'<div style="font-size:16px;font-weight:900;letter-spacing:0.06em;'
        f'color:{accent};">{headline}</div>'
        '<div style="font-size:12.5px;line-height:1.45;color:#D7DEE8;margin-top:6px;">'
        f"{detail}</div></div>",
        unsafe_allow_html=True,
    )

    facts = _strategy_facts(engine)
    if facts:
        st.caption(facts)

    if suggestions:
        st.caption("Pit-stop suggestions, best first (predicted time to the flag).")
        st.markdown(
            _suggestion_rows(engine, suggestions), unsafe_allow_html=True
        )
    else:
        st.caption("No pit stop is needed before the flag with the current conditions.")

    _pit_buttons(engine, suggestions)

    with st.expander("All strategy plans", expanded=False):
        if analysis is None:
            st.caption("Strategy analysis is not available.")
        else:
            st.markdown(
                _strategy_table(engine, analysis), unsafe_allow_html=True
            )
            current = analysis.current_plan
            if current is not None:
                st.caption(
                    f"Current plan: {current.sequence_label()} → "
                    f"{format_lap_time(current.predicted_total_time_s)} · "
                    f"{analysis.evaluated_plans} plans evaluated · "
                    f"pit loss {format_gap(engine.pit_loss_s)}."
                )
