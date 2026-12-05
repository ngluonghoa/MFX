"""Rebalanced regression integration candidate; independent verification and V1 rollback."""
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import subprocess
import sys
import time
import unittest

from tools import mfx_ci_shard_benchmark as bench
from tools import mfx_ci_shard_shadow as shadow
from tools import mfx_ci_v2_hybrid_plan as cpu
from tools import mfx_ci_v2_hybrid_receipts as evidence
from tools import mfx_ci_v2_hybrid_runner as common
from tools import mfx_ci_v2_profile as profile
from tools import mfx_ci_v2_selective as selective


def inputs():
    inventory, groups = bench.discover()
    identity = bench.identity()
    return inventory, groups, identity, profile.prepare(inventory, groups, identity)


def parallelism(budget, lanes):
    checked = cpu.cpu_budget(budget["affinity"], budget["quota"])
    bench.require(checked == budget and lanes in (1, 2), "V2_CPU_EVIDENCE")
    return 2 if lanes == 2 and budget["affinity"] >= 2 and (
        budget["effective_whole_cpus"] is None or budget["effective_whole_cpus"] >= 2) else 1


def child(part, worker, folder):
    inventory, _, identity, decision = inputs()
    bench.require(decision["mode"] == "hybrid", "V2_CHILD_PLAN_MODE")
    plan = decision["plan"]
    selected = plan["workers"][part]["bins"][worker]
    expected = [(k, inventory[k]) for k in selected]
    started = time.perf_counter()
    result = unittest.TextTestRunner(
        verbosity=2, resultclass=lambda *args: bench.RecordedResult(*args, expected=expected)
    ).run(unittest.TestSuite(t for _, t in expected))
    elapsed = time.perf_counter() - started
    bench.require(result.wasSuccessful() and result.testsRun == len(selected) and
                  set(result.outcomes) == set(result.started) == set(selected) and
                  bench.identity() == identity, "V2_CHILD_REGRESSION")
    common.write_json(folder / "receipt.json", {"identity": identity, "outer_part": part,
                      "worker": worker, "plan_sha256": plan["plan_sha256"], "selected": selected,
                      "outcomes": result.outcomes, "test_seconds": result.elapsed, "elapsed_seconds": elapsed})


def invoke(part, worker, folder):
    folder.mkdir()
    data = folder / ".coverage"
    cmd = [sys.executable, "-m", "coverage", "run", "--rcfile=" + common.RC,
           "-m", "tools.mfx_ci_v2_profile_runner", "child", part, worker, str(folder)]
    with (folder / "worker.log").open("w") as log:
        status = subprocess.run(cmd, env={**os.environ, "COVERAGE_FILE": str(data)},
                                stdout=log, stderr=subprocess.STDOUT, timeout=3300, check=False)
    if status.returncode:
        print((folder / "worker.log").read_text()[-12000:], flush=True)
        raise ValueError("V2_WORKER_FAILED:" + worker)
    receipt = common.read_json(folder / "receipt.json")
    receipt["coverage_sha256"] = common.hash_file(data)
    common.write_json(folder / "receipt.json", receipt)
    return receipt


def run(part):
    bench.require(part in bench.PARTS, "V2_PART")
    inventory, groups, identity, decision = inputs()
    root = bench.OUT.resolve()
    root.mkdir(exist_ok=True)
    if decision["mode"] == "v1":
        # A scheduling fallback, never a fallback after a failed test.
        subprocess.run([sys.executable, "-m", "coverage", "run", "--rcfile=" + common.RC,
                        "-m", "tools.mfx_ci_shard_benchmark", "run", part],
                       env={**os.environ, "COVERAGE_FILE": str(root / ".coverage")}, check=True)
        bench.seal()
        print("MFX_V2_V1_FALLBACK " + decision["reason"])
        return
    plan, loads = decision["plan"], decision["loads"]
    bins = plan["workers"][part]["bins"]
    quota = Path("/sys/fs/cgroup/cpu.max")
    budget = cpu.cpu_budget(len(os.sched_getaffinity(0)), quota.read_text().strip() if quota.is_file() else None)
    count = parallelism(budget, len(bins))
    workers = root / "worker-parts"
    workers.mkdir()
    started = time.perf_counter()
    with ThreadPoolExecutor(max_workers=count) as pool:
        pending = {w: pool.submit(invoke, part, w, workers / w) for w in bins}
        receipts = {w: f.result() for w, f in pending.items()}
    wall = time.perf_counter() - started
    merged = evidence.aggregate(plan, part, identity, receipts)
    paths = [workers / w / ".coverage" for w in bins]
    for w, data in zip(bins, paths, strict=True):
        bench.require(common.hash_file(data) == receipts[w]["coverage_sha256"], "V2_CHILD_COVERAGE")
    common.combine(paths, root / ".coverage")
    bench.require(bench.identity() == identity, "V2_PARENT_IDENTITY")
    outer = plan["outer"]
    parent = {"identity": identity, "part": part, "mode": "hybrid", "inventory": list(inventory),
              "groups": groups, "bins": outer, "estimated_ms": loads,
              "plan_sha256": bench.digest(["hybrid", groups, outer, loads]), "selected": outer[part],
              "hybrid_plan_sha256": plan["plan_sha256"], "wall_seconds": wall, "cpu_budget": budget,
              "worker_parallelism": count, "profile_sha256": profile.PROFILE_DIGEST, **merged}
    evidence.check_parent(parent, plan, part, identity, receipts)
    common.write_json(root / "receipt.json", parent)
    bench.seal()


def validate_parent(parent, plan, part, identity, receipts):
    evidence.check_parent(parent, plan, part, identity, receipts)
    bench.require(parent["profile_sha256"] == profile.PROFILE_DIGEST and
                  parent["worker_parallelism"] == parallelism(parent["cpu_budget"], len(receipts)),
                  "V2_PARENT_PROFILE_OR_CPU_DRIFT")


def verify(version, root):
    inventory, groups, identity, decision = inputs()
    bench.require(identity["python"] == version, "V2_VERIFY_PYTHON")
    if decision["mode"] == "v1":
        shadow.verify(version, root)
        return
    plan, loads = decision["plan"], decision["loads"]
    receipts, paths, children = {}, [], []
    for part in bench.PARTS:
        folder = root / f"mfx-shadow-{identity['attempt']}-{version}-{part}"
        parent = common.read_json(folder / "receipt.json")
        data = folder / ".coverage"
        bench.require(common.hash_file(data) == parent["coverage_sha256"], "V2_VERIFY_COVERAGE")
        bins = plan["workers"][part]["bins"]
        rows = {}
        for worker in bins:
            child_folder = folder / "worker-parts" / worker
            rows[worker] = common.read_json(child_folder / "receipt.json")
            child_data = child_folder / ".coverage"
            bench.require(common.hash_file(child_data) == rows[worker]["coverage_sha256"],
                          "V2_VERIFY_CHILD_COVERAGE")
            children.append(child_data)
        validate_parent(parent, plan, part, identity, rows)
        receipts[part] = parent
        paths.append(data)
    outcomes = selective.validate_receipts("hybrid", inventory, groups, identity, plan["outer"], loads, receipts)
    signature = common.signature(paths, "official-parent")
    bench.require(signature == common.signature(children, "official-child"), "V2_CHILD_PARENT_COVERAGE")
    # Preserve the existing A03 report and floor verification used by official downstream QA.
    Path(".ci-a03-coverage.json").write_bytes(Path("coverage-hybrid-official-parent.json").read_bytes())
    print("MFX_SHARD_SHADOW " + json.dumps({"identity": identity, "test_count": len(inventory),
          "outcomes_sha256": bench.digest(outcomes), "discovery_sha256": bench.digest(list(inventory)),
          "coverage_floor_verified": True, "independent_discovery_verified": True,
          "child_parent_coverage_equal": True, "coverage_sha256": bench.digest(signature),
          "schedule": {"mode": "rebalanced-v2", "profile_sha256": profile.PROFILE_DIGEST,
                       "plan_receipt_sha256": plan["plan_sha256"],
                       "selection_reason": decision["reason"]},
          "serial_equivalence_in_this_run": False, "acceptance_authority": False}, sort_keys=True))


if __name__ == "__main__":
    action = sys.argv[1]
    if action == "run":
        run(sys.argv[2])
    elif action == "child":
        child(sys.argv[2], sys.argv[3], Path(sys.argv[4]))
    elif action == "verify":
        verify(sys.argv[2], Path(sys.argv[3]))
    else:
        raise ValueError("V2_PROFILE_RUNNER_ACTION")
