"""Original joint clocks, legacy replay parity and non-public source data."""
import json
from unittest import TestCase
from dataclasses import replace
from tools.mfx_p1167_full_delayed_replay import full_delayed_replay
from tools.mfx_p970_civil_day_evidence import full_buffer_research
from test_mfx_p232_delayed_middle_pairs import shaped
from test_mfx_p970_civil_day_evidence import source
from mfx_research.p232_delayed_middle_pairs import (
    PrivateDelayedMiddleReplay, replay_delayed_middle_pairs,
)


class P1167Tests(TestCase):
    def test_p1167_exact_legacy_joint_technical_and_buffer_parity(self):
        raw, clocks = shaped()
        legacy = replay_delayed_middle_pairs(raw, clocks, (), ())
        report = full_delayed_replay(raw, clocks, (), ())
        self.assertEqual(report["technical_coverage"],
                         PrivateDelayedMiddleReplay._summary(legacy.joint_clock_samples))
        self.assertEqual(report["buffer_research"],
                         legacy.public_summary()["option_b_buffered_invalidation_research"])
        self.assertEqual(report["trigger_slot_accounting"]["distinct_paired_trigger_slots"], 1)
        self.assertFalse(report["may_trade"])
        public = json.dumps(report)
        for value in ('"B2"', '"S2"', '1.17', 'slot_sha256'):
            self.assertNotIn(value, public)

    def test_p1167_full_root_denominator_and_buffer_reconciliation(self):
        raw, clocks = source(300)
        report = full_delayed_replay(raw, clocks, (), ())
        self.assertEqual(report["joint_clock_setups"], 296)
        self.assertEqual(report["not_replayed_due_to_limit"], 264)
        self.assertEqual(report["technical_coverage"]["middle_pairs_replayed"], 32)
        buffers = full_buffer_research(raw, clocks, (), ())
        self.assertEqual({k: buffers[k] for k in report["buffer_research"]},
                         report["buffer_research"])

    def test_p1167_empty_and_misaligned_prefix_fail_closed(self):
        self.assertEqual(full_delayed_replay((), (), (), ())["joint_clock_setups"], 0)
        raw, clocks = shaped()
        bad = (replace(raw[0], start_utc=raw[1].start_utc),) + raw[1:]
        with self.assertRaisesRegex(ValueError, "P917_RAW_HOUR_JOIN_DRIFT"):
            full_delayed_replay(bad, clocks, (), ())
