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
