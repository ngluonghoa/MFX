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
