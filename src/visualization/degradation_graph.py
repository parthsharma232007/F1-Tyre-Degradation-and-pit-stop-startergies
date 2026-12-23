"""Tyre degradation chart (model estimates, updated every lap)."""

from __future__ import annotations

import plotly.graph_objects as go
from plotly.subplots import make_subplots

from config import settings


def build_degradation_figure(
    lap_history: list[dict],
    pit_stops: list[dict],
    total_laps: int,
    tyre_colours: dict[str, str],
    compound_names: dict[str, str],
    height: int = 360,
) -> go.Figure:
    """Plot estimated degradation and remaining performance by lap.

    Loss is on the primary axis (seconds), remaining performance on the
    secondary axis (%).  Points are coloured by the compound that was fitted;
    pit stops are marked so new stints are obvious.
    """
    figure = make_subplots(specs=[[{"secondary_y": True}]])

    if not lap_history:
        figure.add_annotation(
            text="Advance the race to plot tyre degradation lap by lap.",
            showarrow=False,
            font=dict(color="#9AA4B2", size=13),
            x=0.5,
            y=0.5,
            xref="paper",
            yref="paper",
        )
    else:
        laps = [row["lap_number"] for row in lap_history]
        losses = [row["degradation_after_s"] for row in lap_history]
        remaining = [row["remaining_pct"] for row in lap_history]
        colours = [tyre_colours.get(row["compound"], "#9AA4B2") for row in lap_history]
        customdata = [
            [compound_names.get(row["compound"], row["compound"]), row["tyre_age"]]
            for row in lap_history
        ]

        figure.add_trace(
            go.Scatter(
                x=laps,
                y=losses,
                mode="lines+markers",
                name="Degradation (s)",
                line=dict(color="#FF6B6B", width=2),
                marker=dict(size=7, color=colours, line=dict(color="#0B0E13", width=1)),
                customdata=customdata,
                hovertemplate=(
                    "Lap %{x}<br>Loss %{y:.2f}s<br>"
                    "%{customdata[0]}, age %{customdata[1]} laps<extra></extra>"
                ),
                fill="tozeroy",
                fillcolor="rgba(255,107,107,0.08)",
            ),
            secondary_y=False,
        )
        figure.add_trace(
            go.Scatter(
                x=laps,
                y=remaining,
                mode="lines",
                name="Remaining (%)",
                line=dict(color="#3DDC97", width=1.8, dash="dot"),
                hovertemplate="Lap %{x}<br>Remaining %{y:.1f}%<extra></extra>",
            ),
            secondary_y=True,
        )

        # The limit is drawn as a named trace, so the legend explains it and no
        # label sits on top of the plotted lines.
        figure.add_trace(
            go.Scatter(
                x=[0.5, max(total_laps, 1) + 0.5],
                y=[settings.DEG_LOSS_LIMIT_S] * 2,
                mode="lines",
                name=f"Useful-life limit ({settings.DEG_LOSS_LIMIT_S:.1f}s)",
                line=dict(color="rgba(255,212,0,0.55)", width=1, dash="dash"),
                hoverinfo="skip",
            ),
            secondary_y=False,
        )

        for stop in pit_stops:
            figure.add_vline(
                x=stop["lap"],
                line=dict(color="rgba(120,170,255,0.55)", width=1, dash="dot"),
            )
            figure.add_annotation(
                x=stop["lap"],
                y=1.005,
                yref="paper",
                yanchor="bottom",
                text=f"Pit · {compound_names.get(stop['to'], stop['to'])}",
                showarrow=False,
                font=dict(color="#8AB4FF", size=10),
            )

    figure.update_layout(
        height=height,
        margin=dict(l=8, r=8, t=54, b=8),
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        legend=dict(
            orientation="h",
            yanchor="bottom",
            y=1.10,
            xanchor="left",
            x=0,
            font=dict(color="#B8C2CF", size=10),
            bgcolor="rgba(0,0,0,0)",
            itemwidth=30,
        ),
        hovermode="x unified",
        xaxis=dict(
            title=dict(text="Race lap", font=dict(size=11)),
            gridcolor="rgba(255,255,255,0.06)",
            zeroline=False,
            range=[0.5, max(total_laps, 1) + 0.5],
            color="#9AA4B2",
            tickfont=dict(size=10),
        ),
    )
    figure.update_yaxes(
        title_text="Estimated degradation (s)",
        title_font=dict(size=11),
        gridcolor="rgba(255,255,255,0.06)",
        zeroline=False,
        rangemode="tozero",
        color="#9AA4B2",
        tickfont=dict(size=10),
        secondary_y=False,
    )
    figure.update_yaxes(
        title_text="Remaining (%)",
        title_font=dict(size=11),
        range=[0, 105],
        showgrid=False,
        color="#9AA4B2",
        tickfont=dict(size=10),
        secondary_y=True,
    )
    return figure
