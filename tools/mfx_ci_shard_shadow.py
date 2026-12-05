"""Shadow-only verification of sharded discovery without a serial test run.

Independent discovery and coverage floor checks are required. This module has
no authority to publish the official main-push status or accept checkpoints.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

from tools import mfx_ci_shard_benchmark as bench


def validate_shards(inventory, groups, weights, shards, expected):
    """Reconstruct the partition from fresh discovery, not any shard receipt."""
    bench.require(bool(inventory) and len(inventory) == len(set(inventory)),
                  "DISCOVERY_INVENTORY")
    grouped = [key for keys in groups.values() for key in keys]
    bench.require(len(grouped) == len(inventory) and set(grouped) == set(inventory),
                  "DISCOVERY_GROUPS")
    bins, _ = bench.plan(groups, weights)
    bench.require(set(shards) == set(bench.PARTS), "MISSING_SHARD")
    outcomes = {}
    for part in bench.PARTS:
        receipt = shards[part]
        bench.require(receipt["identity"] == expected and receipt["part"] == part,
                      "SHARD_IDENTITY")
        bench.require(receipt["inventory"] == inventory and receipt["groups"] == groups
                      and receipt["bins"] == bins
                      and receipt["plan_sha256"] == bench.digest([groups, bins]),
                      "INDEPENDENT_PLAN_DRIFT")
        assigned = {key for module in bins[part] for key in groups[module]}
        selected = [key for key in inventory if key in assigned]
        bench.require(bool(selected) and receipt["selected"] == selected
                      and set(receipt["outcomes"]) == assigned, "SHARD_INVENTORY")
        bench.require(not outcomes.keys() & assigned, "DUPLICATE_SHARD_TEST")
        for key, outcome in receipt["outcomes"].items():
            bench.require(isinstance(outcome, list) and len(outcome) == 2
                          and outcome[0] in ("PASS", "SKIP", "EXPECTED_FAILURE")
                          and isinstance(outcome[1], str)
                          and (outcome[0] != "PASS" or outcome[1] == ""),
                          "NON_SUCCESS_OUTCOME:" + key)
        outcomes.update(receipt["outcomes"])
    bench.require(set(outcomes) == set(inventory), "INCOMPLETE_DISCOVERY")
    return outcomes


def verify(version, root):
    expected = bench.identity()
    bench.require(expected["python"] == version, "PYTHON_IDENTITY")
    discovered, groups = bench.discover()
    schedule = bench.scheduling_plan(discovered, groups, expected)
    weights = schedule["weights"]
    receipts, paths = {}, {}
    for part in bench.PARTS:
        folder = root / f"mfx-shadow-{expected['attempt']}-{version}-{part}"
        receipt = json.loads((folder / "receipt.json").read_text())
        data = folder / ".coverage"
        bench.require(hashlib.sha256(data.read_bytes()).hexdigest()
                      == receipt["coverage_sha256"], "COVERAGE_HASH")
        bench.require(receipt.get("schedule") == bench.schedule_evidence(schedule)
                      and receipt.get("estimated_ms") == schedule["loads_ms"],
                      "SCHEDULE_RECEIPT_DRIFT")
        receipts[part], paths[part] = receipt, data
    outcomes = validate_shards(list(discovered), groups, weights, receipts, expected)
    env = os.environ.copy()
    env["COVERAGE_FILE"] = ".coverage-shadow"
    subprocess.run([sys.executable, "-m", "coverage", "combine",
                    *(str(paths[p]) for p in bench.PARTS)], env=env, check=True)
    subprocess.run([sys.executable, "-m", "coverage", "json", "--data-file",
                    ".coverage-shadow", "-o", ".ci-a03-coverage.json"], check=True)
    report = json.loads(Path(".ci-a03-coverage.json").read_text())
    bench.coverage_signature(report)
    from tools.check_a03_coverage import evaluate_report, BASELINE
    evaluate_report(report, json.loads(BASELINE.read_text()))
    print("MFX_SHARD_SHADOW " + json.dumps({
        "identity": expected, "test_count": len(outcomes),
        "outcomes_sha256": bench.digest(outcomes),
        "discovery_sha256": bench.digest(list(discovered)),
        "coverage_floor_verified": True, "independent_discovery_verified": True,
        "schedule": bench.schedule_evidence(schedule),
        "serial_equivalence_in_this_run": False, "acceptance_authority": False,
    }, sort_keys=True))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("version")
    parser.add_argument("root", type=Path)
    args = parser.parse_args()
    verify(args.version, args.root)


if __name__ == "__main__":
    main()
