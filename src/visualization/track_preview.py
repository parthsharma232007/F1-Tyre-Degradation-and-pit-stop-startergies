"""Circuit map: the real geometry drawn as SVG, with a moving tyre dot.

The map is one self-contained HTML block.  The dot is animated **inside the
browser** by a small requestAnimationFrame loop, not by rerunning the
Streamlit script and not by sending a new figure every frame.  That removes
the buffering and restarting of the old SVG animation.

Position is computed from distance travelled along a smoothed, arc-length
resampled version of the real circuit line, so the dot never cuts a corner.
A curvature-based time table slows the dot in corners, and the whole lap is
normalised to the map clock (a few readable seconds).

The browser uses an epoch timestamp, so a page rerun or refresh does not
restart the lap: the dot continues from where it should be.
"""

from __future__ import annotations

import html as html_lib
import json
import time

from src.circuits.track_geometry import CircuitGeometry

BACKGROUND = "transparent"
SURFACE_COLOUR = "#39424F"
HALO_COLOUR = "rgba(255,255,255,0.07)"
START_LINE_COLOUR = "#F5F7FA"
TEXT_COLOUR = "#9AA4B2"
# Fixed time-table resolution sent to the browser (integer, keeps the HTML small).
TIME_TABLE_SCALE = 100000


def _svg_geometry(geometry: CircuitGeometry) -> dict:
    """Map units for the SVG: y is flipped because SVG grows downwards."""
    xs = [point[0] for point in geometry.points]
    ys = [-point[1] for point in geometry.points]
    min_x, max_x = min(xs), max(xs)
    min_y, max_y = min(ys), max(ys)
    width = max(max_x - min_x, 1.0)
    height = max(max_y - min_y, 1.0)
    unit = max(width, height)
    pad = unit * 0.06
    path = "M " + " L ".join(f"{x:.1f} {y:.1f}" for x, y in zip(xs, ys)) + " Z"
    return {
        "path": path,
        "xs": xs,
        "ys": ys,
        "view_box": (min_x - pad, min_y - pad, width + 2 * pad, height + 2 * pad),
        "unit": unit,
        "first": (xs[0], ys[0]),
        "second": (xs[1], ys[1]),
    }


def _marker_svg(colour: str, unit: float) -> str:
    """A plain circle, filled with the colour of the fitted tyre compound."""
    r = unit * 0.026
    return (
        f'<circle r="{1.8 * r:.2f}" fill="rgba(11,14,19,0.55)"/>'
        f'<circle r="{r:.2f}" fill="{colour}" '
        f'stroke="#F5F7FA" stroke-width="{0.26 * r:.2f}"/>'
    )


def _time_table(geometry: CircuitGeometry) -> list[int]:
    fractions = geometry.time_fraction or [0.0, 1.0]
    return [int(round(value * TIME_TABLE_SCALE)) for value in fractions]


def build_track_html(
    geometry: CircuitGeometry,
    lap_fraction: float = 0.0,
    lap_duration_s: float | None = None,
    marker_colour: str = "#E10600",
    height: int = 430,
    epoch_ms: int | None = None,
    current_lap: int = 0,
    total_laps: int = 0,
) -> str:
    """One HTML block: circuit outline plus the self-animating tyre dot.

    ``lap_duration_s`` given -> the browser animates the dot around one lap in
    that many seconds, with ``epoch_ms`` as the wall-clock start of lap 0.
    No duration -> the dot is drawn still at ``lap_fraction``.
    """
    data = _svg_geometry(geometry)
    min_x, min_y, width, height_units = data["view_box"]
    unit = data["unit"]

    # Start/finish line, perpendicular to the first track segment.
    (x0, y0), (x1, y1) = data["first"], data["second"]
    dx, dy = x1 - x0, y1 - y0
    length = (dx * dx + dy * dy) ** 0.5 or 1.0
    nx, ny = -dy / length, dx / length
    half = unit * 0.022
    start_line = (
        f'<line x1="{x0 - nx * half:.2f}" y1="{y0 - ny * half:.2f}" '
        f'x2="{x0 + nx * half:.2f}" y2="{y0 + ny * half:.2f}" '
        f'stroke="{START_LINE_COLOUR}" stroke-width="{unit * 0.008:.2f}"/>'
    )

    running = bool(lap_duration_s and lap_duration_s > 0)
    duration_ms = int(round((lap_duration_s or 0.0) * 1000.0))
    if epoch_ms is None:
        epoch_ms = int(
            time.time() * 1000.0 - max(0.0, min(0.999, lap_fraction)) * duration_ms
        )

    xs = json.dumps([round(value, 1) for value in data["xs"]], separators=(",", ":"))
    ys = json.dumps([round(value, 1) for value in data["ys"]], separators=(",", ":"))
    table = json.dumps(_time_table(geometry), separators=(",", ":"))
    static_share = max(0.0, min(0.999, float(lap_fraction)))

    return f"""<!DOCTYPE html>
<html>
<head>
<meta charset="utf-8">
<style>
  html, body {{ margin: 0; padding: 0; background: {BACKGROUND}; overflow: hidden; }}
  svg {{ display: block; width: 100%; height: {height}px; }}
</style>
</head>
<body>
<svg viewBox="{min_x:.2f} {min_y:.2f} {width:.2f} {height_units:.2f}"
     preserveAspectRatio="xMidYMid meet">
  <path d="{data["path"]}" fill="none" stroke="{HALO_COLOUR}"
        stroke-width="{unit * 0.045:.2f}" stroke-linejoin="round"/>
  <path d="{data["path"]}" fill="none" stroke="{SURFACE_COLOUR}"
        stroke-width="{unit * 0.014:.2f}" stroke-linejoin="round"/>
  {start_line}
  <g id="dot" transform="translate(0 0)">{_marker_svg(marker_colour, unit)}</g>
  <text id="laplabel" x="{min_x + width * 0.02:.2f}" y="{min_y + height_units * 0.06:.2f}"
        font-size="{unit * 0.045:.2f}" fill="{TEXT_COLOUR}" font-family="sans-serif">Lap {current_lap}/{total_laps}</text>
</svg>
<script>
(function () {{
  var XS = {xs};
  var YS = {ys};
  var TT = {table};
  var SCALE = {TIME_TABLE_SCALE};
  var RUNNING = {"true" if running else "false"};
  var DURATION = {duration_ms};
  var EPOCH = {epoch_ms};
  var STATIC = {static_share:.6f};
  var dot = document.getElementById("dot");
  var count = XS.length;

  function lookup(share) {{
    // Binary search the cumulative lap-time table.
    var low = 0, high = TT.length - 1;
    while (low < high - 1) {{
      var mid = (low + high) >> 1;
      if (TT[mid] <= share * SCALE) {{ low = mid; }} else {{ high = mid; }}
    }}
    var i = Math.min(low, count - 1);
    var t0 = TT[i], t1 = TT[Math.min(i + 1, TT.length - 1)];
    var frac = t1 > t0 ? (share * SCALE - t0) / (t1 - t0) : 0;
    frac = Math.max(0, Math.min(1, frac));
    var j = (i + 1) % count;
    return [
      XS[i] + (XS[j] - XS[i]) * frac,
      YS[i] + (YS[j] - YS[i]) * frac
    ];
  }}

  function place(share) {{
    var p = lookup(share);
    dot.setAttribute("transform", "translate(" + p[0].toFixed(2) + " " + p[1].toFixed(2) + ")");
  }}

  var displayed = STATIC;
  var lastTime = null;
  var lapsCompleted = {current_lap};
  var totalLaps = {total_laps};
  var prevTarget = STATIC;
  var MAX_SHARE_PER_FRAME = 0.02; // cap so a slow frame cannot jump the car
  function frame(now) {{
    var target;
    if (!RUNNING || DURATION <= 0) {{ target = STATIC; }}
    else {{
      var elapsed = (Date.now() - EPOCH) / DURATION;
      target = ((elapsed % 1) + 1) % 1;
    }}
    // Detect a finish-line crossing (wrap from near end to near start).
    if (prevTarget > 0.9 && target < 0.1) {{
      lapsCompleted = Math.min(totalLaps || lapsCompleted + 1, lapsCompleted + 1);
      var lbl = document.getElementById("laplabel");
      if (lbl) {{ lbl.textContent = "Lap " + lapsCompleted + "/" + (totalLaps || "?"); }}
    }}
    prevTarget = target;
    if (lastTime === null) {{ lastTime = now; displayed = target; }}
    var dt = Math.max(0, Math.min(0.1, (now - lastTime) / 1000.0));
    lastTime = now;
    // Shortest path around the loop between displayed and target.
    var diff = target - displayed;
    if (diff > 0.5) {{ diff -= 1; }}
    if (diff < -0.5) {{ diff += 1; }}
    var step = Math.max(-MAX_SHARE_PER_FRAME, Math.min(MAX_SHARE_PER_FRAME, diff));
    // If the gap is tiny, snap to avoid endless trailing.
    if (Math.abs(diff) < 0.0005) {{ step = diff; }}
    displayed = ((displayed + step) % 1 + 1) % 1;
    place(displayed);
    if (RUNNING) {{ requestAnimationFrame(frame); }}
  }}

  if (!RUNNING || DURATION <= 0) {{
    place(STATIC);
  }} else {{
    requestAnimationFrame(frame);
  }}
}})();
</script>
</body>
</html>"""


def empty_track_html(message: str, height: int = 430) -> str:
    """Shown when real circuit geometry could not be loaded."""
    text = html_lib.escape(message)
    return f"""<!DOCTYPE html>
<html>
<head>
<meta charset="utf-8">
<style>
  html, body {{ margin: 0; padding: 0; background: {BACKGROUND}; }}
  div {{ height: {height}px; display: flex; align-items: center;
         justify-content: center; color: {TEXT_COLOUR};
         font-family: sans-serif; font-size: 13px; text-align: center; }}
</style>
</head>
<body><div>{text}</div></body>
</html>"""
