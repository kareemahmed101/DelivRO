"""
simulation_dispatch.py
──────────────────────
Smart Driver Dispatch simulation.

Dispatch logic:
  1. Order ready for pickup → scan all drivers.
     a. Any driver IDLE at restaurant? → pick the one who has waited longest
        (FIFO among idle drivers, so no driver starves).
     b. All drivers BUSY? → pick the driver with the smallest remaining_eta
        (time until they finish delivery + return trip).
        That driver gets "pre-booked"; when they finish their current trip
        they skip the idle pool and go straight to this order.

Each driver is modelled explicitly so we can inspect its state at any moment.
"""

import simpy
import random
import numpy as np

from simulation import (
    ORDER_TYPES,
    ORDER_TYPE_NAMES,
    _demand_multiplier,
    _type_weights,
    _traffic_multiplier,
    SimulationResults,          # reuse the same result container
)

# ── Driver states ─────────────────────────────────────────────────────────────
IDLE      = "idle"       # at restaurant, waiting for an order
DELIVERING= "delivering" # driving to customer
RETURNING = "returning"  # riding back to restaurant


class DriverAgent:
    """Tracks mutable state for one driver."""
    def __init__(self, driver_id):
        self.driver_id    = driver_id
        self.state        = IDLE
        self.idle_since   = 0.0       # sim-time when became idle
        self.eta          = 0.0       # sim-time when this driver will be free again
        self.prebooked_ev = None      # simpy.Event set when a pre-booked order arrives


class DriverFleet:
    """
    Central registry + dispatcher for all drivers.
    Orders call `request_driver(env)` and yield on the returned event;
    the dispatcher resolves the event with the chosen DriverAgent.
    """

    def __init__(self, env, num_drivers):
        self.env     = env
        self.agents  = [DriverAgent(i) for i in range(num_drivers)]
        # Pending orders waiting for a driver: list of (arrival_time, simpy.Event)
        self._pending: list = []

    # ── Public API ────────────────────────────────────────────────────────────

    def request_driver(self):
        """
        Called by an order when it is ready for pickup.
        Returns a SimPy Event that will be triggered with a DriverAgent when
        a driver is assigned.
        """
        ev = self.env.event()
        idle = self._idle_drivers()

        if idle:
            # Rule 1: assign the longest-waiting idle driver immediately
            driver = max(idle, key=lambda d: d.idle_since)
            driver.state      = DELIVERING
            driver.idle_since = 0.0
            ev.succeed(driver)
        else:
            # Rule 2: no idle driver — queue the order and note it for dispatch
            self._pending.append((self.env.now, ev))

        return ev

    def release_driver(self, driver, return_time):
        """
        Called after a driver finishes delivery + return trip.
        If there are pending orders, immediately assign the driver to the
        oldest one; otherwise mark the driver idle.
        """
        if self._pending:
            # Serve the oldest waiting order (FIFO)
            _arrival, order_ev = self._pending.pop(0)
            driver.state      = DELIVERING
            driver.idle_since = 0.0
            driver.eta        = self.env.now   # will be updated by the order process
            order_ev.succeed(driver)
        else:
            driver.state      = IDLE
            driver.idle_since = self.env.now
            driver.eta        = 0.0

    def nearest_driver_eta(self):
        """
        Returns the minimum ETA among all busy drivers.
        Used by the UI/analytics to show 'how long until next driver free'.
        """
        busy = [d for d in self.agents if d.state != IDLE]
        if not busy:
            return 0.0
        return min(d.eta for d in busy)

    def snapshot(self):
        """Current counts for logging."""
        idle_count = sum(1 for d in self.agents if d.state == IDLE)
        busy_count = len(self.agents) - idle_count
        return idle_count, busy_count

    # ── Private helpers ───────────────────────────────────────────────────────

    def _idle_drivers(self):
        return [d for d in self.agents if d.state == IDLE]


# ── Extended results ──────────────────────────────────────────────────────────

class DispatchResults(SimulationResults):
    """Extends SimulationResults with dispatch-specific metrics."""
    def __init__(self):
        super().__init__()
        # How many orders got an idle driver immediately vs had to wait
        self.immediate_dispatch = 0
        self.queued_dispatch    = 0
        # Per-driver delivery counts
        self.driver_delivery_counts: dict = {}
        # Log: (sim_time, idle_drivers, busy_drivers)
        self.fleet_state_log: list = []
        # Wait-for-driver times split by dispatch type
        self.wait_immediate = []
        self.wait_queued    = []


# ── Main simulation ───────────────────────────────────────────────────────────

def run_simulation_dispatch(
    sim_time,
    num_restaurants,
    num_drivers,
    arrival_rate,
    prep_time_mean,
    prep_time_std,
    travel_time_mean,
    travel_time_std,
    delay_threshold,
    enable_rush_hours         = True,
    enable_traffic            = True,
    enable_order_cancellation = True,
    cancellation_wait_limit   = 20.0,
    enable_driver_return      = True,
    driver_return_time_mean   = 8.0,
    driver_return_time_std    = 3.0,
    enable_kitchen_slowdown   = True,
    seed                      = 42,
):
    random.seed(seed)
    np.random.seed(seed)

    results = DispatchResults()
    env     = simpy.Environment()

    # ── Resources ─────────────────────────────────────────────────────────────
    stations = {
        t: simpy.Resource(env, capacity=num_restaurants)
        for t in ORDER_TYPE_NAMES
    }
    fleet = DriverFleet(env, num_drivers)

    # Init driver delivery counts
    for d in fleet.agents:
        results.driver_delivery_counts[d.driver_id] = 0

    active_orders = {}
    cancelled_ids = set()

    # ── Logging helpers ────────────────────────────────────────────────────────
    def log_queue():
        station_queues = {t: len(stations[t].queue) for t in ORDER_TYPE_NAMES}
        idle, busy = fleet.snapshot()
        # driver "queue" = orders waiting for a driver
        results.queue_log.append(
            (env.now, station_queues, len(fleet._pending))
        )
        results.fleet_state_log.append((env.now, idle, busy))

    def log_driver_util():
        _, busy = fleet.snapshot()
        results.driver_util_log.append(
            (env.now, (busy / num_drivers) * 100)
        )

    def _kitchen_slowdown(station_name):
        if not enable_kitchen_slowdown:
            return 1.0
        queue_len = len(stations[station_name].queue)
        return min(1.0 + 0.04 * queue_len, 1.40)

    # ── Order lifecycle ────────────────────────────────────────────────────────
    def order_process(order_id):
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

        wait_prep   = 0.0
        prep        = 0.0
        wait_driver = 0.0
        travel      = 0.0
        dispatched_immediately = False

        # ── Stage 1: kitchen station ───────────────────────────────────────
        req = station.request()
        log_queue()

        if enable_order_cancellation:
            result = yield req | env.timeout(cancellation_wait_limit)
            if req not in result:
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
                    "Order #":        order_id,
                    "Type":           f"{ORDER_TYPES[order_type]['emoji']} {order_type}",
                    "Arrival":        round(arrival, 2),
                    "Prep Wait":      wait_so_far,
                    "Prep Time":      "—",
                    "Driver Wait":    "—",
                    "Travel Time":    "—",
                    "Total Time":     "—",
                    "Delayed":        "—",
                    "Dispatch":       "—",
                    "Status":         "Cancelled (long wait)",
                })
                return
        else:
            yield req

        log_queue()
        active_orders[order_id]["stage"] = "preparing"
        wait_prep = env.now - arrival
        results.wait_for_prep.append(wait_prep)

        slowdown = _kitchen_slowdown(order_type)
        prep = max(
            0.5,
            random.gauss(prep_time_mean * multiplier * slowdown, prep_time_std)
        )
        yield env.timeout(prep)
        station.release(req)

        prep_done = env.now
        active_orders[order_id]["stage"] = "waiting_driver"

        # ── Stage 2: Smart dispatch ────────────────────────────────────────
        # Check BEFORE requesting whether a driver is idle — for logging
        idle_before = len(fleet._idle_drivers())

        log_queue()
        log_driver_util()

        dispatch_ev = fleet.request_driver()
        driver: DriverAgent = yield dispatch_ev

        log_driver_util()
        active_orders[order_id]["stage"] = "delivering"

        dispatched_immediately = (idle_before > 0)
        wait_driver = env.now - prep_done
        results.wait_for_driver.append(wait_driver)

        if dispatched_immediately:
            results.immediate_dispatch += 1
            results.wait_immediate.append(wait_driver)
        else:
            results.queued_dispatch += 1
            results.wait_queued.append(wait_driver)

        # Travel time (with traffic)
        traffic_factor = _traffic_multiplier(env.now) if enable_traffic else 1.0
        travel = max(
            1.0,
            random.gauss(travel_time_mean * traffic_factor, travel_time_std)
        )

        # Mark driver ETA so the fleet can report nearest ETA
        driver.state = DELIVERING
        driver.eta   = env.now + travel
        yield env.timeout(travel)

        # Return trip
        return_time = 0.0
        if enable_driver_return:
            driver.state = RETURNING
            return_time  = max(
                1.0,
                random.gauss(driver_return_time_mean, driver_return_time_std)
            )
            driver.eta = env.now + return_time
            yield env.timeout(return_time)

        # Update delivery count for this driver
        results.driver_delivery_counts[driver.driver_id] = (
            results.driver_delivery_counts.get(driver.driver_id, 0) + 1
        )

        # Release driver back to fleet (triggers dispatch of next waiting order)
        fleet.release_driver(driver, return_time)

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
            "Dispatch":    "Immediate" if dispatched_immediately else "Queued",
            "Status":      "Completed",
        })

        active_orders.pop(order_id, None)

    # ── Generator ─────────────────────────────────────────────────────────────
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

    # ── Tag incomplete orders ──────────────────────────────────────────────────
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
            "Dispatch":    "—",
            "Status":      f"Incomplete ({info['stage']})",
        })

    results.order_log.sort(key=lambda x: x["Order #"])
    return results
