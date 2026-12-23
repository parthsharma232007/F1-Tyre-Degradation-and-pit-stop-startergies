"""ApexTyre — Streamlit entry point.

Run with:

    streamlit run app.py

The app is a thin shell: it collects a race configuration, owns the single
``RaceEngine`` instance for the session, drives the lap clock and calls the
render functions in ``src/visualization``.  All physics, data loading and
formatting live in the modules those panels import.
"""

from __future__ import annotations

import time

import streamlit as st

from config import settings
from src.circuits.circuit_loader import CircuitDatabase
from src.config.race_config import RaceConfig
from src.config.tyre_config import DEFAULT_COMPOUNDS
from src.models.race_state import STATUS_FINISHED, STATUS_RUNNING
from src.simulation.race_engine import RaceEngine
from src.utils.time_utils import format_lap_time
from src.visualization.race_dashboard import (
    apply_page_style,
    render_circuit_panel,
    render_degradation_chart,
    render_header,
    render_pit_alert,
    render_race_info,
)
from src.visualization.tyre_dashboard import render_tyre_panel

ENGINE_KEY = "apxtyre_engine"
SPEED_KEY = "apxtyre_speed"
AUTOPLAY_KEY = "apxtyre_autoplay"
AUTOPAUSE_KEY = "apxtyre_autopause"
# How often the live dashboard refreshes while the race runs (seconds).
LIVE_TICK_S = 0.35

st.set_page_config(
    page_title="ApexTyre",
    page_icon="🏁",
    layout="wide",
    initial_sidebar_state="expanded",
)


# --------------------------------------------------------------------------- setup
def _default_laps(circuit_id: str, payload: dict) -> int:
    defaults = payload.get("default_laps") or {}
    return int(defaults.get(circuit_id, settings.DEFAULT_RACE_LAPS))


def _ordered_compounds(selected: list[str], all_compounds: list[str]) -> list[str]:
    """Keep the parameter-file order so every table stays stable."""
    return [compound for compound in all_compounds if compound in selected]


def render_setup(database: CircuitDatabase, tyre_payload: dict) -> None:
    st.markdown("## Race setup")
    st.caption(
        "Choose a circuit, a distance, the tyre compounds available and the "
        "starting conditions. Every value below feeds the tyre, lap-time and "
        "strategy models."
    )

    circuits_payload = settings.load_circuits_config()
    circuit_names = database.names()
    circuit_ids = database.ids()

    setup_col, info_col = st.columns([0.55, 0.45], gap="large")

    with setup_col:
        circuit_id = st.selectbox(
            "Circuit",
            options=circuit_ids,
            format_func=lambda key: circuit_names[key],
            key="setup_circuit",
        )
        circuit = database.require(circuit_id)

        total_laps = st.number_input(
            "Race distance (laps)",
            min_value=settings.MIN_RACE_LAPS,
            max_value=settings.MAX_RACE_LAPS,
            value=_default_laps(circuit_id, circuits_payload),
            step=1,
            key=f"setup_laps_{circuit_id}",
            help="The real race distance is the default; change it for a shorter test run.",
        )

        all_compounds = list(tyre_payload["compounds"])
        labels = {
            key: tyre_payload["compounds"][key].get("name", key.title())
            for key in all_compounds
        }
        selected = st.multiselect(
            "Available compounds",
            options=all_compounds,
            default=[c for c in DEFAULT_COMPOUNDS if c in all_compounds],
            format_func=lambda key: labels[key],
            key="setup_compounds",
        )
        available = _ordered_compounds(selected, all_compounds)

        starting_compound = st.selectbox(
            "Starting compound",
            options=available or all_compounds,
            format_func=lambda key: labels[key],
            key=f"setup_start_compound_{circuit_id}",
        )

        weather_labels = settings.WEATHER_LABELS
        initial_weather = st.selectbox(
            "Starting conditions",
            options=list(weather_labels),
            format_func=lambda key: weather_labels[key],
            key="setup_weather",
        )
        sim_speed = st.selectbox(
            "Simulation speed",
            options=list(settings.SIM_SPEEDS),
            index=list(settings.SIM_SPEEDS).index(settings.DEFAULT_SIM_SPEED),
            key=SPEED_KEY,
            help="Wall-clock time between simulated laps when the race runs.",
        )

        start = st.button("Start race", type="primary", use_container_width=True)

    with info_col:
        st.markdown("#### Selected circuit")
        st.metric("Length", f"{circuit.length_m / 1000:.3f} km")
        st.metric("Base lap time (model)", format_lap_time(circuit.base_lap_time_s))
        st.metric("Tyre severity", f"×{circuit.tyre_severity:.2f}")

        calibration = settings.load_calibration()
        calibrated = bool(
            calibration
            and (calibration.get("circuits") or {}).get(circuit.id, {}).get("pit_loss_s")
        )
        pit_loss = circuit.pit_loss_green_s
        if calibrated:
            pit_loss = float(calibration["circuits"][circuit.id]["pit_loss_s"])
        st.metric(
            "Total pit loss",
            f"{pit_loss:.1f}s",
            "OpenF1-calibrated" if calibrated else "green flag · model estimate",
            help=(
                "Total race-time lost in the pit lane, not the ~2.5 s tyre "
                f"change. Safety Car {circuit.pit_loss_sc_s:.1f}s, Virtual "
                f"Safety Car {circuit.pit_loss_vsc_s:.1f}s."
            ),
        )

        if circuit.geometry_file:
            geometry_note = (
                "Real circuit outline available."
                if (settings.GEOMETRY_DIR / circuit.geometry_file).exists()
                else "⚠ Circuit outline file is missing."
            )
        else:
            geometry_note = "⚠ No circuit outline configured."
        st.caption(geometry_note)
        st.caption(
            "Base lap times, wear factors and fuel effects are ApexTyre model "
            "estimates. They are not official F1 data."
        )

    if not start:
        return

    config = RaceConfig(
        circuit_id=circuit_id,
        total_laps=int(total_laps),
        available_compounds=available,
        starting_compound=starting_compound,
        initial_weather=initial_weather,
        sim_speed=sim_speed,
        tyre_parameters=tyre_payload["compounds"],
    )
    result = config.validate()
    for warning in result.warnings:
        st.warning(warning)
    if not result.ok:
        for error in result.errors:
            st.error(error)
        return

    try:
        engine = RaceEngine(config, tyre_parameters=tyre_payload["compounds"])
    except Exception as exc:  # noqa: BLE001 - shown to the user
        st.error(f"Could not start the race: {exc}")
        return

    engine.start()
    st.session_state[ENGINE_KEY] = engine
    st.rerun()


# --------------------------------------------------------------------- controls
def render_sidebar_controls(engine: RaceEngine) -> None:
    state = engine.state
    st.sidebar.markdown("## Race control")
    st.sidebar.caption(f"{state.circuit_name} · {state.country}")

    speed = st.sidebar.selectbox(
        "Simulation speed",
        options=list(settings.SIM_SPEEDS),
        index=list(settings.SIM_SPEEDS).index(state.sim_speed),
        key=SPEED_KEY,
    )
    if speed != state.sim_speed:
        engine.set_speed(speed)
        st.rerun()

    st.sidebar.checkbox(
        "Auto-advance laps",
        key=AUTOPLAY_KEY,
        help="Turn this off to step one lap at a time with Next lap.",
    )
    st.sidebar.checkbox(
        "Pause when the pit window opens",
        key=AUTOPAUSE_KEY,
        help=(
            "Stops the clock once per tyre set when the dashboard warns that a "
            "pit stop is due, so you can choose a stop."
        ),
    )

    running = state.status == STATUS_RUNNING
    finished = state.status == STATUS_FINISHED

    play_col, pause_col = st.sidebar.columns(2, gap="small")
    if play_col.button(
        "Pause" if running else "Start",
        use_container_width=True,
        disabled=finished,
    ):
        if running:
            engine.pause()
        else:
            engine.start()
        st.rerun()
    if pause_col.button(
        "Next lap",
        use_container_width=True,
        disabled=finished or running,
        help="Advance one simulated lap.",
    ):
        engine.advance_lap()
        st.rerun()

    if st.sidebar.button("Restart this race", use_container_width=True):
        engine.restart()
        st.rerun()

    if st.sidebar.button("New race", use_container_width=True):
        st.session_state.pop(ENGINE_KEY, None)
        st.rerun()

    st.sidebar.divider()
    st.sidebar.markdown("#### Weather")
    labels = settings.WEATHER_LABELS
    conditions = list(labels)
    selected = st.sidebar.radio(
        "Track conditions",
        options=conditions,
        index=conditions.index(engine.weather.condition),
        format_func=lambda key: labels[key],
        key="weather_control",
        help="Changing weather recalculates tyre performance, lap times and strategy.",
    )
    if selected != engine.weather.condition:
        engine.set_weather(selected)
        st.rerun()

    st.sidebar.divider()
    st.sidebar.caption("Model estimates · see README.md.")


def tick_clock(engine: RaceEngine) -> None:
    """Simulate the next lap once its wall-clock time has passed."""
    state = engine.state
    if state.status != STATUS_RUNNING or state.is_finished:
        return
    if not st.session_state.get(AUTOPLAY_KEY, True):
        return

    interval = engine.lap_wall_seconds
    autopause = st.session_state.get(AUTOPAUSE_KEY, True)
    advanced = 0
    paused = False

    # At the fastest speeds more than one lap can fall due per refresh.
    while advanced < 10 and not state.is_finished:
        if time.monotonic() - state.lap_started_at < interval * 0.9:
            break
        engine.advance_lap()
        advanced += 1
        if autopause:
            window = engine.pit_window()
            if window["open"] and state.autopause_stint != engine.tyre.stint_number:
                state.autopause_stint = engine.tyre.stint_number
                engine.pause()
                paused = True
                break

    if advanced and (state.is_finished or paused):
        # Rebuild the whole page so the sidebar and the live timer match the
        # new status (paused or finished).
        st.rerun(scope="app")


# ---------------------------------------------------------------------- panels
def dashboard_body(engine: RaceEngine) -> None:
    """Everything that changes as the race runs (refreshed on a timer).

    One screen, three panels: the car on the circuit (left), the tyre state
    and the degradation chart (middle) and the pit-stop alert with the
    strategy suggestions (right).
    """
    tick_clock(engine)
    render_header(engine)
    render_race_info(engine)

    map_col, tyre_col, pit_col = st.columns([0.32, 0.36, 0.32], gap="large")
    with map_col:
        render_circuit_panel(engine)
    with tyre_col:
        render_tyre_panel(engine)
    with pit_col:
        render_pit_alert(engine)

    # The degradation chart gets the full screen width below the three panels so
    # it is easy to read and is not squeezed into the tyre column.
    render_degradation_chart(engine)


def render_dashboard(engine: RaceEngine) -> None:
    render_sidebar_controls(engine)

    # The live part reruns on a timer while the race runs, so the lap clock,
    # the numbers and the car position stay current without a full page
    # reload loop (which would keep every element permanently stale).
    live = engine.state.status == STATUS_RUNNING and not engine.state.is_finished
    fragment = st.fragment(run_every=LIVE_TICK_S if live else None)(dashboard_body)
    fragment(engine)


# ------------------------------------------------------------------------ main
def main() -> None:
    st.session_state.setdefault(AUTOPLAY_KEY, True)
    st.session_state.setdefault(AUTOPAUSE_KEY, True)

    tyre_payload = settings.load_tyre_parameters()
    database = CircuitDatabase.load()

    apply_page_style()
    engine = st.session_state.get(ENGINE_KEY)
    if engine is None:
        render_setup(database, tyre_payload)
        return
    render_dashboard(engine)


main()
