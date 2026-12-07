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


class P971Tests(TestCase):
    def test_native_complete_grid_and_clock(self):
        from test_a04_p66_readonly_m5_h4_live_parity import native_batch
        from tools.mfx_p970_civil_day_evidence import h4_days
        labels = tuple((START+i*4*H).strftime("%Y-%m-%d %H:%M:%S") for i in range(6))
        bars = native_batch(labels).closed_bars
        history = tuple((START+(i+1)*4*H+H, (b,)) for i,b in enumerate(bars))
        days = h4_days(history)
        self.assertEqual(len(days), 1)
        self.assertEqual(days[0].known, START+25*H)
        self.assertEqual(h4_days(history[:2]+history[3:]), ())


class P972Tests(TestCase):
    def test_close_only_mismatch_is_not_parity(self):
        from dataclasses import replace
        from decimal import Decimal
        from tools.mfx_p970_civil_day_evidence import daily_parity
        a = m5_days(*source(48))
        b = (replace(a[0], prices=a[0].prices[:3]+(Decimal("10.5"),)),)
        r = daily_parity(a, b)
        self.assertEqual((r["common"], r["mismatch"], r["m5_only"]), (1, 1, 1))
        self.assertEqual(r["differing_fields"]["close"], 1)
        self.assertFalse(r["native_d1_comparable"])


class P973Tests(TestCase):
    def test_joint_clock_is_later_and_duplicate_rejected(self):
        from dataclasses import replace
        from tools.mfx_p970_civil_day_evidence import paired_day_clocks
        a = m5_days(*source(24))
        b = (replace(a[0], known=a[0].known+H),)
        self.assertEqual(paired_day_clocks(a,b), ((START, START+25*H, True),))
        with self.assertRaisesRegex(ValueError, "P973_DAY_IDENTITY_CLOCK"):
            paired_day_clocks(a+a,b)
        with self.assertRaisesRegex(ValueError, "P973_DAY_IDENTITY_CLOCK"):
            paired_day_clocks(a,(replace(a[0],known=START),))


class P974Tests(TestCase):
    def test_gap_and_late_seal_do_not_bridge(self):
        from tools.mfx_p970_civil_day_evidence import visible_day_suffix
        a = m5_days(*source(72, missing=tuple(range(24,48)), delay=H))
        self.assertEqual(visible_day_suffix(a,cutoff=START+72*H), ())
        self.assertEqual(visible_day_suffix(a,cutoff=START+73*H), a[-1:])
        self.assertEqual(visible_day_suffix(a,cutoff=START+24*H), ())


class P975Tests(TestCase):
    def test_source_availability_independent_at_original_clock(self):
        from dataclasses import replace
        from tools.mfx_p970_civil_day_evidence import independent_capacity
        a = m5_days(*source(24))
        b = (replace(a[0], known=a[0].known+2*H),)
        commits = ((START+25*H, START+25*H),)
        (m5,h4), = independent_capacity(commits,a,b)
        self.assertEqual((m5["days"],h4["days"]), (1,0))
        self.assertFalse(m5["one_one"])


class P976Tests(TestCase):
    def test_mismatch_breaks_common_contiguous_context(self):
        from dataclasses import replace
        from decimal import Decimal
        from tools.mfx_p970_civil_day_evidence import agreed_days, visible_day_suffix
        a = m5_days(*source(72))
        b = (a[0],replace(a[1],prices=a[1].prices[:3]+(Decimal("10.5"),)),a[2])
        common = agreed_days(a,b)
        self.assertEqual(common, (a[0],a[2]))
        self.assertEqual(visible_day_suffix(common,cutoff=START+72*H),a[2:])


class P977Tests(TestCase):
    def test_native_absence_not_promoted_by_proxy(self):
        from test_mfx_p940_full_d1_joint import clocks
        from tools.mfx_p970_civil_day_evidence import native_proxy_exposure
        r = native_proxy_exposure(clocks(), (), (), ())
        self.assertEqual(r["joint_states"], {
            "NO_ARCHIVE|D1_NO_CAPACITY|M5_NO_CAPACITY|H4_NO_CAPACITY|AGREED_NO_CAPACITY":1})
        self.assertFalse(r["native_d1_replacement_authorized"])


class P978Tests(TestCase):
    def test_late_capacity_not_reclassified(self):
        from dataclasses import replace
        from decimal import Decimal
        from tools.mfx_p970_civil_day_evidence import proxy_decision_cohorts
        a = m5_days(*source(144))
        a = tuple(replace(row,prices=(Decimal("10"),Decimal(hi),Decimal(lo),Decimal("10")))
                  for row,hi,lo in zip(a,(11,13,11,14,11,11),(9,9,7,9,6,9)))
        end = START+145*H
        a = a[:-1]+(replace(a[-1],known=end),)
        r = proxy_decision_cohorts(((end,end),),a,a)
        self.assertEqual(r["full"]["decision_only"],1)
        self.assertFalse(r["original_setup_reclassified"])
