"""Regression witnesses for unique daily pivot research."""
from unittest import TestCase

from test_mfx_p990_daily_pivot_deficit import rows_for
from test_mfx_p970_civil_day_evidence import H
from tools.mfx_p1000_pivot_witness_census import candidate_windows


class P1000Tests(TestCase):
    def test_candidate_window_binds_all_causal_days(self):
        rows = rows_for((11, 13, 11), (9, 9, 9))
        self.assertEqual(candidate_windows(rows, 1, cutoff=rows[-1].known),
                         {rows[1].day: ("HIGH", rows)})
        self.assertEqual(candidate_windows(rows, 1, cutoff=rows[-1].known-H), {})

class P1001Tests(TestCase):
    def test_repeated_candidate_is_not_independent_evidence(self):
        from tools.mfx_p1000_pivot_witness_census import candidate_multiplicity
        rows = rows_for((11, 13, 11), (9, 9, 9))
        cutoff = rows[-1].known
        out = candidate_multiplicity(rows, 1, (cutoff-H, cutoff, cutoff+H))
        self.assertEqual(out, {"unique_days": 1, "exposures": 2,
                              "unique_reasons": {"HIGH": 1},
                              "exposure_reasons": {"HIGH": 2},
                              "max_repetitions": 2})

class P1002Tests(TestCase):
    def test_low_flanks_distinguish_ties_dual_and_lower_neighbor(self):
        from tools.mfx_p1000_pivot_witness_census import low_witness_profile
        self.assertEqual(low_witness_profile(rows_for((11, 13, 11), (9, 7, 9)), 1),
                         ("STRICT", "STRICT", "DUAL"))
        self.assertEqual(low_witness_profile(rows_for((11, 12, 13), (9, 9, 8)), 1),
                         ("TIE", "LOWER", "NOT_DUAL"))
        self.assertEqual(low_witness_profile(rows_for((13, 12, 11), (9, 7, 9)), 1),
                         ("STRICT", "STRICT", "NOT_DUAL"))

class P1003Tests(TestCase):
    def test_dual_low_opportunity_remains_rejected_and_deduplicated(self):
        from tools.mfx_p1000_pivot_witness_census import low_blocker_census
        rows = rows_for((11, 13, 11), (9, 7, 9))
        out = low_blocker_census(rows, 1, (rows[-1].known, rows[-1].known+H))
        self.assertEqual(out["unique_profiles"], {"STRICT|STRICT|DUAL": 1})
        self.assertEqual(out["exposure_profiles"], {"STRICT|STRICT|DUAL": 2})

class P1004Tests(TestCase):
    def test_same_key_can_have_different_neighbor_geometry(self):
        from tools.mfx_p1000_pivot_witness_census import witness_relation
        a = rows_for((11, 13, 11), (9, 9, 9))
        b = rows_for((12, 13, 11), (9, 9, 9))
        self.assertEqual(witness_relation(("HIGH", a), ("HIGH", b)),
                         ("OHLC_DIFF", "SAME_SEAL"))
        self.assertEqual(witness_relation(("HIGH", a), ("HIGH", a)),
                         ("EXACT", "SAME_SEAL"))
        with self.assertRaisesRegex(ValueError, "P1004_WITNESS_KEY"):
            witness_relation(("HIGH", a), ("LOW", a))

class P1005Tests(TestCase):
    def test_source_matches_count_once_per_identity(self):
        from tools.mfx_p1000_pivot_witness_census import source_witness_census
        a = rows_for((11, 13, 11), (9, 9, 9))
        b = rows_for((12, 13, 11), (9, 9, 9))
        out = source_witness_census(a, b, 1, (a[-1].known, a[-1].known+H))
        self.assertEqual(out["co_visible_unique"], 1)
        self.assertEqual(out["exposures"]["common"], 2)
        self.assertEqual(out["unique_relations"], {"OHLC_DIFF|SAME_SEAL": 1})
        self.assertEqual(out["exposure_relations"], {"OHLC_DIFF|SAME_SEAL": 2})

class P1006Tests(TestCase):
    def test_duplicate_setup_does_not_duplicate_independent_seal_delay(self):
        from tools.mfx_p1000_pivot_witness_census import unique_witness_delays
        rows = rows_for((11, 13, 11), (9, 9, 9))
        cutoff = rows[-1].known
        out = unique_witness_delays(rows, 1, (cutoff, cutoff+H))
        self.assertEqual(out["unique_pivots"], 1)
        self.assertGreater(out["unique_lag_sum_microseconds"], 0)
        self.assertEqual(out["exposure_lag_sum_microseconds"],
                         2*out["unique_lag_sum_microseconds"])

class P1007Tests(TestCase):
    def test_displaced_suffix_does_not_rewrite_original_pivot(self):
        from tools.mfx_p1000_pivot_witness_census import window_transition
        rows = rows_for((11, 13, 11), (9, 9, 9))
        cutoff = rows[-1].known
        out = window_transition(rows, 1, cutoff, cutoff+24*H)
        self.assertEqual(out["lost"], {rows[1].day})
        self.assertEqual(out["retained"], set())
        self.assertEqual(window_transition(rows, 1, cutoff-H, cutoff)["gained"],
                         {rows[1].day})

class P1008Tests(TestCase):
    def test_transition_identity_can_recur_without_inflating_unique_total(self):
        from tools.mfx_p1000_pivot_witness_census import transition_census
        rows = rows_for((11, 13, 11), (9, 9, 9))
        cutoff = rows[-1].known
        out = transition_census(rows, 1, ((cutoff-H, cutoff), (cutoff, cutoff+H),
                                           (cutoff, cutoff+24*H)))
        self.assertEqual(out["unique_any_transition"], 1)
        self.assertEqual(out["exposures"], {"gained": 1, "lost": 1, "retained": 1})
        self.assertEqual(out["unique_by_transition"], out["exposures"])

class P1009Tests(TestCase):
    def test_live_aggregate_reconciles_p999_and_redacts_private_witnesses(self):
        import json
        from test_mfx_p970_civil_day_evidence import START, source
        from tools.mfx_p970_civil_day_evidence import evidence, m5_days
        from tools.mfx_p1000_pivot_witness_census import pivot_witness_evidence
        raw, commits = source(24)
        report = evidence(raw, commits, (), (), now=START+25*H)
        out = report["pivot_witness_census"]
        self.assertEqual(out["widths"]["1"]["transitions"]["full"]["setups"], 24)
        self.assertEqual(out["widths"]["1"]["agreed_delays"]["unique_pivots"], 0)
        self.assertEqual(out["action"], "NO_SIGNAL")
        self.assertFalse(out["source_admission"])
        self.assertNotIn(START.isoformat(), json.dumps(out))
        self.assertNotIn("prices", json.dumps(out))
        prior = report["daily_pivot_deficit"]
        prior["candidate_census"]["m5"]["1"]["interior_exposures"] += 1
        with self.assertRaisesRegex(ValueError, "P1009_CANDIDATE_DRIFT"):
            pivot_witness_evidence(commits, m5_days(raw, commits), (), prior=prior)
