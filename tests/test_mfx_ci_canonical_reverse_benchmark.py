"""Regression tests for diagnostic pairing order and fail-closed drift."""
import unittest

from tools.mfx_ci_canonical_reverse_benchmark import reverse_pair


class CanonicalReverseBenchmarkTests(unittest.TestCase):
    def test_candidate_first_pair_preserves_exact_evidence(self):
        calls = []
        def run(module, mode, reference):
            calls.append((module, mode, reference))
            return {"mode": mode, "identity": {"sha": "exact"},
                    "selected": ["one"], "outcomes": {"one": "success"},
                    "seconds": 2 if mode == "candidate" else 3}
        report = reverse_pair("module", "oracle", run)
        self.assertEqual(calls, [("module", "candidate", "oracle"),
                                 ("module", "reference", "oracle")])
        self.assertEqual(report["order"], ["candidate", "reference"])
        self.assertEqual(report["baseline"]["seconds"], 3)
        self.assertEqual(report["candidate"]["seconds"], 2)
        self.assertFalse(report["acceptance_authority"])

    def test_rejects_selection_outcome_identity_and_mode_drift(self):
        for field, wrong in (("selected", ["other"]),
                             ("outcomes", {"one": "failure"}),
                             ("identity", {"sha": "other"}),
                             ("mode", "candidate")):
            def run(module, mode, reference):
                row = {"mode": mode, "identity": {"sha": "exact"},
                       "selected": ["one"], "outcomes": {"one": "success"}}
                if mode == "reference":
                    row[field] = wrong
                return row
            with self.subTest(field=field):
                with self.assertRaisesRegex(Exception, "CANONICAL_REVERSE_BENCH_DRIFT"):
                    reverse_pair("module", None, run)


if __name__ == "__main__":
    unittest.main()
