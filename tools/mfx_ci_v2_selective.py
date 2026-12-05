"""Isolated V2 six-shard experiment; no publisher or acceptance authority."""
from __future__ import annotations

import argparse
from collections import Counter
import hashlib
import json
import math
import os
from pathlib import Path
import subprocess
import sys
import time
import unittest

from tools import mfx_ci_shard_benchmark as bench
from tools.mfx_ci_shard_shadow import validate_shards

MODULE = "test_mfx_p667_sim_multi_horizon_study"
MODULE_BLOB = "ce309ece793c7ab3c2921d7828c900e74a5a5261"
SOURCE = {"run": "47478206634", "attempt": "1",
          "sha": "7ea001f611a4534da3ec9be68bea6c04e517d1da",
          "tree": "e2ecc22a037c291c3a16621acd71d1d14691ae26"}
SOURCE_PINS = {
    "3.11": ("5218c04f6694ecc0f78be6b4d1e8629da1a62285a00ab80d0428d70c0ac91c41",
             "c8406da5d8ad9bef70d9a32e68dcf66edf53580c90404e28995219d3628b189d",
             "36252729d914f1ae0e2c98fcf602cd4fe30a73e8fa0e5ad6bd843b1bc7933439",
             "5b8a4f4431ca7f91e0b5067ff207b46f7cf14b3e7f47f4f56d1da65eec77f2ff"),
    "3.12": ("8d3c5d62a88b97f676b087f70fa26ee807c68bd00bbbd9ffd80cb140795a022e",
             "af26fb1db6f3b3dd1707ff9ca9b20e5629d224d18e2556e26a7079d6e4a14197",
             "383ec84cf6047aed299210dc10b1721718479e5ebf2620cfc934e65f7088372d",
             "7220f2c3fdcaefeb37ceb20e12fd8d658f631eee491b5a7dd542d3d95a1c0aef")}
DISCOVERY = "74142bd3fbafbaeb85d25cd90386493e9085fcc62c28dcfa73b319db5d922d56"
OUTCOMES = "36c3fff7d0d64864822c366c7c47f69038a652f222884b3735cdb8ec0aadf199"


def milliseconds(seconds):
    bench.require(type(seconds) in (int, float) and math.isfinite(seconds)
                  and 0 <= seconds <= 3600, "V2_TIMING")
    return max(1, round(seconds * 1000))


def historical_weights(root, version):
    identity = {**SOURCE, "python": version}
    receipts = {}
    for part, pin in zip(bench.PARTS, SOURCE_PINS[version], strict=True):
        folder = root / f"mfx-shadow-1-{version}-{part}"
        raw = (folder / "receipt.json").read_bytes()
        bench.require(hashlib.sha256(raw).hexdigest() == pin, "V2_SOURCE_PIN")
        record = json.loads(raw)
        bench.require(hashlib.sha256((folder / ".coverage").read_bytes()).hexdigest()
                      == record["coverage_sha256"], "V2_SOURCE_COVERAGE")
        receipts[part] = record
    first = receipts["0"]
    inventory, groups = first["inventory"], first["groups"]
    bench.require(len(inventory) == 5204 and bench.digest(inventory) == DISCOVERY,
                  "V2_SOURCE_DISCOVERY")
    plan = bench.scheduling_plan(inventory, groups, identity)
    outcomes = validate_shards(inventory, groups, plan["weights"], receipts, identity)
    bench.require(bench.digest(outcomes) == OUTCOMES, "V2_SOURCE_OUTCOMES")
    timings = {}
    for record in receipts.values():
        bench.require(record["schedule"] == bench.schedule_evidence(plan)
                      and set(record["test_seconds"]) == set(record["selected"]),
                      "V2_SOURCE_SCHEDULE")
        timings.update({k: milliseconds(v) for k, v in record["test_seconds"].items()})
    bench.require(set(timings) == set(inventory), "V2_SOURCE_TIMING_INVENTORY")
    return timings


def check_split_eligibility(inventory, groups):
    blob = subprocess.check_output(["git", "hash-object", f"tests/{MODULE}.py"],
                                   text=True).strip()
    bench.require(blob == MODULE_BLOB, "V2_SPLIT_SOURCE_DRIFT")
    module = sys.modules[MODULE]
    bench.require(all(not hasattr(module, name) for name in
                      ("setUpModule", "tearDownModule", "load_tests")),
                  "V2_MODULE_FIXTURE")
    ids = groups[MODULE]
    bench.require(len(ids) == 20, "V2_SPLIT_INVENTORY")
    for key in ids:
        cls = type(inventory[key])
        bench.require(cls.__module__ == MODULE
                      and cls.setUpClass.__func__ is unittest.TestCase.setUpClass.__func__
                      and cls.tearDownClass.__func__ is unittest.TestCase.tearDownClass.__func__
                      and cls.run is unittest.TestCase.run, "V2_CLASS_FIXTURE")


def allocate(inventory, groups, timings, count, split):
    bench.require(type(count) is int and 1 <= count <= 20, "V2_PART_COUNT")
    bench.require(len(inventory) == len(set(inventory))
                  and Counter(k for ids in groups.values() for k in ids)
                  == Counter(inventory), "V2_GROUP_PARTITION")
    units = {}
    for name, ids in groups.items():
        if name in split:
            units.update({f"test:{key}": [key] for key in ids})
        else:
            units[f"module:{name}"] = ids
    loads = [0] * count
    bins = {str(i): [] for i in range(count)}
    weights = {u: sum(timings.get(k, 1000) for k in ids) for u, ids in units.items()}
    for unit in sorted(units, key=lambda u: (-weights[u], u)):
        index = min(range(count), key=lambda i: (loads[i], i))
        bins[str(index)].extend(units[unit])
        loads[index] += weights[unit]
    positions = {key: i for i, key in enumerate(inventory)}
    bins = {p: sorted(ids, key=positions.__getitem__) for p, ids in bins.items()}
    bench.require(all(bins.values()) and Counter(k for ids in bins.values() for k in ids)
                  == Counter(inventory), "V2_PLAN_PARTITION")
    return bins, loads


def plan_for(mode, inventory, groups, identity, history):
    if mode == "baseline":
        schedule = bench.scheduling_plan(inventory, groups, identity)
        bins = {p: [key for key in inventory
                    if key in {k for m in modules for k in groups[m]}]
                for p, modules in schedule["bins"].items()}
        return bins, schedule["loads_ms"]
    check_split_eligibility(inventory, groups)
    return allocate(list(inventory), groups, historical_weights(history, identity["python"]),
                    6, {MODULE})


def run(mode, part, history):
    inventory, groups = bench.discover()
    identity = bench.identity()
    bins, loads = plan_for(mode, inventory, groups, identity, history)
    selected = bins[part]
    expected = [(key, inventory[key]) for key in selected]
    start = time.perf_counter()
    result = unittest.TextTestRunner(
        verbosity=2, resultclass=lambda *args: bench.RecordedResult(*args, expected=expected)
    ).run(unittest.TestSuite(test for _, test in expected))
    elapsed = time.perf_counter() - start
    bench.require(result.wasSuccessful() and result.testsRun == len(selected)
                  and set(result.outcomes) == set(result.started) == set(selected),
                  "V2_REGRESSION")
    bench.require(bench.identity() == identity, "V2_IDENTITY_DRIFT")
    receipt = {"identity": identity, "part": part, "mode": mode,
               "inventory": list(inventory), "groups": groups, "bins": bins,
               "estimated_ms": loads, "plan_sha256": bench.digest([mode, groups, bins, loads]),
               "selected": selected, "outcomes": result.outcomes,
               "elapsed_seconds": elapsed, "test_seconds": result.elapsed}
    bench.OUT.mkdir(exist_ok=True)
    (bench.OUT / "receipt.json").write_text(json.dumps(receipt, sort_keys=True))


def validate_receipts(mode, inventory, groups, identity, bins, loads, receipts):
    bench.require(set(receipts) == set(bins), "V2_RECEIPT_SET")
    outcomes = {}
    for part, receipt in receipts.items():
        selected = bins[part]
        bench.require(receipt["identity"] == identity and receipt["mode"] == mode
                      and receipt["part"] == part and receipt["inventory"] == list(inventory)
                      and receipt["groups"] == groups and receipt["bins"] == bins
                      and receipt["estimated_ms"] == loads
                      and receipt["plan_sha256"] == bench.digest([mode, groups, bins, loads])
                      and receipt["selected"] == selected
                      and set(receipt["outcomes"]) == set(receipt["test_seconds"]) == set(selected)
                      and not outcomes.keys() & set(selected), "V2_RECEIPT_DRIFT")
        for value in receipt["outcomes"].values():
            bench.require(type(value) is list and len(value) == 2
                          and value[0] in ("PASS", "SKIP", "EXPECTED_FAILURE")
                          and type(value[1]) is str
                          and (value[0] != "PASS" or value[1] == ""), "V2_OUTCOME")
        measured = sum(receipt["test_seconds"].values())
        for value in receipt["test_seconds"].values():
            milliseconds(value)
        milliseconds(receipt["elapsed_seconds"])
        bench.require(measured <= receipt["elapsed_seconds"] + 0.01, "V2_TIMING_DRIFT")
        outcomes.update(receipt["outcomes"])
    bench.require(set(outcomes) == set(inventory), "V2_COMPLETE_DISCOVERY")
    return outcomes


def compare(version, history, root):
    inventory, groups = bench.discover()
    identity = bench.identity()
    bench.require(identity["python"] == version, "V2_PYTHON")
    outcomes, coverage, times = {}, {}, {}
    for mode in ("baseline", "selective"):
        bins, loads = plan_for(mode, inventory, groups, identity, history)
        receipts, files = {}, []
        for part in bins:
            folder = root / f"mfx-v2-{mode}-{identity['attempt']}-{version}-{part}"
            receipt = json.loads((folder / "receipt.json").read_text())
            data = folder / ".coverage"
            bench.require(hashlib.sha256(data.read_bytes()).hexdigest()
                          == receipt["coverage_sha256"], "V2_COVERAGE_HASH")
            receipts[part] = receipt
            files.append(str(data))
        outcomes[mode] = validate_receipts(mode, inventory, groups, identity, bins, loads, receipts)
        times[mode] = [receipts[p]["elapsed_seconds"] for p in bins]
        env = {**os.environ, "COVERAGE_FILE": f".coverage-v2-{mode}"}
        subprocess.run([sys.executable, "-m", "coverage", "combine", "--keep", *files],
                       env=env, check=True)
        output = Path(f"coverage-v2-{mode}.json")
        subprocess.run([sys.executable, "-m", "coverage", "json", "-o", str(output)],
                       env=env, check=True)
        report = json.loads(output.read_text())
        coverage[mode] = bench.coverage_signature(report)
        from tools.check_a03_coverage import evaluate_report, BASELINE
        evaluate_report(report, json.loads(BASELINE.read_text()))
    bench.require(outcomes["baseline"] == outcomes["selective"], "V2_OUTCOME_DRIFT")
    bench.require(coverage["baseline"] == coverage["selective"], "V2_COVERAGE_DRIFT")
    print("MFX_V2_SELECTIVE_PAIRED " + json.dumps({
        "identity": identity, "test_count": len(inventory),
        "discovery_sha256": bench.digest(list(inventory)),
        "outcomes_sha256": bench.digest(outcomes["baseline"]),
        "coverage_sha256": bench.digest(coverage["baseline"]),
        "shard_seconds": times, "longest_seconds": {k: max(v) for k, v in times.items()},
        "aggregate_seconds": {k: sum(v) for k, v in times.items()},
        "exact_outcomes_equal": True, "exact_coverage_equal": True,
        "acceptance_authority": False}, sort_keys=True))


def main():
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("run")
    p.add_argument("mode", choices=("baseline", "selective"))
    p.add_argument("part")
    p.add_argument("history", type=Path)
    p = sub.add_parser("compare")
    p.add_argument("version", choices=tuple(SOURCE_PINS))
    p.add_argument("history", type=Path)
    p.add_argument("root", type=Path)
    args = parser.parse_args()
    if args.command == "run":
        run(args.mode, args.part, args.history)
    else:
        compare(args.version, args.history, args.root)


if __name__ == "__main__":
    main()
