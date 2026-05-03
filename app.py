import streamlit as st
import pandas as pd
import numpy as np

from simulation import run_simulation
from simulation_dispatch import run_simulation_dispatch
from charts import (
    chart_delivery_hist,
    chart_driver_util,
    chart_queue_length,
    chart_order_type_breakdown,
    chart_demand_curve,
)
from charts_dispatch import (
    chart_dispatch_breakdown,
    chart_wait_comparison,
    chart_fleet_state,
    chart_driver_workload,
    chart_pending_queue,
)
from exports import export_orders_excel
from ui import (
    load_css, show_hero, show_pipeline,
    show_kpi_cards, show_section, show_station_breakdown,
)

st.set_page_config(layout="wide", page_title="DeliverSim")
load_css()
show_hero()
show_pipeline()

# ═══════════════════════════════════════════════════════════════════════════════
# SHARED SIDEBAR  (same params drive both tabs)
# ═══════════════════════════════════════════════════════════════════════════════
with st.sidebar:
    st.markdown(
        "<div class='sidebar-label'>"
        "<i class='fa-solid fa-gear' style='color:rgb(128,128,128);'></i>"
        " Simulation Config</div>",
        unsafe_allow_html=True,
    )
    sim_time    = st.slider("Simulation Time (min)", 60, 600, 240,
                             help="Total duration of the simulation in minutes. A full operating day is ~480 min (8 hours). Longer runs reveal steady-state behaviour and rare events; shorter runs model a single rush period.")
    drivers     = st.slider("Drivers", 1, 20, 5,
                             help="Number of delivery drivers in the fleet. Each driver handles one delivery at a time. Too few drivers create a pickup bottleneck; too many leave drivers idle between orders.")
    restaurants = st.slider("Restaurants (stations per type)", 1, 10, 3,
                             help="Number of restaurants, each contributing one parallel slot per kitchen station (Grills, Drinks, Pizza, Pasta). More restaurants = more concurrent prep capacity across all station types.")

    st.markdown(
        "<div class='sidebar-label' style='margin-top:18px'>"
        "<i class='fa-solid fa-kitchen-set' style='color:rgb(128,128,128);'></i>"
        " Kitchen Settings</div>",
        unsafe_allow_html=True,
    )
    prep_mean = st.slider("Base Prep Time (min)", 2, 20, 8,
                           help="Average prep time for a standard order before station multipliers are applied. Each station scales this differently — Grills ×1.6 · Pizza ×1.2 · Pasta ×0.85 · Drinks ×0.35.")
    prep_std  = st.slider("Prep Time Variation", 0, 8, 2,
                           help="Standard deviation of prep time (in minutes). Higher values simulate an inconsistent kitchen — some orders finish much faster or slower than the mean. Set to 0 for perfectly deterministic prep.")

    st.markdown(
        "<div class='sidebar-label' style='margin-top:18px'>"
        "<i class='fa-solid fa-truck-moving' style='color:rgb(128,128,128);'></i>"
        " Delivery Settings</div>",
        unsafe_allow_html=True,
    )
    travel_mean     = st.slider("Avg Travel Time (min)", 5, 40, 15,
                                 help="Mean time a driver spends travelling from the restaurant to the customer. Scales with the rush-hour traffic multiplier when traffic is enabled.")
    travel_std      = st.slider("Travel Time Variation", 0, 10, 4,
                                 help="Standard deviation of travel time (in minutes). Models route variability — traffic jams, roadworks, wrong turns. Set to 0 for constant travel time.")
    arrival_rate    = st.slider("Base Order Arrival Rate", 0.1, 3.0, 0.8, step=0.1,
                                 help="Orders arriving per minute at baseline (off-peak). The actual rate is multiplied by the demand curve during rush hours — e.g. 0.8 base can spike to ~2.5 orders/min at dinner peak.")
    delay_threshold = st.slider("Delay Threshold (min)", 20, 90, 45,
                                 help="Total delivery time (prep + driver wait + travel) beyond which an order is flagged as delayed. Used to calculate the delay rate KPI and colour the delivery-time histogram.")

    st.markdown(
        "<div class='sidebar-label' style='margin-top:18px'>"
        "<i class='fa-solid fa-sliders' style='color:rgb(128,128,128);'></i>"
        " Realism Features</div>",
        unsafe_allow_html=True,
    )
    enable_rush_hours         = st.toggle("Rush-Hour Demand Curve", value=True,
                                           help="Simulates a realistic two-peak demand curve: a lunch rush (~120 min) and a larger dinner rush (~330 min). When off, orders arrive at the flat base rate throughout the simulation.")
    enable_traffic            = st.toggle("Rush-Hour Traffic",       value=True,
                                           help="Adds a traffic multiplier to travel times during rush hours (up to +70%). Lunch and dinner peaks slow drivers down, extending delivery times even when the kitchen is fast.")
    enable_order_cancellation = st.toggle("Order Cancellations",    value=True,
                                           help="Customers abandon their order if the kitchen queue wait exceeds the Cancellation Patience limit. Cancelled orders are tracked separately and excluded from delivery-time stats.")
    cancel_limit              = st.slider("Cancellation Patience (min)", 5, 40, 20,
                                           disabled=not enable_order_cancellation,
                                           help="Maximum minutes a customer will wait for kitchen prep to begin before cancelling. Only active when Order Cancellations is enabled.")
    enable_driver_return      = st.toggle("Driver Return Trip",     value=True,
                                           help="After completing a delivery, the driver must ride back to the restaurant before picking up the next order. Disabling this models a scenario where drivers are pre-positioned near customers.")
    return_mean               = st.slider("Avg Return Time (min)",  2, 20, 8,
                                           disabled=not enable_driver_return,
                                           help="Mean time for a driver to return to the restaurant after a delivery. Adds to the effective cycle time per driver, reducing overall fleet throughput.")
    return_std                = st.slider("Return Time Variation",  0,  8,  3,
                                           disabled=not enable_driver_return,
                                           help="Standard deviation of the return trip time (in minutes). Higher values simulate unpredictable return routes.")
    enable_kitchen_slowdown   = st.toggle("Kitchen Load Slowdown",  value=True,
                                           help="Stations slow down under heavy queue pressure — each order waiting adds 4% extra prep time, capped at +40%. Models real-world effects like cooks juggling many tickets and equipment running hot.")

    st.markdown("<br>", unsafe_allow_html=True)
    run_btn = st.button("▶ Run Simulation", use_container_width=True)

# Shared kwargs dict — avoids repeating 14 args twice
_sim_kwargs = dict(
    sim_time                  = sim_time,
    num_restaurants           = restaurants,
    num_drivers               = drivers,
    arrival_rate              = arrival_rate,
    prep_time_mean            = prep_mean,
    prep_time_std             = prep_std,
    travel_time_mean          = travel_mean,
    travel_time_std           = travel_std,
    delay_threshold           = delay_threshold,
    enable_rush_hours         = enable_rush_hours,
    enable_traffic            = enable_traffic,
    enable_order_cancellation = enable_order_cancellation,
    cancellation_wait_limit   = cancel_limit,
    enable_driver_return      = enable_driver_return,
    driver_return_time_mean   = return_mean,
    driver_return_time_std    = return_std,
    enable_kitchen_slowdown   = enable_kitchen_slowdown,
)

# ═══════════════════════════════════════════════════════════════════════════════
# TABS
# ═══════════════════════════════════════════════════════════════════════════════
tab1, tab2 = st.tabs([
    "📦  Standard Simulation",
    "🚀  Smart Driver Dispatch",
])

# ───────────────────────────────────────────────────────────────────────────────
# TAB 1 — Standard (FIFO) simulation
# ───────────────────────────────────────────────────────────────────────────────
with tab1:
    if run_btn:
        with st.spinner("Running standard simulation…"):
            r1 = run_simulation(**_sim_kwargs)
        st.session_state["r1"] = r1

    r1 = st.session_state.get("r1")
    if r1 is None:
        st.info("Configure parameters in the sidebar and press **▶ Run Simulation**.")
    else:
        show_kpi_cards(r1)

        show_section("Kitchen Station Breakdown", "🍽️")
        show_station_breakdown(r1)

        show_section("Order Log", "📋")
        df1 = pd.DataFrame(r1.order_log)
        time_cols = ["Arrival","Prep Wait","Prep Time","Driver Wait","Travel Time","Total Time"]
        for col in time_cols:
            df1[col] = pd.to_numeric(df1[col], errors="coerce")
            df1[col] = df1[col].apply(
                lambda x: f"{int(x//60):02}:{int(x%60):02}" if pd.notnull(x) else ""
            )
        st.dataframe(df1, use_container_width=True)

        if r1.incomplete_orders > 0:
            st.markdown(f"<div class='info-box'>⚠️ <strong>{r1.incomplete_orders} incomplete orders</strong> still in-progress when simulation ended.</div>", unsafe_allow_html=True)
        if enable_order_cancellation and r1.cancelled_orders > 0:
            st.markdown(f"<div class='info-box'>🚫 <strong>{r1.cancelled_orders} orders cancelled</strong> — customers waited longer than {cancel_limit} min.</div>", unsafe_allow_html=True)

        show_section("Analytics", "📊")
        c1, c2 = st.columns(2)
        with c1:
            st.plotly_chart(chart_delivery_hist(r1, delay_threshold), use_container_width=True, key="t1_delivery_hist")
        with c2:
            st.plotly_chart(chart_driver_util(r1), use_container_width=True, key="t1_driver_util")

        if enable_rush_hours and r1.demand_log:
            st.plotly_chart(chart_demand_curve(r1), use_container_width=True, key="t1_demand_curve")

        st.plotly_chart(chart_queue_length(r1), use_container_width=True, key="t1_queue_length")
        st.plotly_chart(chart_order_type_breakdown(r1), use_container_width=True, key="t1_order_type")

        show_section("Export", "💾")
        st.download_button(
            "⬇ Download Excel Report",
            export_orders_excel(r1),
            "DeliverSim_Standard.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )

# ───────────────────────────────────────────────────────────────────────────────
# TAB 2 — Smart Driver Dispatch
# ───────────────────────────────────────────────────────────────────────────────
with tab2:
    if run_btn:
        with st.spinner("Running smart dispatch simulation…"):
            r2 = run_simulation_dispatch(**_sim_kwargs)
        st.session_state["r2"] = r2

    r2 = st.session_state.get("r2")
    if r2 is None:
        st.info("Configure parameters in the sidebar and press **▶ Run Simulation**.")
    else:
        # ── Dispatch-mode explanation ──────────────────────────────────────
        st.markdown("""
        <div class='info-box' style='margin-bottom:24px;'>
            <strong style='color:#f97316;'>🚀 Smart Dispatch Logic</strong><br>
            When an order is ready for pickup the dispatcher checks the fleet:
            <br><br>
            <strong style='color:#2dd4bf;'>① Idle driver at restaurant?</strong>
            → Assigned instantly to the driver who has waited longest (FIFO among idle drivers — no driver starves).
            <br>
            <strong style='color:#fbbf24;'>② All drivers busy?</strong>
            → Order is queued; the next driver to return from any delivery picks it up immediately on arrival.
        </div>
        """, unsafe_allow_html=True)
    # ── Order log ─────────────────────────────────────────────────────
        show_section("Order Log", "📋")
        df2 = pd.DataFrame(r2.order_log)
        for col in ["Arrival","Prep Wait","Prep Time","Driver Wait","Travel Time","Total Time"]:
            df2[col] = pd.to_numeric(df2[col], errors="coerce")
            df2[col] = df2[col].apply(
                lambda x: f"{int(x//60):02}:{int(x%60):02}" if pd.notnull(x) else ""
            )
        st.dataframe(df2, use_container_width=True)
        # ── Dispatch KPI strip ─────────────────────────────────────────────
        total_d   = r2.immediate_dispatch + r2.queued_dispatch
        imm_pct   = round(r2.immediate_dispatch / total_d * 100, 1) if total_d else 0
        q_pct     = round(r2.queued_dispatch    / total_d * 100, 1) if total_d else 0
        avg_imm   = round(np.mean(r2.wait_immediate), 1) if r2.wait_immediate else 0
        avg_q     = round(np.mean(r2.wait_queued),    1) if r2.wait_queued    else 0

        st.markdown(f"""
        <div class='metric-grid' style='grid-template-columns:repeat(4,1fr);'>
            <div class='metric-card teal'>
                <div class='accent-line'></div>
                <div class='metric-label'>Immediate Dispatches</div>
                <div class='metric-value'>{r2.immediate_dispatch}</div>
                <div class='metric-unit'>{imm_pct}% of dispatched orders &middot; avg {avg_imm} min wait</div>
            </div>
            <div class='metric-card' style='border-color:rgba(251,191,36,0.2);background:rgba(251,191,36,0.05);'>
                <div class='accent-line' style='background:linear-gradient(90deg,#d97706,#fbbf24);'></div>
                <div class='metric-label'>Queued Dispatches</div>
                <div class='metric-value' style='color:#fbbf24;'>{r2.queued_dispatch}</div>
                <div class='metric-unit'>{q_pct}% of dispatched orders &middot; avg {avg_q} min wait</div>
            </div>
            <div class='metric-card orange'>
                <div class='accent-line'></div>
                <div class='metric-label'>Total Orders</div>
                <div class='metric-value'>{r2.total_orders}</div>
                <div class='metric-unit'>{r2.completed_orders} completed &middot; {r2.cancelled_orders} cancelled</div>
            </div>
            <div class='metric-card rose'>
                <div class='accent-line'></div>
                <div class='metric-label'>Delay Rate</div>
                <div class='metric-value'>{round(r2.delayed_orders/r2.completed_orders*100,1) if r2.completed_orders else 0}%</div>
                <div class='metric-unit'>{r2.delayed_orders} orders exceeded {delay_threshold} min</div>
            </div>
        </div>
        """, unsafe_allow_html=True)

        # ── Station breakdown ──────────────────────────────────────────────
        show_section("Kitchen Station Breakdown", "🍽️")
        show_station_breakdown(r2)

        # ── Dispatch charts ────────────────────────────────────────────────
        show_section("Dispatch Analytics", "🚗")

        c1, c2 = st.columns(2)
        with c1:
            st.plotly_chart(chart_dispatch_breakdown(r2), use_container_width=True, key="t2_dispatch_breakdown")
        with c2:
            st.plotly_chart(chart_wait_comparison(r2), use_container_width=True, key="t2_wait_comparison")

        st.plotly_chart(chart_fleet_state(r2, drivers), use_container_width=True, key="t2_fleet_state")

        c3, c4 = st.columns(2)
        with c3:
            st.plotly_chart(chart_driver_workload(r2), use_container_width=True, key="t2_driver_workload")
        with c4:
            st.plotly_chart(chart_pending_queue(r2), use_container_width=True, key="t2_pending_queue")

        # Standard charts too
        show_section("Delivery Analytics", "📊")
        ca, cb = st.columns(2)
        with ca:
            st.plotly_chart(chart_delivery_hist(r2, delay_threshold), use_container_width=True, key="t2_delivery_hist")
        with cb:
            st.plotly_chart(chart_driver_util(r2), use_container_width=True, key="t2_driver_util")

        if enable_rush_hours and r2.demand_log:
            st.plotly_chart(chart_demand_curve(r2), use_container_width=True, key="t2_demand_curve")

        st.plotly_chart(chart_queue_length(r2), use_container_width=True, key="t2_queue_length")

        show_section("Export", "💾")
        st.download_button(
            "⬇ Download Excel Report",
            export_orders_excel(r2),
            "DeliverSim_SmartDispatch.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )