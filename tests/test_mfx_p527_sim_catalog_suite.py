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


    def test_p529_entry_scenario_dispatch_uses_fixed_detector_not_caller_labels(self):
        from mfx_research.p527_sim_catalog_suite import SimFamilyScenario, compute_entry_scenario
        from mfx_research.p517_sim_family_composition import compute_range_family
        from test_mfx_p392_sim_range_stage_research import fixture
        args = fixture("B3")
        s = SimFamilyScenario("E03", "SIM:RANGE", args)
        self.assertEqual(compute_entry_scenario(s), compute_range_family(*args))
        e02 = SimFamilyScenario("E02", "SIM:PULLBACK", b2s2_fixture("B2"))
        self.assertEqual(compute_entry_scenario(e02), compute_b2s2_family(*e02.args))
        for fake in (replace(s, pair_id="P01"), replace(s, case_id="LIVE:EURUSD"),
                     replace(s, args=s.args[:-1]), replace(s, args=(s.args[0], s.args[1], s.args[2].replace(tzinfo=None)))):
            with self.assertRaises(ValueError):
                compute_entry_scenario(fake)


    def test_p530_nonentry_scenario_dispatch_never_converts_watch_to_entry(self):
        from datetime import timedelta
        from decimal import Decimal as D
        from forex_trading.quotes import Quote, QuoteQuality
        from test_mfx_p485_sim_countertrend_watch import fixture
        from mfx_research.p485_sim_countertrend_watch import CountertrendLevelPolicy, CountertrendQuotePolicy
        from mfx_research.p517_sim_family_composition import compute_countertrend_family
        from mfx_research.p527_sim_catalog_suite import SimFamilyScenario, compute_nonentry_scenario
        data, p, decision = fixture()
        levels = CountertrendLevelPolicy("SIM:LEVEL", D("0.5"), D("0.5"))
        qp = CountertrendQuotePolicy("SIM:QUOTE", timedelta(minutes=1), D("0.1"))
        q = Quote("SIM:OFFLINE", "SIM:REV1", decision, decision, D("1.184"), D("1.1842"), QuoteQuality.VERIFIED)
        args = (data, p, decision, levels, qp, q)
        s = SimFamilyScenario("P01", "SIM:WATCH", args)
        r = compute_nonentry_scenario(s)
        self.assertEqual(r, compute_countertrend_family(*args))
        self.assertEqual((r.long.role, r.short.role), ("WATCH_ONLY", "WATCH_ONLY"))
        self.assertFalse(r.long.may_open_position or r.short.may_auto_exit or r.may_publish)
        with self.assertRaisesRegex(ValueError, "P530_NONENTRY_FAMILY_REQUIRED"):
            compute_nonentry_scenario(replace(s, pair_id="E01"))


    def test_p531_case_provenance_binds_full_input_and_rejects_conflicting_source_bar(self):
        from mfx_research.p527_sim_catalog_suite import SimFamilyScenario, compute_case_evidence, _source_identity
        bars, history, policy, decision = b2s2_fixture("B2")
        scenario = SimFamilyScenario("E02", "SIM:CASE", (bars, history, policy, decision))
        r = compute_case_evidence(scenario)
        first = bars.trigger_m15[0]
        self.assertEqual((r.instrument_version, r.calendar_version, r.provider_id),
                         (first.key.instrument_version, first.key.calendar_version, first.observation.provider_id))
        self.assertIn(first.observation.stream_id, r.stream_ids)
        revised = (replace(history[0], open=history[0].close),) + history[1:]
        s = replace(scenario, args=(bars, revised, policy, decision))
        self.assertNotEqual(r.input_sha256, compute_case_evidence(s).input_sha256)
        with self.assertRaisesRegex(ValueError, "P531_CONFLICTING_SAME_CASE_SOURCE_BAR"):
            _source_identity((history[0], revised[0]))
        mixed = replace(first, key=replace(first.key, instrument_version="SIM:OTHER"))
        with self.assertRaisesRegex(ValueError, "P531_MIXED_CASE_SOURCE_IDENTITY"):
            _source_identity((first, mixed))
