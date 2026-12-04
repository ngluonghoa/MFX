"""Experimental MFX adaptive CI profiling; no acceptance or main mutation."""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import statistics
import subprocess
import sys

from tools import mfx_ci_shard_benchmark as bench
from tools.mfx_ci_shard_shadow import validate_shards

VERSIONS = ("3.11", "3.12")
SOURCE = {
    "sha": "e736a83360e342eac6a67963ac8ce8f2d35a62a5",
    "tree": "de896c987280bfc0fe8e9f3e4f2793c57a3cc837",
    "run": "47386085063", "attempt": "1",
}
SOURCE_DISCOVERY = "2577972738b18ebd9869256536f0b0b99859793d9f58a4729a9516f39726c182"
SOURCE_OUTCOMES = "476ab9792d552aa6f101724629d3587c708fc0b428cd4ef4339adaa8510ad9ed"
STATIC = bench.WEIGHTS
PROFILE = Path("adaptive-profile.json")


def read_evidence(root, prefix, version, expected):
    receipts, coverage = {}, {}
    for part in bench.PARTS:
        folder = root / f"{prefix}-{expected['attempt']}-{version}-{part}"
        receipt = json.loads((folder / "receipt.json").read_text())
        data = folder / ".coverage"
        bench.require(hashlib.sha256(data.read_bytes()).hexdigest()
                      == receipt["coverage_sha256"], "ADAPTIVE_COVERAGE_HASH")
        receipts[part], coverage[part] = receipt, data
    return receipts, coverage


def duration(value):
    bench.require(type(value) in (float, int) and math.isfinite(value)
                  and 0 <= value <= 3600, "ADAPTIVE_INVALID_DURATION")
    return float(value)


def profile_sample(receipts, expected, weights, discovery_sha, outcomes_sha):
    first = receipts["0"]
    inventory, groups = first["inventory"], first["groups"]
    outcomes = validate_shards(inventory, groups, weights, receipts, expected)
    bench.require(bench.digest(inventory) == discovery_sha
                  and bench.digest(outcomes) == outcomes_sha,
                  "ADAPTIVE_SOURCE_VERIFIER_DRIFT")
    costs = {}
    for part in bench.PARTS:
        receipt = receipts[part]
        times = receipt["test_seconds"]
        selected = receipt["selected"]
        bench.require(set(times) == set(selected), "ADAPTIVE_TIMING_INVENTORY")
        seconds = {key: duration(value) for key, value in times.items()}
        total = sum(seconds.values())
        elapsed = duration(receipt["elapsed_seconds"])
        bench.require(elapsed + 0.01 >= total, "ADAPTIVE_WALL_TIME_DRIFT")
        # Allocate unmeasured fixture/runner overhead conservatively per
        # occurrence while preserving whole module fixture scopes.
        overhead = max(0., elapsed - total) / len(selected)
        for module in receipt["bins"][part]:
            costs[module] = max(1, math.ceil(1000 * (
                sum(seconds[key] for key in groups[module])
                + overhead * len(groups[module]))))
    bench.require(set(costs) == set(groups), "ADAPTIVE_MODULE_INVENTORY")
    return costs


def rolling_weights(samples, fallback):
    bench.require(bool(samples) and len(samples) <= 5, "ADAPTIVE_HISTORY_SIZE")
    combined = {}
    for module in sorted(set(fallback).union(*(set(x) for x in samples))):
        values = [sample[module] for sample in samples if module in sample]
        if values:
            bench.require(all(type(v) is int and 1 <= v <= 3600000 for v in values),
                          "ADAPTIVE_WEIGHT_INVALID")
            combined[module] = math.ceil(statistics.median(values))
        else:
            combined[module] = fallback[module]
    return combined


def build(root):
    weights = json.loads(STATIC.read_text())["module_milliseconds"]
    profile = {"schema": "mfx.ci.adaptive.experimental.v1",
               "source": SOURCE, "versions": {}, "acceptance_authority": False}
    for version in VERSIONS:
        expected = {**SOURCE, "python": version}
        receipts, _ = read_evidence(root, "mfx-shadow", version, expected)
        sample = profile_sample(receipts, expected, weights, SOURCE_DISCOVERY, SOURCE_OUTCOMES)
        current = rolling_weights([sample], weights)
        groups = receipts["0"]["groups"]
        _, old_load = bench.plan(groups, weights)
        _, new_load = bench.plan(groups, current)
        # Compare both schedules against the measured cost vector, not
        # estimates from different weight scales.
        old_bins, _ = bench.plan(groups, weights)
        new_bins, _ = bench.plan(groups, current)
        measured = lambda bins: [sum(sample[m] for m in bins[p]) for p in bench.PARTS]
        profile["versions"][version] = {"module_milliseconds": current,
            "occurrences": len(receipts["0"]["inventory"]),
            "static_predicted_ms": measured(old_bins),
            "adaptive_predicted_ms": measured(new_bins),
            "static_plan_weights_ms": old_load, "adaptive_plan_weights_ms": new_load}
    PROFILE.write_text(json.dumps(profile, sort_keys=True))
    print("MFX_ADAPTIVE_PROFILE " + json.dumps({
        "source": SOURCE, "profile_sha256": bench.digest(profile),
        "versions": {v: {k: x for k, x in p.items() if k != "module_milliseconds"}
                     for v, p in profile["versions"].items()},
        "acceptance_authority": False}, sort_keys=True))


def weights_for(mode, version):
    if mode == "static":
        return json.loads(STATIC.read_text())["module_milliseconds"]
    profile = json.loads(PROFILE.read_text())
    bench.require(profile["schema"] == "mfx.ci.adaptive.experimental.v1"
                  and profile["source"] == SOURCE
                  and profile["acceptance_authority"] is False,
                  "ADAPTIVE_PROFILE_IDENTITY")
    return profile["versions"][version]["module_milliseconds"]


def run(mode, part):
    version = bench.identity()["python"]
    weights = weights_for(mode, version)
    # Do not alter tracked static weights or the official entrypoint.
    path = Path("benchmark-adaptive-weights.json")
    path.write_text(json.dumps({"module_milliseconds": weights}, sort_keys=True))
    bench.WEIGHTS = path
    bench.run(part)


def coverage_report(paths, mode):
    env = os.environ.copy()
    env["COVERAGE_FILE"] = f".coverage-{mode}"
    subprocess.run([sys.executable, "-m", "coverage", "combine", "--keep",
                    *(str(paths[p]) for p in bench.PARTS)], env=env, check=True)
    subprocess.run([sys.executable, "-m", "coverage", "json", "--data-file",
                    f".coverage-{mode}", "-o", f"{mode}-coverage.json"], check=True)
    report = json.loads(Path(f"{mode}-coverage.json").read_text())
    from tools.check_a03_coverage import evaluate_report, BASELINE
    evaluate_report(report, json.loads(BASELINE.read_text()))
    return bench.coverage_signature(report)


def compare(version, root):
    expected = bench.identity()
    bench.require(expected["python"] == version, "ADAPTIVE_PYTHON_IDENTITY")
    discovered, groups = bench.discover()
    results, coverage, times = {}, {}, {}
    for mode in ("static", "adaptive"):
        receipts, paths = read_evidence(root, f"mfx-adaptive-{mode}", version, expected)
        results[mode] = validate_shards(list(discovered), groups, weights_for(mode, version),
                                       receipts, expected)
        coverage[mode] = coverage_report(paths, mode)
        times[mode] = [duration(receipts[p]["elapsed_seconds"]) for p in bench.PARTS]
    bench.require(results["static"] == results["adaptive"], "ADAPTIVE_OUTCOME_DRIFT")
    bench.require(coverage["static"] == coverage["adaptive"], "ADAPTIVE_COVERAGE_DRIFT")
    print("MFX_ADAPTIVE_BENCHMARK " + json.dumps({
        "identity": expected, "test_count": len(discovered),
        "discovery_sha256": bench.digest(list(discovered)),
        "outcomes_sha256": bench.digest(results["static"]),
        "static_shard_seconds": times["static"], "adaptive_shard_seconds": times["adaptive"],
        "static_longest_seconds": max(times["static"]),
        "adaptive_longest_seconds": max(times["adaptive"]),
        "static_aggregate_seconds": sum(times["static"]),
        "adaptive_aggregate_seconds": sum(times["adaptive"]),
        "exact_coverage_equal": True, "all_test_outcomes_equal": True,
        "acceptance_authority": False}, sort_keys=True))


def main():
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("build")
    p.add_argument("root", type=Path)
    p = sub.add_parser("run")
    p.add_argument("mode", choices=("static", "adaptive"))
    p.add_argument("part", choices=bench.PARTS)
    p = sub.add_parser("compare")
    p.add_argument("version", choices=VERSIONS)
    p.add_argument("root", type=Path)
    args = parser.parse_args()
    if args.command == "build":
        build(args.root)
    elif args.command == "run":
        run(args.mode, args.part)
    else:
        compare(args.version, args.root)


if __name__ == "__main__":
    main()
