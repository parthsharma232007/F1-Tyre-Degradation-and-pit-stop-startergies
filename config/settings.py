"""Central configuration for ApexTyre.

Every tunable number used by the simulation lives either here, in
``config/tyre_parameters.json`` or in ``config/circuits.json``.  Nothing in the
mathematical engines is hardcoded to a literal race result: the engines read
these parameters, so they can be recalibrated with OpenF1 data later.

Every number below is labelled in its comment as **measured**, **estimated** or
**assumed**.  "Measured" means it comes from real session data (OpenF1 or the
published circuit data set), "estimated" means a physically reasonable value
taken from published F1 engineering ranges, and "assumed" means a modelling
choice of this project.

Units
-----
* Time            -> seconds unless the name says otherwise
* Distance        -> metres for track length, metres for local geometry
* Fuel            -> kilograms
* Temperature     -> degrees Celsius
"""

from __future__ import annotations

import json
from pathlib import Path

# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------
PROJECT_ROOT = Path(__file__).resolve().parent.parent

CONFIG_DIR = PROJECT_ROOT / "config"
DATA_DIR = PROJECT_ROOT / "data"
RAW_DATA_DIR = DATA_DIR / "raw"
PROCESSED_DATA_DIR = DATA_DIR / "processed"
CACHE_DIR = DATA_DIR / "cache"
GEOMETRY_DIR = DATA_DIR / "circuit_geometry"

CIRCUITS_FILE = CONFIG_DIR / "circuits.json"
TYRE_PARAMETERS_FILE = CONFIG_DIR / "tyre_parameters.json"
CALIBRATION_FILE = PROCESSED_DATA_DIR / "calibration.json"
RAW_GEOMETRY_SOURCE = RAW_DATA_DIR / "f1-circuits.geojson"

# ---------------------------------------------------------------------------
# OpenF1
# ---------------------------------------------------------------------------
OPENF1_BASE_URL = "https://api.openf1.org/v1"
OPENF1_TIMEOUT_S = 20
# Historical data does not change, so a long cache lifetime is safe.  The
# simulator never needs the network at runtime; this only affects the
# optional calibration pipeline.
CACHE_TTL_SECONDS = 7 * 24 * 3600

# ---------------------------------------------------------------------------
# Race distance
# ---------------------------------------------------------------------------
MIN_RACE_LAPS = 1
MAX_RACE_LAPS = 120
DEFAULT_RACE_LAPS = 30

# ---------------------------------------------------------------------------
# Fuel model  (all values assumed / estimated, never "official")
# ---------------------------------------------------------------------------
# M0: fuel load at the start of a race.  Assumed 100 kg (the F1 race fuel
# limit is 110 kg; teams normally start close to 100 kg for a dry race).
FUEL_START_KG = 100.0
# How much fuel a lap costs in lap time.  Estimated: the widely used F1 figure
# is about 0.03 s/kg (range 0.025-0.035).
FUEL_TIME_PENALTY_S_PER_KG = 0.030
# The circuit base lap time (``config/circuits.json``) is defined at this fuel
# load, so the fuel term is zero at half distance.  Assumed: half of M0.
REFERENCE_FUEL_KG = FUEL_START_KG / 2.0
# Kept for the older fuel model and the calibration script.
MAX_FUEL_KG = 110.0
FUEL_KG_PER_METRE = 0.00036
FUEL_BUFFER_KG = 1.5

# ---------------------------------------------------------------------------
# Tyre model
# ---------------------------------------------------------------------------
# Track temperature used to scale degradation (reference point).
# Assumed: a typical dry track runs near 35 °C.
REFERENCE_TRACK_TEMP_C = 35.0
# Extra alpha (s/lap) per 1 °C above the reference track temperature.
# Estimated from the usual "hot track = faster wear" trend.
TRACK_TEMP_ALPHA_PER_C = 0.0017
# Driver and car multipliers on alpha.  Assumed 1.0 because the project has no
# driver/car input; keep them named so they can be tuned in one place.
DRIVER_WEAR_FACTOR = 1.0
CAR_WEAR_FACTOR = 1.0
# A tyre is "used up" when its degradation loss reaches this many seconds per
# lap.  Assumed: 1.8 s/lap is the point where a stop normally pays back.
DEG_LOSS_LIMIT_S = 1.8
# Warm-up penalty decays to zero over this many laps of a new set.
WARMUP_LAPS = 2
# Seconds added per lap, at most, when charging the battery/gearing climb is
# ignored: no extra term, kept at 0 so the equation stays honest.
DELTA_TIME_FLOOR_S = 0.0

# ---------------------------------------------------------------------------
# Pit stops
# ---------------------------------------------------------------------------
# TOTAL race-time loss of a green-flag stop (pit entry to pit exit through the
# pit lane), not the ~2.5 s stationary tyre change.  Per-circuit values live in
# circuits.json (``pit_loss_green_s``); this is the fallback.
DEFAULT_PIT_LOSS_S = 22.5
PIT_LOSS_MIN_S = 18.0
PIT_LOSS_MAX_S = 32.0
# Total loss under a Safety Car and a Virtual Safety Car.  Estimated from
# typical F1 figures (the field is slowed, so the stop costs less).
DEFAULT_PIT_LOSS_SC_S = 12.7
DEFAULT_PIT_LOSS_VSC_S = 15.7
# Biggest pit-loss value the strategy engine will accept from calibration.
# Fresh-tyre gain per lap used only as a documentation reference for the
# break-even check; the engine computes the real gain from the model.
FRESH_TYRE_GAIN_REFERENCE_S = 1.08

# ---------------------------------------------------------------------------
# Strategy search
# ---------------------------------------------------------------------------
MIN_STINT_LAPS = 5
MAX_STOPS = 3
# A plan is legal in a dry race only if this many different dry compounds are
# used (the F1 two-compound rule).
DRY_COMPOUNDS_REQUIRED = 2

# ---------------------------------------------------------------------------
# Tyre warning thresholds (state machine, hysteresis applied by the engine)
# ---------------------------------------------------------------------------
WATCH_HEALTH_PCT = 45.0
WARNING_HEALTH_PCT = 30.0
CRITICAL_HEALTH_PCT = 18.0
WATCH_RUL_LAPS = 8
WARNING_RUL_LAPS = 5
CRITICAL_RUL_LAPS = 3
WATCH_PACE_LOSS_S = 1.0
WARNING_PACE_LOSS_S = 1.5
CRITICAL_PACE_LOSS_S = 2.0
WARNING_STATES = ["green", "watch", "warning", "critical", "finish"]
STATE_RANK = {name: index for index, name in enumerate(WARNING_STATES)}
# Legacy names kept for the old 70%/3-lap pit window display.
PIT_WINDOW_REMAINING_PCT = 70.0
PIT_WINDOW_LAPS_LEFT = 3

# ---------------------------------------------------------------------------
# Weather states
# ---------------------------------------------------------------------------
WEATHER_LABELS = {
    "dry": "Dry",
    "light_rain": "Light rain",
    "heavy_rain": "Heavy rain",
}

# Air/track temperature assumptions per condition (ApexTyre model estimates).
WEATHER_TRACK_TEMP_C = {
    "dry": 38.0,
    "light_rain": 27.0,
    "heavy_rain": 22.0,
}

# How much of the dry-weather thermal degradation remains in the wet.
# Cooler, wetter surfaces wear tyres less, but dry tyres lose grip.
WEATHER_WEAR_FACTOR = {
    "dry": 1.0,
    "light_rain": 0.55,
    "heavy_rain": 0.25,
}

# ---------------------------------------------------------------------------
# Simulation display speeds (simulated-lap interval in seconds)
# ---------------------------------------------------------------------------
SIM_SPEEDS = {
    "0.5x": 1.4,
    "1x": 0.7,
    "2x": 0.35,
    "5x": 0.14,
    "10x": 0.06,
}
DEFAULT_SIM_SPEED = "1x"

# ---------------------------------------------------------------------------
# Map marker timing
# ---------------------------------------------------------------------------
# The car crosses the circuit map in this many wall-clock seconds, whatever
# the simulation speed is.  This keeps the marker slow and readable, like a
# real timing screen, instead of a blur at 5x and 10x.
MAP_LAP_SCALE = 0.18  # multiplier on the circuit's base lap time
MAP_LAP_MIN_S = 8.0
MAP_LAP_MAX_S = 18.0
# Smoothing/resampling of the circuit outline for the map animation.
MAP_PATH_POINTS = 1200
MAP_PATH_SMOOTH_STEPS = 6
# Lateral acceleration used to slow the dot in corners (m/s^2).  Estimated:
# a modern F1 car pulls about 4.5 g in a fast corner; 4.2 g keeps the dot from
# stopping completely in hairpins.
MAP_LATERAL_ACCEL_M_S2 = 41.0
# Minimum speed share so the dot always moves in the tightest corner.
MAP_MIN_SPEED_SHARE = 0.22

# ---------------------------------------------------------------------------
# Cached JSON loaders
# ---------------------------------------------------------------------------


def load_circuits_config(path: Path | None = None) -> dict:
    """Load the circuit database from JSON."""
    path = path or CIRCUITS_FILE
    with open(path, "r", encoding="utf-8") as handle:
        return json.load(handle)


def load_tyre_parameters(path: Path | None = None) -> dict:
    """Load the tyre compound parameter set from JSON."""
    path = path or TYRE_PARAMETERS_FILE
    with open(path, "r", encoding="utf-8") as handle:
        return json.load(handle)


def load_calibration(path: Path | None = None) -> dict | None:
    """Load optional OpenF1-derived calibration, if the pipeline has run."""
    path = path or CALIBRATION_FILE
    if not path.exists():
        return None
    try:
        with open(path, "r", encoding="utf-8") as handle:
            return json.load(handle)
    except (OSError, json.JSONDecodeError):
        return None
