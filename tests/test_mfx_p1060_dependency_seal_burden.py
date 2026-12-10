"""Exact fixed-horizon burden regression witnesses."""
from unittest import TestCase
from test_mfx_p970_civil_day_evidence import START, H, source
from test_mfx_p990_daily_pivot_deficit import rows_for
from test_mfx_p1050_suffix_dependencies import clocks_for


class P1060Tests(TestCase):
    def test_partial_and_late_slots_count_independently(self):
        from tools.mfx_p1050_suffix_dependencies import dependency_days
        from tools.mfx_p1060_dependency_seal_burden import dependency_slot_burden
        rows = rows_for((13,14),(7,7))
        clocks = clocks_for(rows)
        del clocks[rows[0].day]
        cutoff = rows[1].day+24*H
        deps = dependency_days(tuple(r.day for r in rows),rows[1:],clocks,cutoff,H)
        self.assertEqual(dependency_slot_burden(deps,clocks,cutoff,H),
                         {"expected":48,"visible":23,"later_sealed":24,"absent":1})


class P1061Tests(TestCase):
    def test_isolated_and_adjacent_missing_days_do_not_collapse(self):
        from tools.mfx_p1060_dependency_seal_burden import deficit_runs
        deps = tuple((START+i*24*H,"PARTIAL_ARCHIVE" if missing else "COMPLETE_VISIBLE",
                      None if missing else START+(i+1)*24*H)
                     for i,missing in enumerate((True,False,True,True)))
        self.assertEqual(deficit_runs(deps),(1,2))
        with self.assertRaisesRegex(ValueError,"P1061_DEPENDENCY_GRID"):
            deficit_runs(deps[::2])


class P1062Tests(TestCase):
    def test_same_seal_is_one_cohort_with_two_roles(self):
        from tools.mfx_p1060_dependency_seal_burden import seal_cohorts
        seal = START+50*H
        local = ((START,"COMPLETE_VISIBLE",seal),)
        bridge = ((START+24*H,"COMPLETE_VISIBLE",seal),
                  (START+48*H,"PARTIAL_ARCHIVE",None))
        self.assertEqual(seal_cohorts(local,bridge),{seal:{"local":1,"bridge":1}})


class P1063Tests(TestCase):
    def test_critical_cohort_counts_ties_and_elapsed_closure_lag(self):
        from tools.mfx_p1060_dependency_seal_burden import critical_burden
        seal = START+50*H
        local = ((START,"COMPLETE_VISIBLE",seal),)
        bridge = ((START+24*H,"FULL_GRID_NOT_YET_SEALED",seal),)
        out = critical_burden(local,bridge,START+48*H,START+49*H)
        self.assertEqual(out,{"role":"TIED","critical_days":2,
            "closure_lag_us":7200000000,"original_remaining_us":7200000000,
            "decision_remaining_us":3600000000})
        self.assertIsNone(critical_burden(local,((START+24*H,"PARTIAL_ARCHIVE",None),),
                                         START+48*H,START+49*H)["critical_days"])


class P1064Tests(TestCase):
    def test_cleared_cohort_remains_countable_with_missing_neighbor(self):
        from tools.mfx_p1060_dependency_seal_burden import cohort_clearance
        local = ((START,"FULL_GRID_NOT_YET_SEALED",START+50*H),)
        bridge = ((START+24*H,"FULL_GRID_NOT_YET_SEALED",START+50*H),
                  (START+48*H,"PARTIAL_ARCHIVE",None))
        out = cohort_clearance(local,bridge,START+49*H,START+50*H)
        self.assertEqual(out["cleared"],{"cohorts":1,"local_days":1,"bridge_days":1})
        self.assertEqual(out["still_late"]["cohorts"],0)


class P1065Tests(TestCase):
    def test_fixed_clearance_does_not_count_new_day_slots_as_gains(self):
        from tools.mfx_p1050_suffix_dependencies import fixed_horizon_dependencies
        from tools.mfx_p1060_dependency_seal_burden import slot_burden_transition
        rows = rows_for((13,14,13,12),(7,7,7,7))
        clocks = clocks_for(rows[:3])
        a,b = rows[2].day+24*H,rows[3].day+24*H
        local,bridge = fixed_horizon_dependencies(rows[:3],rows[:3],clocks,a,H)
        later_local,later_bridge = fixed_horizon_dependencies(rows[:3],rows[:3],clocks,b,H)
        out = slot_burden_transition(local,bridge,later_local,later_bridge,clocks,a,b,H)
        self.assertEqual(out["local"]["newly_visible"],24)
        self.assertEqual(out["bridge"]["newly_visible"],0)
        self.assertEqual(out["added"]["absent"],24)


class P1066Tests(TestCase):
    def test_shared_seal_counts_days_per_role_not_number_of_cohorts(self):
        from tools.mfx_p1050_suffix_dependencies import horizon_transition,fixed_horizon_dependencies
        from tools.mfx_p1060_dependency_seal_burden import cohort_clearance,reconcile_cohort_days
        rows = rows_for((13,14,13,12),(7,7,7,7))
        clocks = clocks_for(rows)
        a,b = rows[-1].day+24*H,rows[-1].known
        local,bridge = fixed_horizon_dependencies(rows[:3],rows,clocks,a,H)
        profile = horizon_transition(rows[:3],rows,clocks,a,b,H)
        counts = cohort_clearance(local,bridge,a,b)
        reconcile_cohort_days(counts,profile)
        counts["cleared"]["bridge_days"] = 0
        with self.assertRaisesRegex(ValueError,"P1066_COHORT_DRIFT"):
            reconcile_cohort_days(counts,profile)


class P1067Tests(TestCase):
    def test_missing_bridge_is_not_a_late_full_seal_or_new_pivot(self):
        from tools.mfx_p1060_dependency_seal_burden import burden_profile
        rows = rows_for((13,14,13,12),(7,7,7,7))
        index = {r.day+i*H:(r.known,r.prices) for r in rows[:3] for i in range(24)}
        out,_,_,_ = burden_profile(index,rows[:3],rows[:3],1,"HIGH",
                                   rows[-1].known,rows[-1].known,H)
        self.assertEqual(out["obstruction"],"FIXED_ARCHIVE_INCOMPLETE")
        self.assertEqual(out["bridge_deficit_runs"],[1])
        self.assertEqual(out["slots"]["bridge"]["original"]["absent"],24)
        self.assertIsNone(out["critical"]["closure_lag_us"])


class P1068Tests(TestCase):
    def test_repeated_witness_has_distinct_unique_days_and_seal_cohorts(self):
        import json
        from tools.mfx_p1060_dependency_seal_burden import burden_census
        from tools.mfx_p1050_suffix_dependencies import horizon_census
        rows = rows_for((13,14,13),(7,7,7))
        index = {r.day+i*H:(r.known,r.prices) for r in rows[:2] for i in range(24)}
        cutoff = rows[-1].known
        pairs = ((cutoff,cutoff),(cutoff+H,cutoff+H))
        out = burden_census(rows,rows[:2],index,{},1,pairs,step=H)
        old = horizon_census(rows,rows[:2],index,{},1,pairs,step=H)
        self.assertEqual(out["prior_exposure_profiles"],old["exposure_profiles"])
        self.assertEqual(out["prior_unique_witness_profiles"],old["unique_witness_profiles"])
        self.assertEqual((out["unique_fixed_dependency_days"],out["unique_fixed_seal_cohorts"]),(3,2))
        self.assertEqual(out["burden"]["local_missing_slot_exposures"],48)
        self.assertNotIn(START.isoformat(),json.dumps(out))


class P1069Tests(TestCase):
    def test_live_burden_reconciles_exact_p1059_profiles_without_authority(self):
        from tools.mfx_p970_civil_day_evidence import evidence,m5_days
        from tools.mfx_p1060_dependency_seal_burden import dependency_seal_evidence
        raw,commits = source(24)
        report = evidence(raw,commits,(),(),now=START+25*H)
        out = report["dependency_seal_burden"]
        self.assertFalse(out["source_admission"])
        self.assertFalse(out["missing_slots_backfilled"])
        self.assertTrue(out["archive_seal_is_not_publisher_first_known"])
        self.assertEqual(out["action"],"NO_SIGNAL")
        prior = report["suffix_dependencies"]
        prior["widths"]["1"]["m5_only"]["full"]["exposure_profiles"] = {"invalid":1}
        with self.assertRaisesRegex(ValueError,"P1069_PROFILE_DRIFT"):
            dependency_seal_evidence(raw,commits,(),m5_days(raw,commits),(),prior=prior)
