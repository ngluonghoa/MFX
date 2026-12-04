"""Isolated same-checkout rolling profile benchmark; no acceptance authority."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import subprocess
import tempfile

from tools import mfx_ci_adaptive_consumer as consumer
from tools import mfx_ci_adaptive_profile as adaptive
from tools import mfx_ci_shard_benchmark as bench
from tools.mfx_ci_shard_shadow import validate_shards

PROFILE = Path("profile/rolling-profile-candidate.json")
PROFILE_DIGEST = "268f2272c212008dee3b3703a195dffa9ea35424e8117283d54b44ff4496eb21"
STATIC_BLOB = "ea07ddc2b45e1b1e642e20e8da82cd6ac7ad125d"
MODES = ("static", "rolling")


def make_plan(mode, inventory, groups, identity, fallback, fallback_digest,
              profile_path=PROFILE, profile_digest=PROFILE_DIGEST):
    bench.require(mode in MODES, "ROLLING_BENCH_MODE")
    if mode == "static":
        return consumer.prepare_plan(inventory, groups, identity, fallback,
                                     fallback_digest)
    plan = consumer.prepare_plan(inventory, groups, identity, fallback,
                                 fallback_digest, profile_path, profile_digest)
    bench.require(plan["mode"] == "rolling"
                  and plan["profile_sha256"] == profile_digest,
                  "ROLLING_BENCH_PROFILE_REQUIRED")
    return plan


def metadata(mode, plan):
    return {
        "mode": mode,
        "profile_sha256": plan["profile_sha256"],
        "plan_receipt_sha256": bench.digest(plan),
        "weights_sha256": bench.digest(plan["weights"]),
    }


def verify_receipt(mode, receipt, plan, inventory, groups, part):
    bench.require(receipt.get("rolling_benchmark") == metadata(mode, plan),
                  "ROLLING_BENCH_RECEIPT_BINDING")
    bench.require(receipt["identity"] == plan["identity"]
                  and receipt["part"] == part
                  and receipt["inventory"] == inventory
                  and receipt["groups"] == groups
                  and receipt["bins"] == plan["bins"]
                  and receipt["plan_sha256"] == plan["plan_sha256"]
                  and receipt["estimated_ms"] == plan["loads_ms"],
                  "ROLLING_BENCH_PLAN_DRIFT")
    selected = receipt["selected"]
    seconds = receipt["test_seconds"]
    bench.require(set(seconds) == set(selected), "ROLLING_BENCH_TIMING_INVENTORY")
    measured = sum(adaptive.duration(x) for x in seconds.values())
    elapsed = adaptive.duration(receipt["elapsed_seconds"])
    bench.require(elapsed + 0.01 >= measured, "ROLLING_BENCH_TIMING_DRIFT")
    return elapsed


def inputs():
    static = bench.WEIGHTS
    blob = subprocess.check_output(["git", "hash-object", str(static)],
                                   text=True).strip()
    bench.require(blob == STATIC_BLOB, "ROLLING_BENCH_STATIC_BLOB_DRIFT")
    fallback = json.loads(static.read_text())["module_milliseconds"]
    inventory, groups = bench.discover()
    return list(inventory), groups, bench.identity(), fallback, bench.digest(fallback)


def run(mode, part):
    inventory, groups, identity, fallback, digest = inputs()
    plan = make_plan(mode, inventory, groups, identity, fallback, digest)
    original = bench.WEIGHTS
    with tempfile.TemporaryDirectory() as tmp:
        weights = Path(tmp) / "weights.json"
        weights.write_text(json.dumps({"module_milliseconds": plan["weights"]}))
        bench.WEIGHTS = weights
        try:
            bench.run(part)
        finally:
            bench.WEIGHTS = original
    path = bench.OUT / "receipt.json"
    receipt = json.loads(path.read_text())
    receipt["rolling_benchmark"] = metadata(mode, plan)
    verify_receipt(mode, receipt, plan, inventory, groups, part)
    path.write_text(json.dumps(receipt, sort_keys=True))


def compare(version, root):
    inventory, groups, identity, fallback, digest = inputs()
    bench.require(identity["python"] == version, "ROLLING_BENCH_PYTHON_DRIFT")
    outcomes, signatures, times, plans = {}, {}, {}, {}
    for mode in MODES:
        plan = make_plan(mode, inventory, groups, identity, fallback, digest)
        receipts, paths = adaptive.read_evidence(
            root, f"mfx-rolling-paired-{mode}", version, identity)
        times[mode] = [verify_receipt(mode, receipts[p], plan, inventory, groups, p)
                       for p in bench.PARTS]
        outcomes[mode] = validate_shards(inventory, groups, plan["weights"],
                                         receipts, identity)
        signatures[mode] = adaptive.coverage_report(paths, mode)
        plans[mode] = metadata(mode, plan)
    bench.require(outcomes["static"] == outcomes["rolling"], "ROLLING_BENCH_OUTCOME_DRIFT")
    bench.require(signatures["static"] == signatures["rolling"], "ROLLING_BENCH_COVERAGE_DRIFT")
    print("MFX_ROLLING_PAIRED_BENCHMARK " + json.dumps({
        "identity": identity, "test_count": len(inventory),
        "discovery_sha256": bench.digest(inventory),
        "outcomes_sha256": bench.digest(outcomes["static"]),
        "coverage_signature_sha256": bench.digest(signatures["static"]),
        "plans": plans, "shard_seconds": times,
        "longest_seconds": {m: max(t) for m, t in times.items()},
        "aggregate_seconds": {m: sum(t) for m, t in times.items()},
        "exact_coverage_equal": True, "all_test_outcomes_equal": True,
        "acceptance_authority": False, "publication_authority": False,
    }, sort_keys=True))


def main():
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("run")
    p.add_argument("mode", choices=MODES)
    p.add_argument("part", choices=bench.PARTS)
    p = sub.add_parser("compare")
    p.add_argument("version", choices=consumer.VERSIONS)
    p.add_argument("root", type=Path)
    args = parser.parse_args()
    if args.command == "run":
        run(args.mode, args.part)
    else:
        compare(args.version, args.root)


if __name__ == "__main__":
    main()
