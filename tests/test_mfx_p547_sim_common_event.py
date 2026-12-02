"""Common-event feature and detector integration regressions."""
from dataclasses import replace
from datetime import timedelta
from decimal import Decimal
import unittest

from mfx_research.p527_sim_catalog_suite import _market_bars
from mfx_research.p547_sim_common_event import SimEventPacket, compute_sim_event_features
from test_mfx_p527_sim_catalog_suite import _args_e01


def fixture():
    args = _args_e01()
    return SimEventPacket("SIM:EVENT-1", args[2], _market_bars(args)), args


class SimCommonEventTests(unittest.TestCase):
    def test_p547_canonical_event_inventory_rejects_duplicate_future_and_mixed_bars(self):
        packet, _ = fixture()
        features = compute_sim_event_features(packet)
        self.assertEqual(features, compute_sim_event_features(replace(packet, bars=tuple(reversed(packet.bars)))))
        self.assertEqual(features.instrument_version, "SIM:EURUSD")
        self.assertEqual(len(features.input_sha256), 64)
        for bad in (replace(packet, bars=packet.bars + packet.bars[:1]),
                    replace(packet, decision=packet.decision - timedelta(days=1)),
                    replace(packet, event_id="REAL:EVENT")):
            with self.assertRaises(ValueError):
                compute_sim_event_features(bad)
