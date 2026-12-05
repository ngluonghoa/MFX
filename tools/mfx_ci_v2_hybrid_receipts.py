"""Exact child-to-parent hybrid receipt aggregation; no acceptance authority."""
from __future__ import annotations

import math

from tools import mfx_ci_v2_hybrid_plan as planner


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def seconds(value):
    require(type(value) in (int, float) and math.isfinite(value) and 0 <= value <= 3600,
            "HYBRID_RECEIPT_TIMING")
    return value


def aggregate(plan, part, identity, receipts):
    """Parent independently verifies the complete exact child partition and evidence."""
    row = plan["workers"][part]
    bins = row["bins"]
    require(set(receipts) == set(bins), "HYBRID_RECEIPT_SET")
    outcomes, timings, elapsed = {}, {}, []
    for worker, selected in bins.items():
        r = receipts[worker]
        require(r["identity"] == identity and r["outer_part"] == part and r["worker"] == worker and
                r["plan_sha256"] == plan["plan_sha256"] and r["selected"] == selected and
                set(r["outcomes"]) == set(r["test_seconds"]) == set(selected) and
                not outcomes.keys() & set(selected), "HYBRID_RECEIPT_DRIFT")
        for outcome in r["outcomes"].values():
            require(type(outcome) is list and len(outcome) == 2 and
                    outcome[0] in ("PASS", "SKIP", "EXPECTED_FAILURE") and
                    type(outcome[1]) is str and (outcome[0] != "PASS" or outcome[1] == ""),
                    "HYBRID_RECEIPT_OUTCOME")
        e = seconds(r["elapsed_seconds"])
        require(sum(seconds(v) for v in r["test_seconds"].values()) <= e + 0.01,
                "HYBRID_RECEIPT_TIMING_DRIFT")
        elapsed.append(e)
        outcomes.update(r["outcomes"])
        timings.update(r["test_seconds"])
    require(set(outcomes) == set(plan["outer"][part]), "HYBRID_RECEIPT_INCOMPLETE")
    return {"outcomes": outcomes, "test_seconds": timings, "elapsed_seconds": sum(elapsed),
            "worker_elapsed_seconds": elapsed, "worker_receipt_sha256": planner.digest(receipts)}


def check_parent(parent, plan, part, identity, receipts):
    expected = aggregate(plan, part, identity, receipts)
    require(parent["identity"] == identity and parent["part"] == part and parent["mode"] == "hybrid" and
            parent["hybrid_plan_sha256"] == plan["plan_sha256"] and
            all(parent[k] == v for k, v in expected.items()), "HYBRID_PARENT_RECEIPT_DRIFT")
    wall = seconds(parent["wall_seconds"])
    require(wall + 0.01 >= max(expected["worker_elapsed_seconds"]), "HYBRID_PARENT_WALL_DRIFT")
    return expected
