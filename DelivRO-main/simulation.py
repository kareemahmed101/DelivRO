import simpy
import random
import numpy as np

# ── Station definitions ───────────────────────────────────────────────────────
ORDER_TYPES = {
    "Grills": {"prep_multiplier": 1.6,  "emoji": "🔥", "color": "#f97316"},
    "Drinks": {"prep_multiplier": 0.35, "emoji": "🥤", "color": "#2dd4bf"},
    "Pizza":  {"prep_multiplier": 1.2,  "emoji": "🍕", "color": "#fb7185"},
    "Pasta":  {"prep_multiplier": 0.85, "emoji": "🍝", "color": "#a78bfa"},
}
ORDER_TYPE_NAMES = list(ORDER_TYPES.keys())


# ── Time-of-day demand profile ────────────────────────────────────────────────
def _demand_multiplier(t):
    """
    Returns a float >= 0.2 that scales the base arrival_rate at simulation
    time t.  Models a realistic two-peak (lunch ~120 min / dinner ~330 min)
    daily demand curve within an 8-hour (480-min) operating window.
    """
    minute_of_day = t % 480
    lunch  = np.exp(-0.5 * ((minute_of_day - 120) / 45) ** 2)
    dinner = np.exp(-0.5 * ((minute_of_day - 330) / 60) ** 2)
    return 0.2 + 1.2 * lunch + 1.8 * dinner   # baseline 0.2 + peaks


# ── Time-of-day order-type probabilities ─────────────────────────────────────
def _type_weights(t):
    """
    Probability weights for order types shift across the day:
      - Morning: more Drinks
      - Lunch: balanced, Drinks peak
      - Afternoon: even spread
      - Dinner: Grills and Pizza dominate
    Order: [Grills, Drinks, Pizza, Pasta]
    """
    minute_of_day = t % 480
    if minute_of_day < 90:
        return [0.25, 0.40, 0.15, 0.20]
    elif minute_of_day < 180:
        return [0.30, 0.35, 0.20, 0.15]
    elif minute_of_day < 270:
        return [0.25, 0.25, 0.25, 0.25]
    else:
        return [0.40, 0.15, 0.30, 0.15]


# ── Traffic multiplier on travel time ─────────────────────────────────────────
def _traffic_multiplier(t):
    """
    Rush-hour traffic can add up to ~70 % extra travel time.
    Two peaks mirroring the demand curve.
    """
    minute_of_day = t % 480
    lunch_traffic  = 0.5 * np.exp(-0.5 * ((minute_of_day - 135) / 30) ** 2)
    dinner_traffic = 0.7 * np.exp(-0.5 * ((minute_of_day - 345) / 40) ** 2)
    return 1.0 + lunch_traffic + dinner_traffic


class SimulationResults:
    def __init__(self):
        self.delivery_times    = []
        self.wait_for_prep     = []
        self.wait_for_driver   = []
        self.delayed_orders    = 0
        self.cancelled_orders  = 0
        self.total_orders      = 0
        self.completed_orders  = 0
        self.incomplete_orders = 0
        self.order_log         = []
        # (time, {station: queue_len, ...}, driver_queue_len)
        self.queue_log         = []
        self.driver_util_log   = []
        # NEW: effective arrival rate over time, for charting
        self.demand_log        = []
        # NEW: list of {order_id, reason, wait_time, time} dicts
        self.cancellation_log  = []
        # per-type tracking
        self.type_counts = {t: 0 for t in ORDER_TYPE_NAMES}
        self.type_times  = {t: [] for t in ORDER_TYPE_NAMES}


def run_simulation(
    sim_time,
    num_restaurants,
    num_drivers,
    arrival_rate,
    prep_time_mean,
    prep_time_std,
    travel_time_mean,
    travel_time_std,
    delay_threshold,
    # ── Realism knobs (all default-safe for existing call-sites) ─────────────
    enable_rush_hours         = True,   # time-varying demand curve
    enable_traffic            = True,   # traffic slows drivers at rush hour
    enable_order_cancellation = True,   # customers bail if kitchen wait is too long
    cancellation_wait_limit   = 20.0,   # minutes before a customer cancels
    enable_driver_return      = True,   # drivers ride back to base after delivery
    driver_return_time_mean   = 8.0,    # avg return-trip minutes
    driver_return_time_std    = 3.0,
    enable_kitchen_slowdown   = True,   # stations slow under heavy queue load
    seed                      = 42,
):
    random.seed(seed)
    np.random.seed(seed)

    results = SimulationResults()
    env     = simpy.Environment()

    # ── Resources ─────────────────────────────────────────────────────────────
    # One SimPy Resource per station; capacity = num_restaurants so each
    # restaurant contributes one parallel slot per station type.
    stations = {
        t: simpy.Resource(env, capacity=num_restaurants)
        for t in ORDER_TYPE_NAMES
    }
    drivers = simpy.Resource(env, capacity=num_drivers)

    active_orders = {}
    cancelled_ids = set()

    # ── Logging helpers ────────────────────────────────────────────────────────
    def log_queue():
        station_queues = {t: len(stations[t].queue) for t in ORDER_TYPE_NAMES}
        results.queue_log.append(
            (env.now, station_queues, len(drivers.queue))
        )

    def log_driver_util():
        results.driver_util_log.append(
            (env.now, (drivers.count / num_drivers) * 100)
        )

    # ── Kitchen slowdown helper ────────────────────────────────────────────────
    def _kitchen_slowdown(station_name):
        """
        Extra prep-time multiplier (>=1.0) when a station queue is long.
        Models real-world pressure: cooks juggling many tickets, heat build-up,
        equipment running hot.  Each order waiting adds 4 %, capped at +40 %.
        """
        if not enable_kitchen_slowdown:
            return 1.0
        queue_len = len(stations[station_name].queue)
        return min(1.0 + 0.04 * queue_len, 1.40)

    # ── Order lifecycle ────────────────────────────────────────────────────────
    def order_process(order_id):
        # ── Pick order type based on time-of-day probabilities ────────────
        weights    = _type_weights(env.now)
        order_type = random.choices(ORDER_TYPE_NAMES, weights=weights, k=1)[0]
        multiplier = ORDER_TYPES[order_type]["prep_multiplier"]
        station    = stations[order_type]

        arrival = env.now
        active_orders[order_id] = {
            "arrival": arrival,
            "stage":   "waiting_prep",
            "type":    order_type,
        }

        wait_prep   = 0
        prep        = 0
        wait_driver = 0
        travel      = 0

        # ── Stage 1: Wait for kitchen station ─────────────────────────────
        req = station.request()
        log_queue()

        if enable_order_cancellation:
            # Race: station grant vs. patience timeout
            result = yield req | env.timeout(cancellation_wait_limit)
            if req not in result:
                # Customer cancelled — patience ran out
                req.cancel()
                cancelled_ids.add(order_id)
                results.cancelled_orders += 1
                wait_so_far = round(env.now - arrival, 2)
                results.cancellation_log.append({
                    "order_id":  order_id,
                    "reason":    "prep_wait_too_long",
                    "wait_time": wait_so_far,
                    "time":      round(env.now, 2),
                })
                active_orders.pop(order_id, None)
                results.order_log.append({
                    "Order #":     order_id,
                    "Type":        f"{ORDER_TYPES[order_type]['emoji']} {order_type}",
                    "Arrival":     round(arrival, 2),
                    "Prep Wait":   wait_so_far,
                    "Prep Time":   "—",
                    "Driver Wait": "—",
                    "Travel Time": "—",
                    "Total Time":  "—",
                    "Delayed":     "—",
                    "Status":      "Cancelled (long wait)",
                })
                return
        else:
            yield req

        log_queue()
        active_orders[order_id]["stage"] = "preparing"
        wait_prep = env.now - arrival
        results.wait_for_prep.append(wait_prep)

        # Prep time: base × station multiplier × load-based slowdown
        slowdown = _kitchen_slowdown(order_type)
        prep = max(
            0.5,
            random.gauss(prep_time_mean * multiplier * slowdown, prep_time_std)
        )
        yield env.timeout(prep)
        station.release(req)

        prep_done = env.now
        active_orders[order_id]["stage"] = "waiting_driver"

        # ── Stage 2: Wait for an available driver ─────────────────────────
        with drivers.request() as dreq:
            log_queue()
            log_driver_util()
            yield dreq
            log_driver_util()

            active_orders[order_id]["stage"] = "delivering"
            wait_driver = env.now - prep_done
            results.wait_for_driver.append(wait_driver)

            # Travel time scales with real-world traffic at current sim time
            traffic_factor = _traffic_multiplier(env.now) if enable_traffic else 1.0
            travel = max(
                1.0,
                random.gauss(travel_time_mean * traffic_factor, travel_time_std)
            )
            yield env.timeout(travel)

            # Driver return trip — they must ride back before next pickup
            if enable_driver_return:
                active_orders.get(order_id, {})   # still alive?
                return_time = max(
                    1.0,
                    random.gauss(driver_return_time_mean, driver_return_time_std)
                )
                yield env.timeout(return_time)
            # dreq auto-released here

        total = env.now - arrival

        results.delivery_times.append(total)
        results.completed_orders += 1
        results.type_counts[order_type] += 1
        results.type_times[order_type].append(total)

        if total > delay_threshold:
            results.delayed_orders += 1

        results.order_log.append({
            "Order #":     order_id,
            "Type":        f"{ORDER_TYPES[order_type]['emoji']} {order_type}",
            "Arrival":     round(arrival,      2),
            "Prep Wait":   round(wait_prep,    2),
            "Prep Time":   round(prep,         2),
            "Driver Wait": round(wait_driver,  2),
            "Travel Time": round(travel,       2),
            "Total Time":  round(total,        2),
            "Delayed":     "Yes" if total > delay_threshold else "No",
            "Status":      "Completed",
        })

        active_orders.pop(order_id, None)

    # ── Order generator (time-varying Poisson arrivals) ────────────────────────
    def generator():
        order_id = 1
        while True:
            effective_rate = (
                arrival_rate * _demand_multiplier(env.now)
                if enable_rush_hours
                else arrival_rate
            )
            effective_rate = max(effective_rate, 0.01)
            results.demand_log.append((env.now, effective_rate))

            inter = random.expovariate(effective_rate)
            yield env.timeout(inter)
            results.total_orders += 1
            env.process(order_process(order_id))
            order_id += 1

    env.process(generator())
    env.run(until=sim_time)

    # ── Tag orders still in-flight at sim end ──────────────────────────────────
    results.incomplete_orders = len(active_orders)
    for order_id, info in active_orders.items():
        if order_id in cancelled_ids:
            continue
        order_type = info.get("type", "Unknown")
        emoji      = ORDER_TYPES.get(order_type, {}).get("emoji", "")
        results.order_log.append({
            "Order #":     order_id,
            "Type":        f"{emoji} {order_type}",
            "Arrival":     round(info["arrival"], 2),
            "Prep Wait":   "—",
            "Prep Time":   "—",
            "Driver Wait": "—",
            "Travel Time": "—",
            "Total Time":  "—",
            "Delayed":     "—",
            "Status":      f"Incomplete ({info['stage']})",
        })

    results.order_log.sort(key=lambda x: x["Order #"])
    return results
