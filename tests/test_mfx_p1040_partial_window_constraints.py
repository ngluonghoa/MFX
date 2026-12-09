"""Regression witnesses for causal same-source partial-window constraints."""
from unittest import TestCase
from test_mfx_p970_civil_day_evidence import H, START
from test_mfx_p1030_partial_price_evidence import prices


class P1040Tests(TestCase):
    def test_only_visible_slots_supply_bounds(self):
        from tools.mfx_p1040_partial_window_constraints import visible_day_bounds
        index = {START: (START+H, prices()), START+H: (START+25*H, prices(10,20,1,10))}
        self.assertEqual(visible_day_bounds(index, START, START+24*H, H), (False,11,9))
        self.assertEqual(visible_day_bounds(index, START, START+25*H, H), (False,20,1))


class P1041Tests(TestCase):
    def test_partial_center_can_prove_only_against_complete_neighbor(self):
        from tools.mfx_p1040_partial_window_constraints import directional_constraint as relation
        self.assertEqual(relation((False,14,6),(True,13,7),"HIGH"),"PROVEN_STRICT")
        self.assertEqual(relation((False,14,6),(False,13,7),"HIGH"),"UNRESOLVED")
        self.assertEqual(relation((True,14,6),(False,15,5),"LOW"),"REFUTED_STRICT")
        self.assertEqual(relation((True,14,6),(False,14,6),"HIGH"),"REFUTED_STRICT")


class P1042Tests(TestCase):
    def test_one_unknown_neighbor_prevents_flank_proof(self):
        from tools.mfx_p1040_partial_window_constraints import flank_constraint
        center = (True,14,6)
        self.assertEqual(flank_constraint(center,((True,13,7),(False,None,None)),"LOW"),"UNRESOLVED")
        self.assertEqual(flank_constraint(center,((True,13,7),(False,15,5)),"LOW"),"REFUTED")


class P1043Tests(TestCase):
    def test_two_flanks_are_not_collapsed_to_one_observed_neighbor(self):
        from tools.mfx_p1040_partial_window_constraints import directional_window
        self.assertEqual(directional_window(((True,13,7),(True,14,6),(False,12,8)),1,"HIGH"),
                         ("PROVEN","UNRESOLVED","UNRESOLVED"))


class P1044Tests(TestCase):
    def test_dual_extreme_is_not_single_direction_and_unknown_stays_unknown(self):
        from tools.mfx_p1040_partial_window_constraints import window_constraints
        a = (True,13,7)
        self.assertEqual(window_constraints((a,(False,14,6),a),1)["geometry"],"DUAL_PROVEN")
        self.assertEqual(window_constraints((a,(False,14,8),a),1)["geometry"],"UNRESOLVED")


class P1045Tests(TestCase):
    def test_partial_center_is_distinct_from_unobserved_center(self):
        from test_mfx_p990_daily_pivot_deficit import rows_for
        from tools.mfx_p1040_partial_window_constraints import local_constraint_profile
        rows = rows_for((13,14,13),(7,6,7))
        index = {r.day+i*H: (r.known,r.prices) for r in (rows[0],rows[2]) for i in range(24)}
        cutoff = rows[-1].known
        self.assertEqual(local_constraint_profile(index,rows,1,cutoff,H)["center_state"],"UNOBSERVED")
        index[rows[1].day] = (rows[1].known,rows[1].prices)
        result = local_constraint_profile(index,rows,1,cutoff,H)
        self.assertEqual((result["center_state"],result["geometry"]),("PARTIAL","DUAL_PROVEN"))


class P1046Tests(TestCase):
    def test_exact_local_geometry_does_not_override_missing_newer_suffix(self):
        from test_mfx_p990_daily_pivot_deficit import rows_for
        from tools.mfx_p1040_partial_window_constraints import local_with_suffix
        rows = rows_for((13,14,13),(7,7,7))
        index = {r.day+i*H: (r.known,r.prices) for r in rows for i in range(24)}
        out = local_with_suffix(index,rows,rows,1,rows[-1].known+24*H,H)
        self.assertEqual(out["local_reason"],"HIGH")
        self.assertFalse(out["suffix_visible"])


class P1047Tests(TestCase):
    def test_late_neighbor_can_resolve_but_not_rewrite_original_geometry(self):
        from test_mfx_p990_daily_pivot_deficit import rows_for
        from tools.mfx_p1040_partial_window_constraints import constraint_transition
        rows = rows_for((13,14,13),(7,7,7))
        index = {r.day+i*H: (r.known,r.prices) for r in rows for i in range(24)}
        original = rows[-1].day+24*H
        a,b = constraint_transition(index,rows,rows,1,original,rows[-1].known,H)
        self.assertEqual((a["high"][2],b["high"][2]),("UNRESOLVED","PROVEN"))
        self.assertEqual((a["complete_days"],b["complete_days"]),(2,3))


class P1048Tests(TestCase):
    def test_repeated_unmatched_window_has_one_unique_witness(self):
        import json
        from test_mfx_p990_daily_pivot_deficit import rows_for
        from tools.mfx_p1040_partial_window_constraints import constraint_census
        rows = rows_for((13,14,13),(7,7,7))
        m5 = {r.day+i*H: (r.known,r.prices) for r in rows[:2] for i in range(24)}
        cutoff = rows[-1].known
        out = constraint_census(rows,rows[:2],m5,{},1,((cutoff,cutoff),(cutoff+H,cutoff+H)),step=H)
        self.assertEqual((out["witness_exposures"],out["unique_witnesses"],out["blocker_exposures"]),(2,1,2))
        self.assertNotIn(START.isoformat(),json.dumps(out))


class P1049Tests(TestCase):
    def test_live_constraint_report_reconciles_p1039_without_authority(self):
        from test_mfx_p970_civil_day_evidence import source
        from tools.mfx_p970_civil_day_evidence import evidence,m5_days
        from tools.mfx_p1040_partial_window_constraints import partial_window_evidence
        raw,commits = source(24)
        report = evidence(raw,commits,(),(),now=START+25*H)
        out = report["partial_window_constraints"]
        self.assertFalse(out["partial_pivot_confirmed"])
        self.assertFalse(out["missing_prices_reconstructed"])
        self.assertEqual(out["action"],"NO_SIGNAL")
        prior = report["partial_price_evidence"]
        prior["widths"]["1"]["h4_only"]["full"]["blocker_exposures"] = 1
        with self.assertRaisesRegex(ValueError,"P1049_CENSUS_DRIFT"):
            partial_window_evidence(raw,commits,(),m5_days(raw,commits),(),prior=prior)
