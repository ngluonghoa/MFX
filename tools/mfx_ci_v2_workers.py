"""Experimental same-runner worker pool for pinned P667 only; no acceptance."""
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

RC = "tools/mfx_ci_shard_benchmark.coveragerc"


def worker_plan(inventory, groups, timings, count):
    bench.require(type(count) is int and count in (1, 2), "WORKER_COUNT")
    selected = set(groups[selective.MODULE])
    keys = [k for k in inventory if k in selected]
    bench.require(len(keys) == len(selected) == 20, "WORKER_INVENTORY")
    subset = {selective.MODULE: keys}
    bins, loads = selective.allocate(keys, subset, timings, count, {selective.MODULE})
    return keys, subset, bins, loads


def plan(history, count):
    inventory, groups = bench.discover()
    identity = bench.identity()
    selective.check_split_eligibility(inventory, groups)
    timings = selective.historical_weights(history, identity["python"])
    keys, subset, bins, loads = worker_plan(inventory, groups, timings, count)
    return inventory, identity, keys, subset, bins, loads


def child(history, count, part, folder):
    inventory, identity, keys, groups, bins, loads = plan(history, count)
    selected = bins[part]
    expected = [(k, inventory[k]) for k in selected]
    started = time.perf_counter()
    result = unittest.TextTestRunner(
        verbosity=2, resultclass=lambda *args: bench.RecordedResult(*args, expected=expected)
    ).run(unittest.TestSuite(test for _, test in expected))
    elapsed = time.perf_counter() - started
    bench.require(result.wasSuccessful() and result.testsRun == len(selected)
                  and set(result.outcomes) == set(result.started) == set(selected),
                  "WORKER_REGRESSION")
    bench.require(bench.identity() == identity, "WORKER_IDENTITY_DRIFT")
    mode = f"workers-{count}"
    receipt = {"identity": identity, "part": part, "mode": mode, "inventory": keys,
               "groups": groups, "bins": bins, "estimated_ms": loads,
               "plan_sha256": bench.digest([mode, groups, bins, loads]),
               "selected": selected, "outcomes": result.outcomes,
               "elapsed_seconds": elapsed, "test_seconds": result.elapsed}
    (folder / "receipt.json").write_text(json.dumps(receipt, sort_keys=True))


def invoke(history, count, part, folder):
    folder.mkdir()
    data = folder / ".coverage"
    env = {**os.environ, "COVERAGE_FILE": str(data)}
    args = [sys.executable, "-m", "coverage", "run", "--rcfile=" + RC,
            "-m", "tools.mfx_ci_v2_workers", "child", str(history), str(count),
            part, str(folder)]
    with (folder / "worker.log").open("w") as log:
        result = subprocess.run(args, env=env, stdout=log, stderr=subprocess.STDOUT,
                                timeout=1800, check=False)
    if result.returncode:
        print((folder / "worker.log").read_text()[-12000:], flush=True)
        raise ValueError("WORKER_CHILD_FAILED:" + part)
    receipt = json.loads((folder / "receipt.json").read_text())
    receipt["coverage_sha256"] = hashlib.sha256(data.read_bytes()).hexdigest()
    (folder / "receipt.json").write_text(json.dumps(receipt, sort_keys=True))
    return receipt


def run_phase(history, count, root):
    _, identity, keys, groups, bins, loads = plan(history, count)
    folder = root / f"workers-{count}"
    folder.mkdir()
    started = time.perf_counter()
    with ThreadPoolExecutor(max_workers=count) as executor:
        pending = {p: executor.submit(invoke, history, count, p, folder / p)
                   for p in bins}
        receipts = {p: f.result() for p, f in pending.items()}
    wall = time.perf_counter() - started
    outcomes = selective.validate_receipts(f"workers-{count}", keys, groups,
                                          identity, bins, loads, receipts)
    paths = [folder / p / ".coverage" for p in bins]
    for p, data in zip(bins, paths, strict=True):
        bench.require(hashlib.sha256(data.read_bytes()).hexdigest()
                      == receipts[p]["coverage_sha256"], "WORKER_COVERAGE_HASH")
    env = {**os.environ, "COVERAGE_FILE": str(folder / ".coverage-combined")}
    subprocess.run([sys.executable, "-m", "coverage", "combine", "--keep", *map(str, paths)],
                   env=env, check=True)
    output = folder / "coverage.json"
    subprocess.run([sys.executable, "-m", "coverage", "json", "-o", str(output)],
                   env=env, check=True)
    coverage = bench.coverage_signature(json.loads(output.read_text()))
    bench.require(bench.identity() == identity, "WORKER_PARENT_IDENTITY_DRIFT")
    return {"identity": identity, "keys": keys, "outcomes": outcomes, "coverage": coverage,
            "wall_seconds": wall, "worker_test_seconds": [receipts[p]["elapsed_seconds"] for p in bins]}


def compare_phases(serial, parallel):
    for field in ("identity", "keys", "outcomes", "coverage"):
        bench.require(serial[field] == parallel[field], "WORKER_PAIRED_DRIFT:" + field)
    return {"identity": serial["identity"], "test_count": len(serial["keys"]),
            "discovery_sha256": bench.digest(serial["keys"]),
            "outcomes_sha256": bench.digest(serial["outcomes"]),
            "coverage_sha256": bench.digest(serial["coverage"]),
            "wall_seconds": {"serial": serial["wall_seconds"], "parallel": parallel["wall_seconds"]},
            "worker_test_seconds": {"serial": serial["worker_test_seconds"],
                                    "parallel": parallel["worker_test_seconds"]},
            "exact_outcomes_equal": True, "exact_subset_coverage_equal": True,
            "acceptance_authority": False}


def paired(history, root, first):
    cpu = len(os.sched_getaffinity(0))
    bench.require(cpu >= 2, "WORKER_INSUFFICIENT_CPU_AFFINITY")
    root = root.resolve()
    root.mkdir()
    results = {}
    for count in ((1, 2) if first == "serial" else (2, 1)):
        results[count] = run_phase(history.resolve(), count, root)
    report = {**compare_phases(results[1], results[2]), "first": first, "cpu_affinity": cpu}
    (root / "paired.json").write_text(json.dumps(report, sort_keys=True))
    print("MFX_V2_WORKER_PAIRED " + json.dumps(report, sort_keys=True))


def main():
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="action", required=True)
    p = sub.add_parser("child")
    p.add_argument("history", type=Path)
    p.add_argument("count", type=int, choices=(1, 2))
    p.add_argument("part")
    p.add_argument("folder", type=Path)
    p = sub.add_parser("paired")
    p.add_argument("history", type=Path)
    p.add_argument("root", type=Path)
    p.add_argument("first", choices=("serial", "parallel"))
    args = parser.parse_args()
    if args.action == "child":
        child(args.history, args.count, args.part, args.folder)
    else:
        paired(args.history, args.root, args.first)


if __name__ == "__main__":
    main()
