"""Source-only pivot obstruction regression tests."""
from unittest import TestCase

from test_mfx_p990_daily_pivot_deficit import rows_for
from test_mfx_p970_civil_day_evidence import H
from tools.mfx_p1010_source_witness_obstruction import counterpart_day_states


def slots(rows):
    return {r.day+i*H: r.known for r in rows for i in range(24)}


class P1010Tests(TestCase):
    def test_counterpart_day_grid_distinguishes_missing_and_late(self):
        rows = rows_for((11, 13, 11), (9, 7, 9))
        cutoff = rows[-1].day+24*H
        self.assertEqual(counterpart_day_states(rows, rows[:2], slots(rows[:2]),
                                                cutoff=cutoff, step=H),
                         ("COMPLETE_VISIBLE", "COMPLETE_VISIBLE", "NO_ARCHIVE_SLOTS"))
        self.assertEqual(counterpart_day_states(rows, rows, slots(rows),
                                                cutoff=cutoff, step=H)[-1],
                         "FULL_GRID_NOT_YET_SEALED")


class P1011Tests(TestCase):
    def test_eventual_window_never_bridges_missing_neighbor(self):
        from tools.mfx_p1010_source_witness_obstruction import eventual_window
        rows = rows_for((11, 13, 11), (9, 7, 9))
        other = rows_for((13, 12, 11), (9, 7, 9))
        self.assertEqual(eventual_window(rows, rows[::2], 1), ("INCOMPLETE", None))
        self.assertEqual(eventual_window(rows, rows, 1), ("EXACT", "DUAL_EXTREME"))
        self.assertEqual(eventual_window(rows, other, 1), ("OHLC_DIFF", "LOW"))


class P1012Tests(TestCase):
    def test_local_sealed_window_can_be_outside_latest_suffix(self):
        from tools.mfx_p1010_source_witness_obstruction import local_window_visibility
        rows = rows_for((13, 12, 11), (9, 7, 9))
        self.assertEqual(local_window_visibility(rows, rows, 1,
                                                 cutoff=rows[-1].known),
                         ("SUFFIX_VISIBLE", "EXACT", "LOW"))
        self.assertEqual(local_window_visibility(rows, rows, 1,
                                                 cutoff=rows[-1].known+24*H),
                         ("SUFFIX_BLOCKED", "EXACT", "LOW"))


class P1013Tests(TestCase):
    def test_suffix_boundary_is_after_complete_local_witness(self):
        from tools.mfx_p1010_source_witness_obstruction import suffix_obstruction
        rows = rows_for((13, 12, 11), (9, 7, 9))
        self.assertEqual(suffix_obstruction(rows, rows, slots(rows), 1,
                                            cutoff=rows[-1].known+24*H, step=H),
                         "NO_ARCHIVE_SLOTS")
        self.assertEqual(suffix_obstruction(rows, rows, slots(rows), 1,
                                            cutoff=rows[-1].known, step=H),
                         "NOT_BLOCKED")


class P1014Tests(TestCase):
    def test_visible_but_different_geometry_is_not_missing_data(self):
        from tools.mfx_p1010_source_witness_obstruction import unmatched_profile
        a = rows_for((13, 12, 11), (9, 7, 9))
        b = rows_for((11, 13, 11), (9, 7, 9))
        profile = unmatched_profile(("LOW", a), b, slots(b), 1,
                                    cutoff=b[-1].known, step=H)
        self.assertEqual(profile[:5],
                         ("LOW", "SUFFIX_VISIBLE", "OHLC_DIFF", "DUAL_EXTREME",
                          "NOT_BLOCKED"))
        with self.assertRaisesRegex(ValueError, "P1014_MATCHED_WITNESS"):
            unmatched_profile(("LOW", a), a, slots(a), 1, cutoff=a[-1].known, step=H)


class P1015Tests(TestCase):
    def test_repeated_source_only_witness_is_one_unique_witness(self):
        from tools.mfx_p1010_source_witness_obstruction import unmatched_census
        a = rows_for((13, 12, 11), (9, 7, 9))
        cutoff = a[-1].known
        out = unmatched_census(a, a[:2], slots(a[:2]), 1,
                               (cutoff, cutoff+H), step=H)
        self.assertEqual(out["unique_witnesses"], 1)
        self.assertEqual(out["exposures"], 2)
        self.assertEqual(sum(out["unique_profile_counts"].values()), 1)


class P1016Tests(TestCase):
    def test_late_counterpart_match_preserves_original_source_only_identity(self):
        from dataclasses import replace
        from tools.mfx_p1010_source_witness_obstruction import unmatched_decision
        rows = rows_for((13, 12, 11), (9, 7, 9))
        late = rows[:-1]+(replace(rows[-1], known=rows[-1].known+H),)
        cutoff = rows[-1].known
        self.assertEqual(unmatched_decision(rows, late, 1, cutoff, cutoff+H),
                         {(rows[1].day, "LOW"): "BOTH"})
        self.assertEqual(unmatched_decision(rows, late, 1, cutoff, cutoff+24*H),
                         {(rows[1].day, "LOW"): "NEITHER"})


class P1017Tests(TestCase):
    def test_one_unmatched_identity_can_have_multiple_decision_states(self):
        from dataclasses import replace
        from tools.mfx_p1010_source_witness_obstruction import unmatched_transition_census
        rows = rows_for((13, 12, 11), (9, 7, 9))
        late = rows[:-1]+(replace(rows[-1], known=rows[-1].known+H),)
        cutoff = rows[-1].known
        out = unmatched_transition_census(rows, late, 1,
                                          ((cutoff, cutoff), (cutoff, cutoff+H)))
        self.assertEqual(out["unique_witnesses"], 1)
        self.assertEqual(out["exposure_transitions"], {"LOW|BOTH": 1,
                                                      "LOW|FIRST_ONLY": 1})


class P1018Tests(TestCase):
    def test_obstruction_cohorts_reconcile_original_and_decision_denominators(self):
        from test_mfx_p970_civil_day_evidence import source
        from tools.mfx_p1010_source_witness_obstruction import obstruction_cohorts
        rows = rows_for((13, 12, 11), (9, 7, 9))
        _, commits = source(96)
        out = obstruction_cohorts(commits, rows, (), {}, 1, step=H)
        self.assertEqual(out["full"]["transition"]["setups"], len(commits))
        self.assertGreater(out["full"]["original"]["exposures"], 0)
        for cohort in out.values():
            self.assertEqual(cohort["original"]["exposures"],
                             cohort["transition"]["exposures"])
            self.assertEqual(cohort["original"]["unique_witnesses"],
                             cohort["transition"]["unique_witnesses"])


class P1019Tests(TestCase):
    def test_live_source_obstructions_reconcile_p1009_without_private_values(self):
        import json
        from test_mfx_p970_civil_day_evidence import START, source
        from tools.mfx_p970_civil_day_evidence import evidence, m5_days
        from tools.mfx_p1010_source_witness_obstruction import source_obstruction_evidence
        raw, commits = source(24)
        report = evidence(raw, commits, (), (), now=START+25*H)
        out = report["source_witness_obstruction"]
        self.assertEqual(out["widths"]["1"]["h4_only"]["full"]["original"]["exposures"], 0)
        self.assertEqual(out["action"], "NO_SIGNAL")
        self.assertFalse(out["source_admission"])
        self.assertNotIn(START.isoformat(), json.dumps(out))
        self.assertNotIn("prices", json.dumps(out))
        prior = report["pivot_witness_census"]
        prior["widths"]["1"]["cross_source"]["exposures"]["h4_only"] = 1
        with self.assertRaisesRegex(ValueError, "P1019_SOURCE_DRIFT"):
            source_obstruction_evidence(raw, commits, (), m5_days(raw, commits), (),
                                        prior=prior)
