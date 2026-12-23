"""Circuit geometry: real coordinate paths and car position interpolation.

The geometry is stored locally in local metre coordinates (converted once from
the OpenStreetMap-derived GeoJSON).  This module never invents a track: if a
file is missing, loading raises ``GeometryUnavailableError`` so the UI can say
so explicitly.

On load the raw outline is:

1. closed and smoothed with a Catmull-Rom spline,
2. resampled to ``MAP_PATH_POINTS`` evenly spaced points (by arc length),
3. given a cumulative distance table, and
4. given a time table that slows the moving dot in corners, using
   ``v = min(v_max, sqrt(a_lat / curvature))`` normalised to the lap.

The car is then positioned by distance travelled, interpolated inside one
segment only.  That keeps the dot exactly on the drawn line: it never cuts a
corner and it never jumps between far-apart points.
"""

from __future__ import annotations

import bisect
import json
import math
from dataclasses import dataclass, field
from pathlib import Path

from config import settings


class GeometryUnavailableError(RuntimeError):
    """Raised when real circuit geometry is not available locally."""


def _drop_duplicate_close(points: list[list[float]]) -> list[list[float]]:
    cleaned = [points[0]]
    for point in points[1:]:
        if math.hypot(point[0] - cleaned[-1][0], point[1] - cleaned[-1][1]) > 1e-6:
            cleaned.append(point)
    if len(cleaned) > 3 and math.hypot(
        cleaned[-1][0] - cleaned[0][0], cleaned[-1][1] - cleaned[0][1]
    ) <= 1e-6:
        cleaned.pop()
    return cleaned


def catmull_rom_closed(points: list[list[float]], steps: int = 6) -> list[list[float]]:
    """Closed Catmull-Rom spline through every raw point."""
    count = len(points)
    if count < 4:
        return [list(p) for p in points]
    steps = max(1, int(steps))
    result: list[list[float]] = []
    for index in range(count):
        p0 = points[(index - 1) % count]
        p1 = points[index]
        p2 = points[(index + 1) % count]
        p3 = points[(index + 2) % count]
        for step in range(steps):
            t = step / steps
            t2 = t * t
            t3 = t2 * t
            x = 0.5 * (
                2.0 * p1[0]
                + (-p0[0] + p2[0]) * t
                + (2.0 * p0[0] - 5.0 * p1[0] + 4.0 * p2[0] - p3[0]) * t2
                + (-p0[0] + 3.0 * p1[0] - 3.0 * p2[0] + p3[0]) * t3
            )
            y = 0.5 * (
                2.0 * p1[1]
                + (-p0[1] + p2[1]) * t
                + (2.0 * p0[1] - 5.0 * p1[1] + 4.0 * p2[1] - p3[1]) * t2
                + (-p0[1] + 3.0 * p1[1] - 3.0 * p2[1] + p3[1]) * t3
            )
            result.append([x, y])
    return result


def resample_closed(points: list[list[float]], count: int) -> list[list[float]]:
    """Resample a closed polyline to ``count`` points spaced evenly by arc length."""
    count = max(16, int(count))
    closed = points + [points[0]]
    cumulative = [0.0]
    for (x0, y0), (x1, y1) in zip(closed, closed[1:]):
        cumulative.append(cumulative[-1] + math.hypot(x1 - x0, y1 - y0))
    total = cumulative[-1]
    if total <= 0:
        raise GeometryUnavailableError("Geometry has no length.")
    step = total / count
    result: list[list[float]] = []
    segment = 1
    for index in range(count):
        target = index * step
        while segment < len(cumulative) - 1 and cumulative[segment] < target:
            segment += 1
        start = closed[segment - 1]
        end = closed[segment]
        span = cumulative[segment] - cumulative[segment - 1]
        t = 0.0 if span <= 0 else (target - cumulative[segment - 1]) / span
        result.append(
            [start[0] + (end[0] - start[0]) * t, start[1] + (end[1] - start[1]) * t]
        )
    return result


def cumulative_distances(points: list[list[float]]) -> list[float]:
    cumulative = [0.0]
    for (x0, y0), (x1, y1) in zip(points, points[1:]):
        cumulative.append(cumulative[-1] + math.hypot(x1 - x0, y1 - y0))
    # Close the loop so the table ends where it starts.
    cumulative.append(cumulative[-1] + math.hypot(
        points[0][0] - points[-1][0], points[0][1] - points[-1][1]
    ))
    return cumulative


def curvature_profile(points: list[list[float]], window: int = 3) -> list[float]:
    """Curvature (1/m) at every point, from a local three-point circle fit."""
    count = len(points)
    raw: list[float] = []
    w = max(1, window)
    for index in range(count):
        prev = points[(index - w) % count]
        here = points[index]
        nxt = points[(index + w) % count]
        a = math.hypot(here[0] - prev[0], here[1] - prev[1])
        b = math.hypot(nxt[0] - here[0], nxt[1] - here[1])
        c = math.hypot(nxt[0] - prev[0], nxt[1] - prev[1])
        area2 = abs(
            (here[0] - prev[0]) * (nxt[1] - prev[1])
            - (here[1] - prev[1]) * (nxt[0] - prev[0])
        )
        denom = a * b * c
        raw.append(0.0 if denom <= 1e-9 else 2.0 * area2 / denom)

    # Moving average so a single noisy GPS point cannot make the dot stutter.
    radius = 4
    smooth = []
    for index in range(count):
        window_values = [raw[(index + offset) % count] for offset in range(-radius, radius + 1)]
        smooth.append(sum(window_values) / len(window_values))
    return smooth


def speed_shares(curvature: list[float]) -> list[float]:
    """Relative speed at every point, limited by lateral acceleration.

    ``v = min(v_max, sqrt(a_lat / curvature))``, normalised so the fastest
    point is 1.0 and the slowest is at least ``MAP_MIN_SPEED_SHARE``.
    """
    a_lat = settings.MAP_LATERAL_ACCEL_M_S2
    floor = settings.MAP_MIN_SPEED_SHARE
    speeds = []
    for kappa in curvature:
        if kappa <= 1e-6:
            speeds.append(float("inf"))
        else:
            speeds.append(math.sqrt(a_lat / kappa))
    finite = [value for value in speeds if math.isfinite(value)]
    v_max = max(finite) if finite else 1.0
    return [max(floor, min(1.0, value / v_max)) if math.isfinite(value) else 1.0 for value in speeds]


def time_fractions(distances: list[float], speeds: list[float]) -> list[float]:
    """Cumulative share of the lap time at every point (0..1)."""
    count = len(speeds)
    times = []
    for index in range(count):
        span = distances[index + 1] - distances[index]
        speed = max(0.05, speeds[index])
        times.append(span / speed)
    total = sum(times) or 1.0
    fractions = [0.0]
    running = 0.0
    for value in times:
        running += value
        fractions.append(min(1.0, running / total))
    fractions[-1] = 1.0
    return fractions


@dataclass
class CircuitGeometry:
    circuit_id: str
    name: str
    points: list[list[float]]
    cumulative_m: list[float]
    length_m: float
    curvature: list[float] = field(default_factory=list)
    speed_share: list[float] = field(default_factory=list)
    time_fraction: list[float] = field(default_factory=list)

    @property
    def point_count(self) -> int:
        return len(self.points)

    def _interpolate(self, index: int, t: float) -> tuple[float, float]:
        start = self.points[index]
        end = self.points[(index + 1) % self.point_count]
        t = max(0.0, min(1.0, t))
        return (
            start[0] + (end[0] - start[0]) * t,
            start[1] + (end[1] - start[1]) * t,
        )

    def position_at_fraction(self, fraction: float) -> tuple[float, float]:
        """Interpolate the car's x/y position at a 0..1 fraction of the lap."""
        if not self.points:
            raise GeometryUnavailableError("Geometry has no points.")
        fraction = fraction % 1.0
        target = fraction * self.length_m
        index = bisect.bisect_right(self.cumulative_m, target) - 1
        index = max(0, min(index, self.point_count - 1))
        span = self.cumulative_m[index + 1] - self.cumulative_m[index]
        t = 0.0 if span <= 0 else (target - self.cumulative_m[index]) / span
        return self._interpolate(index, t)

    def position_at_time_share(self, share: float) -> tuple[float, float]:
        """Position at a 0..1 share of the *lap time* (corners take longer)."""
        if not self.time_fraction:
            return self.position_at_fraction(share)
        share = share % 1.0
        index = bisect.bisect_right(self.time_fraction, share) - 1
        index = max(0, min(index, self.point_count - 1))
        low = self.time_fraction[index]
        high = self.time_fraction[index + 1]
        t = 0.0 if high <= low else (share - low) / (high - low)
        return self._interpolate(index, t)

    def distance_to_track(self, x: float, y: float) -> float:
        """Shortest distance from a point to the drawn line (for checks)."""
        best = float("inf")
        count = self.point_count
        for index in range(count):
            x0, y0 = self.points[index]
            x1, y1 = self.points[(index + 1) % count]
            dx, dy = x1 - x0, y1 - y0
            length_sq = dx * dx + dy * dy
            if length_sq <= 0:
                t = 0.0
            else:
                t = max(0.0, min(1.0, ((x - x0) * dx + (y - y0) * dy) / length_sq))
            px, py = x0 + dx * t, y0 + dy * t
            best = min(best, math.hypot(x - px, y - py))
        return best

    def path_arrays(self) -> tuple[list[float], list[float]]:
        xs = [p[0] for p in self.points] + [self.points[0][0]]
        ys = [p[1] for p in self.points] + [self.points[0][1]]
        return xs, ys

    def aspect_ratio(self) -> float:
        """x-range divided by y-range, used to keep the map undistorted."""
        xs, ys = self.path_arrays()
        width = max(xs) - min(xs)
        height = max(ys) - min(ys)
        return width / height if height > 0 else 1.0


def build_geometry(
    circuit_id: str,
    name: str,
    raw_points: list[list[float]],
    path_points: int | None = None,
    smooth_steps: int | None = None,
) -> CircuitGeometry:
    """Smoothed, evenly spaced geometry with a curvature-based time table."""
    points = _drop_duplicate_close(raw_points)
    if len(points) < 4:
        raise GeometryUnavailableError(f"Circuit geometry is incomplete: {circuit_id}")
    smooth = catmull_rom_closed(
        points,
        steps=settings.MAP_PATH_SMOOTH_STEPS if smooth_steps is None else smooth_steps,
    )
    resampled = resample_closed(
        smooth,
        settings.MAP_PATH_POINTS if path_points is None else path_points,
    )
    distances = cumulative_distances(resampled)
    curvature = curvature_profile(resampled)
    speeds = speed_shares(curvature)
    fractions = time_fractions(distances, speeds)
    return CircuitGeometry(
        circuit_id=circuit_id,
        name=name,
        points=resampled,
        cumulative_m=distances,
        length_m=distances[-1],
        curvature=curvature,
        speed_share=speeds,
        time_fraction=fractions,
    )


def load_geometry(geometry_file: str, geometry_dir: Path | None = None) -> CircuitGeometry:
    """Load processed geometry for one circuit."""
    geometry_dir = geometry_dir or settings.GEOMETRY_DIR
    path = geometry_dir / geometry_file
    if not path.exists():
        raise GeometryUnavailableError(f"Circuit geometry file not found: {path}")

    with open(path, "r", encoding="utf-8") as handle:
        payload = json.load(handle)

    raw_points = payload.get("points") or []
    if len(raw_points) < 2:
        raise GeometryUnavailableError(f"Circuit geometry is incomplete: {path}")

    return build_geometry(
        circuit_id=payload.get("circuit_id", path.stem),
        name=payload.get("name", path.stem),
        raw_points=raw_points,
    )
