"""Isolated paired 5-lane/8-lane benchmark, not an acceptance or scheduling gate."""
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import time
import unittest

from tools import mfx_ci_shard_benchmark as bench
from tools import mfx_ci_v2_hybrid_plan as cpu
from tools import mfx_ci_v2_hybrid_receipts as evidence
from tools import mfx_ci_v2_hybrid_runner as common
from tools import mfx_ci_v2_multilane_advisory as advisory
from tools import mfx_ci_v2_profile as profile
from tools import mfx_ci_v2_profile_runner as official
from tools import mfx_ci_v2_selective as selective

MODES = ("baseline", "multilane")
ROOT = Path("multilane-pair-out")


def adapt(inventory, groups, model):
    selected = [key for row in model["lanes"].values() for key in row["ids"]]
    bench.require(Counter(selected) == Counter(inventory), "MULTILANE_ADAPT_PARTITION")
    bench.require(model["lane_counts"] == [2, 2, 2, 2], "MULTILANE_ADAPT_CAPACITY")
    positions = {key: i for i, key in enumerate(inventory)}
    workers, outer = {}, {}
    for part in bench.PARTS:
        lanes = [model["lanes"][part + "/" + worker] for worker in ("0", "1")]
        bins = {str(i): sorted(row["ids"], key=positions.__getitem__) for i, row in enumerate(lanes)}
        bench.require(all(bins.values()), "MULTILANE_EMPTY_LANE")
        workers[part] = {"bins": bins, "estimated_ms": [row["load_ms"] for row in lanes]}
        outer[part] = sorted([key for ids in bins.values() for key in ids], key=positions.__getitem__)
    body = {"inventory": list(inventory), "groups": groups, "outer": outer,
            "workers": workers, "advisory_sha256": model["plan_sha256"],
            "module_blob": advisory.HOT_BLOB}
    return {**body, "plan_sha256": bench.digest(body), "acceptance_authority": False,
            "dispatch_authority": False}


def inputs(mode):
    bench.require(mode in MODES, "MULTILANE_MODE")
    inventory, groups = bench.discover()
    identity = bench.identity()
    baseline = profile.prepare(inventory, groups, identity)
    bench.require(baseline["mode"] == "hybrid", "MULTILANE_BASELINE_NOT_SELECTED")
    if mode == "baseline":
        return inventory, groups, identity, baseline["plan"], baseline["loads"]
    selective.check_split_eligibility(inventory, groups)
    record = profile.validate_profile(common.read_json(profile.PROFILE))
    weights, _ = profile.weights_for(list(inventory), groups, identity["python"], record)
    model = advisory.plan(list(inventory), groups, weights, (2, 2, 2, 2),
                          hot_blob=advisory.HOT_BLOB, fixture_verified=True)
    p = adapt(list(inventory), groups, model)
    loads = [max(p["workers"][part]["estimated_ms"]) for part in bench.PARTS]
    return inventory, groups, identity, p, loads


def child(mode, part, worker, folder):
    inventory, _, identity, p, _ = inputs(mode)
    selected = p["workers"][part]["bins"][worker]
    expected = [(key, inventory[key]) for key in selected]
    started = time.perf_counter()
    result = unittest.TextTestRunner(
        verbosity=2, resultclass=lambda *args: bench.RecordedResult(*args, expected=expected)
    ).run(unittest.TestSuite(test for _, test in expected))
    elapsed = time.perf_counter() - started
    bench.require(result.wasSuccessful() and result.testsRun == len(selected)
                  and set(result.outcomes) == set(result.started) == set(selected)
                  and bench.identity() == identity, "MULTILANE_CHILD_REGRESSION")
    common.write_json(folder / "receipt.json", {
        "identity": identity, "outer_part": part, "worker": worker,
        "plan_sha256": p["plan_sha256"], "selected": selected,
        "outcomes": result.outcomes, "test_seconds": result.elapsed, "elapsed_seconds": elapsed})


def invoke(mode, part, worker, folder):
    folder.mkdir()
    data = folder / ".coverage"
    command = [sys.executable, "-m", "coverage", "run", "--rcfile=" + common.RC,
               "-m", "tools.mfx_ci_v2_multilane_benchmark", "child", mode, part, worker, str(folder)]
    with (folder / "worker.log").open("w") as log:
        proc = subprocess.run(command, env={**os.environ, "COVERAGE_FILE": str(data)},
                              stdout=log, stderr=subprocess.STDOUT, timeout=3300, check=False)
    if proc.returncode:
        print((folder / "worker.log").read_text()[-12000:], flush=True)
        raise ValueError("MULTILANE_CHILD_FAILED:" + worker)
    row = common.read_json(folder / "receipt.json")
    row["coverage_sha256"] = common.hash_file(data)
    common.write_json(folder / "receipt.json", row)
    return row


def cpu_evidence():
    quota = Path("/sys/fs/cgroup/cpu.max")
    return cpu.cpu_budget(len(os.sched_getaffinity(0)), quota.read_text().strip() if quota.is_file() else None)


def mode_run(mode, part, root, budget):
    inventory, groups, identity, p, loads = inputs(mode)
    bins = p["workers"][part]["bins"]
    count = official.parallelism(budget, len(bins))
    bench.require(count == len(bins), "MULTILANE_INSUFFICIENT_CPU")
    folder = root / mode
    folder.mkdir()
    workers = folder / "worker-parts"
    workers.mkdir()
    started = time.perf_counter()
    with ThreadPoolExecutor(max_workers=count) as pool:
        pending = {w: pool.submit(invoke, mode, part, w, workers / w) for w in bins}
        rows = {w: f.result() for w, f in pending.items()}
    wall = time.perf_counter() - started
    merged = evidence.aggregate(p, part, identity, rows)
    paths = [workers / w / ".coverage" for w in bins]
    for w, data in zip(bins, paths, strict=True):
        bench.require(common.hash_file(data) == rows[w]["coverage_sha256"], "MULTILANE_CHILD_HASH")
    common.combine(paths, folder / ".coverage")
    bench.require(bench.identity() == identity and cpu_evidence() == budget, "MULTILANE_RUN_IDENTITY")
    parent = {"identity": identity, "part": part, "mode": "hybrid", "inventory": list(inventory),
              "groups": groups, "bins": p["outer"], "estimated_ms": loads,
              "plan_sha256": bench.digest(["hybrid", groups, p["outer"], loads]),
              "selected": p["outer"][part], "hybrid_plan_sha256": p["plan_sha256"],
              "wall_seconds": wall, "cpu_budget": budget, "worker_parallelism": count,
              "coverage_sha256": common.hash_file(folder / ".coverage"), **merged}
    evidence.check_parent(parent, p, part, identity, rows)
    common.write_json(folder / "receipt.json", parent)


def pair(part):
    bench.require(part in bench.PARTS, "MULTILANE_PART")
    identity = bench.identity()
    budget = cpu_evidence()
    bench.require(official.parallelism(budget, 2) == 2, "MULTILANE_PAIR_CPU")
    order = MODES if (int(part) + (identity["python"] == "3.12")) % 2 == 0 else MODES[::-1]
    root = ROOT.resolve()
    root.mkdir()
    for mode in order:
        mode_run(mode, part, root, budget)
    common.write_json(root / "pair.json", {"identity": identity, "part": part,
        "cpu_budget": budget, "order": list(order), "acceptance_authority": False})


def raw_arcs(path):
    with sqlite3.connect("file:" + str(path.resolve()) + "?mode=ro", uri=True) as db:
        bench.require(db.execute("pragma integrity_check").fetchone() == ("ok",), "MULTILANE_SQLITE")
        return set(db.execute("select file.path, context.context, arc.fromno, arc.tono from arc "
                              "join file on arc.file_id=file.id join context on arc.context_id=context.id"))


def compare(version, root):
    reports, signatures, arcs, times = {}, {}, {}, {}
    for mode in MODES:
        inventory, groups, identity, p, loads = inputs(mode)
        bench.require(version == identity["python"], "MULTILANE_COMPARE_PYTHON")
        receipts, parents, children = {}, [], []
        union = set()
        for part in bench.PARTS:
            pair_root = root / f"mfx-multilane-pair-{identity['attempt']}-{version}-{part}"
            meta = common.read_json(pair_root / "pair.json")
            order = MODES if (int(part) + (version == "3.12")) % 2 == 0 else MODES[::-1]
            bench.require(meta["identity"] == identity and meta["part"] == part
                          and meta["order"] == list(order) and meta["acceptance_authority"] is False,
                          "MULTILANE_PAIR_IDENTITY")
            folder = pair_root / mode
            parent = common.read_json(folder / "receipt.json")
            parent_path = folder / ".coverage"
            bench.require(common.hash_file(parent_path) == parent["coverage_sha256"]
                          and parent["cpu_budget"] == meta["cpu_budget"]
                          and parent["worker_parallelism"] == official.parallelism(meta["cpu_budget"], len(p["workers"][part]["bins"]))
                          == len(p["workers"][part]["bins"]), "MULTILANE_PARENT_EVIDENCE")
            rows, child_arcs = {}, set()
            for worker in p["workers"][part]["bins"]:
                wfolder = folder / "worker-parts" / worker
                rows[worker] = common.read_json(wfolder / "receipt.json")
                path = wfolder / ".coverage"
                bench.require(common.hash_file(path) == rows[worker]["coverage_sha256"], "MULTILANE_CHILD_EVIDENCE")
                child_arcs |= raw_arcs(path)
                children.append(path)
            evidence.check_parent(parent, p, part, identity, rows)
            bench.require(raw_arcs(parent_path) == child_arcs, "MULTILANE_RAW_PARENT_CHILD")
            union |= child_arcs
            receipts[part] = parent
            parents.append(parent_path)
        reports[mode] = selective.validate_receipts("hybrid", inventory, groups, identity, p["outer"], loads, receipts)
        signatures[mode] = common.signature(parents, "multilane-" + mode)
        bench.require(signatures[mode] == common.signature(children, "multilane-child-" + mode),
                      "MULTILANE_COVERAGE_PARENT_CHILD")
        arcs[mode] = union
        times[mode] = [receipts[part]["wall_seconds"] for part in bench.PARTS]
    bench.require(reports["baseline"] == reports["multilane"]
                  and signatures["baseline"] == signatures["multilane"]
                  and arcs["baseline"] == arcs["multilane"], "MULTILANE_PARITY_DRIFT")
    result = {"identity": identity, "test_count": len(inventory), "discovery_sha256": bench.digest(list(inventory)),
              "outcomes_sha256": bench.digest(reports["baseline"]), "coverage_sha256": bench.digest(signatures["baseline"]),
              "raw_arcs_sha256": bench.digest(sorted(arcs["baseline"])), "raw_arc_count": len(arcs["baseline"]),
              "wall_seconds": times, "critical_seconds": {mode: max(times[mode]) for mode in MODES},
              "all_outcomes_equal": True, "exact_coverage_equal": True, "raw_arcs_equal": True,
              "acceptance_authority": False}
    common.write_json(Path("multilane-comparison.json"), result)
    print("MFX_MULTILANE_PAIRED " + json.dumps(result, sort_keys=True), flush=True)


if __name__ == "__main__":
    action = sys.argv[1]
    if action == "pair":
        pair(sys.argv[2])
    elif action == "child":
        child(sys.argv[2], sys.argv[3], sys.argv[4], Path(sys.argv[5]))
    elif action == "compare":
        compare(sys.argv[2], Path(sys.argv[3]))
    elif action == "preflight":
        for mode in MODES:
            inv, _, ident, p, loads = inputs(mode)
            print(json.dumps({"mode": mode, "identity": ident, "inventory": len(inv),
                  "loads": loads, "plan_sha256": p["plan_sha256"], "acceptance_authority": False}))
    else:
        raise ValueError("MULTILANE_ACTION")
