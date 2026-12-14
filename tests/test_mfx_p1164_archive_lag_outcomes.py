"""P1164 archive availability proxy, not provider latency or first-known."""
from dataclasses import replace
from datetime import timedelta
from unittest import TestCase

from test_mfx_p940_full_d1_joint import clocks
from test_mfx_p1145_private_buffer_research import receipt, path
from tools.mfx_p1164_archive_lag_outcomes import archive_lag_outcomes, _lag_bin


class P1164Tests(TestCase):
    def test_exact_bins_and_boundary_join(self):
        self.assertEqual(_lag_bin(timedelta(minutes=15)), "15_TO_LT_60_MIN")
        self.assertEqual(_lag_bin(timedelta(minutes=60)), "60_TO_LT_240_MIN")
        self.assertEqual(_lag_bin(timedelta(minutes=240)), "GE_240_MIN")
        seq = clocks()
        a = replace(receipt(path(None), path(None)), cutoff_utc=seq[0][1]-timedelta(minutes=45))
        r = archive_lag_outcomes((a,), seq, (0,))
        self.assertEqual(sum(r["lag_setups"].values()), 1)
        self.assertEqual(sum(x["INTACT_OBSERVED_GRID"] for x in r["profiles"]["0"].values()), 2)
        self.assertFalse(r["publisher_first_known_verified"])
        with self.assertRaisesRegex(ValueError, "CLOCK_DRIFT"):
            archive_lag_outcomes((receipt(None, None),), seq, (0,))
