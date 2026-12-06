"""Full rooted M5 readiness research; no market qualification or signal."""
from datetime import datetime, timedelta, timezone
from unittest import TestCase

START = datetime(2026, 1, 1, tzinfo=timezone.utc)
HOUR = timedelta(hours=1)


def clocks(n):
    return tuple((START+(i+1)*HOUR+timedelta(minutes=7), START+(i+1)*HOUR)
                 for i in range(n))


def fixture(n):
    from mfx_cache.td_m5_codec import ClosedM5Bar
    rows = tuple(ClosedM5Bar((START+timedelta(minutes=5*i)).isoformat(),
                             "1.1", "1.2", "1.0", "1.1")
                 for i in range(n*12))
    return rows, clocks(n)


class FullReadinessTests(TestCase):
    def test_p910_full_precursor_bound_explicit(self):
        from mfx_research.p232_delayed_middle_pairs import middle_pair_clock_census
        data = clocks(257)
        with self.assertRaisesRegex(ValueError, "P233_BOUNDED"):
            middle_pair_clock_census(data)
        full = middle_pair_clock_census(data, max_hours=1024)
        self.assertEqual(full.private_eligible_indices, tuple(range(4,257)))
        with self.assertRaisesRegex(ValueError, "P233_BOUNDED"):
            middle_pair_clock_census(data, max_hours=1025)
