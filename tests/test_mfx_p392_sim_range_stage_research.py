"""Hermetic B3/S4 sequential range-stage research tests."""
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import unittest

from forex_trading.market_data import (
    BarCoverage, BarLifecycle, BarSide, MarketBar, MarketBarKey,
    Observation, SourceQuality, Timeframe,
)
from mfx_research.p044_sim_range_rejection import SimRangeResearchParameters
from mfx_research.p392_sim_range_stage_research import (
    RangeStageBars, RangeStagePolicy, validate_range_stage_inputs,
)

D = Decimal
T = datetime(2026, 11, 10, 8, tzinfo=timezone.utc)


def bar(tf, end, o="1.105", h="1.110", low="1.100", c="1.105"):
    span = {Timeframe.H4: timedelta(hours=4), Timeframe.H1: timedelta(hours=1),
            Timeframe.M15: timedelta(minutes=15)}[tf]
    key = MarketBarKey(
        instrument_version="SIM:EURUSD", timeframe=tf,
        bar_start_utc=end-span, bar_end_utc=end,
        calendar_version="SIM:UTC-CLOSED", aggregation_version="SIM:AGG",
        side=BarSide.MID,
    )
    obs = Observation(
        provider_id="SIM:OFFLINE", stream_id="SIM:" + tf.value,
        endpoint="SIM:IN_MEMORY", revision_id="SIM:REV1",
        raw_sha256="a"*64, first_known_utc=end, retrieved_at_utc=end,
        source_timezone_policy="SIM:UTC", license_scope_claim="SYNTHETIC_ONLY",
    )
    return MarketBar(key=key, observation=obs, revision_number=1,
                     first_known_utc=end, open=D(o), high=D(h), low=D(low), close=D(c),
                     lifecycle=BarLifecycle.CLOSED, coverage=BarCoverage.COMPLETE,
                     quality=SourceQuality.VERIFIED)


def fixture(rule="B3", base=T):
    h4 = tuple(bar(Timeframe.H4, base-timedelta(hours=4*(3-i))) for i in range(4))
    h1 = tuple(bar(Timeframe.H1, base-timedelta(hours=4-i)) for i in range(5))
    h1 = h1[:-1] + (replace(h1[-1], close=D("1.101" if rule == "B3" else "1.109")),)
    if rule == "B3":
        values = (("1.100","1.101","1.098","1.099"),
                  ("1.099","1.104","1.0988","1.102"),
                  ("1.102","1.107","1.101","1.105"))
    else:
        values = (("1.110","1.112","1.109","1.111"),
                  ("1.111","1.1112","1.106","1.108"),
                  ("1.108","1.109","1.103","1.105"))
    m15 = tuple(bar(Timeframe.M15, base+timedelta(minutes=15*(i+1)), *v)
                for i, v in enumerate(values))
    h1_policy = SimRangeResearchParameters("SIM:P392-H1", 4, 2, D("0.10"),
                                          D("0.50"), D("0.10"))
    policy = RangeStagePolicy("SIM:P392-H4H1", h1_policy, 3, 2,
                              D("0.10"), D("0.25"), D("0.25"))
    return RangeStageBars(h4, h1, m15), policy, base+timedelta(minutes=46)


class StageRangeResearchTests(unittest.TestCase):
    def test_p392_h4_h1_context_is_preknown_exact_and_current(self):
        data, p, decision = fixture()
        self.assertEqual(validate_range_stage_inputs(data, p, decision), T)
        for bad in (replace(data, four_hour=data.four_hour[1:]),
                    replace(data, hourly=list(data.hourly)),
                    replace(data, trigger_m15=data.trigger_m15[:2])):
            with self.assertRaises(ValueError):
                validate_range_stage_inputs(bad, p, decision)
        late = data.four_hour[-1]
        late = replace(late, observation=replace(late.observation,
                                               retrieved_at_utc=T+timedelta(seconds=1)))
        with self.assertRaises(ValueError):
            validate_range_stage_inputs(replace(data, four_hour=data.four_hour[:-1]+(late,)),
                                        p, decision)
        stale = tuple(bar(Timeframe.H4, x.key.bar_end_utc-timedelta(hours=4))
                      for x in data.four_hour)
        with self.assertRaisesRegex(ValueError, "CONTEXT_NOT_CURRENT"):
            validate_range_stage_inputs(replace(data, four_hour=stale), p, decision)
        for change in (dict(h4_lookback=True), dict(h4_min_edge_touches=4),
                       dict(watch_tr_multiple=D("NaN")), dict(h1=object())):
            with self.assertRaises((TypeError, ValueError)):
                replace(p, **change)


    def test_p393_independent_bounds_exclude_trigger_and_prior_close_seed(self):
        from mfx_research.p392_sim_range_stage_research import compute_range_bounds
        data, p, decision = fixture()
        h4, h1 = compute_range_bounds(data, p, decision)
        self.assertEqual((h4.low, h4.high, h4.mean_tr, h4.lower_touches, h4.upper_touches),
                         (D("1.100"), D("1.110"), D(".010"), 3, 3))
        self.assertEqual((h1.low, h1.high, h1.mean_tr, h1.lower_touches, h1.upper_touches),
                         (D("1.100"), D("1.110"), D(".010"), 4, 4))
        seed = replace(data.hourly[0], high=D("1.200"), low=D("1.000"))
        changed = replace(data, hourly=(seed,)+data.hourly[1:])
        self.assertEqual(compute_range_bounds(changed, p, decision), (h4, h1))
        flat = tuple(replace(b, open=D("1.1"), close=D("1.1"), high=D("1.1"), low=D("1.1"))
                     for b in data.four_hour)
        with self.assertRaisesRegex(ValueError, "DEGENERATE"):
            compute_range_bounds(replace(data, four_hour=flat), p, decision)


    def test_p394_r0_requires_both_supported_ranges_and_edge_agreement(self):
        from mfx_research.p392_sim_range_stage_research import compute_range_context
        data, p, decision = fixture()
        self.assertTrue(compute_range_context(data, p, decision).r0)
        shifted = tuple(replace(b, open=b.open+D(".01"), close=b.close+D(".01"),
                                high=b.high+D(".01"), low=b.low+D(".01"))
                        for b in data.four_hour)
        ctx = compute_range_context(replace(data, four_hour=shifted), p, decision)
        self.assertTrue(ctx.h4_supported and ctx.h1_supported)
        self.assertFalse(ctx.edges_agree)
        self.assertFalse(ctx.r0)
        one = replace(data.four_hour[-1], high=D("1.130"))
        ctx = compute_range_context(replace(data, four_hour=data.four_hour[:-1]+(one,)), p, decision)
        self.assertFalse(ctx.h4_supported)
        self.assertFalse(ctx.r0)


    def test_p395_watch_is_pretrigger_side_specific_and_context_gated(self):
        from mfx_research.p392_sim_range_stage_research import observe_range_watch
        for rule, other in (("B3", "S4"), ("S4", "B3")):
            data, p, decision = fixture(rule)
            self.assertTrue(observe_range_watch(rule, data, p, decision))
            self.assertFalse(observe_range_watch(other, data, p, decision))
            middle = replace(data.hourly[-1], close=D("1.105"))
            self.assertFalse(observe_range_watch(rule, replace(data, hourly=data.hourly[:-1]+(middle,)), p, decision))
            self.assertFalse(observe_range_watch(rule, data, replace(p, watch_tr_multiple=D(".05")), decision))
        with self.assertRaisesRegex(ValueError, "ONLY_B3_S4"):
            observe_range_watch("B2", data, p, decision)


    def test_p396_early_requires_bounded_sweep_reclaim_and_causal_availability(self):
        from mfx_research.p392_sim_range_stage_research import observe_range_early
        for rule in ("B3", "S4"):
            data, p, decision = fixture(rule)
            self.assertTrue(observe_range_early(rule, data, p, decision))
            a, b, c = data.trigger_m15
            late = replace(a, observation=replace(a.observation,
                           retrieved_at_utc=b.key.bar_start_utc+timedelta(seconds=1)))
            self.assertFalse(observe_range_early(rule, replace(data, trigger_m15=(late,b,c)), p, decision))
            deep = replace(a, low=D("1.090")) if rule == "B3" else replace(a, high=D("1.120"))
            self.assertFalse(observe_range_early(rule, replace(data, trigger_m15=(deep,b,c)), p, decision))
            self.assertFalse(observe_range_early(rule, data,
                             replace(p, h1=replace(p.h1, reclaim_margin_true_range_multiple=D(".5"))), decision))


    def test_p397_confirmation_is_distinct_later_micro_break_within_range(self):
        from mfx_research.p392_sim_range_stage_research import observe_range_confirm, observe_range_early
        for rule in ("B3", "S4"):
            data, p, decision = fixture(rule)
            self.assertTrue(observe_range_confirm(rule, data, p, decision))
            a, b, c = data.trigger_m15
            no_break = replace(c, close=b.close)
            changed = replace(data, trigger_m15=(a,b,no_break))
            self.assertTrue(observe_range_early(rule, changed, p, decision))
            self.assertFalse(observe_range_confirm(rule, changed, p, decision))
            late = replace(b, observation=replace(b.observation,
                           retrieved_at_utc=c.key.bar_start_utc+timedelta(seconds=1)))
            changed = replace(data, trigger_m15=(a,late,c))
            self.assertTrue(observe_range_early(rule, changed, p, decision))
            self.assertFalse(observe_range_confirm(rule, changed, p, decision))


    def test_p398_receipt_binds_source_anchors_and_full_input_digest(self):
        from mfx_research.p392_sim_range_stage_research import compute_range_stage_receipt
        for rule, anchors in (("B3", (40,41,42,43)), ("S4", (139,140,141,142))):
            data, p, decision = fixture(rule)
            receipt = compute_range_stage_receipt(rule, data, p, decision)
            self.assertEqual(receipt.phase_anchors, anchors)
            self.assertEqual(receipt.phase_flags, (True, True, True, True))
            self.assertEqual(receipt.phase_known_at, (T,T,T+timedelta(minutes=30),T+timedelta(minutes=45)))
            self.assertEqual(receipt.action, "NO_SIGNAL")
            self.assertFalse(receipt.source_numeric_approved or receipt.release_ready)
            self.assertEqual(receipt, compute_range_stage_receipt(rule, data, p, decision))
            self.assertNotEqual(receipt.input_sha256, compute_range_stage_receipt(rule, data, p,
                                decision+timedelta(seconds=1)).input_sha256)


    def test_p399_rebuild_rejects_aliases_and_redacts_prices_and_provenance(self):
        from mfx_research.p392_sim_range_stage_research import (
            compute_range_stage_receipt, summarize_range_stage_research, verify_range_stage_receipt,
        )
        data, p, decision = fixture()
        receipt = compute_range_stage_receipt("B3", data, p, decision)
        summary = summarize_range_stage_research(receipt, "B3", data, p, decision)
        self.assertEqual(summary, {"rule":"B3","observed_phase_count":4,"research_only":True,
                                  "source_numeric_approved":False,"release_ready":False,"action":"NO_SIGNAL"})
        for forged in (replace(receipt, phase_flags=(1,True,True,True)),
                       replace(receipt, source_numeric_approved=True),
                       replace(receipt, input_sha256="0"*64)):
            with self.assertRaisesRegex(ValueError, "REBUILD_MISMATCH"):
                verify_range_stage_receipt(forged, "B3", data, p, decision)


    def test_p400_pair_is_symmetric_without_promotion_on_identical_snapshot(self):
        from mfx_research.p392_sim_range_stage_research import compute_paired_range_stage_research
        def mirror(b):
            k = D("2.210")
            return replace(b, open=k-b.open, high=k-b.low, low=k-b.high, close=k-b.close)
        data, p, decision = fixture()
        reflected = RangeStageBars(tuple(map(mirror,data.four_hour)), tuple(map(mirror,data.hourly)),
                                   tuple(map(mirror,data.trigger_m15)))
        a = compute_paired_range_stage_research(data, p, decision)
        b = compute_paired_range_stage_research(reflected, p, decision)
        self.assertEqual(a.buy.phase_flags, b.sell.phase_flags)
        self.assertEqual(a.sell.phase_flags, b.buy.phase_flags)
        self.assertTrue(a.buy.phase_flags[-1] and b.sell.phase_flags[-1])
        for pair in (a,b):
            self.assertFalse(pair.dual_confirm_conflict or pair.release_ready)
            self.assertEqual(pair.action, "NO_SIGNAL")


    def test_p401_replay_rejects_time_overlap_and_shared_history_rewrite(self):
        from mfx_research.p392_sim_range_stage_research import RangeReplayWindow, replay_range_stage_research
        a, p, da = fixture()
        b, _, db = fixture("S4", T+timedelta(hours=12))
        first, second = RangeReplayWindow(a, da), RangeReplayWindow(b, db)
        results = replay_range_stage_research((first,second), p)
        self.assertEqual(len(results), 2)
        self.assertTrue(results[0].buy.phase_flags[-1] and results[1].sell.phase_flags[-1])
        self.assertTrue(all(x.action == "NO_SIGNAL" for x in results))
        for invalid in ((first,first),(second,first)):
            with self.assertRaisesRegex(ValueError, "NONCAUSAL"):
                replay_range_stage_research(invalid,p)
        seed = replace(b.four_hour[0], close=D("1.106"))
        changed = replace(second, data=replace(b, four_hour=(seed,)+b.four_hour[1:]))
        with self.assertRaisesRegex(ValueError, "HISTORY_REWRITE"):
            replay_range_stage_research((first,changed),p)
        with self.assertRaisesRegex(ValueError,"BOUNDED"):
            replay_range_stage_research((first,)*129,p)


    def test_p402_pair_rebuild_rejects_reversed_sides_and_forged_conflict(self):
        from mfx_research.p392_sim_range_stage_research import (
            compute_paired_range_stage_research, verify_paired_range_stage_research,
        )
        data, p, decision = fixture()
        pair = compute_paired_range_stage_research(data,p,decision)
        self.assertEqual(verify_paired_range_stage_research(pair,data,p,decision),pair)
        for forged in (replace(pair,buy=pair.sell,sell=pair.buy),
                       replace(pair,dual_confirm_conflict=0),
                       replace(pair,action="BUY")):
            with self.assertRaisesRegex(ValueError,"REBUILD_MISMATCH"):
                verify_paired_range_stage_research(forged,data,p,decision)
