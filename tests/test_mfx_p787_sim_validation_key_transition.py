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
