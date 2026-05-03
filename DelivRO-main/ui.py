import streamlit as st
import numpy as np


# ── Hex → rgba helper ─────────────────────────────────────────────────────────
def _hex_to_rgba(hex_color, alpha):
    h = hex_color.lstrip("#")
    r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    return f"rgba({r},{g},{b},{alpha})"


def load_css():
    with open("styles.css") as f:
        st.markdown(f"<style>{f.read()}</style>", unsafe_allow_html=True)


def show_hero():
    st.markdown("""
    <div class='hero'>
        <div class='hero-badge'>▸ DISCRETE EVENT SIMULATION</div>
        <h1 class='hero-title'>
            Deliv<span style="color: #f97316;">RO</span>
            <i class="fa-solid fa-motorcycle" style="color:#f97316;padding-left:10px;"></i>
        </h1>
        <p class='hero-sub'>Food Delivery Operations Simulator — Model queues, bottlenecks, and driver efficiency in real time.</p>
    </div>
    """, unsafe_allow_html=True)


def show_pipeline():
    st.markdown("""
    <div class='pipeline'>
        <div class='pipe-step'>
            <div class='pipe-icon active'><i class="fa-solid fa-cart-shopping" style="color:rgb(255,212,59);"></i></div>
            <div class='pipe-label'>Order<br>Placed</div>
        </div>
        <div class='pipe-step'>
            <div class='pipe-icon active'><i class="fa-solid fa-fire-burner" style="color:rgb(255,212,59);"></i></div>
            <div class='pipe-label'>Grills<br>Queue</div>
        </div>
        <div class='pipe-step'>
            <div class='pipe-icon active'><i class="fa-solid fa-mug-hot" style="color:rgb(255,212,59);"></i></div>
            <div class='pipe-label'>Drinks<br>Queue</div>
        </div>
        <div class='pipe-step'>
            <div class='pipe-icon active'><i class="fa-solid fa-clock" style="color:rgb(255,212,59);"></i></div>
            <div class='pipe-label'>Driver<br>Queue</div>
        </div>
        <div class='pipe-step'>
            <div class='pipe-icon active'><i class="fa-solid fa-gauge-high" style="color:rgb(255,212,59);"></i></div>
            <div class='pipe-label'>En Route</div>
        </div>
        <div class='pipe-step'>
            <div class='pipe-icon active'><i class="fa-solid fa-box-open" style="color:rgb(255,212,59);"></i></div>
            <div class='pipe-label'>Delivered</div>
        </div>
    </div>
    """, unsafe_allow_html=True)


def show_kpi_cards(results):
    completed    = results.completed_orders
    delayed      = results.delayed_orders
    cancelled    = results.cancelled_orders
    avg_time     = round(np.mean(results.delivery_times), 1) if results.delivery_times else 0
    delay_rate   = round((delayed / completed * 100), 1)     if completed > 0 else 0
    cancel_rate  = round((cancelled / results.total_orders * 100), 1) if results.total_orders > 0 else 0
    avg_util     = round(np.mean([x[1] for x in results.driver_util_log]), 1) if results.driver_util_log else 0

    st.markdown(f"""
    <div class='metric-grid' style='grid-template-columns: repeat(5, 1fr);'>
        <div class='metric-card orange'>
            <div class='accent-line'></div>
            <div class='metric-label'>Total Orders</div>
            <div class='metric-value'>{results.total_orders}</div>
            <div class='metric-unit'>{completed} completed &middot; {results.incomplete_orders} incomplete</div>
        </div>
        <div class='metric-card teal'>
            <div class='accent-line'></div>
            <div class='metric-label'>Avg Delivery Time</div>
            <div class='metric-value'>{avg_time}</div>
            <div class='metric-unit'>minutes per order</div>
        </div>
        <div class='metric-card rose'>
            <div class='accent-line'></div>
            <div class='metric-label'>Delay Rate</div>
            <div class='metric-value'>{delay_rate}%</div>
            <div class='metric-unit'>{delayed} orders exceeded threshold</div>
        </div>
        <div class='metric-card violet'>
            <div class='accent-line'></div>
            <div class='metric-label'>Driver Utilization</div>
            <div class='metric-value'>{avg_util}%</div>
            <div class='metric-unit'>average across simulation</div>
        </div>
        <div class='metric-card' style='border-color:rgba(239,68,68,0.2); background:rgba(239,68,68,0.05);'>
            <div class='accent-line' style='background:linear-gradient(90deg,#dc2626,#f87171);'></div>
            <div class='metric-label'>Cancellation Rate</div>
            <div class='metric-value' style='color:#f87171;'>{cancel_rate}%</div>
            <div class='metric-unit'>{cancelled} orders cancelled</div>
        </div>
    </div>
    """, unsafe_allow_html=True)


def show_station_breakdown(results):
    """4-card row — per-station order count and avg delivery time."""
    from simulation import ORDER_TYPES, ORDER_TYPE_NAMES

    cards_html = ""
    for t in ORDER_TYPE_NAMES:
        count      = results.type_counts[t]
        times      = results.type_times[t]
        avg        = round(np.mean(times), 1) if times else 0
        color      = ORDER_TYPES[t]["color"]
        emoji      = ORDER_TYPES[t]["emoji"]
        border_col = _hex_to_rgba(color, 0.18)
        fill_col   = _hex_to_rgba(color, 0.07)

        cards_html += (
            "<div class=\"metric-card\" "
            f"style=\"border-color:{border_col}; background:{fill_col};\">"
            f"<div class=\"accent-line\" style=\"background:{color};\"></div>"
            f"<div class=\"metric-label\">{emoji} {t}</div>"
            f"<div class=\"metric-value\" style=\"color:{color}; font-size:1.5rem;\">{count}</div>"
            f"<div class=\"metric-unit\">orders &middot; avg {avg} min</div>"
            "</div>"
        )

    st.markdown(
        f"<div class='metric-grid'>{cards_html}</div>",
        unsafe_allow_html=True,
    )


def show_section(title, icon=""):
    st.markdown(
        f"<div class='section-header'>{icon} {title}</div>",
        unsafe_allow_html=True,
    )
