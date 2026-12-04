"""Independent candidate-first paired canonical diagnostic; no acceptance authority."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from tools import mfx_ci_canonical_benchmark as forward
from tools import mfx_ci_shard_benchmark as bench


def reverse_pair(module, reference, runner=None):
    runner = forward.run if runner is None else runner
    candidate = runner(module, "candidate", reference)
    baseline = runner(module, "reference", reference)
    bench.require(
        candidate["selected"] == baseline["selected"]
        and candidate["outcomes"] == baseline["outcomes"]
        and candidate["identity"] == baseline["identity"]
        and candidate["mode"] == "candidate"
        and baseline["mode"] == "reference",
        "CANONICAL_REVERSE_BENCH_DRIFT",
    )
    return {"module": module, "order": ["candidate", "reference"],
            "baseline": baseline, "candidate": candidate,
            "acceptance_authority": False}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("module")
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    bench.discover()
    from test_mfx_ci_canonical_performance import reference_canonical
    report = reverse_pair(args.module, reference_canonical)
    args.output.write_text(json.dumps(report, sort_keys=True))
    baseline, candidate = report["baseline"], report["candidate"]
    print("MFX_CANONICAL_REVERSE_PAIRED " + json.dumps({
        "identity": baseline["identity"], "module": args.module,
        "order": report["order"], "count": len(baseline["selected"]),
        "reference_seconds": baseline["seconds"],
        "candidate_seconds": candidate["seconds"],
        "outcomes_sha256": bench.digest(baseline["outcomes"]),
        "report_sha256": bench.digest(report), "acceptance_authority": False,
    }))


if __name__ == "__main__":
    main()
