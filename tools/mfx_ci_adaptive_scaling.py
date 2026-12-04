"""Experimental runner-budget-aware scaling; no official CI authority."""
from __future__ import annotations
import argparse
from contextlib import contextmanager
import json
from pathlib import Path

from tools import mfx_ci_adaptive_consumer as consumer
from tools import mfx_ci_adaptive_rolling_benchmark as rolling
from tools import mfx_ci_shard_benchmark as bench

COUNTS = (4, 6, 8)


@contextmanager
def shard_count(count):
    bench.require(type(count) is int and count in COUNTS, "SCALE_COUNT")
    original = bench.PARTS
    bench.PARTS = tuple(str(i) for i in range(count))
    try:
        yield
    finally:
        bench.PARTS = original


def schedule(jobs, slots):
    """Deterministic longest-first estimate, never a runner allocation claim."""
    bench.require(type(slots) is int and slots > 0, "SCALE_SLOTS")
    bench.require(bool(jobs) and all(type(k) is str and type(v) is int and v > 0
                                   for k, v in jobs.items()), "SCALE_JOBS")
    lanes = [0] * min(slots, len(jobs))
    assignments = []
    for name, cost in sorted(jobs.items(), key=lambda item: (-item[1], item[0])):
        lane = min(range(len(lanes)), key=lambda i: (lanes[i], i))
        start = lanes[lane]
        lanes[lane] += cost
        assignments.append({"job": name, "lane": lane, "start_ms": start,
                            "end_ms": lanes[lane]})
    return {"makespan_ms": max(lanes), "runner_work_ms": sum(jobs.values()),
            "jobs": assignments}


def evaluate(groups, versions, capacity, occupied, overhead_ms=15000,
             min_gain_bps=500):
    """Evaluate four, six and eight shards per Python version.
    
    Capacity and competing occupancy are explicit inputs, not discovered
    facts. Preserve module fixtures and all discovered occurrences.
    No dispatch if capacity is exhausted. Select larger counts only when
    modeled benefit clears the configured threshold over four shards.
    """
    bench.require(type(capacity) is int and 1 <= capacity <= 64
                  and type(occupied) is int and 0 <= occupied <= capacity,
                  "SCALE_CAPACITY")
    bench.require(type(overhead_ms) is int and 0 <= overhead_ms <= 600000
                  and type(min_gain_bps) is int and 0 <= min_gain_bps <= 10000,
                  "SCALE_POLICY")
    bench.require(set(versions) == set(consumer.VERSIONS)
                  and all(consumer.valid_weights(w) and set(w) == set(groups)
                          for w in versions.values()), "SCALE_WEIGHTS")
    inventory = [x for keys in groups.values() for x in keys]
    bench.require(len(groups) >= 4 and all(groups.values())
                  and len(set(inventory)) == len(inventory), "SCALE_INVENTORY")
    slots = capacity - occupied
    result = {"capacity_assumption": capacity, "occupied_assumption": occupied,
              "available_slots": slots, "overhead_ms": overhead_ms,
              "min_gain_bps": min_gain_bps, "candidates": {},
              "acceptance_authority": False, "publication_authority": False}
    if slots == 0:
        return dict(result, decision="DEFER_NO_CAPACITY", selected_count=None)
    for count in COUNTS:
        if len(groups) < count:
            continue
        plans, jobs = {}, {}
        with shard_count(count):
            for version, weights in sorted(versions.items()):
                bins, loads = bench.plan(groups, weights)
                bench.require(all(bins.values()) and
                    sorted(m for b in bins.values() for m in b) == sorted(groups),
                    "SCALE_PARTITION")
                plans[version] = {"bins": bins, "loads_ms": loads,
                                  "plan_sha256": bench.digest([groups, bins])}
                jobs.update({f"{version}:{p}": loads[int(p)] + overhead_ms
                             for p in bench.PARTS})
        result["candidates"][str(count)] = {
            "plans": plans, **schedule(jobs, slots)}
    base = result["candidates"]["4"]["makespan_ms"]
    best = min(result["candidates"], key=lambda k: (
        result["candidates"][k]["makespan_ms"],
        result["candidates"][k]["runner_work_ms"], int(k)))
    gain = (base - result["candidates"][best]["makespan_ms"]) * 10000 // base
    chosen = int(best) if gain >= min_gain_bps else 4
    return dict(result, decision="MODELED_CANDIDATE_ONLY", selected_count=chosen)


def main():
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest="command", required=True)
    model = sub.add_parser("model")
    model.add_argument("output", type=Path)
    run = sub.add_parser("run")
    run.add_argument("count", type=int, choices=COUNTS)
    run.add_argument("mode", choices=rolling.MODES)
    run.add_argument("part")
    compare = sub.add_parser("compare")
    compare.add_argument("count", type=int, choices=COUNTS)
    compare.add_argument("version", choices=consumer.VERSIONS)
    compare.add_argument("root", type=Path)
    args = p.parse_args()
    if args.command == "run":
        with shard_count(args.count):
            bench.require(args.part in bench.PARTS, "SCALE_PART")
            rolling.run(args.mode, args.part)
    elif args.command == "compare":
        with shard_count(args.count):
            rolling.compare(args.version, args.root)
    else:
        inventory, groups, identity, fallback, digest = rolling.inputs()
        weights = {}
        for version in consumer.VERSIONS:
            plan = rolling.make_plan("rolling", inventory, groups,
                                    dict(identity, python=version), fallback, digest)
            weights[version] = plan["weights"]
        scenarios = [evaluate(groups, weights, cap, occupied)
                     for cap, occupied in ((4, 0), (6, 0), (8, 0), (12, 0), (16, 0), (8, 4), (4, 4))]
        output = {"identity": identity, "profile_sha256": rolling.PROFILE_DIGEST,
                  "discovery_sha256": bench.digest(inventory), "count": len(inventory),
                  "scenarios": scenarios, "acceptance_authority": False}
        args.output.write_text(json.dumps(output, sort_keys=True))
        print("MFX_SCALE_MODEL " + json.dumps({
            "identity": identity, "test_count": len(inventory),
            "discovery_sha256": output["discovery_sha256"],
            "model_sha256": bench.digest(output),
            "scenarios": [{"capacity": s["capacity_assumption"],
                           "occupied": s["occupied_assumption"],
                           "selected_count": s["selected_count"],
                           "decision": s["decision"],
                           "predicted_ms": {k: c["makespan_ms"]
                                            for k, c in s["candidates"].items()}}
                          for s in scenarios],
            "acceptance_authority": False}, sort_keys=True))


if __name__ == "__main__":
    main()
