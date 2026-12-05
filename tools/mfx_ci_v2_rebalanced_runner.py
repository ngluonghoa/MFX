"""Isolated measured rebalance full-suite runner, four outer jobs and five inner lanes."""
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import subprocess
import sys
import time
import unittest

from tools import mfx_ci_shard_benchmark as bench
from tools import mfx_ci_v2_selective as selective
from tools import mfx_ci_v2_rebalance as replay
from tools import mfx_ci_v2_rebalance_preflight as fresh
from tools import mfx_ci_v2_hybrid_plan as cpu
from tools import mfx_ci_v2_hybrid_receipts as evidence
from tools import mfx_ci_v2_hybrid_runner as common


def worker_plan(inventory, groups, advisory):
    result = advisory["rebalance"]
    replay.require(result["plan_sha256"] == replay.digest({k: v for k, v in result.items()
                                                          if k != "plan_sha256"}),
                   "REBALANCED_PLAN_HASH")
    outer, lanes, weights = result["outer"], result["lanes"], result["loads_ms"]
    replay.require(set(outer) == set(cpu.PARTS) and set(lanes) ==
                   {"0:0", "0:1", "1:0", "2:0", "3:0"} and set(weights) == set(lanes),
                   "REBALANCED_LANES")
    workers = {}
    for p in cpu.PARTS:
        keys = [key for key in lanes if key.startswith(p + ":")]
        bins = {k.split(":")[1]: lanes[k] for k in keys}
        workers[p] = {"bins": bins, "estimated_ms": [weights[k] for k in keys]}
        replay.require(sorted(k for ids in bins.values() for k in ids) == sorted(outer[p]),
                       "REBALANCED_OUTER_PARTITION")
    replay.require(sorted(k for ids in outer.values() for k in ids) == sorted(inventory),
                   "REBALANCED_COMPLETE_PARTITION")
    body = {"inventory": inventory, "groups": groups, "outer": outer, "workers": workers,
            "hot_part": "0", "module_blob": replay.MODULE_BLOB,
            "advisory_sha256": advisory["preflight_sha256"]}
    return {**body, "plan_sha256": replay.digest(body), "acceptance_authority": False,
            "dispatch_authority": False}


def inputs(history):
    inventory, groups = bench.discover()
    identity = bench.identity()
    selective.check_split_eligibility(inventory, groups)
    baseline, baseline_loads = selective.plan_for("baseline", inventory, groups, identity, history)
    historical = replay.read_history(history, identity["python"])
    advisory = fresh.make_plan(list(inventory), groups, historical, baseline, replay.MODULE_BLOB, True)
    plan = worker_plan(list(inventory), groups, advisory)
    loads = [max(plan["workers"][p]["estimated_ms"]) for p in cpu.PARTS]
    return inventory, groups, identity, baseline, baseline_loads, plan, loads


def child(part, worker, history, folder):
    inventory, _, identity, _, _, plan, _ = inputs(history)
    selected = plan["workers"][part]["bins"][worker]
    expected = [(k, inventory[k]) for k in selected]
    started = time.perf_counter()
    result = unittest.TextTestRunner(
        verbosity=2, resultclass=lambda *args: bench.RecordedResult(*args, expected=expected)
    ).run(unittest.TestSuite(t for _, t in expected))
    wall = time.perf_counter() - started
    bench.require(result.wasSuccessful() and result.testsRun == len(selected) and
                  set(result.outcomes) == set(result.started) == set(selected) and
                  bench.identity() == identity, "REBALANCED_CHILD_REGRESSION")
    common.write_json(folder / "receipt.json", {"identity": identity, "outer_part": part,
                      "worker": worker, "plan_sha256": plan["plan_sha256"], "selected": selected,
                      "outcomes": result.outcomes, "test_seconds": result.elapsed, "elapsed_seconds": wall})


def invoke(part, worker, history, folder):
    folder.mkdir()
    data = folder / ".coverage"
    cmd = [sys.executable, "-m", "coverage", "run", "--rcfile=" + common.RC, "-m",
           "tools.mfx_ci_v2_rebalanced_runner", "child", part, worker, str(history), str(folder)]
    with (folder / "worker.log").open("w") as log:
        result = subprocess.run(cmd, env={**os.environ, "COVERAGE_FILE": str(data)},
                                stdout=log, stderr=subprocess.STDOUT, timeout=3300, check=False)
    if result.returncode:
        print((folder / "worker.log").read_text()[-12000:], flush=True)
        raise ValueError("REBALANCED_CHILD_FAILED:" + worker)
    receipt = common.read_json(folder / "receipt.json")
    receipt["coverage_sha256"] = common.hash_file(data)
    common.write_json(folder / "receipt.json", receipt)
    return receipt


def run(part, history):
    inventory, groups, identity, _, _, plan, loads = inputs(history)
    bins = plan["workers"][part]["bins"]
    quota = Path("/sys/fs/cgroup/cpu.max")
    budget = cpu.cpu_budget(len(os.sched_getaffinity(0)), quota.read_text().strip() if quota.is_file() else None)
    if len(bins) > 1:
        bench.require(budget["affinity"] >= 2 and (budget["effective_whole_cpus"] is None or
                      budget["effective_whole_cpus"] >= 2), "REBALANCED_CPU_INSUFFICIENT")
    root = bench.OUT.resolve()
    root.mkdir(exist_ok=True)
    workers = root / "worker-parts"
    workers.mkdir()
    started = time.perf_counter()
    with ThreadPoolExecutor(max_workers=len(bins)) as pool:
        pending = {w: pool.submit(invoke, part, w, history.resolve(), workers / w) for w in bins}
        receipts = {w: f.result() for w, f in pending.items()}
    wall = time.perf_counter() - started
    merged = evidence.aggregate(plan, part, identity, receipts)
    paths = [workers / w / ".coverage" for w in bins]
    for w, path in zip(bins, paths, strict=True):
        bench.require(common.hash_file(path) == receipts[w]["coverage_sha256"], "REBALANCED_CHILD_COVERAGE")
    common.combine(paths, root / ".coverage")
    bench.require(bench.identity() == identity, "REBALANCED_PARENT_IDENTITY")
    outer = plan["outer"]
    parent = {"identity": identity, "part": part, "mode": "hybrid", "inventory": list(inventory),
              "groups": groups, "bins": outer, "estimated_ms": loads,
              "plan_sha256": bench.digest(["hybrid", groups, outer, loads]), "selected": outer[part],
              "hybrid_plan_sha256": plan["plan_sha256"], "wall_seconds": wall, "cpu_budget": budget, **merged}
    evidence.check_parent(parent, plan, part, identity, receipts)
    common.write_json(root / "receipt.json", parent)
    bench.seal()


def compare(version, history, root):
    inventory, groups, identity, baseline, baseline_loads, plan, loads = inputs(history)
    bench.require(identity["python"] == version, "REBALANCED_PYTHON")
    outcomes, signatures, times, children = {}, {}, {}, []
    for mode in ("baseline", "hybrid"):
        receipts, paths = {}, []
        for part in cpu.PARTS:
            folder = root / f"mfx-v2-rebalanced-{mode}-{identity['attempt']}-{version}-{part}"
            parent = common.read_json(folder / "receipt.json")
            data = folder / ".coverage"
            bench.require(common.hash_file(data) == parent["coverage_sha256"], "REBALANCED_COVERAGE_HASH")
            if mode == "hybrid":
                child_rows = {}
                for worker in plan["workers"][part]["bins"]:
                    child_folder = folder / "worker-parts" / worker
                    child_rows[worker] = common.read_json(child_folder / "receipt.json")
                    child_data = child_folder / ".coverage"
                    bench.require(common.hash_file(child_data) == child_rows[worker]["coverage_sha256"],
                                  "REBALANCED_CHILD_COVERAGE_HASH")
                    children.append(child_data)
                evidence.check_parent(parent, plan, part, identity, child_rows)
                budget = cpu.cpu_budget(parent["cpu_budget"]["affinity"], parent["cpu_budget"]["quota"])
                bench.require(parent["cpu_budget"] == budget, "REBALANCED_CPU_EVIDENCE_DRIFT")
                if len(child_rows) > 1:
                    bench.require(budget["affinity"] >= 2 and (budget["effective_whole_cpus"] is None or
                                  budget["effective_whole_cpus"] >= 2), "REBALANCED_CPU_EVIDENCE")
            receipts[part] = parent
            paths.append(data)
        bins, costs = (baseline, baseline_loads) if mode == "baseline" else (plan["outer"], loads)
        outcomes[mode] = selective.validate_receipts(mode, inventory, groups, identity, bins, costs, receipts)
        times[mode] = [r["wall_seconds"] if mode == "hybrid" else r["elapsed_seconds"] for r in receipts.values()]
        signatures[mode] = common.signature(paths, mode)
    bench.require(outcomes["baseline"] == outcomes["hybrid"], "REBALANCED_OUTCOME_DRIFT")
    bench.require(signatures["baseline"] == signatures["hybrid"] == common.signature(children, "children"),
                  "REBALANCED_COVERAGE_DRIFT")
    print("MFX_V2_REBALANCED_PAIRED " + json.dumps({"identity": identity, "test_count": len(inventory),
          "discovery_sha256": bench.digest(list(inventory)), "outcomes_sha256": bench.digest(outcomes["baseline"]),
          "coverage_sha256": bench.digest(signatures["baseline"]), "hybrid_plan_sha256": plan["plan_sha256"],
          "wall_seconds": times, "exact_outcomes_equal": True, "exact_coverage_equal": True,
          "acceptance_authority": False}, sort_keys=True))


if __name__ == "__main__":
    action = sys.argv[1]
    if action == "run":
        run(sys.argv[2], Path(sys.argv[3]))
    elif action == "child":
        child(sys.argv[2], sys.argv[3], Path(sys.argv[4]), Path(sys.argv[5]))
    elif action == "compare":
        compare(sys.argv[2], Path(sys.argv[3]), Path(sys.argv[4]))
    elif action == "preflight":
        inventory, _, identity, baseline, _, plan, loads = inputs(Path(sys.argv[2]))
        print("MFX_V2_REBALANCED_RUNNER_PREFLIGHT " + json.dumps({"identity": identity, "test_count": len(inventory),
              "baseline_counts": {k: len(v) for k, v in baseline.items()},
              "candidate_counts": {k: len(v) for k, v in plan["outer"].items()},
              "worker_counts": {k: len(v["bins"]) for k, v in plan["workers"].items()},
              "plan_sha256": plan["plan_sha256"], "modeled_loads_ms": loads,
              "acceptance_authority": False}, sort_keys=True))
    else:
        raise ValueError("REBALANCED_ACTION")
