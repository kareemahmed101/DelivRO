"""
charts_dispatch.py
──────────────────
Plotly charts that are specific to the Smart Driver Dispatch tab.
"""

import plotly.graph_objects as go
import numpy as np
from simulation import ORDER_TYPES, ORDER_TYPE_NAMES

CARD_BG    = "#13161f"
GRID_COLOR = "#1f2840"
TEXT_COLOR = "#94a3b8"
ORANGE     = "#f97316"
VIOLET     = "#a78bfa"
TEAL       = "#2dd4bf"
ROSE       = "#fb7185"
BLUE       = "#60a5fa"
GREEN      = "#4ade80"
AMBER      = "#fbbf24"

BASE_LAYOUT = dict(
    paper_bgcolor=CARD_BG,
    plot_bgcolor=CARD_BG,
    font=dict(family="Sora, sans-serif", color=TEXT_COLOR, size=12),
    margin=dict(l=20, r=20, t=50, b=20),
)


# ── 1. Dispatch type breakdown (immediate vs queued) ──────────────────────────
def chart_dispatch_breakdown(results):
    """Pie/donut showing how many orders were immediately dispatched vs queued."""
    immediate = results.immediate_dispatch
    queued    = results.queued_dispatch

    fig = go.Figure(go.Pie(
        labels=["Immediate (idle driver)", "Queued (nearest driver)"],
        values=[immediate, queued],
        hole=0.55,
        marker=dict(colors=[TEAL, AMBER]),
        textfont=dict(color="#f1f5f9", size=13),
        textinfo="label+percent",
        hovertemplate="%{label}: %{value} orders<extra></extra>",
    ))
    fig.add_annotation(
        text=f"{immediate + queued}<br><span style='font-size:11px'>dispatched</span>",
        x=0.5, y=0.5, showarrow=False,
        font=dict(size=20, color="#f1f5f9"),
    )
    fig.update_layout(
        **BASE_LAYOUT,
        title=dict(text="Dispatch Type Breakdown", font=dict(color="#f1f5f9", size=14)),
        showlegend=True,
        legend=dict(bgcolor="rgba(0,0,0,0)", font=dict(color=TEXT_COLOR)),
    )
    return fig


# ── 2. Driver wait time: immediate vs queued ──────────────────────────────────
def chart_wait_comparison(results):
    """Overlapping histograms comparing driver-wait time by dispatch type."""
    fig = go.Figure()

    if results.wait_immediate:
        fig.add_trace(go.Histogram(
            x=results.wait_immediate, nbinsx=25,
            name="Immediate dispatch",
            marker_color=TEAL, opacity=0.8,
        ))
    if results.wait_queued:
        fig.add_trace(go.Histogram(
            x=results.wait_queued, nbinsx=25,
            name="Queued dispatch",
            marker_color=AMBER, opacity=0.8,
        ))

    fig.update_layout(
        **BASE_LAYOUT,
        barmode="overlay",
        title=dict(text="Driver Wait Time: Immediate vs Queued Dispatch", font=dict(color="#f1f5f9", size=14)),
        xaxis_title="Minutes waiting for driver",
        yaxis_title="Orders",
        legend=dict(bgcolor="rgba(0,0,0,0)", font=dict(color=TEXT_COLOR)),
        xaxis=dict(gridcolor=GRID_COLOR, zerolinecolor=GRID_COLOR),
        yaxis=dict(gridcolor=GRID_COLOR, zerolinecolor=GRID_COLOR),
    )
    return fig


# ── 3. Fleet state over time (idle vs busy drivers) ───────────────────────────
def chart_fleet_state(results, num_drivers):
    """Stacked area: idle drivers vs busy drivers over sim time."""
    if not results.fleet_state_log:
        return go.Figure()

    times = [x[0] for x in results.fleet_state_log]
    idle  = [x[1] for x in results.fleet_state_log]
    busy  = [x[2] for x in results.fleet_state_log]

    fig = go.Figure()
    fig.add_trace(go.Scatter(
        x=times, y=busy,
        mode="lines", name="Busy drivers",
        line=dict(color=ROSE, width=2),
        fill="tozeroy", fillcolor="rgba(251,113,133,0.12)",
        stackgroup="one",
    ))
    fig.add_trace(go.Scatter(
        x=times, y=idle,
        mode="lines", name="Idle drivers",
        line=dict(color=GREEN, width=2),
        fill="tozeroy", fillcolor="rgba(74,222,128,0.10)",
        stackgroup="one",
    ))
    fig.add_hline(
        y=num_drivers, line_dash="dot", line_color=VIOLET, line_width=1.5,
        annotation_text=f"Fleet size ({num_drivers})",
        annotation_font_color=VIOLET, annotation_position="bottom right",
    )
    fig.update_layout(
        **BASE_LAYOUT,
        title=dict(text="Fleet State Over Time — Idle vs Busy Drivers", font=dict(color="#f1f5f9", size=14)),
        xaxis_title="Simulation Time (min)",
        yaxis_title="Drivers",
        xaxis=dict(gridcolor=GRID_COLOR, zerolinecolor=GRID_COLOR),
        yaxis=dict(gridcolor=GRID_COLOR, zerolinecolor=GRID_COLOR, range=[0, num_drivers + 1]),
        legend=dict(bgcolor="rgba(0,0,0,0)", font=dict(color=TEXT_COLOR)),
    )
    return fig


# ── 4. Per-driver delivery count bar chart ────────────────────────────────────
def chart_driver_workload(results):
    """Bar chart showing how many deliveries each driver completed."""
    counts  = results.driver_delivery_counts
    if not counts:
        return go.Figure()

    driver_ids = [f"Driver {k+1}" for k in sorted(counts.keys())]
    values     = [counts[k] for k in sorted(counts.keys())]
    avg        = np.mean(values) if values else 0

    # Color bars: above-average = rose, below = teal
    colors = [ROSE if v > avg else TEAL for v in values]

    fig = go.Figure(go.Bar(
        x=driver_ids, y=values,
        marker_color=colors, opacity=0.85,
        text=values, textposition="outside",
        textfont=dict(color=TEXT_COLOR),
    ))
    fig.add_hline(
        y=avg, line_dash="dash", line_color=ORANGE, line_width=1.5,
        annotation_text=f"Avg {avg:.1f}",
        annotation_font_color=ORANGE, annotation_position="top right",
    )
    fig.update_layout(
        **BASE_LAYOUT,
        title=dict(text="Deliveries Completed per Driver", font=dict(color="#f1f5f9", size=14)),
        xaxis_title="Driver",
        yaxis_title="Deliveries",
        xaxis=dict(gridcolor=GRID_COLOR, zerolinecolor=GRID_COLOR),
        yaxis=dict(gridcolor=GRID_COLOR, zerolinecolor=GRID_COLOR),
        bargap=0.3,
    )
    return fig


# ── 5. Pending order queue over time ─────────────────────────────────────────
def chart_pending_queue(results):
    """
    Line chart of how many orders are sitting ready but waiting for a driver.
    A persistently high pending queue means drivers are the bottleneck.
    """
    if not results.queue_log:
        return go.Figure()

    times   = [x[0] for x in results.queue_log]
    pending = [x[2] for x in results.queue_log]   # index 2 = driver pending count

    fig = go.Figure()
    fig.add_trace(go.Scatter(
        x=times, y=pending,
        mode="lines", name="Orders awaiting driver",
        line=dict(color=AMBER, width=2),
        fill="tozeroy", fillcolor="rgba(251,191,36,0.08)",
    ))
    fig.update_layout(
        **BASE_LAYOUT,
        title=dict(text="Pending Pickup Queue — Orders Waiting for a Driver", font=dict(color="#f1f5f9", size=14)),
        xaxis_title="Simulation Time (min)",
        yaxis_title="Orders ready, no driver yet",
        xaxis=dict(gridcolor=GRID_COLOR, zerolinecolor=GRID_COLOR),
        yaxis=dict(gridcolor=GRID_COLOR, zerolinecolor=GRID_COLOR),
        legend=dict(bgcolor="rgba(0,0,0,0)", font=dict(color=TEXT_COLOR)),
    )
    return fig
