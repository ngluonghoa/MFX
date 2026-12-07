"""Regression evidence for bounded daily proxy reconstruction."""
from unittest import TestCase
from test_mfx_p277_civil_day_research import START, H, source
from tools.mfx_p970_civil_day_evidence import m5_days


class P970Tests(TestCase):
    def test_full_root_not_legacy_256_hour_limit(self):
        raw, commits = source(288, delay=H)
        days = m5_days(raw, commits)
        self.assertEqual(len(days), 12)
        self.assertEqual(days[-1].known, START+289*H)
        self.assertEqual(tuple(map(str, days[0].prices)), ("10", "11", "9", "10"))

    def test_missing_hour_not_reconstructed(self):
        self.assertEqual(len(m5_days(*source(48, missing=(5,)))), 1)
