"""Hermetic rolling-history intake tests; zero checkpoint credit."""
from copy import deepcopy
from pathlib import Path
import unittest
from unittest.mock import patch

from tools import mfx_ci_adaptive_history as history
from tools import mfx_ci_shard_benchmark as bench


def source(run="1", sha="a", attempt="1"):
    weights = {"a": 100, "b": 200}
    record = {"discovery_sha256": "1" * 64, "outcomes_sha256": "2" * 64,
              "weights_sha256": bench.digest(weights), "weights": weights}
    return {"sha": sha * 40, "tree": "b" * 40, "run": run, "attempt": attempt,
            "versions": {v: deepcopy(record) for v in ("3.11", "3.12")}}


class TestAdaptiveHistory(unittest.TestCase):
    def test_version_specific_rolling_and_provenance(self):
        sources = [source("1", "a"), source("2", "c"), source("3", "d")]
        samples = [{"a": 100}, {"a": 300}, {"a": 200}, {"a": 500},
                   {"a": 900, "b": 50}, {"a": 700}]
        with patch.object(history.adaptive, "read_evidence",
                          return_value=({"0": {}}, {})) as read, patch.object(
                              history.adaptive, "profile_sample", side_effect=samples):
            result = history.build_candidate(sources, Path("root"), {"a": 10, "b": 20})
        self.assertEqual(read.call_count, 6)
        self.assertEqual(read.call_args_list[2].args[0], Path("root/2/1"))
        self.assertEqual(result["versions"]["3.11"]["module_milliseconds"], {"a": 200, "b": 50})
        self.assertEqual(result["versions"]["3.12"]["module_milliseconds"], {"a": 500, "b": 20})
        self.assertEqual(result["versions"]["3.11"]["sample_counts"], {"a": 3, "b": 1})
        self.assertEqual(result["versions"]["3.12"]["sample_counts"], {"a": 3, "b": 0})
        self.assertFalse(result["publication_authority"])
        self.assertFalse(result["acceptance_authority"])
        self.assertFalse(result["source_native_status_verified_here"])
        self.assertEqual([r["run"] for r in result["sources"]], ["1", "2", "3"])

    def test_duplicate_or_unsorted_run_rejected_before_reads(self):
        for sources in ([source(), source("1", "c")],
                        [source("2"), source("1", "c")]):
            with patch.object(history.adaptive, "read_evidence") as read:
                with self.assertRaisesRegex(ValueError, "RUN_ORDER_OR_DUPLICATE"):
                    history.build_candidate(sources, Path("."), {"a": 1})
                read.assert_not_called()

    def test_duplicate_checkout_rejected(self):
        with self.assertRaisesRegex(ValueError, "DUPLICATE_CHECKOUT"):
            history.build_candidate([source(), source("2")], Path("."), {"a": 1})

    def test_wrong_weight_digest_rejected(self):
        s = source()
        s["versions"]["3.11"]["weights"]["a"] = 900
        with self.assertRaisesRegex(ValueError, "WEIGHT_DIGEST"):
            history.validate_descriptor(s)

    def test_missing_python_rejected(self):
        s = source()
        del s["versions"]["3.12"]
        with self.assertRaisesRegex(ValueError, "VERSION_INVENTORY"):
            history.validate_descriptor(s)

    def test_invalid_source_id_rejected(self):
        for invalid in ("0", "01", "../1", True):
            with self.assertRaisesRegex(ValueError, "SOURCE_IDENTITY"):
                history.validate_descriptor(source(invalid))

    def test_partial_history_does_not_emit_candidate(self):
        with patch.object(history.adaptive, "read_evidence",
                          side_effect=FileNotFoundError("missing receipt")):
            with self.assertRaises(FileNotFoundError):
                history.build_candidate([source()], Path("."), {"a": 1})

    def test_max_history_and_invalid_fallback(self):
        with self.assertRaisesRegex(ValueError, "HISTORY_COUNT"):
            history.build_candidate([source()] * 6, Path("."), {"a": 1})
        with self.assertRaisesRegex(ValueError, "FALLBACK_INVALID"):
            history.build_candidate([source()], Path("."), {"a": True})
