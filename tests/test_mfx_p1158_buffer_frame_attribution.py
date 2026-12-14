"""P1158 frame attribution is not an inferred missing-price outcome."""
from unittest import TestCase

from mfx_research.unified_modes import MfxMode
from test_mfx_p1145_private_buffer_research import path, receipt
from tools.mfx_p1158_buffer_frame_attribution import frame_attribution, _classify


class P1158Tests(TestCase):
    def test_all_frame_combinations(self):
        expected = (("BOTH_BREACH", "H1_ONLY_BREACH", "H1_ONLY_BREACH"),
                    ("H4_ONLY_BREACH", "BOTH_INTACT", "H4_UNKNOWN"),
                    ("H4_ONLY_BREACH", "H1_UNKNOWN", "BOTH_UNKNOWN"))
        self.assertEqual(tuple(tuple(_classify(a, b) for b in (True, False, None))
                               for a in (True, False, None)), expected)

    def test_observed_breach_survives_missing_other_frame(self):
        r = frame_attribution((receipt(path("-0.00005", False), None),))
        self.assertEqual(r["profiles"]["0"]["H1_ONLY_BREACH"], 2)
        self.assertEqual(r["profiles"]["0.00005"]["BOTH_UNKNOWN"], 2)
        self.assertFalse(r["parameter_selected"])
        with self.assertRaisesRegex(ValueError, "PRODUCTION_PROFILE"):
            frame_attribution((), mode=MfxMode.PRODUCTION)
