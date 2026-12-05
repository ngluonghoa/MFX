"""Isolated full-suite hybrid benchmark runner; no publisher/acceptance authority."""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time
import unittest

from tools import mfx_ci_shard_benchmark as bench
from tools import mfx_ci_v2_selective as selective
from tools import mfx_ci_v2_hybrid_plan as planner
from tools import mfx_ci_v2_hybrid_receipts as evidence

RC = "tools/mfx_ci_shard_benchmark.coveragerc"


def inputs(history):
    inventory, groups = bench.discover()
    identity = bench.identity()
    selective.check_split_eligibility(inventory, groups)
    outer, loads = selective.plan_for("baseline", inventory, groups, identity, history)
    weights = selective.historical_weights(history, identity["python"])
    plan = planner.plan(list(inventory), groups, outer, weights, selective.MODULE_BLOB, True, 2)
    return inventory, groups, identity, outer, loads, plan


def read_json(path):
    return json.loads(path.read_text())


def write_json(path, value):
    path.write_text(json.dumps(value, sort_keys=True))


def hash_file(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def child(part, worker, history, folder):
    inventory, _, identity, _, _, plan = inputs(history)
    selected = plan["workers"][part]["bins"][worker]
    expected = [(k, inventory[k]) for k in selected]
    start = time.perf_counter()
    result = unittest.TextTestRunner(
        verbosity=2, resultclass=lambda *args: bench.RecordedResult(*args, expected=expected)
    ).run(unittest.TestSuite(t for _, t in expected))
    elapsed = time.perf_counter() - start
    bench.require(result.wasSuccessful() and result.testsRun == len(selected) and
                  set(result.outcomes) == set(result.started) == set(selected), "HYBRID_CHILD_REGRESSION")
    bench.require(bench.identity() == identity, "HYBRID_CHILD_IDENTITY")
    write_json(folder / "receipt.json", {"identity": identity, "outer_part": part, "worker": worker,
               "plan_sha256": plan["plan_sha256"], "selected": selected, "outcomes": result.outcomes,
               "test_seconds": result.elapsed, "elapsed_seconds": elapsed})


def invoke(part, worker, history, folder):
    folder.mkdir()
    data = folder / ".coverage"
    env = {**os.environ, "COVERAGE_FILE": str(data)}
    cmd = [sys.executable, "-m", "coverage", "run", "--rcfile=" + RC,
           "-m", "tools.mfx_ci_v2_hybrid_runner", "child", part, worker, str(history), str(folder)]
    with (folder / "worker.log").open("w") as log:
        status = subprocess.run(cmd, env=env, stdout=log, stderr=subprocess.STDOUT, timeout=3300, check=False)
    if status.returncode:
        print((folder / "worker.log").read_text()[-12000:], flush=True)
        raise ValueError("HYBRID_CHILD_FAILED:" + worker)
    receipt = read_json(folder / "receipt.json")
    receipt["coverage_sha256"] = hash_file(data)
    write_json(folder / "receipt.json", receipt)
    return receipt


def combine(paths, destination):
    env = {**os.environ, "COVERAGE_FILE": str(destination), "COVERAGE_RCFILE": RC}
    subprocess.run([sys.executable, "-m", "coverage", "combine", "--keep", *map(str, paths)],
                   env=env, check=True)


def signature(paths, name):
    data = Path(f".coverage-hybrid-{name}")
    combine(paths, data)
    output = Path(f"coverage-hybrid-{name}.json")
    subprocess.run([sys.executable, "-m", "coverage", "json", "--data-file", str(data), "-o", str(output)],
                   env={**os.environ, "COVERAGE_RCFILE": RC}, check=True)
    report = read_json(output)
    from tools.check_a03_coverage import evaluate_report, BASELINE
    evaluate_report(report, read_json(BASELINE))
    return bench.coverage_signature(report)


def run(part, history):
    inventory, groups, identity, outer, loads, plan = inputs(history)
    bins = plan["workers"][part]["bins"]
    quota_path = Path("/sys/fs/cgroup/cpu.max")
    budget = planner.cpu_budget(len(os.sched_getaffinity(0)), quota_path.read_text().strip()
                                if quota_path.is_file() else None)
    if len(bins) > 1:
        bench.require(budget["affinity"] >= 2 and (budget["effective_whole_cpus"] is None or
                      budget["effective_whole_cpus"] >= 2), "HYBRID_CPU_INSUFFICIENT")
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
    for w, p in zip(bins, paths, strict=True):
        bench.require(hash_file(p) == receipts[w]["coverage_sha256"], "HYBRID_CHILD_COVERAGE")
    combine(paths, root / ".coverage")
    bench.require(bench.identity() == identity, "HYBRID_PARENT_IDENTITY")
    parent = {"identity": identity, "part": part, "mode": "hybrid", "inventory": list(inventory),
              "groups": groups, "bins": outer, "estimated_ms": loads,
              "plan_sha256": bench.digest(["hybrid", groups, outer, loads]), "selected": outer[part],
              "hybrid_plan_sha256": plan["plan_sha256"], "wall_seconds": wall, "cpu_budget": budget, **merged}
    evidence.check_parent(parent, plan, part, identity, receipts)
    write_json(root / "receipt.json", parent)
    bench.seal()


def compare(version, history, root):
    inventory, groups, identity, outer, loads, plan = inputs(history)
    bench.require(identity["python"] == version, "HYBRID_PYTHON")
    outcomes, signatures, times = {}, {}, {}
    children = []
    for mode in ("baseline", "hybrid"):
        receipts, paths = {}, []
        for part in planner.PARTS:
            folder = root / f"mfx-v2-hybrid-{mode}-{identity['attempt']}-{version}-{part}"
            parent = read_json(folder / "receipt.json")
            data = folder / ".coverage"
            bench.require(hash_file(data) == parent["coverage_sha256"], "HYBRID_COVERAGE_HASH")
            if mode == "hybrid":
                child_rows = {}
                for worker in plan["workers"][part]["bins"]:
                    child_folder = folder / "worker-parts" / worker
                    child_rows[worker] = read_json(child_folder / "receipt.json")
                    child_data = child_folder / ".coverage"
                    bench.require(hash_file(child_data) == child_rows[worker]["coverage_sha256"],
                                  "HYBRID_CHILD_COVERAGE_HASH")
                    children.append(child_data)
                evidence.check_parent(parent, plan, part, identity, child_rows)
                budget = planner.cpu_budget(parent["cpu_budget"]["affinity"], parent["cpu_budget"]["quota"])
                bench.require(parent["cpu_budget"] == budget, "HYBRID_CPU_EVIDENCE_DRIFT")
                if len(child_rows) > 1:
                    bench.require(budget["affinity"] >= 2 and (budget["effective_whole_cpus"] is None or
                                  budget["effective_whole_cpus"] >= 2), "HYBRID_CPU_EVIDENCE")
            receipts[part] = parent
            paths.append(data)
        outcomes[mode] = selective.validate_receipts(mode, inventory, groups, identity, outer, loads, receipts)
        times[mode] = [r["wall_seconds"] if mode == "hybrid" else r["elapsed_seconds"] for r in receipts.values()]
        signatures[mode] = signature(paths, mode)
    bench.require(outcomes["baseline"] == outcomes["hybrid"], "HYBRID_FULL_OUTCOME_DRIFT")
    bench.require(signatures["baseline"] == signatures["hybrid"] == signature(children, "children"),
                  "HYBRID_FULL_COVERAGE_DRIFT")
    print("MFX_V2_HYBRID_PAIRED " + json.dumps({"identity": identity, "test_count": len(inventory),
          "discovery_sha256": bench.digest(list(inventory)), "outcomes_sha256": bench.digest(outcomes["baseline"]),
          "coverage_sha256": bench.digest(signatures["baseline"]), "hybrid_plan_sha256": plan["plan_sha256"],
          "hot_part": plan["hot_part"], "wall_seconds": times, "exact_outcomes_equal": True,
          "exact_coverage_equal": True, "acceptance_authority": False}, sort_keys=True))


def main():
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="action", required=True)
    p = sub.add_parser("run")
    p.add_argument("part", choices=planner.PARTS)
    p.add_argument("history", type=Path)
    p = sub.add_parser("child")
    p.add_argument("part", choices=planner.PARTS)
    p.add_argument("worker")
    p.add_argument("history", type=Path)
    p.add_argument("folder", type=Path)
    p = sub.add_parser("compare")
    p.add_argument("version", choices=("3.11", "3.12"))
    p.add_argument("history", type=Path)
    p.add_argument("root", type=Path)
    args = parser.parse_args()
    if args.action == "run":
        run(args.part, args.history)
    elif args.action == "child":
        child(args.part, args.worker, args.history, args.folder)
    else:
        compare(args.version, args.history, args.root)


if __name__ == "__main__":
    main()
