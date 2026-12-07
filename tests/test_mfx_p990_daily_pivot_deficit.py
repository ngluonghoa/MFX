"""Causal pivot attribution, separate from trading or source admission."""
from datetime import timedelta
from dataclasses import replace
from decimal import Decimal
from unittest import TestCase
from test_mfx_p970_civil_day_evidence import START, H, source, SEAL_DELAY
from tools.mfx_p970_civil_day_evidence import m5_days
from tools.mfx_p990_daily_pivot_deficit import candidate_reasons


def rows_for(hi, lo):
    rows = m5_days(*source(24*len(hi)))
    return tuple(replace(r,prices=(Decimal(10),Decimal(h),Decimal(low),Decimal(10)))
                 for r,h,low in zip(rows,hi,lo))


class P990Tests(TestCase):
    def test_strict_dual_and_tie_rejections_are_distinct(self):
        self.assertEqual(candidate_reasons(rows_for((11,13,11),(9,7,9)),1),{1:"DUAL_EXTREME"})
        self.assertEqual(candidate_reasons(rows_for((11,13,13),(9,9,9)),1),{1:"BOTH_TIE"})
        self.assertEqual(candidate_reasons(rows_for((11,13,11),(9,9,9)),1),{1:"HIGH"})
        with self.assertRaisesRegex(ValueError,"P990_GAP"):
            candidate_reasons(rows_for((11,12,11),(9,9,9))[::2],1)


class P991Tests(TestCase):
    def test_neighbor_seal_controls_causal_pivot_witness(self):
        from tools.mfx_p990_daily_pivot_deficit import pivot_witness_clocks
        rows=rows_for((11,13,11),(9,9,9))
        cutoff=rows[-1].known
        self.assertEqual(pivot_witness_clocks(rows,1,cutoff=cutoff),
                         {(rows[1].day,"HIGH"):cutoff})
        with self.assertRaisesRegex(ValueError,"P991_FUTURE_WITNESS"):
            pivot_witness_clocks(rows,1,cutoff=cutoff-H)


class P992Tests(TestCase):
    def test_closed_grid_never_bridges_gap_or_uses_unclosed_day(self):
        from tools.mfx_p990_daily_pivot_deficit import seal_exclusion
        rows=rows_for((11,13,11,12),(9,9,9,9))
        cutoff=rows[2].day+24*H
        self.assertEqual(seal_exclusion(rows,cutoff=cutoff),
                         {"causal_rows":0,"closed_grid_rows":3,"late_seal_rows":1,
                          "excluded_rows":3,"counterfactual_only":True})
        self.assertEqual(seal_exclusion(rows[::2],cutoff=cutoff)["closed_grid_rows"],1)


class P993Tests(TestCase):
    def test_seal_limited_capacity_is_not_causal_capacity(self):
        from tools.mfx_p990_daily_pivot_deficit import capacity_attribution
        rows=rows_for((11,13,11,14,11,11),(9,9,7,9,6,9))
        cutoff=rows[-1].day+24*H
        out=capacity_attribution(rows,1,cutoff=cutoff)
        self.assertEqual((out["causal_state"],out["closed_grid_state"],out["cause"]),
                         ("ROW_SHORT","CAPACITY","LATE_SEAL_CAPACITY"))
        self.assertFalse(out["original_setup_reclassified"])
        self.assertEqual(capacity_attribution(rows,1,cutoff=rows[-1].known)["cause"],
                         "CAUSAL_CAPACITY")


class P994Tests(TestCase):
    def test_census_preserves_independent_source_opportunities(self):
        from tools.mfx_p990_daily_pivot_deficit import original_candidate_census
        rows=rows_for((11,13,11),(9,9,9))
        end=rows[-1].known+H
        out=original_candidate_census(((end+SEAL_DELAY,end),),rows,())
        self.assertEqual(out["m5"]["1"],{"setups":1,"interior_exposures":1,"reasons":{"HIGH":1}})
        self.assertEqual(out["h4"]["1"]["interior_exposures"],0)
        self.assertEqual(out["agreed"]["1"]["interior_exposures"],0)


class P995Tests(TestCase):
    def test_matching_identity_can_have_distinct_causal_witness_seals(self):
        from tools.mfx_p990_daily_pivot_deficit import source_pivot_identity
        rows=rows_for((11,13,11),(9,9,9))
        late=rows[:-1]+(replace(rows[-1],known=rows[-1].known+H),)
        out=source_pivot_identity(rows,late,cutoff=late[-1].known,width=1)
        self.assertEqual((out["common"],out["m5_earlier"],out["h4_earlier"],out["same_seal"]),(1,1,0,0))
        early=source_pivot_identity(rows,late,cutoff=rows[-1].known,width=1)
        self.assertEqual((early["m5_only"],early["h4_only"],early["common"]),(1,0,0))


class P996Tests(TestCase):
    def test_right_closure_and_archive_delay_are_separate(self):
        from tools.mfx_p990_daily_pivot_deficit import witness_delay_summary
        rows=rows_for((11,13,11),(9,9,9))
        out=witness_delay_summary(rows,1,cutoff=rows[-1].known)
        self.assertEqual(out["right_closure_microseconds"],172800000000)
        self.assertEqual(out["archive_lag_max_microseconds"],SEAL_DELAY//timedelta(microseconds=1))
        self.assertFalse(out["publisher_first_known_verified"])


class P997Tests(TestCase):
    def test_late_witness_gain_never_rewrites_original(self):
        from tools.mfx_p990_daily_pivot_deficit import pivot_identity_transition
        rows=rows_for((11,13,11),(9,9,9))
        original=rows[-1].day+24*H
        out=pivot_identity_transition(rows,1,original=original,decision=rows[-1].known)
        self.assertEqual(out,{"original_pivots":0,"decision_pivots":1,"retained":0,
                             "gained":1,"lost":0,"original_setup_reclassified":False})
        with self.assertRaisesRegex(ValueError,"P997_CLOCK_ORDER"):
            pivot_identity_transition(rows,1,original=rows[-1].known,decision=original)


class P998Tests(TestCase):
    def test_full_and_joint_denominators_keep_seal_deficit_distinct(self):
        from tools.mfx_p990_daily_pivot_deficit import cohort_pivot_attribution
        rows=rows_for((11,13,11),(9,9,9))
        raw,commits=source(72)
        out=cohort_pivot_attribution(commits,rows,rows)
        full=out["widths"]["1"]["full"]
        self.assertEqual(full["setups"],72)
        self.assertEqual(sum(full["causes"].values()),72)
        self.assertEqual(full["pivots"]["decision_pivots"],
                         full["pivots"]["retained"]+full["pivots"]["gained"])
        self.assertGreater(full["pivots"]["gained"],0)
        self.assertFalse(out["original_setup_reclassified"])


class P999Tests(TestCase):
    def test_integrated_deficit_keeps_reconciled_redacted_no_signal(self):
        import json
        from tools.mfx_p970_civil_day_evidence import evidence
        from tools.mfx_p990_daily_pivot_deficit import daily_pivot_deficit_evidence
        raw,commits=source(24)
        report=evidence(raw,commits,(),(),now=START+25*H)
        out=report["daily_pivot_deficit"]
        self.assertEqual(out["cohort_attribution"]["widths"]["1"]["full"]["setups"],24)
        self.assertEqual(out["witness_delays"]["one_one"]["pivot_exposures"],0)
        self.assertEqual(out["action"],"NO_SIGNAL")
        self.assertFalse(out["source_admission"])
        self.assertNotIn(START.isoformat(),json.dumps(out))
        self.assertNotIn("prices",json.dumps(out))
        prior={"original_joint_geometry":{"one_one":{"CAPACITY":1},"two_two":{}}}
        with self.assertRaisesRegex(ValueError,"P999_BASELINE_DRIFT"):
            daily_pivot_deficit_evidence(commits,m5_days(raw,commits),(),prior=prior)
