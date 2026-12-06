"""Hermetic full-rooted private D1 cohort tests, no source or execution authority."""
from datetime import timedelta
from unittest import TestCase
from test_mfx_p278_d1_vintage_research import BASE, H, row, snap


def clocks(n=1):
    return tuple((BASE + (i + 1) * H + timedelta(minutes=7), BASE + (i + 1) * H)
                 for i in range(n))


class FullD1JointTests(TestCase):
    def test_p940_later_visible_whole_vintage_never_backfills_setup(self):
        from tools.mfx_p940_full_d1_joint import vintage_pairs
        a = snap(BASE, (row(24), row(25)))
        b = snap(BASE + timedelta(minutes=20), (row(25),))
        history = ((BASE, a), (BASE + timedelta(minutes=30), b))
        self.assertEqual(vintage_pairs(clocks(), history), ((a, b),))
        self.assertEqual(vintage_pairs(clocks(), history[1:]), ((None, b),))
