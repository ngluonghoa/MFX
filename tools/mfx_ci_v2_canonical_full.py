"""Isolated full-suite stream comparison; no production source or acceptance changes."""
from contextlib import ExitStack
import json
from pathlib import Path
import subprocess
import sys
import time
import unittest
from unittest.mock import patch

from mfx_research import p527_sim_catalog_suite as suite
from tools import mfx_ci_shard_benchmark as bench
from tools import mfx_ci_v2_canonical_stream as stream
from tools import mfx_ci_v2_canonical_stream_probe as probe
from tools import mfx_ci_v2_hybrid_runner as common
from tools import mfx_ci_v2_selective as selective

MODES = ("baseline", "candidate")


def aliases(modules, original):
    """Snapshot exact loaded aliases by object identity, not name heuristics."""
    result = []
    for key, module in sorted(modules.items()):
        if module is None or not (key.startswith("mfx_research.") or key.startswith("test_")):
            continue
        for name, value in sorted(vars(module).items()):
            if value is original:
                result.append((module, name))
    return result


def source_guard():
    for path, expected in probe.SOURCE_PINS.items():
        bench.require(subprocess.check_output(["git", "hash-object", path], text=True).strip() == expected,
                      "STREAM_FULL_SOURCE_DRIFT")


def inputs():
    source_guard()
    inventory, groups = bench.discover()
    identity = bench.identity()
    bins, loads = selective.plan_for("baseline", inventory, groups, identity, Path("."))
    original = suite._fingerprint
    targets = aliases(dict(sys.modules), original)
    bench.require(any(module is suite and name == "_fingerprint" for module, name in targets),
                  "STREAM_FULL_ALIAS")
    names = [module.__name__ + "." + name for module, name in targets]
    bench.require(len(names) == len(set(names)), "STREAM_FULL_DUPLICATE_ALIAS")
    return inventory, groups, identity, bins, loads, targets, names


def run(mode, part):
    bench.require(mode in MODES and part in bench.PARTS, "STREAM_FULL_MODE")
    inventory, groups, identity, bins, loads, targets, names = inputs()
    selected = bins[part]
    expected = [(k, inventory[k]) for k in selected]
    with ExitStack() as stack:
        if mode == "candidate":
            for module, name in targets:
                stack.enter_context(patch.object(module, name, stream.fingerprint))
        started = time.perf_counter()
        result = unittest.TextTestRunner(
            verbosity=2, resultclass=lambda *args: bench.RecordedResult(*args, expected=expected)
        ).run(unittest.TestSuite(test for _, test in expected))
        elapsed = time.perf_counter() - started
    bench.require(result.wasSuccessful() and result.testsRun == len(selected) and
                  set(result.outcomes) == set(result.started) == set(selected), "STREAM_FULL_OUTCOME")
    bench.require(bench.identity() == identity, "STREAM_FULL_IDENTITY")
    source_guard()
    record = {"identity": identity, "mode": mode, "part": part, "inventory": list(inventory),
              "groups": groups, "bins": bins, "estimated_ms": loads,
              "plan_sha256": bench.digest([mode, groups, bins, loads]), "selected": selected,
              "outcomes": result.outcomes, "test_seconds": result.elapsed,
              "elapsed_seconds": elapsed, "aliases": names}
    bench.OUT.mkdir(exist_ok=True)
    common.write_json(bench.OUT / "receipt.json", record)


def validate(mode, inventory, groups, identity, bins, loads, names, receipts):
    bench.require(all(r.get("aliases") == names for r in receipts.values()), "STREAM_FULL_ALIAS_DRIFT")
    return selective.validate_receipts(mode, inventory, groups, identity, bins, loads, receipts)


def compare(version, root):
    inventory, groups, identity, bins, loads, _, names = inputs()
    bench.require(identity["python"] == version, "STREAM_FULL_PYTHON")
    outcomes, signatures, elapsed = {}, {}, {}
    for mode in MODES:
        receipts, paths = {}, []
        for part in bench.PARTS:
            folder = root / f"mfx-v2-stream-full-{mode}-{identity['attempt']}-{version}-{part}"
            receipt = common.read_json(folder / "receipt.json")
            data = folder / ".coverage"
            bench.require(common.hash_file(data) == receipt["coverage_sha256"], "STREAM_FULL_COVERAGE_HASH")
            receipts[part] = receipt
            paths.append(data)
        outcomes[mode] = validate(mode, inventory, groups, identity, bins, loads, names, receipts)
        signatures[mode] = common.signature(paths, "stream-" + mode)
        elapsed[mode] = [receipts[p]["elapsed_seconds"] for p in bench.PARTS]
    bench.require(outcomes["baseline"] == outcomes["candidate"], "STREAM_FULL_OUTCOME_DRIFT")
    bench.require(signatures["baseline"] == signatures["candidate"], "STREAM_FULL_COVERAGE_DRIFT")
    print("MFX_V2_STREAM_FULL_PAIRED " + json.dumps({"identity": identity, "test_count": len(inventory),
          "discovery_sha256": bench.digest(list(inventory)), "outcomes_sha256": bench.digest(outcomes["baseline"]),
          "coverage_sha256": bench.digest(signatures["baseline"]), "aliases_sha256": bench.digest(names),
          "alias_count": len(names), "wall_seconds": elapsed, "exact_outcomes_equal": True,
          "exact_coverage_equal": True, "acceptance_authority": False,
          "integration_evidence": False}, sort_keys=True))


if __name__ == "__main__":
    action = sys.argv[1]
    if action == "run":
        run(sys.argv[2], sys.argv[3])
    elif action == "compare":
        compare(sys.argv[2], Path(sys.argv[3]))
    elif action == "preflight":
        inventory, _, identity, bins, _, _, names = inputs()
        print("MFX_V2_STREAM_FULL_PREFLIGHT " + json.dumps({"identity": identity, "test_count": len(inventory),
              "discovery_sha256": bench.digest(list(inventory)), "counts": {p: len(v) for p, v in bins.items()},
              "aliases_sha256": bench.digest(names), "alias_count": len(names),
              "acceptance_authority": False}, sort_keys=True))
    else:
        raise ValueError("STREAM_FULL_ACTION")
