"""Paired same-runner exact P528 canonical performance experiment."""
from __future__ import annotations
import argparse
import json
from pathlib import Path
import time
from unittest.mock import patch
from tools import mfx_ci_shard_benchmark as bench
from tools import mfx_ci_regression_profile as profiler
from mfx_research import p527_sim_catalog_suite as suite
import unittest


def run(module, mode, reference):
    inventory, groups = bench.discover()
    selected = profiler.selected_occurrences(inventory, groups, (module,))
    expected = [(k, inventory[k]) for k in selected]
    runner = unittest.TextTestRunner(verbosity=2,
        resultclass=lambda *args: bench.RecordedResult(*args, expected=expected))
    chosen = reference if mode == "reference" else suite._canonical
    started = time.perf_counter()
    with patch.object(suite, "_canonical", chosen):
        result = runner.run(unittest.TestSuite(test for _, test in expected))
    seconds = time.perf_counter() - started
    bench.require(result.wasSuccessful() and result.testsRun == len(selected)
                  and set(result.outcomes) == set(selected), "CANONICAL_BENCH_OUTCOMES")
    return {"mode": mode, "identity": bench.identity(), "selected": selected,
            "outcomes": result.outcomes, "seconds": seconds,
            "test_seconds": result.elapsed, "acceptance_authority": False}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("module")
    p.add_argument("output", type=Path)
    args = p.parse_args()
    # Discover first so the test-directory import path is established.
    bench.discover()
    from test_mfx_ci_canonical_performance import reference_canonical
    baseline = run(args.module, "reference", reference_canonical)
    candidate = run(args.module, "candidate", reference_canonical)
    bench.require(baseline["selected"] == candidate["selected"]
                  and baseline["outcomes"] == candidate["outcomes"]
                  and baseline["identity"] == candidate["identity"], "CANONICAL_BENCH_DRIFT")
    report = {"module": args.module, "baseline": baseline, "candidate": candidate,
              "acceptance_authority": False}
    args.output.write_text(json.dumps(report, sort_keys=True))
    print("MFX_CANONICAL_PAIRED " + json.dumps({
        "identity": baseline["identity"], "module": args.module,
        "count": len(baseline["selected"]),
        "reference_seconds": baseline["seconds"], "candidate_seconds": candidate["seconds"],
        "outcomes_sha256": bench.digest(baseline["outcomes"]),
        "report_sha256": bench.digest(report), "acceptance_authority": False}))


if __name__ == "__main__":
    main()
