"""P1162 sampled versus excluded full-root joint denominator."""
from unittest import TestCase

from mfx_research.unified_modes import MfxMode
from test_mfx_p940_full_d1_joint import clocks
from test_mfx_p278_d1_vintage_research import BASE
from test_mfx_p1144_option_b_ordinal_research import candidate
from tools.mfx_p1162_buffer_sample_custody import buffer_sample_custody


class P1162Tests(TestCase):
    def test_exact_latest_sample_and_excluded_denominators(self):
        seq = clocks(48)
        r = buffer_sample_custody(seq, ((BASE, candidate()),), tuple(range(16, 48)))
        self.assertEqual(r["full_joint"]["setups"], 44)
        self.assertEqual(r["sampled"]["setups"], 32)
        self.assertEqual(r["excluded"]["setups"], 12)
        self.assertFalse(r["independent_samples_inferred"])

    def test_non_latest_or_production_rejected(self):
        seq = clocks(48)
        with self.assertRaisesRegex(ValueError, "DENOMINATOR"):
            buffer_sample_custody(seq, (), tuple(range(4, 36)))
        with self.assertRaisesRegex(ValueError, "PRODUCTION_PROFILE"):
            buffer_sample_custody((), (), (), mode=MfxMode.PRODUCTION)
        self.assertEqual(buffer_sample_custody((), (), ())["full_joint"]["setups"], 0)
