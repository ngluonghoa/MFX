"""Same-runner isolated P686 timing probe, without changing tracked research source."""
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

TARGET = "test_mfx_p667_sim_multi_horizon_study.SimMultiHorizonStudyTests.test_p686_verified_maturation_append_matches_full_rebuild_and_rejects_forged_history"
SOURCE_PINS = {
    "mfx_research/p527_sim_catalog_suite.py": "d0190158ff6c43b3aec5c6d88ec30d040769b115",
    "tests/test_mfx_p667_sim_multi_horizon_study.py": "ce309ece793c7ab3c2921d7828c900e74a5a5261",
}


def run(mode, destination):
    bench.require(mode in ("baseline", "candidate"), "STREAM_MODE")
    for path, expected in SOURCE_PINS.items():
        bench.require(subprocess.check_output(["git", "hash-object", path], text=True).strip() == expected,
                      "STREAM_SOURCE_DRIFT")
    inventory, _ = bench.discover()
    targets = [(key, test) for key, test in inventory.items() if test.id() == TARGET]
    bench.require(len(targets) == 1, "STREAM_TARGET")
    identity = bench.identity()
    original = suite._fingerprint
    aliases = [(module, name) for key, module in list(sys.modules.items())
               if module is not None and (key.startswith("mfx_research.") or
                                          key == "test_mfx_p667_sim_multi_horizon_study")
               for name, value in list(vars(module).items()) if value is original]
    bench.require(any(module is suite and name == "_fingerprint" for module, name in aliases), "STREAM_ALIAS")
    alias_names = sorted(module.__name__ + "." + name for module, name in aliases)
    with ExitStack() as stack:
        if mode == "candidate":
            for module, name in aliases:
                stack.enter_context(patch.object(module, name, stream.fingerprint))
        started = time.perf_counter()
        result = unittest.TextTestRunner(
            verbosity=2, resultclass=lambda *args: bench.RecordedResult(*args, expected=targets)
        ).run(unittest.TestSuite(test for _, test in targets))
        elapsed = time.perf_counter() - started
    bench.require(result.wasSuccessful() and result.testsRun == 1 and
                  set(result.outcomes) == {targets[0][0]}, "STREAM_TARGET_OUTCOME")
    bench.require(bench.identity() == identity, "STREAM_IDENTITY_DRIFT")
    record = {"identity": identity, "mode": mode, "target": TARGET, "outcomes": result.outcomes,
              "aliases": alias_names, "wall_seconds": elapsed, "acceptance_authority": False}
    destination.write_text(json.dumps(record, sort_keys=True))
    print("MFX_V2_STREAM_PHASE " + json.dumps(record, sort_keys=True))


def compare(root):
    a, b = (json.loads((root / (m + ".json")).read_text()) for m in ("baseline", "candidate"))
    bench.require(a["mode"] == "baseline" and b["mode"] == "candidate" and
                  a["identity"] == b["identity"] == bench.identity() and
                  a["target"] == b["target"] == TARGET and a["outcomes"] == b["outcomes"] and
                  a["aliases"] == b["aliases"], "STREAM_PAIR_DRIFT")
    print("MFX_V2_STREAM_PAIRED " + json.dumps({"identity": a["identity"],
          "baseline_seconds": a["wall_seconds"], "candidate_seconds": b["wall_seconds"],
          "outcomes_sha256": bench.digest(a["outcomes"]), "alias_count": len(a["aliases"]),
          "acceptance_authority": False}, sort_keys=True))


if __name__ == "__main__":
    if sys.argv[1] == "compare":
        compare(Path(sys.argv[2]))
    else:
        run(sys.argv[1], Path(sys.argv[2]))
