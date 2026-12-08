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


class P1024Tests(TestCase):
    def test_local_window_gap_is_distinct_from_newer_suffix_block(self):
        from tools.mfx_p1020_blocking_grid import blocking_days
        a=rows_for((13,12,11),(9,7,9))
        cutoff=a[-1].known
        self.assertEqual(blocking_days(("LOW",a),a[:2],slots(a[:2]),1,cutoff=cutoff,step=H),
                         (("RIGHT",a[-1].day,"NO_ARCHIVE_SLOTS"),))
        self.assertEqual(blocking_days(("LOW",a),a,slots(a),1,cutoff=cutoff+24*H,step=H),
                         (("NEWER_SUFFIX",a[-1].day+24*H,"NO_ARCHIVE_SLOTS"),))


class P1025Tests(TestCase):
    def test_partial_day_reports_missing_geometry_not_recoverability(self):
        from tools.mfx_p1020_blocking_grid import blocker_grid_profile
        day=START
        out=blocker_grid_profile({day:day+H},{day:day+4*H},day,day+24*H,H)
        self.assertEqual((out["visible"],out["absent"],out["late"]),(1,23,0))
        self.assertEqual(out["aligned_counts"]["VISIBLE|1|0|3"],1)
        self.assertIsNone(out["remaining_seal_microseconds"])


class P1026Tests(TestCase):
    def test_unmatched_event_keeps_blocker_day_distinct_from_center(self):
        from tools.mfx_p1020_blocking_grid import blocker_events
        a=rows_for((13,12,11),(9,7,9))
        out=blocker_events(a,a[:2],slots(a[:2]),{},1,a[-1].known,H)
        self.assertEqual(out,{(a[1].day,"LOW"):
                             (("RIGHT",a[-1].day,"NO_ARCHIVE_SLOTS"),)})


class P1027Tests(TestCase):
    def test_decision_can_resolve_late_not_absent_slots(self):
        from tools.mfx_p1020_blocking_grid import blocker_transition
        day=START
        clocks={day+i*H:day+25*H for i in range(24)}
        self.assertEqual(blocker_transition(clocks,day,day+24*H,day+25*H,H),
                         ("ALL_VISIBLE",24))
        del clocks[day]
        self.assertEqual(blocker_transition(clocks,day,day+24*H,day+25*H,H),
                         ("PARTIAL_REMAINS",23))


class P1028Tests(TestCase):
    def test_repeated_witness_and_blocker_day_do_not_inflate_unique_counts(self):
        from tools.mfx_p1020_blocking_grid import blocker_census
        a=rows_for((13,12,11),(9,7,9))
        cutoff=a[-1].known
        out=blocker_census(a,a[:2],slots(a[:2]),{},1,
                           ((cutoff,cutoff),(cutoff+H,cutoff+H)),step=H)
        self.assertEqual((out["unique_witnesses"],out["unique_blocker_days"],
                          out["witness_exposures"],out["blocker_exposures"]),(1,1,2,2))
        self.assertEqual(out["blocker_states"],{"RIGHT|NO_ARCHIVE_SLOTS":2})


class P1029Tests(TestCase):
    def test_live_blocking_grid_reconciles_p1019_and_redacts_private_values(self):
        import json
        from test_mfx_p970_civil_day_evidence import source
        from tools.mfx_p970_civil_day_evidence import evidence,m5_days
        from tools.mfx_p1020_blocking_grid import blocking_grid_evidence
        raw,commits=source(24)
        report=evidence(raw,commits,(),(),now=START+25*H)
        out=report["blocking_grid"]
        self.assertEqual(out["widths"]["1"]["h4_only"]["full"]["witness_exposures"],0)
        self.assertEqual(out["action"],"NO_SIGNAL")
        self.assertFalse(out["missing_slots_backfilled"])
        self.assertNotIn(START.isoformat(),json.dumps(out))
        self.assertNotIn("prices",json.dumps(out))
        prior=report["source_witness_obstruction"]
        prior["widths"]["1"]["h4_only"]["full"]["original"]["exposures"]=1
        with self.assertRaisesRegex(ValueError,"P1029_SOURCE_DRIFT"):
            blocking_grid_evidence(raw,commits,(),m5_days(raw,commits),(),prior=prior)
