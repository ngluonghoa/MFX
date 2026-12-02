"""Regression of actual computed offline family and catalog evidence."""
from dataclasses import replace
import unittest

from mfx_research.offline_ema_signals import CandidateAction
from mfx_research.mfx_b2s2_confirmed_policy_v2 import compute_mfx_b2s2_v2_closed_candidate
from mfx_research.p527_sim_catalog_suite import compute_b2s2_family
from test_mfx_p189_b2s2_closed_ohlc_mirror import fixture as b2s2_fixture


class SimCatalogSuiteTests(unittest.TestCase):
    def test_p527_b2s2_pair_recomputes_both_directions_on_same_input_not_reflection(self):
        for rule, action in (("B2", CandidateAction.BUY), ("S2", CandidateAction.SELL)):
            args = b2s2_fixture(rule)
            result = compute_b2s2_family(*args)
            self.assertEqual(result.long, compute_mfx_b2s2_v2_closed_candidate("B2", *args))
            self.assertEqual(result.short, compute_mfx_b2s2_v2_closed_candidate("S2", *args))
            selected = result.long if rule == "B2" else result.short
            other = result.short if rule == "B2" else result.long
            self.assertIs(selected.experimental_action, action)
            self.assertIs(other.experimental_action, CandidateAction.NO_SIGNAL)
            self.assertFalse(result.conflict or result.source_numeric_approved or result.may_publish)
            self.assertEqual((result.action, result.original_source_obligations_pending), ("NO_SIGNAL", 36))


    def test_p528_e02_seals_full_pretrigger_history_and_rejects_forged_receipt(self):
        from mfx_research.p527_sim_catalog_suite import verify_b2s2_family
        bars, history, policy, decision = b2s2_fixture("B2")
        args = (bars, history, policy, decision)
        r = compute_b2s2_family(*args)
        self.assertEqual(len(r.input_sha256), 64)
        self.assertEqual(verify_b2s2_family(r, *args), r)
        revised = (replace(history[0], open=history[0].close),) + history[1:]
        self.assertNotEqual(history, revised)
        self.assertNotEqual(compute_b2s2_family(bars, revised, policy, decision).input_sha256,
                            r.input_sha256)
        for fake in (replace(r, source_numeric_approved=True),
                     replace(r, input_sha256="0"*64),
                     replace(r, original_source_obligations_pending=True)):
            with self.assertRaisesRegex(ValueError, "P528_E02_EXACT_REBUILD_MISMATCH"):
                verify_b2s2_family(fake, *args)
