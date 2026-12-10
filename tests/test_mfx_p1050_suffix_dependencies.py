"""Synthetic causal suffix dependency regressions."""
from unittest import TestCase
from test_mfx_p970_civil_day_evidence import START, H, source
from test_mfx_p990_daily_pivot_deficit import rows_for


def clocks_for(rows):
    return {r.day+i*H: r.known for r in rows for i in range(24)}


class P1050Tests(TestCase):
    def test_bridge_excludes_witness_and_current_open_day(self):
        from tools.mfx_p1050_suffix_dependencies import bridge_days
        rows = rows_for((13,14,13,12,13),(7,7,7,7,7))
        self.assertEqual(bridge_days(rows[:3], rows[-1].known), tuple(r.day for r in rows[3:]))
        self.assertEqual(bridge_days(rows[:3], rows[2].known), ())
        with self.assertRaisesRegex(ValueError,"P1050_WINDOW"):
            bridge_days(rows[:3], rows[1].known)


class P1051Tests(TestCase):
    def test_partial_dependency_has_no_seal_and_late_complete_has_exact_seal(self):
        from tools.mfx_p1050_suffix_dependencies import dependency_days
        rows = rows_for((13,14),(7,7))
        clocks = clocks_for(rows)
        del clocks[rows[0].day]
        cutoff = rows[1].day+24*H
        deps = dependency_days(tuple(r.day for r in rows),rows[1:],clocks,cutoff,H)
        self.assertEqual(deps,((rows[0].day,"PARTIAL_ARCHIVE",None),
                               (rows[1].day,"FULL_GRID_NOT_YET_SEALED",rows[1].known)))
        with self.assertRaisesRegex(ValueError,"P1051_SEAL_DRIFT"):
            dependency_days(tuple(r.day for r in rows),rows,clocks,cutoff,H)


class P1052Tests(TestCase):
    def test_missing_day_dominates_late_without_erasing_either_count(self):
        from tools.mfx_p1050_suffix_dependencies import dependency_summary
        deps = ((START,"NO_ARCHIVE_SLOTS",None),
                (START+24*H,"FULL_GRID_NOT_YET_SEALED",START+49*H))
        out = dependency_summary(deps)
        self.assertEqual((out["status"],out["missing_days"],out["late_days"]),("INCOMPLETE_ARCHIVE",1,1))
        self.assertEqual(dependency_summary(())["status"],"EMPTY")
        self.assertEqual(dependency_summary(deps[1:])["status"],"UNSEALED")


class P1053Tests(TestCase):
    def test_newer_missing_day_does_not_reduce_complete_local_geometry(self):
        from tools.mfx_p1050_suffix_dependencies import fixed_horizon_dependencies, dependency_summary
        rows = rows_for((13,14,13,12),(7,7,7,7))
        clocks = clocks_for(rows[:3])
        local, bridge = fixed_horizon_dependencies(rows[:3],rows[:3],clocks,rows[-1].known,H)
        self.assertEqual(dependency_summary(local)["status"],"COMPLETE_VISIBLE")
        self.assertEqual(dependency_summary(bridge)["status"],"INCOMPLETE_ARCHIVE")
        self.assertEqual(bridge,((rows[3].day,"NO_ARCHIVE_SLOTS",None),))


class P1054Tests(TestCase):
    def test_critical_seal_preserves_role_and_rejects_incomplete_deadline(self):
        from tools.mfx_p1050_suffix_dependencies import critical_seal
        a = ((START,"COMPLETE_VISIBLE",START+25*H),)
        b = ((START+24*H,"FULL_GRID_NOT_YET_SEALED",START+49*H),)
        self.assertEqual(critical_seal(a,b),(START+49*H,"NEWER_BRIDGE"))
        self.assertEqual(critical_seal(a,()),(START+25*H,"LOCAL"))
        self.assertEqual(critical_seal(a,((START+24*H,"PARTIAL_ARCHIVE",None),)),
                         (None,"INCOMPLETE_ARCHIVE"))
        self.assertEqual(critical_seal(a,((START+24*H,"COMPLETE_VISIBLE",START+25*H),))[1],"TIED")


class P1055Tests(TestCase):
    def test_fixed_seal_can_clear_while_newly_closed_day_blocks(self):
        from tools.mfx_p1050_suffix_dependencies import horizon_transition
        rows = rows_for((13,14,13,12),(7,7,7,7))
        a = rows[2].day+24*H
        b = rows[3].day+24*H
        out = horizon_transition(rows[:3],rows[:3],clocks_for(rows[:3]),a,b,H)
        self.assertEqual(out["fixed_seal_state"],"DECISION_VISIBLE")
        self.assertEqual(out["decision_local"]["status"],"COMPLETE_VISIBLE")
        self.assertEqual(out["decision_fixed_bridge"]["status"],"EMPTY")
        self.assertEqual(out["decision_added_bridge"]["status"],"INCOMPLETE_ARCHIVE")
        with self.assertRaisesRegex(ValueError,"P1055_CLOCK_ORDER"):
            horizon_transition(rows[:3],rows[:3],clocks_for(rows[:3]),b,a,H)


class P1056Tests(TestCase):
    def test_exact_local_high_remains_suffix_blocked_without_newer_archive_day(self):
        from tools.mfx_p1050_suffix_dependencies import causal_horizon_profile
        rows = rows_for((13,14,13,12),(7,7,7,7))
        index = {r.day+i*H:(r.known,r.prices) for r in rows[:3] for i in range(24)}
        cutoff = rows[-1].known
        horizon,a,b = causal_horizon_profile(index,rows[:3],rows[:3],1,cutoff,cutoff,H)
        self.assertEqual(a["local_reason"],"HIGH")
        self.assertFalse(b["suffix_visible"])
        self.assertEqual(horizon["fixed_critical_role"],"INCOMPLETE_ARCHIVE")


class P1057Tests(TestCase):
    def test_fixed_clearance_is_not_counterpart_match_when_new_day_is_missing(self):
        from tools.mfx_p1050_suffix_dependencies import decision_obstruction
        base = {"fixed_seal_state":"DECISION_VISIBLE","decision_added_bridge":{"status":"INCOMPLETE_ARCHIVE"}}
        self.assertEqual(decision_obstruction("HIGH",base,{"suffix_visible":False}),
                         "NEWLY_CLOSED_DEPENDENCY_BLOCKED")
        base["decision_added_bridge"] = {"status":"EMPTY"}
        self.assertEqual(decision_obstruction("HIGH",base,{"suffix_visible":True,"local_reason":"LOW"}),
                         "VISIBLE_DIFFERENT_GEOMETRY")
        self.assertEqual(decision_obstruction("HIGH",base,{"suffix_visible":True,"local_reason":"HIGH"}),
                         "COUNTERPART_DIRECTION_VISIBLE")


class P1058Tests(TestCase):
    def test_repeated_source_only_window_retains_exact_prior_denominator(self):
        import json
        from tools.mfx_p1050_suffix_dependencies import horizon_census
        from tools.mfx_p1040_partial_window_constraints import constraint_census
        rows = rows_for((13,14,13),(7,7,7))
        m5 = {r.day+i*H:(r.known,r.prices) for r in rows[:2] for i in range(24)}
        cutoff = rows[-1].known
        pairs = ((cutoff,cutoff),(cutoff+H,cutoff+H))
        out = horizon_census(rows,rows[:2],m5,{},1,pairs,step=H)
        prior = constraint_census(rows,rows[:2],m5,{},1,pairs,step=H)
        self.assertEqual(out["prior_exposure_transitions"],prior["exposure_transitions"])
        self.assertEqual(out["prior_unique_witness_transitions"],prior["unique_witness_transitions"])
        self.assertEqual((out["witness_exposures"],out["unique_witnesses"]),(2,1))
        self.assertEqual(out["exposure_obstructions"],{"HIGH|FIXED_ARCHIVE_INCOMPLETE":2})
        self.assertNotIn(START.isoformat(),json.dumps(out))


class P1059Tests(TestCase):
    def test_live_suffix_dependencies_reconcile_p1049_without_authority(self):
        from tools.mfx_p970_civil_day_evidence import evidence,m5_days
        from tools.mfx_p1050_suffix_dependencies import suffix_dependency_evidence
        raw,commits = source(24)
        report = evidence(raw,commits,(),(),now=START+25*H)
        out = report["suffix_dependencies"]
        self.assertFalse(out["source_admission"])
        self.assertFalse(out["missing_days_backfilled"])
        self.assertTrue(out["fixed_horizon_is_not_actual_suffix_qualification"])
        self.assertEqual(out["action"],"NO_SIGNAL")
        prior = report["partial_window_constraints"]
        prior["widths"]["1"]["m5_only"]["full"]["exposure_transitions"] = {"invalid":1}
        with self.assertRaisesRegex(ValueError,"P1059_TRANSITION_DRIFT"):
            suffix_dependency_evidence(raw,commits,(),m5_days(raw,commits),(),prior=prior)
