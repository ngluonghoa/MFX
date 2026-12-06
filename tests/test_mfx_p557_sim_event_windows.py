"""Exact window selection from common-event fixtures."""
from dataclasses import replace
from datetime import timedelta
import unittest

from forex_trading.market_data import Timeframe
from mfx_research.p557_sim_event_windows import select_event_window
from test_mfx_p547_sim_common_event import fixture


class SimEventWindowTests(unittest.TestCase):
    def test_p557_exact_contiguous_window_rejects_gap_and_future(self):
        packet, args = fixture()
        rows = args[0].m15
        start, end = rows[0].key.bar_start_utc, rows[-1].key.bar_end_utc
        self.assertEqual(select_event_window(packet, Timeframe.M15, start, end, packet.decision), rows)
        missing = replace(packet, bars=tuple(b for b in packet.bars if b != rows[0]))
        with self.assertRaisesRegex(ValueError, "P557_MISSING"):
            select_event_window(missing, Timeframe.M15, start, end, packet.decision)
        with self.assertRaisesRegex(ValueError, "P557_CAUSAL"):
            select_event_window(packet, Timeframe.M15, start, end, start)


    def test_p558_prior_window_is_exact_and_known_before_cutoff(self):
        from mfx_research.p557_sim_event_windows import prior_event_window
        packet, args = fixture()
        rows = args[0].h1
        cutoff = rows[-1].key.bar_end_utc
        self.assertEqual(prior_event_window(packet, Timeframe.H1, cutoff, len(rows)), rows)
        late = replace(rows[-1], observation=replace(rows[-1].observation,
                       retrieved_at_utc=cutoff+timedelta(seconds=1)))
        changed = replace(packet, bars=tuple(late if b == rows[-1] else b for b in packet.bars))
        with self.assertRaises(ValueError):
            prior_event_window(changed, Timeframe.H1, cutoff, len(rows))
        with self.assertRaisesRegex(ValueError, "P558_EXACT"):
            prior_event_window(packet, Timeframe.H1, cutoff, True)


    def test_p559_explicit_trigger_plan_bounds_and_policy_limit(self):
        from mfx_research.p557_sim_event_windows import EventTriggerPlan, event_trigger_window
        packet, args = fixture()
        rows = args[0].m15
        start, end = rows[0].key.bar_start_utc, rows[-1].key.bar_end_utc
        plan = EventTriggerPlan(start, end, start, start, start)
        self.assertEqual(event_trigger_window(packet, plan, 2), rows)
        with self.assertRaisesRegex(ValueError, "P559_TRIGGER_EXCEEDS"):
            event_trigger_window(packet, plan, 1)
        with self.assertRaises(ValueError):
            replace(plan, trigger_end=start)


    def test_p560_major_adapter_rebuilds_original_detector_windows(self):
        from mfx_research.p557_sim_event_windows import EventTriggerPlan, derive_major_event_bars
        packet, args = fixture()
        data, policy = args[:2]
        cutoff = data.m15[0].key.bar_start_utc
        plan = EventTriggerPlan(cutoff, data.m15[-1].key.bar_end_utc, cutoff,
                               data.confirm_h4[-1].key.bar_end_utc, data.confirm_d1[-1].key.bar_end_utc)
        self.assertEqual(derive_major_event_bars(packet, plan, policy), data)
        with self.assertRaisesRegex(ValueError, "P560_UNUSED"):
            derive_major_event_bars(packet, replace(plan, confirm_h1_end=cutoff+timedelta(hours=1)), policy)


    def test_p561_watch_adapter_cannot_consume_entry_confirmation_windows(self):
        from mfx_research.p557_sim_event_windows import EventTriggerPlan, derive_watch_event_bars
        from test_mfx_p547_sim_common_event import shared_fixture
        packet, scenarios = shared_fixture()
        data, policy = scenarios[1].args[:2]
        cutoff = data.m15[0].key.bar_start_utc
        plan = EventTriggerPlan(cutoff, data.m15[-1].key.bar_end_utc, cutoff, cutoff, cutoff)
        self.assertEqual(derive_watch_event_bars(packet, plan, policy), data)
        with self.assertRaisesRegex(ValueError, "P561_WATCH"):
            derive_watch_event_bars(packet, replace(plan, confirm_h4_end=cutoff+timedelta(hours=4)), policy)


    def test_p562_range_adapter_uses_pretrigger_context_and_three_closed_slots(self):
        from mfx_research.p557_sim_event_windows import derive_range_event_bars
        from mfx_research.p547_sim_common_event import SimEventPacket
        from mfx_research.p527_sim_catalog_suite import _market_bars
        from test_mfx_p392_sim_range_stage_research import fixture as range_fixture
        data, policy, decision = range_fixture("B3")
        packet = SimEventPacket("SIM:RANGE", decision, _market_bars(data))
        cutoff = data.trigger_m15[0].key.bar_start_utc
        self.assertEqual(derive_range_event_bars(packet, cutoff, policy), data)
        with self.assertRaises(ValueError):
            derive_range_event_bars(replace(packet, bars=packet.bars[:-1]), cutoff, policy)


    def test_p563_compression_adapter_rebuilds_trend_compression_and_confirm_windows(self):
        from mfx_research.p557_sim_event_windows import EventTriggerPlan, derive_compression_event_bars
        from mfx_research.p547_sim_common_event import SimEventPacket
        from mfx_research.p527_sim_catalog_suite import _market_bars
        from test_mfx_p527_sim_catalog_suite import _args_e06
        args = _args_e06()
        data, policy, decision = args[:3]
        packet = SimEventPacket("SIM:COMPRESS", decision, _market_bars(data), args[4].quote)
        cutoff = data.m15[0].key.bar_start_utc
        plan = EventTriggerPlan(cutoff, data.m15[-1].key.bar_end_utc,
                               data.confirm_h1[-1].key.bar_end_utc if data.confirm_h1 else cutoff,
                               data.confirm_h4[-1].key.bar_end_utc if data.confirm_h4 else cutoff, cutoff)
        self.assertEqual(derive_compression_event_bars(packet, plan, policy), data)
        with self.assertRaisesRegex(ValueError, "P557_GRID_BOUNDARY"):
            replace(plan, confirm_d1_end=cutoff+timedelta(days=1))
        next_midnight = cutoff.replace(hour=0, minute=0, second=0, microsecond=0)+timedelta(days=1)
        with self.assertRaisesRegex(ValueError, "P563_UNUSED"):
            derive_compression_event_bars(packet, replace(plan, confirm_d1_end=next_midnight), policy)


    def test_p564_momentum_adapter_seals_daily_context_and_later_confirmations(self):
        from mfx_research.p557_sim_event_windows import EventTriggerPlan, derive_momentum_event_bars
        from mfx_research.p547_sim_common_event import SimEventPacket
        from mfx_research.p527_sim_catalog_suite import _market_bars
        from test_mfx_p527_sim_catalog_suite import _args_e07
        args = _args_e07()
        data, policy, decision = args[:3]
        packet = SimEventPacket("SIM:MOMENTUM", decision, _market_bars(data), args[5].quote)
        cutoff = data.m15[0].key.bar_start_utc
        plan = EventTriggerPlan(cutoff, data.m15[-1].key.bar_end_utc,
                               data.confirm_h1[-1].key.bar_end_utc if data.confirm_h1 else cutoff,
                               data.confirm_h4[-1].key.bar_end_utc if data.confirm_h4 else cutoff, cutoff)
        self.assertEqual(derive_momentum_event_bars(packet, plan, policy), data)
        missing = replace(packet, bars=tuple(b for b in packet.bars if b != data.d1[0]))
        with self.assertRaises(ValueError):
            derive_momentum_event_bars(missing, plan, policy)


    def test_p565_first_pivot_adapter_rebuilds_explicit_structural_history(self):
        from mfx_research.p557_sim_event_windows import EventPivotPlan, derive_first_pivot_event_bars
        from mfx_research.p547_sim_common_event import SimEventPacket
        from mfx_research.p527_sim_catalog_suite import _market_bars
        from test_mfx_p527_sim_catalog_suite import _args_e04
        data, policy, decision = _args_e04()
        packet = SimEventPacket("SIM:PIVOT", decision, _market_bars(data))
        plan = EventPivotPlan(data.pullback_m15[0].key.bar_start_utc,
                              data.pullback_m15[-1].key.bar_end_utc, len(data.four_hour), len(data.hourly))
        self.assertEqual(derive_first_pivot_event_bars(packet, plan, policy), data)
        with self.assertRaisesRegex(ValueError, "P565_EXACT"):
            replace(plan, h4_count=True)


    def test_p566_break_retest_adapter_preserves_detector_history_and_retest_limit(self):
        from mfx_research.p557_sim_event_windows import EventPivotPlan, derive_break_retest_event_bars
        from mfx_research.p547_sim_common_event import SimEventPacket
        from mfx_research.p527_sim_catalog_suite import _market_bars
        from test_mfx_p527_sim_catalog_suite import _args_e05
        data, policy, decision, _ = _args_e05()
        packet = SimEventPacket("SIM:RETEST", decision, _market_bars(data))
        plan = EventPivotPlan(data.retest[0].key.bar_start_utc, data.retest[-1].key.bar_end_utc,
                              len(data.h4), len(data.h1))
        self.assertEqual(derive_break_retest_event_bars(packet, plan, policy), data)
        with self.assertRaises(ValueError):
            derive_break_retest_event_bars(packet, replace(plan, h1_count=1), policy)


class UTCGridFastPathTests(unittest.TestCase):
    """Independent old predicate oracle; timing is diagnostic, never a gate."""

    @staticmethod
    def old_grid(value, span):
        from datetime import datetime, timedelta, timezone

        if type(value) is not datetime or value.utcoffset() != timedelta(0):
            raise ValueError("P557_UTC_BOUNDARY")
        if (value - datetime(1970, 1, 1, tzinfo=timezone.utc)) % span:
            raise ValueError("P557_GRID_BOUNDARY")

    def test_exact_old_grid_outcomes_and_custom_timezone(self):
        from datetime import datetime, timezone, tzinfo
        from mfx_research.p557_sim_event_windows import _grid

        class Custom(tzinfo):
            def __init__(self, offset):
                self.offset = offset

            def utcoffset(self, dt):
                if self.offset == "raise":
                    raise RuntimeError("custom timezone")
                return self.offset

        class Derived(datetime):
            def utcoffset(self):
                raise AssertionError("subclass must not be inspected")

        zones = (None, timezone.utc, timezone(timedelta(0), "alias"),
                 timezone(timedelta(hours=1)), Custom(timedelta(0)),
                 Custom(None), Custom("raise"))
        values = [datetime(y, 1, 1, minute=minute, tzinfo=zone, fold=fold)
                  for y in (1, 1970, 2026, 9999)
                  for minute in (0, 1, 5) for zone in zones for fold in (0, 1)]
        values.extend((Derived(2026, 1, 1, tzinfo=timezone.utc), None, "UTC"))

        def outcome(fn, value, span):
            try:
                return ("RETURN", fn(value, span))
            except Exception as exc:
                return (type(exc), str(exc))

        for value in values:
            for span in (timedelta(minutes=5), timedelta(hours=1), timedelta(0)):
                self.assertEqual(outcome(_grid, value, span),
                                 outcome(self.old_grid, value, span))

    def test_custom_zero_offset_not_bypassed(self):
        from datetime import datetime, timezone, tzinfo
        from mfx_research.p557_sim_event_windows import _grid

        class CountingZone(tzinfo):
            calls = 0

            def utcoffset(self, dt):
                self.calls += 1
                return timedelta(0)

        span = timedelta(minutes=5)
        baseline_zone, candidate_zone = CountingZone(), CountingZone()
        for fn, zone in ((self.old_grid, baseline_zone), (_grid, candidate_zone)):
            value = datetime(2026, 1, 1, tzinfo=zone)
            for _ in range(4):
                fn(value, span)
        self.assertGreater(baseline_zone.calls, 0)
        self.assertEqual(baseline_zone.calls, candidate_zone.calls)
        self.assertIsNone(_grid(datetime(2026, 1, 1, tzinfo=timezone.utc), span))
