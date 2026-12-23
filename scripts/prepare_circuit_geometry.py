"""Convert raw OpenStreetMap-derived circuit outlines into ApexTyre geometry.

Source: https://github.com/bacinger/f1-circuits (MIT licence), a GeoJSON file
of circuit centre lines.  We store the raw download in data/raw/ and convert
each supported circuit into local metre coordinates so the simulator never
needs the network to draw a track.

Run from the project root:

    python scripts/prepare_circuit_geometry.py

Output per circuit (data/circuit_geometry/<id>.json):
    points       [[x_m, y_m], ...]  local metric coordinates
    cumulative_m [d, ...]           distance along the line at each point
    length_m                        total centre-line length from the source
"""

from __future__ import annotations

import json
import math
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from config import settings  # noqa: E402

EARTH_RADIUS_M = 6_371_000.0


def project_to_metres(coords: list[list[float]]) -> list[list[float]]:
    """Project lon/lat to a local equirectangular metre grid.

    At circuit scale (a few km) this distortion is negligible and keeps the
    drawn layout faithful to the real outline.
    """
    lon0 = sum(c[0] for c in coords) / len(coords)
    lat0 = sum(c[1] for c in coords) / len(coords)
    scale_x = math.cos(math.radians(lat0)) * EARTH_RADIUS_M * math.pi / 180.0
    scale_y = EARTH_RADIUS_M * math.pi / 180.0
    points = []
    for lon, lat in coords:
        points.append([round((lon - lon0) * scale_x, 2), round((lat - lat0) * scale_y, 2)])
    return points


def cumulative_distances(points: list[list[float]]) -> list[float]:
    cumulative = [0.0]
    for (x0, y0), (x1, y1) in zip(points, points[1:]):
        cumulative.append(cumulative[-1] + math.hypot(x1 - x0, y1 - y0))
    return cumulative


def main() -> int:
    raw_path = settings.RAW_GEOMETRY_SOURCE
    if not raw_path.exists():
        print(f"Raw geometry not found: {raw_path}")
        print("Download it from https://github.com/bacinger/f1-circuits first.")
        return 1

    with open(raw_path, "r", encoding="utf-8") as handle:
        geo = json.load(handle)
    features = {f["properties"]["id"]: f for f in geo["features"]}

    circuits = settings.load_circuits_config()["circuits"]
    settings.GEOMETRY_DIR.mkdir(parents=True, exist_ok=True)

    for circuit in circuits:
        source_id = circuit["source_circuit_id"]
        feature = features.get(source_id)
        if feature is None:
            print(f"  ! {circuit['id']}: source {source_id} missing from raw file")
            continue

        coords = feature["geometry"]["coordinates"]
        points = project_to_metres(coords)
        cumulative = cumulative_distances(points)
        payload = {
            "circuit_id": circuit["id"],
            "name": circuit["name"],
            "source": "bacinger/f1-circuits",
            "source_circuit_id": source_id,
            "source_length_m": circuit["length_m"],
            "points": points,
            "cumulative_m": [round(d, 3) for d in cumulative],
            "geometry_length_m": round(cumulative[-1], 2),
        }
        out_path = settings.GEOMETRY_DIR / circuit["geometry_file"]
        with open(out_path, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, separators=(",", ":"))
        print(
            f"  wrote {out_path.name}: {len(points)} points, "
            f"source {circuit['length_m']} m, line {cumulative[-1]:.0f} m"
        )

    print("Done.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
