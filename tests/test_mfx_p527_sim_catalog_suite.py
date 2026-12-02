"""Regression of actual computed offline family and catalog evidence."""
from dataclasses import replace
import unittest

from mfx_research.offline_ema_signals import CandidateAction
from mfx_research.mfx_b2s2_confirmed_policy_v2 import compute_mfx_b2s2_v2_closed_candidate
from mfx_research.p527_sim_catalog_suite import compute_b2s2_family
from test_mfx_p189_b2s2_closed_ohlc_mirror import fixture as b2s2_fixture


def _args_e01():
    from datetime import timedelta
    from decimal import Decimal as D
    from test_mfx_p471_sim_major_reversal_research import fixture
    from forex_trading.quotes import Quote, QuoteQuality, PriceSide
    from mfx_research.bidask_cost_aware_sim_risk import SimExitLevels, SimPerUnitCosts
    from mfx_research.p471_sim_major_reversal_research import (
        MajorLevelPolicy, MajorWatchPolicy, MajorExecutionPolicy, MajorCostInputs,
    )
    data,p,decision=fixture()
    levels=MajorLevelPolicy("SIM:LEVEL",D("0.5"))
    watch=MajorWatchPolicy("SIM:WATCH",D("0.5"),D("0.5"),D("0.2"))
    exe=MajorExecutionPolicy("SIM:EXEC",timedelta(minutes=2),D("1.5"),D("0.1"),D("1"))
    q=Quote("SIM:OFFLINE","SIM:REV1",decision,decision,D("1.230"),D("1.2302"),QuoteQuality.VERIFIED)
    fees=SimPerUnitCosts("SIM:FEES",D("0.0001"),D("0.0001"),D("0.00005"),D("0.00005"))
    long=MajorCostInputs(q,SimExitLevels("SIM:LONG",D("1.180"),D("1.350"),PriceSide.BID),fees)
    short=MajorCostInputs(q,SimExitLevels("SIM:SHORT",D("1.280"),D("1.110"),PriceSide.ASK),fees)
    args=(data,p,decision,levels,watch,exe,long,short)
    return args


def _args_e04():
    from test_mfx_p403_sim_first_pivot_research import fixture
    data,policy,decision=fixture()
    args=(data,policy,decision)
    return args


def _args_e05():
    from decimal import Decimal
    from test_mfx_p416_sim_break_retest_research import fixture
    from mfx_research.p416_sim_break_retest_research import RetestRiskPolicy
    data,policy,decision=fixture()
    risk=RetestRiskPolicy("SIM:TEST",Decimal("0.001"),Decimal("0.1"),True)
    args=(data,policy,decision,risk)
    return args


def _args_e06():
    from datetime import timedelta
    from decimal import Decimal as D
    from test_mfx_p429_sim_compression_research import fixture
    from forex_trading.quotes import Quote, QuoteQuality, PriceSide
    from mfx_research.bidask_cost_aware_sim_risk import SimExitLevels, SimPerUnitCosts
    from mfx_research.p429_sim_compression_research import CompressionCostPolicy, CompressionCostInputs
    data,p,decision=fixture()
    q=Quote("SIM:OFFLINE","SIM:REV1",decision,decision,D("1.1420"),D("1.1422"),QuoteQuality.VERIFIED)
    costs=CompressionCostPolicy("SIM:COST",timedelta(minutes=2),D("0.5"),D("0.1"),D("1"))
    fees=SimPerUnitCosts("SIM:FEES",D("0.0001"),D("0.0001"),D("0.00005"),D("0.00005"))
    long=CompressionCostInputs(q,SimExitLevels("SIM:LONG",D("1.115"),D("1.200"),PriceSide.BID),fees)
    short=CompressionCostInputs(q,SimExitLevels("SIM:SHORT",D("1.200"),D("1.115"),PriceSide.ASK),fees)
    args=(data,p,decision,costs,long,short)
    return args


def _args_e07():
    from datetime import timedelta
    from decimal import Decimal as D
    from test_mfx_p443_sim_momentum_research import fixture
    from forex_trading.quotes import Quote, QuoteQuality, PriceSide
    from mfx_research.bidask_cost_aware_sim_risk import SimExitLevels, SimPerUnitCosts
    from mfx_research.p443_sim_momentum_research import (
        MomentumQualityPolicy, MomentumExecutionPolicy, MomentumCostInputs,
    )
    data,p,decision=fixture()
    q=MomentumQualityPolicy("SIM:BODY",D("0.6"))
    e=MomentumExecutionPolicy("SIM:EXEC",timedelta(minutes=2),D("0.5"),D("0.2"),D("0.01"),D("1"))
    quote=Quote("SIM:OFFLINE","SIM:REV1",decision,decision,D("1.138"),D("1.1382"),QuoteQuality.VERIFIED)
    fees=SimPerUnitCosts("SIM:FEES",D("0.0001"),D("0.0001"),D("0.00005"),D("0.00005"))
    long=MomentumCostInputs(quote,SimExitLevels("SIM:LONG",D("1.110"),D("1.210"),PriceSide.BID),fees)
    short=MomentumCostInputs(quote,SimExitLevels("SIM:SHORT",D("1.210"),D("1.110"),PriceSide.ASK),fees)
    args=(data,p,decision,q,e,long,short)
    return args


def _args_e08():
    from datetime import timedelta
    from decimal import Decimal as D
    from test_mfx_p456_sim_false_break_research import fixture
    from forex_trading.quotes import Quote, QuoteQuality, PriceSide
    from mfx_research.bidask_cost_aware_sim_risk import SimExitLevels, SimPerUnitCosts
    from mfx_research.p456_sim_false_break_research import (
        FalseBreakScopePolicy, FalseBreakExecutionPolicy, FalseBreakCostInputs,
    )
    data,p,decision=fixture()
    scope=FalseBreakScopePolicy("SIM:SCOPE",D("0.001"),D("0.040"),2)
    exe=FalseBreakExecutionPolicy("SIM:EXEC",timedelta(minutes=2),D("0.1"),D("1"))
    q=Quote("SIM:OFFLINE","SIM:REV1",decision,decision,D("1.110"),D("1.1102"),QuoteQuality.VERIFIED)
    fees=SimPerUnitCosts("SIM:FEES",D("0.0001"),D("0.0001"),D("0.00005"),D("0.00005"))
    short=FalseBreakCostInputs(q,SimExitLevels("SIM:SHORT",D("1.140"),D("1.040"),PriceSide.ASK),fees)
    long=FalseBreakCostInputs(q,SimExitLevels("SIM:LONG",D("1.080"),D("1.180"),PriceSide.BID),fees)
    args=(data,p,decision,scope,exe,long,short)
    return args


def _args_p01():
    from datetime import timedelta
    from decimal import Decimal as D
    from test_mfx_p485_sim_countertrend_watch import fixture
    from forex_trading.quotes import Quote, QuoteQuality
    from mfx_research.p485_sim_countertrend_watch import CountertrendLevelPolicy, CountertrendQuotePolicy
    data,p,decision=fixture()
    levels=CountertrendLevelPolicy("SIM:LEVEL",D("0.5"),D("0.5"))
    qp=CountertrendQuotePolicy("SIM:QUOTE",timedelta(minutes=1),D("0.1"))
    q=Quote("SIM:OFFLINE","SIM:REV1",decision,decision,D("1.184"),D("1.1842"),QuoteQuality.VERIFIED)
    args=(data,p,decision,levels,qp,q)
    return args


def _args_p02():
    from datetime import timedelta
    from decimal import Decimal as D
    from test_mfx_p495_sim_position_protection import fixture, position
    from forex_trading.quotes import Quote, QuoteQuality
    from mfx_research.confirmed_swings import SyntheticPivotParameters
    from mfx_research.p495_sim_position_protection import SimProtectionLevelPolicy, SimProtectionQuotePolicy
    data,decision=fixture()
    pivot=SyntheticPivotParameters("SIM:PIVOT",1,1)
    levels=SimProtectionLevelPolicy("SIM:LEVEL",3,D("0.5"))
    qp=SimProtectionQuotePolicy("SIM:QUOTE",timedelta(minutes=1),D("0.1"))
    p=replace(position(),planned_target=D("1.190"))
    q=Quote("SIM:OFFLINE","SIM:REV1",decision,decision,D("1.168"),D("1.1682"),QuoteQuality.VERIFIED)
    args=(data,pivot,decision,levels,p,None,qp,q)
    return args


def _args_p03():
    from datetime import timedelta
    from decimal import Decimal as D
    from test_mfx_p506_sim_exhaustion_protection import fixture, T
    from forex_trading.quotes import Quote, QuoteQuality
    from mfx_research.p495_sim_position_protection import SimProtectionQuotePolicy, SimOpenProtectionPosition
    from mfx_research.p506_sim_exhaustion_protection import SimExhaustionPolicy
    data,p,decision=fixture()
    limits=SimExhaustionPolicy("SIM:LIMIT",D("2.5"),D("1.2"),D("0.5"),D("1"))
    qp=SimProtectionQuotePolicy("SIM:QUOTE",timedelta(minutes=2),D("0.1"))
    q=Quote("SIM:OFFLINE","SIM:REV1",decision,decision,D("1.190"),D("1.1902"),QuoteQuality.VERIFIED)
    pos=SimOpenProtectionPosition("SIM:LONG","SIM:EURUSD","LONG",T,T,D("1.100"),D("1.220"))
    short=SimOpenProtectionPosition("SIM:SHORT","SIM:EURUSD","SHORT",T,T,D("1.300"),D("1.180"))
    args=(data,p,decision,limits,pos,short,qp,q)
    return args


def _all_scenarios():
    from mfx_research.p527_sim_catalog_suite import SimFamilyScenario
    from test_mfx_p392_sim_range_stage_research import fixture
    args = (("E01", _args_e01()), ("E02", b2s2_fixture("B2")),
            ("E03", fixture("B3")), ("E04", _args_e04()),
            ("E05", _args_e05()), ("E06", _args_e06()), ("E07", _args_e07()),
            ("E08", _args_e08()), ("P01", _args_p01()), ("P02", _args_p02()), ("P03", _args_p03()))
    return tuple(SimFamilyScenario(pair, "SIM:CASE-"+pair, packet) for pair, packet in args)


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


    def test_p532_computes_exact_eleven_family_suite_without_case_reuse(self):
        from mfx_research.p527_sim_catalog_suite import compute_sim_catalog
        cases = _all_scenarios()
        result = compute_sim_catalog(cases)
        self.assertEqual(tuple(x.pair_id for x in result.cases),
                         tuple(s.pair_id for s in cases))
        self.assertEqual(result, compute_sim_catalog(tuple(reversed(cases))))
        self.assertEqual(result.scope, "INDEPENDENT_SIM_CASES_NOT_ONE_MARKET_EVENT")
        self.assertFalse(result.may_trade or result.release_ready)
        for invalid in (cases[:-1], cases[:-1]+(cases[0],),
                        cases[:-1]+(replace(cases[-1], case_id=cases[0].case_id),)):
            with self.assertRaises(ValueError):
                compute_sim_catalog(invalid)


    def test_p533_projects_exact_sealed_22_labels_preserving_e02_and_nonentry_scope(self):
        from mfx_research.p030_approved_nonentry_design import read_22_zone_design_manifest
        from mfx_research.p527_sim_catalog_suite import project_sim_catalog_labels
        rows = project_sim_catalog_labels(_all_scenarios())
        design = read_22_zone_design_manifest()
        self.assertEqual({r.label: r.design_role for r in rows},
                         {z.label: z.purpose for z in design.zones})
        self.assertEqual(sum(r.original_label for r in rows), 18)
        e02 = [r for r in rows if r.pair_id == "E02"]
        self.assertTrue(all(r.phase_flags is None and r.anchors is None for r in e02))
        self.assertTrue(all(r.anchor_scope == "INDEPENDENT_P161_DRAFT_36_PENDING" for r in e02))
        self.assertTrue(all(r.phase_flags is None for r in rows if r.pair_id.startswith("P")))
        self.assertTrue(all(r.action == "NO_SIGNAL" and not r.source_numeric_approved for r in rows))


    def test_p534_role_observations_remain_independent_not_combined_market_signals(self):
        from mfx_research.p527_sim_catalog_suite import summarize_sim_catalog, project_sim_catalog_labels, compute_sim_catalog
        scenarios = _all_scenarios()
        report = summarize_sim_catalog(scenarios)
        rows = project_sim_catalog_labels(scenarios)
        suite = compute_sim_catalog(scenarios)
        self.assertEqual([count for _, count, _ in report.role_counts], [8, 8, 2, 2, 2])
        for role, count, observed in report.role_counts:
            self.assertEqual(count, sum(r.design_role == role for r in rows))
            self.assertEqual(observed, sum(r.observed for r in rows if r.design_role == role))
        expected = tuple((c.pair_id, c.case_id) for c in suite.cases if getattr(c.computed, "conflict", False))
        self.assertEqual(report.within_case_conflicts, expected)
        self.assertEqual(report.scope, "INDEPENDENT_CASE_OBSERVATIONS_NOT_COMBINED_SIGNALS")
        self.assertFalse(report.may_trade or report.may_auto_exit or report.may_publish)


    def test_p535_catalog_receipt_rebuild_rejects_forged_role_count_digest_and_authority(self):
        from mfx_research.p527_sim_catalog_suite import compute_sim_catalog_receipt, verify_sim_catalog_receipt
        scenarios = _all_scenarios()
        r = compute_sim_catalog_receipt(scenarios)
        self.assertEqual(len(r.receipt_sha256), 64)
        self.assertEqual(verify_sim_catalog_receipt(r, tuple(reversed(scenarios))), r)
        fake_row = replace(r.labels[0], design_role="WATCH_ONLY")
        fake_summary = replace(r.summary, role_counts=r.summary.role_counts[:-1])
        for fake in (replace(r, labels=(fake_row,)+r.labels[1:]),
                     replace(r, summary=fake_summary),
                     replace(r, receipt_sha256="0"*64),
                     replace(r, source_numeric_approved=0),
                     replace(r, may_publish=True)):
            with self.assertRaisesRegex(ValueError, "P535_CATALOG_RECEIPT_EXACT_REBUILD_MISMATCH"):
                verify_sim_catalog_receipt(fake, scenarios)


    def test_p536_catalog_history_preserves_named_case_and_accepts_only_new_later_case(self):
        from datetime import timedelta
        from mfx_research.p527_sim_catalog_suite import compare_sim_catalog_progress
        before = _all_scenarios()
        same = compare_sim_catalog_progress(before, tuple(reversed(before)))
        self.assertEqual(len(same.retained_pairs), 11)
        self.assertEqual(same.new_case_pairs, ())
        self.assertEqual(same.previous_receipt_sha256, same.current_receipt_sha256)
        e02 = before[1]
        args = e02.args[:-1]+(e02.args[-1]+timedelta(seconds=1),)
        later = replace(e02, case_id="SIM:CASE-E02-LATER", args=args)
        after = before[:1]+(later,)+before[2:]
        diff = compare_sim_catalog_progress(before, after)
        self.assertEqual(diff.new_case_pairs, ("E02",))
        self.assertEqual(len(diff.retained_pairs), 10)
        self.assertNotEqual(diff.previous_receipt_sha256, diff.current_receipt_sha256)
        self.assertFalse(diff.source_numeric_approved or diff.release_ready)
        for invalid, error in ((replace(e02, args=args), "P536_IMMUTABLE_CASE_REVISED"),
                               (replace(e02, case_id="SIM:NEW"), "P536_NEW_CASE_MUST_ADVANCE_DECISION_CLOCK")):
            with self.assertRaisesRegex(ValueError, error):
                compare_sim_catalog_progress(before, before[:1]+(invalid,)+before[2:])
