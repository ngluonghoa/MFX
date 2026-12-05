"""Targeted exact-source CPU diagnostic; never regression or acceptance authority."""
from __future__ import annotations

import argparse
import cProfile
import json
from pathlib import Path
import pstats
import subprocess
import time
import unittest

TARGET = ("test_mfx_p667_sim_multi_horizon_study.SimMultiHorizonStudyTests."
          "test_p686_verified_maturation_append_matches_full_rebuild_and_rejects_forged_history#1")
SOURCE_PINS = {
    "tests/test_mfx_p667_sim_multi_horizon_study.py": "ce309ece793c7ab3c2921d7828c900e74a5a5261",
    "mfx_research/p527_sim_catalog_suite.py": "d0190158ff6c43b3aec5c6d88ec30d040769b115",
}


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def select(inventory, groups, target):
    require(target == TARGET and len(inventory) == len(set(inventory)), "DEEP_PROFILE_TARGET")
    module = TARGET.split(".", 1)[0]
    require(module in groups and len(groups[module]) == 20 and
            len(set(groups[module])) == 20 and groups[module].count(target) == 1 and
            set(groups[module]) <= set(inventory), "DEEP_PROFILE_INVENTORY")
    require(sum(ids.count(target) for ids in groups.values()) == 1, "DEEP_PROFILE_DUPLICATE")
    return [target]


def profile_rows(stats, root):
    rows = []
    for (filename, line, function), (cc, nc, tt, ct, _) in stats.items():
        path = Path(filename)
        if path.is_absolute():
            try:
                filename = path.relative_to(root).as_posix()
            except ValueError:
                filename = "external/" + path.name
        rows.append({"file": filename, "line": line, "function": function,
                     "primitive_calls": cc, "total_calls": nc,
                     "self_seconds": tt, "cumulative_seconds": ct})
    return sorted(rows, key=lambda x: (-x["self_seconds"], x["file"], x["line"], x["function"]))


def run(output):
    from tools import mfx_ci_shard_benchmark as bench
    from tools import mfx_ci_v2_selective as selective
    identity = bench.identity()
    for path, pin in SOURCE_PINS.items():
        require(subprocess.check_output(["git", "hash-object", path], text=True).strip() == pin,
                "DEEP_PROFILE_SOURCE_DRIFT:" + path)
    inventory, groups = bench.discover()
    selective.check_split_eligibility(inventory, groups)
    selected = select(list(inventory), groups, TARGET)
    expected = [(k, inventory[k]) for k in selected]
    runner = unittest.TextTestRunner(verbosity=2,
        resultclass=lambda *args: bench.RecordedResult(*args, expected=expected))
    profiler = cProfile.Profile()
    started = time.perf_counter()
    result = profiler.runcall(runner.run, unittest.TestSuite(t for _, t in expected))
    wall = time.perf_counter() - started
    require(result.wasSuccessful() and result.testsRun == len(selected) and
            set(result.outcomes) == set(result.started) == set(selected), "DEEP_PROFILE_OUTCOMES")
    require(bench.identity() == identity, "DEEP_PROFILE_IDENTITY_DRIFT")
    rows = profile_rows(pstats.Stats(profiler).stats, Path.cwd())
    report = {"identity": identity, "source_pins": SOURCE_PINS, "selected": selected,
              "outcomes": result.outcomes, "test_seconds": result.elapsed,
              "profiled_wall_seconds": wall, "top_self": rows[:40],
              "top_cumulative": sorted(rows, key=lambda r: -r["cumulative_seconds"])[:40],
              "canonical_rows": [r for r in rows if r["file"].endswith("p527_sim_catalog_suite.py") and
                                 r["function"] in ("_canonical", "_fingerprint", "<listcomp>")],
              "instrumentation_overhead_included": True, "acceptance_authority": False}
    output.write_text(json.dumps(report, sort_keys=True))
    print("MFX_V2_DEEP_PROFILE " + json.dumps({"identity": identity, "test_count": len(selected),
          "outcomes_sha256": bench.digest(result.outcomes), "report_sha256": bench.digest(report),
          "profiled_wall_seconds": wall, "top_self": report["top_self"][:10],
          "canonical_rows": report["canonical_rows"], "acceptance_authority": False}, sort_keys=True))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    run(args.output)


if __name__ == "__main__":
    main()
