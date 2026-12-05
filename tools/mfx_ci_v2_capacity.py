"""Measured, advisory four/six-shard capacity model; never dispatch or accept."""
from __future__ import annotations

import math
import re

VERSIONS = ("3.11", "3.12")
MODES = {"baseline": 4, "selective": 6}


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def measured_pair(reports):
    """Validate the shape of a previously independently verified paired report."""
    require(set(reports) == set(VERSIONS), "CAPACITY_VERSIONS")
    shared = None
    costs = {m: [] for m in MODES}
    for version in VERSIONS:
        report = reports[version]
        identity = report["identity"]
        require(identity["python"] == version and
                all(re.fullmatch(r"[0-9a-f]{40}", identity[k]) for k in ("sha", "tree")) and
                all(re.fullmatch(r"[1-9][0-9]*", identity[k]) for k in ("run", "attempt")),
                "CAPACITY_IDENTITY")
        digests = tuple(report[k] for k in ("discovery_sha256", "outcomes_sha256", "coverage_sha256"))
        require(all(re.fullmatch(r"[0-9a-f]{64}", x) for x in digests) and
                type(report["test_count"]) is int and report["test_count"] > 0 and
                report["exact_outcomes_equal"] is True and report["exact_coverage_equal"] is True and
                report["acceptance_authority"] is False, "CAPACITY_EVIDENCE")
        key = tuple(identity[k] for k in ("sha", "tree", "run", "attempt")) + digests + (report["test_count"],)
        require(shared is None or shared == key, "CAPACITY_PAIR_DRIFT")
        shared = key
        require(set(report["shard_seconds"]) == set(MODES), "CAPACITY_MODES")
        for mode, count in MODES.items():
            values = report["shard_seconds"][mode]
            require(type(values) is list and len(values) == count and
                    all(type(v) in (int, float) and math.isfinite(v) and 0 < v <= 3600 for v in values),
                    "CAPACITY_TIMING")
            costs[mode].extend(math.ceil(v * 1000) for v in values)
    return costs


def bounds(costs, slots):
    """Work-conserving identical-slot bounds, not GitHub queue-time forecasts."""
    require(type(slots) is int and slots > 0 and bool(costs) and
            all(type(x) is int and x > 0 for x in costs), "CAPACITY_SLOTS_OR_COSTS")
    total, longest = sum(costs), max(costs)
    lower = max(longest, (total + slots - 1) // slots)
    if slots >= len(costs):
        return {"lower_ms": longest, "upper_ms": longest, "runner_work_ms": total}
    upper = (total + (slots - 1) * longest + slots - 1) // slots
    return {"lower_ms": lower, "upper_ms": min(total, upper), "runner_work_ms": total}


def advise(reports, capacity, occupied, overhead_ms=15000, min_gain_bps=500):
    """Conservative six-shard advice only when even its upper bound beats four's lower bound.

    Unknown capacity retains the existing four-shard schedule. Explicit capacities
    are assumptions, not runner entitlement or a permission to alter official CI.
    """
    require(type(overhead_ms) is int and 0 <= overhead_ms <= 600000 and
            type(min_gain_bps) is int and 0 < min_gain_bps <= 10000, "CAPACITY_POLICY")
    costs = measured_pair(reports)
    result = {"capacity_assumption": capacity, "occupied_assumption": occupied,
              "acceptance_authority": False, "dispatch_authority": False,
              "overhead_ms": overhead_ms, "min_gain_bps": min_gain_bps}
    if capacity is None and occupied is None:
        return dict(result, decision="KEEP_FOUR_UNKNOWN_CAPACITY", selected_count=4)
    require(type(capacity) is int and 1 <= capacity <= 64 and
            type(occupied) is int and 0 <= occupied <= capacity, "CAPACITY_ASSUMPTIONS")
    slots = capacity - occupied
    if not slots:
        return dict(result, decision="DEFER_EXPERIMENT_NO_CAPACITY", selected_count=None)
    estimates = {m: bounds([v + overhead_ms for v in values], slots) for m, values in costs.items()}
    base, candidate = estimates["baseline"]["lower_ms"], estimates["selective"]["upper_ms"]
    gain = (base - candidate) * 10000 // base
    selected = 6 if gain >= min_gain_bps else 4
    return dict(result, available_slots=slots, estimates=estimates, conservative_gain_bps=gain,
                selected_count=selected, decision="MODELED_SIX_CANDIDATE_ONLY" if selected == 6
                else "KEEP_FOUR_INSUFFICIENT_EVIDENCE")
