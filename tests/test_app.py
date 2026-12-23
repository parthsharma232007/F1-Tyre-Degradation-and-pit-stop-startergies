"""Smoke test for the Streamlit entry point (headless, via AppTest)."""

from __future__ import annotations

from pathlib import Path

from streamlit.testing.v1 import AppTest

APP = Path(__file__).resolve().parents[1] / "app.py"


def _start_race(laps: int = 6, autoplay: bool = False) -> AppTest:
    at = AppTest.from_file(APP, default_timeout=120)
    at.session_state["apxtyre_autoplay"] = autoplay
    at.run()
    at.number_input[0].set_value(laps).run()

    start = [button for button in at.button if button.label == "Start race"]
    assert start, "Start button not found"
    start[0].click().run()
    assert not at.exception
    return at


def test_setup_screen_renders():
    at = AppTest.from_file(APP, default_timeout=60).run()
    assert not at.exception
    assert at.button


def test_start_race_starts_the_clock():
    at = _start_race()
    engine = at.session_state["apxtyre_engine"]
    assert engine.state.current_lap == 0
    # The setup button must start the race, not only build the engine.
    assert engine.state.status == "running"


def test_pause_and_advance_one_lap():
    at = _start_race()
    pause = [button for button in at.button if button.label == "Pause"]
    assert pause, "Pause button not found"
    pause[0].click().run()

    next_lap = [button for button in at.button if button.label == "Next lap"]
    assert next_lap, "Next lap button not found"
    next_lap[0].click().run()
    assert not at.exception

    engine = at.session_state["apxtyre_engine"]
    assert engine.state.current_lap == 1
    assert len(engine.state.lap_history) == 1


def test_pit_alert_appears_when_the_tyre_wears():
    at = _start_race(laps=40)
    engine = at.session_state["apxtyre_engine"]
    for _ in range(30):
        if engine.pit_window()["open"]:
            break
        engine.advance_lap()
    at.run()

    assert not at.exception
    assert engine.pit_window()["open"], "Pit window did not open before the flag"
    headings = " ".join(markdown.value for markdown in at.markdown)
    assert (
        "WARNING · HIGH DEGRADATION" in headings
        or "CRITICAL · BOX NOW" in headings
        or "WATCH · DEGRADATION WINDOW" in headings
    ), "No tyre warning shown in the pit panel"
    page_html = " ".join(markdown.value for markdown in at.markdown)
    assert page_html.count("pit lap") >= 3, "Pit suggestions are missing"
    box_buttons = [b for b in at.button if "Box now" in b.label]
    assert box_buttons, "No Box now button in the pit alert"


def test_restart_clears_the_race():
    at = _start_race(laps=4)
    [b for b in at.button if b.label == "Pause"][0].click().run()
    [b for b in at.button if b.label == "Next lap"][0].click().run()

    restart = [b for b in at.button if b.label == "Restart this race"]
    assert restart
    restart[0].click().run()
    assert not at.exception
    assert at.session_state["apxtyre_engine"].state.current_lap == 0
