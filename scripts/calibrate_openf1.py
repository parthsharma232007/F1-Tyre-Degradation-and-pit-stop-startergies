"""Calibrate ApexTyre model assumptions from historical OpenF1 data.

This is an optional, offline-first pipeline.  It downloads one recent race
session per supported circuit (raw responses are cached in data/cache) and
writes data/processed/calibration.json.  The simulator does not need the
network at runtime: without the calibration file it simply uses the documented
defaults from config/circuits.json and config/settings.py.

Usage (from the project root):

    python scripts/calibrate_openf1.py
    python scripts/calibrate_openf1.py --years 2025 2024 --refresh
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from config import settings  # noqa: E402
from src.data import calibration  # noqa: E402
from src.data.openf1_provider import OpenF1Error, OpenF1Provider  # noqa: E402


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Build ApexTyre OpenF1 calibration data")
    parser.add_argument(
        "--years",
        nargs="+",
        type=int,
        default=[2025, 2024, 2023],
        help="Season years to search, most recent first (default: 2025 2024 2023)",
    )
    parser.add_argument(
        "--refresh",
        action="store_true",
        help="Ignore the local cache and re-download responses",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    provider = OpenF1Provider()
    circuits = settings.load_circuits_config()["circuits"]
    results = []
    failures = 0

    for circuit in circuits:
        openf1_name = circuit.get("openf1_name")
        if not openf1_name:
            continue
        print(f"[{circuit['id']}] looking up {openf1_name} race sessions...")
        session = provider.latest_session(openf1_name, years=tuple(args.years))
        if session is None:
            print(f"  ! no OpenF1 race session found for {openf1_name}; using defaults")
            failures += 1
            continue

        key = session["session_key"]
        try:
            if args.refresh:
                stints = provider._cached_request("stints", {"session_key": key}, force_refresh=True)
                pits = provider._cached_request("pit", {"session_key": key}, force_refresh=True)
                weather = provider._cached_request("weather", {"session_key": key}, force_refresh=True)
                laps = provider._cached_request("laps", {"session_key": key}, force_refresh=True)
            else:
                stints = provider.stints(key)
                pits = provider.pit(key)
                weather = provider.weather(key)
                laps = provider.laps(key)
        except OpenF1Error as exc:
            print(f"  ! data unavailable for session {key}: {exc}")
            failures += 1
            continue

        entry = calibration.build_circuit_calibration(
            circuit, session, stints, pits, weather, laps
        )
        results.append(entry)
        pit = entry["pit_stationary"]
        print(
            f"  session {key} ({session.get('year')}): "
            f"{pit.get('stops', 0)} stops, stationary median {pit.get('median_s', '—')}s "
            f"→ pit loss {entry['pit_loss_s']}s"
        )
        if entry["compound_stint_lengths"]:
            lengths = ", ".join(
                f"{compound} {data['median_laps']} laps"
                for compound, data in entry["compound_stint_lengths"].items()
            )
            print(f"  median stint lengths: {lengths}")

    if not results:
        print("\nNo calibration data could be collected. ApexTyre will use defaults.")
        return 1

    payload = calibration.assemble_calibration(results)
    path = calibration.save_calibration(payload)
    print(f"\nWrote {path} with calibration for {len(results)} circuits.")
    if failures:
        print(f"{failures} circuit(s) kept documented defaults.")
    print("Start the app; the strategy engine will use the calibrated pit losses.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
