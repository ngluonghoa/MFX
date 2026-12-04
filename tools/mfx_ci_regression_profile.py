"""Targeted CPU diagnostics on unchanged regression occurrences; no test waiver."""
from __future__ import annotations
import argparse
import cProfile
import json
from pathlib import Path
import pstats
import time
import unittest
from tools import mfx_ci_shard_benchmark as bench

TARGETS = ("test_mfx_p647_sim_rolling_schedule_plan",
           "test_mfx_p797_sim_validation_cohort_transition",
           "test_mfx_p867_sim_holdout_observation_age")


def selected_occurrences(inventory, groups, modules):
    bench.require(bool(modules) and len(modules) == len(set(modules))
                  and set(modules) <= set(groups), "PROFILE_TARGETS")
    assigned = [key for m in modules for key in groups[m]]
    bench.require(bool(assigned) and len(assigned) == len(set(assigned))
                  and set(assigned) <= set(inventory), "PROFILE_OCCURRENCES")
    return [key for key in inventory if key in set(assigned)]


def profile(modules, output):
    inventory, groups = bench.discover()
    selected = selected_occurrences(inventory, groups, modules)
    expected = [(k, inventory[k]) for k in selected]
    profiler = cProfile.Profile()
    runner = unittest.TextTestRunner(verbosity=2,
        resultclass=lambda *args: bench.RecordedResult(*args, expected=expected))
    started = time.perf_counter()
    result = profiler.runcall(runner.run,
        unittest.TestSuite(test for _, test in expected))
    elapsed = time.perf_counter() - started
    bench.require(result.wasSuccessful() and result.testsRun == len(selected)
                  and set(result.outcomes) == set(selected), "PROFILE_OUTCOMES")
    stats = pstats.Stats(profiler).stats
    rows = [{"file": str(Path(file).name), "line": line, "function": name,
             "primitive_calls": cc, "total_calls": nc,
             "self_seconds": tt, "cumulative_seconds": ct}
            for (file, line, name), (cc, nc, tt, ct, _) in stats.items()]
    report = {"identity": bench.identity(), "modules": list(modules),
              "selected": selected, "outcomes": result.outcomes,
              "test_seconds": result.elapsed, "profiled_elapsed_seconds": elapsed,
              "top_self": sorted(rows, key=lambda r: -r["self_seconds"])[:40],
              "top_cumulative": sorted(rows, key=lambda r: -r["cumulative_seconds"])[:40],
              "instrumentation_overhead_included": True, "acceptance_authority": False}
    output.write_text(json.dumps(report, sort_keys=True))
    print("MFX_REGRESSION_PROFILE " + json.dumps({
        "identity": report["identity"], "modules": list(modules),
        "count": len(selected), "outcomes_sha256": bench.digest(result.outcomes),
        "report_sha256": bench.digest(report),
        "profiled_elapsed_seconds": elapsed, "acceptance_authority": False}))


def main():
    p = argparse.ArgumentParser()
    p.add_argument("output", type=Path)
    p.add_argument("modules", nargs="+", choices=TARGETS)
    args = p.parse_args()
    profile(args.modules, args.output)


if __name__ == "__main__":
    main()
