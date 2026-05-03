import plotly.graph_objects as go
import numpy as np
from simulation import ORDER_TYPES, ORDER_TYPE_NAMES

DARK_BG    = "#0d0f14"
CARD_BG    = "#13161f"
GRID_COLOR = "#1f2840"
TEXT_COLOR = "#94a3b8"
ORANGE     = "#f97316"
VIOLET     = "#a78bfa"
TEAL       = "#2dd4bf"
ROSE       = "#fb7185"
BLUE       = "#60a5fa"
RED        = "#f87171"

STATION_COLORS = {t: ORDER_TYPES[t]["color"] for t in ORDER_TYPE_NAMES}

BASE_LAYOUT = dict(
    paper_bgcolor=CARD_BG,
    plot_bgcolor=CARD_BG,
    font=dict(family="Sora, sans-serif", color=TEXT_COLOR, size=12),
    margin=dict(l=20, r=20, t=50, b=20),
)


# ── 1. Delivery-time histogram ─────────────────────────────────────────────────
def chart_delivery_hist(results, delay_threshold):
    times   = results.delivery_times
    on_time = [t for t in times if t <= delay_threshold]
    delayed = [t for t in times if t > delay_threshold]

    fig = go.Figure()
    fig.add_trace(go.Histogram(
        x=on_time, nbinsx=20, name="On Time",
        marker_color=TEAL, opacity=0.85,
    ))
    fig.add_trace(go.Histogram(
        x=delayed, nbinsx=20, name="Delayed",
        marker_color=ROSE, opacity=0.85,
    ))
    fig.add_vline(
        x=delay_threshold, line_dash="dash",
        line_color=ORANGE, line_width=2,
        annotation_text=f"Threshold ({delay_threshold} min)",
        annotation_font_color=ORANGE,
        annotation_position="top right",
    )
    fig.update_layout(
        **BASE_LAYOUT,
        title=dict(text="Delivery Time Distribution", font=dict(color="#f1f5f9", size=14)),
        barmode="overlay",
        xaxis_title="Minutes",
        yaxis_title="Orders",
        legend=dict(bgcolor="rgba(0,0,0,0)", font=dict(color=TEXT_COLOR)),
        xaxis=dict(gridcolor=GRID_COLOR, zerolinecolor=GRID_COLOR),
        yaxis=dict(gridcolor=GRID_COLOR, zerolinecolor=GRID_COLOR),
    )
    return fig


# ── 2. Driver utilisation over time ───────────────────────────────────────────
def chart_driver_util(results):
    times = [x[0] for x in results.driver_util_log]
    util  = [x[1] for x in results.driver_util_log]

    fig = go.Figure()
    fig.add_trace(go.Scatter(
        x=times, y=util, mode="lines",
        name="Utilization %",
        line=dict(color=VIOLET, width=2),
        fill="tozeroy", fillcolor="rgba(124,58,237,0.08)",
    ))
    fig.add_hline(
        y=80, line_dash="dot", line_color=ORANGE, line_width=1.5,
        annotation_text="80% threshold",
        annotation_font_color=ORANGE, annotation_position="bottom right",
    )
    fig.update_layout(
        **BASE_LAYOUT,
        title=dict(text="Driver Utilization Over Time", font=dict(color="#f1f5f9", size=14)),
        xaxis_title="Simulation Time (min)",
        yaxis_title="Utilization %",
        yaxis=dict(gridcolor=GRID_COLOR, zerolinecolor=GRID_COLOR, range=[0, 105]),
        xaxis=dict(gridcolor=GRID_COLOR, zerolinecolor=GRID_COLOR),
        legend=dict(bgcolor="rgba(0,0,0,0)", font=dict(color=TEXT_COLOR)),
    )
    return fig


# ── 3. Per-station queue lengths over time ─────────────────────────────────────
def chart_queue_length(results):
    if not results.queue_log:
        return go.Figure()

    times    = [x[0] for x in results.queue_log]
    driver_q = [x[2] for x in results.queue_log]

    fig = go.Figure()

    for station in ORDER_TYPE_NAMES:
        emoji     = ORDER_TYPES[station]["emoji"]
        color     = STATION_COLORS[station]
        station_q = [x[1].get(station, 0) for x in results.queue_log]

        r, g, b   = tuple(int(color.lstrip("#")[i:i+2], 16) for i in (0, 2, 4))
        fill_col  = f"rgba({r},{g},{b},0.06)"

        fig.add_trace(go.Scatter(
            x=times, y=station_q,
            mode="lines",
            name=f"{emoji} {station}",
            line=dict(color=color, width=2),
            fill="tozeroy", fillcolor=fill_col,
        ))

    fig.add_trace(go.Scatter(
        x=times, y=driver_q,
        mode="lines", name="🚗 Driver Queue",
        line=dict(color=BLUE, width=2, dash="dot"),
    ))

    fig.update_layout(
        **BASE_LAYOUT,
        title=dict(text="Queue Lengths Over Time — by Station", font=dict(color="#f1f5f9", size=14)),
        xaxis_title="Simulation Time (min)",
        yaxis_title="Orders Waiting",
        xaxis=dict(gridcolor=GRID_COLOR, zerolinecolor=GRID_COLOR),
        yaxis=dict(gridcolor=GRID_COLOR, zerolinecolor=GRID_COLOR),
        legend=dict(bgcolor="rgba(0,0,0,0)", font=dict(color=TEXT_COLOR)),
    )
    return fig


# ── 4. Order-type breakdown (count + avg delivery time) ────────────────────────
def chart_order_type_breakdown(results):
    types     = ORDER_TYPE_NAMES
    counts    = [results.type_counts[t] for t in types]
    avg_times = [
        round(np.mean(results.type_times[t]), 1) if results.type_times[t] else 0
        for t in types
    ]
    colors = [STATION_COLORS[t] for t in types]
    labels = [f"{ORDER_TYPES[t]['emoji']} {t}" for t in types]

    fig = go.Figure()
    fig.add_trace(go.Bar(
        x=labels, y=counts,
        name="Orders",
        marker_color=colors,
        opacity=0.85,
        yaxis="y",
        text=counts,
        textposition="outside",
        textfont=dict(color=TEXT_COLOR),
    ))
    fig.add_trace(go.Scatter(
        x=labels, y=avg_times,
        mode="lines+markers",
        name="Avg Delivery (min)",
        line=dict(color=ORANGE, width=2),
        marker=dict(size=8, color=ORANGE),
        yaxis="y2",
    ))
    fig.update_layout(
        **BASE_LAYOUT,
        title=dict(text="Order Volume & Avg Delivery Time by Station", font=dict(color="#f1f5f9", size=14)),
        xaxis=dict(gridcolor=GRID_COLOR, zerolinecolor=GRID_COLOR),
        yaxis=dict(title="Number of Orders", gridcolor=GRID_COLOR, zerolinecolor=GRID_COLOR),
        yaxis2=dict(
            title="Avg Delivery Time (min)",
            overlaying="y", side="right",
            gridcolor="rgba(0,0,0,0)",
            color=ORANGE,
        ),
        legend=dict(bgcolor="rgba(0,0,0,0)", font=dict(color=TEXT_COLOR)),
        bargap=0.3,
    )
    return fig


# ── 5. NEW: Effective demand (arrival rate) over time ──────────────────────────
def chart_demand_curve(results):
    """
    Shows how the effective order arrival rate varies over the simulation,
    revealing lunch and dinner rush peaks.
    """
    if not results.demand_log:
        return go.Figure()

    times = [x[0] for x in results.demand_log]
    rates = [x[1] for x in results.demand_log]

    fig = go.Figure()
    fig.add_trace(go.Scatter(
        x=times, y=rates,
        mode="lines",
        name="Effective Arrival Rate",
        line=dict(color=ORANGE, width=2.5),
        fill="tozeroy",
        fillcolor="rgba(249,115,22,0.08)",
    ))

    # Annotate the two peaks automatically
    if rates:
        peak_idx  = int(np.argmax(rates))
        peak_time = times[peak_idx]
        peak_rate = rates[peak_idx]
        fig.add_annotation(
            x=peak_time, y=peak_rate,
            text=f"Peak: {peak_rate:.2f} orders/min",
            showarrow=True, arrowhead=2,
            font=dict(color=ORANGE, size=11),
            arrowcolor=ORANGE,
            ax=40, ay=-30,
        )

    fig.update_layout(
        **BASE_LAYOUT,
        title=dict(text="Effective Order Arrival Rate Over Time (Rush-Hour Curve)", font=dict(color="#f1f5f9", size=14)),
        xaxis_title="Simulation Time (min)",
        yaxis_title="Orders / min",
        xaxis=dict(gridcolor=GRID_COLOR, zerolinecolor=GRID_COLOR),
        yaxis=dict(gridcolor=GRID_COLOR, zerolinecolor=GRID_COLOR),
        legend=dict(bgcolor="rgba(0,0,0,0)", font=dict(color=TEXT_COLOR)),
    )
    return fig
