"""Regression witnesses for private causal blocker grid research."""
from unittest import TestCase
from test_mfx_p970_civil_day_evidence import H, START
from test_mfx_p990_daily_pivot_deficit import rows_for
from test_mfx_p1010_source_witness_obstruction import slots


class P1020Tests(TestCase):
    def test_partial_grid_does_not_conflate_late_and_absent(self):
        from tools.mfx_p1020_blocking_grid import slot_partition
        day = START
        out = slot_partition({day:day+H,day+H:day+25*H},day,day+24*H,H)
        self.assertEqual(out[:3],("VISIBLE","LATE","ABSENT"))
        self.assertEqual(out.count("ABSENT"),22)


class P1021Tests(TestCase):
    def test_adjacent_absent_and_late_slots_remain_separate_runs(self):
        from tools.mfx_p1020_blocking_grid import obstruction_runs
        self.assertEqual(obstruction_runs(("ABSENT","ABSENT","LATE","VISIBLE","ABSENT")),
                         {"ABSENT":(2,1),"LATE":(1,)})


class P1022Tests(TestCase):
    def test_h4_presence_cannot_fill_missing_m5_hours(self):
        from tools.mfx_p1020_blocking_grid import aligned_grid
        day=START
        out=aligned_grid({day:day+H},{day:day+4*H},day,day+24*H)
        self.assertEqual(out[0],("VISIBLE",1,0,3))
        self.assertEqual(out[1],("ABSENT",0,0,4))


class P1023Tests(TestCase):
    def test_incomplete_day_has_no_fabricated_seal_deadline(self):
        from tools.mfx_p1020_blocking_grid import remaining_seal
        day=START
        clocks={day+i*H:day+25*H for i in range(24)}
        self.assertEqual(remaining_seal(clocks,day,day+24*H,H),3600000000)
        del clocks[day]
        self.assertIsNone(remaining_seal(clocks,day,day+24*H,H))
