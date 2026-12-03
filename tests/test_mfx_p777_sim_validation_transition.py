"""Regression tests for descriptive cross-run SIM evidence comparisons."""
import unittest

from mfx_research import p777_sim_validation_transition as transition


class TestValidationTransition(unittest.TestCase):
    def test_p777_both_artifacts_require_independent_rebuild(self):
        from mfx_research.p767_sim_validation_artifact import run_validation_artifact
        from mfx_research.unified_modes import MfxMode
        from test_mfx_p717_sim_holdout_comparison import TestHoldoutComparison
        args = TestHoldoutComparison()._actual()
        payload = run_validation_artifact(MfxMode.VALIDATION, *args)
        left, right = transition._verified_pair(MfxMode.VALIDATION, payload, payload, args, args)
        self.assertEqual(left, right)
        for first, second in ((payload+b" ", payload), (payload, payload+b" ")):
            with self.assertRaises(ValueError):
                transition._verified_pair(MfxMode.VALIDATION, first, second, args, args)
        with self.assertRaises(ValueError):
            transition._verified_pair(MfxMode.VALIDATION, payload, payload, list(args), args)

    def test_p778_component_identity_changes_even_when_counts_equal(self):
        a = {"digests": {"evidence": "a", "comparison": "b"}, "key_count": 32}
        b = {"digests": {"evidence": "c", "comparison": "b"}, "key_count": 32}
        changes = transition._identity_changes(a, b)
        self.assertEqual(changes["evidence"], {"previous": "a", "current": "c", "changed": True})
        self.assertFalse(changes["comparison"]["changed"])
