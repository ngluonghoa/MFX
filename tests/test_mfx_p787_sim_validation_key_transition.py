"""Regression tests for key-local cross-run synthetic validation diagnostics."""
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from mfx_research import p787_sim_validation_key_transition as diagnostic
from mfx_research.unified_modes import MfxMode


class TestKeyTransition(unittest.TestCase):
    def test_p787_full_report_must_match_supplied_artifact(self):
        args = (None,) * 14
        report = object()
        with patch.object(diagnostic, "_decode_artifact"), patch.object(
                diagnostic, "compute_integrated_validation", return_value=report) as rebuild, patch.object(
                diagnostic, "_manifest", return_value={"a": 1}):
            self.assertIs(diagnostic._verified_run(MfxMode.VALIDATION, b'{"a":1}', args), report)
            rebuild.assert_called_once_with(*args)
            with self.assertRaisesRegex(ValueError, "P787_EXACT_ARTIFACT"):
                diagnostic._verified_run(MfxMode.VALIDATION, b'{"a":2}', args)
            with self.assertRaisesRegex(ValueError, "P787_EXACT_RUN"):
                diagnostic._verified_run(MfxMode.VALIDATION, b'{"a":1}', args[:-1])

    def test_p788_scope_changes_distinguish_window_from_development_design(self):
        freeze = SimpleNamespace(receipt_sha256="f", development_archive_sha256="a",
                                 development_design_sha256="d", development_plan_sha256="p",
                                 template_sha256="t", window=SimpleNamespace(window_sha256="w"))
        left = SimpleNamespace(later_archive_sha256="l", holdout_plan_sha256="h")
        right = SimpleNamespace(later_archive_sha256="m", holdout_plan_sha256="h")
        result = diagnostic._scope_changes((left, freeze), (right, freeze))
        self.assertTrue(result["development_design"]["same"])
        self.assertTrue(result["holdout_window"]["same"])
        self.assertFalse(result["holdout_archive"]["same"])

    def test_p789_union_keeps_new_removed_and_shared_horizons(self):
        from mfx_research.p717_sim_holdout_comparison import SimComparisonKey
        a, b, c = (SimComparisonKey("B4", "ENTRY_LONG_CANDIDATE", h) for h in (1, 3, 5))
        row = SimpleNamespace
        pairs = diagnostic._key_pairs((row(key=a), row(key=b)), (row(key=b), row(key=c)))
        self.assertEqual(tuple(p[0] for p in pairs), (a, b, c))
        self.assertIsNone(pairs[0][2])
        self.assertIsNone(pairs[2][1])
        with self.assertRaisesRegex(ValueError, "P789_DUPLICATE"):
            diagnostic._key_pairs((row(key=a), row(key=a)), ())
        with self.assertRaisesRegex(ValueError, "P789_LABEL_ROLE"):
            diagnostic._key_pairs((row(key=a),), (row(key=SimComparisonKey("B4", "ENTRY_SHORT_CANDIDATE", 1)),))

    def test_p790_missing_key_is_not_an_empty_or_absent_period(self):
        row = SimpleNamespace(support=SimpleNamespace(development_status="ABSENT",
                                                     holdout_status="EMPTY"))
        result = diagnostic._support_pair(None, row)
        self.assertEqual(result["development"], {"previous": "NOT_IN_RUN", "current": "ABSENT"})
        self.assertEqual(result["holdout"], {"previous": "NOT_IN_RUN", "current": "EMPTY"})

    def test_p791_counts_distinguish_missing_from_observed_zero(self):
        counts = SimpleNamespace(**dict(zip(diagnostic._COUNT_FIELDS, (2, 1, 1, 1, 0, 0, 1))))
        zero = SimpleNamespace(**dict.fromkeys(diagnostic._COUNT_FIELDS, 0))
        a = SimpleNamespace(support=SimpleNamespace(development=counts, holdout=None))
        b = SimpleNamespace(support=SimpleNamespace(development=zero, holdout=zero))
        result = diagnostic._count_pair(a, b)
        self.assertEqual(result["development"]["delta"]["selected"], -2)
        self.assertIsNone(result["holdout"]["previous"])
        self.assertIsNone(result["holdout"]["delta"])
        self.assertEqual(result["holdout"]["current"]["selected"], 0)

    def test_p792_frequency_contrast_preserves_exact_signed_fraction_and_missing(self):
        from mfx_research.p717_sim_holdout_comparison import SimSignedFraction
        a = SimpleNamespace(frequency_delta=SimSignedFraction(-1, 3))
        b = SimpleNamespace(frequency_delta=SimSignedFraction(1, 6))
        self.assertEqual(diagnostic._frequency_pair(a, b)["delta"], (1, 2))
        self.assertIsNone(diagnostic._frequency_pair(None, b)["delta"])
        self.assertEqual(diagnostic._frequency_pair(b, b)["delta"], (0, 1))

    def test_p793_magnitude_contrasts_do_not_conflate_mean_median_or_absence(self):
        from mfx_research.p717_sim_holdout_comparison import SimSignedFraction
        a = SimpleNamespace(magnitude=SimpleNamespace(mean_delta=SimSignedFraction(1, 5),
                                                       median_delta=None))
        b = SimpleNamespace(magnitude=SimpleNamespace(mean_delta=SimSignedFraction(2, 5),
                                                       median_delta=SimSignedFraction(0, 1)))
        result = diagnostic._magnitude_pair(a, b)
        self.assertEqual(result["mean_delta"]["delta"], (1, 5))
        self.assertIsNone(result["median_delta"]["delta"])
        self.assertEqual(result["median_delta"]["current"], (0, 1))

    def test_p794_caveat_changes_do_not_treat_removed_key_as_resolved(self):
        a = SimpleNamespace(support_caveats=("A", "B"), deletion_stability=SimpleNamespace(status="UNSUPPORTED"))
        b = SimpleNamespace(support_caveats=("B", "C"), deletion_stability=SimpleNamespace(status="SIGN_INVARIANT"))
        result = diagnostic._caveat_pair(a, b)
        self.assertEqual(result["change"], {"added": ("C",), "absent_now": ("A",), "persistent": ("B",)})
        self.assertEqual(result["current_deletion"], "SIGN_INVARIANT")
        self.assertIsNone(diagnostic._caveat_pair(a, None)["change"])

    def test_p795_distinct_real_holdout_artifacts_bind_changed_scope_and_all_keys(self):
        from dataclasses import replace
        from datetime import timedelta
        from mfx_research.p707_sim_fixed_holdout import seal_holdout_freeze, compute_holdout_evidence
        from mfx_research.p767_sim_validation_artifact import run_validation_artifact
        from test_mfx_p607_sim_m5_source import m5_source
        from test_mfx_p717_sim_holdout_comparison import TestHoldoutComparison
        old = TestHoldoutComparison()._actual()
        window = replace(old[2], end=old[2].end+timedelta(minutes=5))
        freeze = seal_holdout_freeze(window, *old[3:12])
        later = m5_source(319)
        evidence = compute_holdout_evidence(freeze, window, *old[3:12], later, old[13])
        new = (evidence, freeze, window, *old[3:12], later, old[13])
        mode = MfxMode.VALIDATION
        previous, current = (run_validation_artifact(mode, *args) for args in (old, new))
        self.assertNotEqual(previous, current)
        report = diagnostic.compare_validation_keys(mode, previous, current, old, new)
        self.assertTrue(report["scope_changes"]["development_design"]["same"])
        self.assertFalse(report["scope_changes"]["holdout_window"]["same"])
        self.assertNotEqual(report["previous_integrated"], report["current_integrated"])
        self.assertEqual(len(report["rows"]), 32)
        self.assertEqual(len({r["key"] for r in report["rows"]}), 32)
        self.assertEqual(report["action"], "NO_SIGNAL")
        self.assertFalse(report["release_ready"] or report["market_oos_verified"]
                         or report["parameter_selection_authorized"])

    def test_p796_exact_key_report_verification_rejects_tampering_and_size(self):
        args = (MfxMode.VALIDATION, b"old", b"new", (), ())
        report = {"action": "NO_SIGNAL", "rows": ({"key": ("B4", "ENTRY_LONG_CANDIDATE", 1)},)}
        expected = diagnostic._encode_key_report(report)
        with patch.object(diagnostic, "compare_validation_keys", return_value=report) as rebuild:
            self.assertEqual(diagnostic.verify_validation_keys(expected, *args), expected)
            rebuild.assert_called_once_with(*args)
            with self.assertRaisesRegex(ValueError, "P796_EXACT"):
                diagnostic.verify_validation_keys(expected.replace(b"NO_SIGNAL", b"BUY"), *args)
            with self.assertRaisesRegex(ValueError, "P796_BOUNDED"):
                diagnostic.verify_validation_keys(bytearray(expected), *args)
        with self.assertRaisesRegex(ValueError, "P796_KEY_REPORT"):
            diagnostic._encode_key_report({"x": "a"*524288})
