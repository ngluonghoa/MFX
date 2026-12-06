"""Hermetic causal H4 deficit tests; no source, network or trading authority."""
from datetime import timedelta
from unittest import TestCase

from test_mfx_p920_full_h4_readiness import h4_history, m5_clocks, H4, HOUR
from test_a04_p66_readonly_m5_h4_live_parity import START


class H4DeficitTests(TestCase):
    def test_p930_exact_due_slot_distinguishes_missing_and_late(self):
        from tools.mfx_p930_h4_deficit import expected_slot_states
        commits = m5_clocks(8)
        history = h4_history(1)
        rows = expected_slot_states(commits, history)
        self.assertEqual(rows[0][2], "ABSENT")
        self.assertEqual(rows[4], (START, history[0][0], "VISIBLE"))
        late = ((history[0][0] + timedelta(minutes=10), history[0][1]),)
        self.assertEqual(expected_slot_states(commits, late)[4][2], "LATE")

    def test_p931_late_due_arrival_not_backdated(self):
        from tools.mfx_p930_h4_deficit import late_due_partition
        known, bars = h4_history(1)[0]
        history = ((known + timedelta(minutes=10), bars),)
        result = late_due_partition(m5_clocks(8), history)
        self.assertEqual(result["first_probe"], 1)
        self.assertEqual(sum(result.values()), 1)

    def test_p932_anchor_grid_age_keeps_missing_due_slots(self):
        from tools.mfx_p930_h4_deficit import anchor_rows, anchor_age_summary
        commits = m5_clocks(13)
        history = h4_history(1)
        rows = anchor_rows(commits, history)
        self.assertEqual(rows[0], (None, None, None))
        self.assertEqual(rows[4], (START, 0, 900))
        self.assertEqual(rows[8], (START, 1, 15300))
        self.assertGreater(anchor_age_summary(commits, history)["total_due_gap_slots"], 0)

    def test_p933_short_native_input_is_not_full_pivot_history(self):
        from tools.mfx_p930_h4_deficit import pivot_input_deficit
        from unittest.mock import patch
        commits = m5_clocks(8)
        states = ("NO_ARCHIVE",) * 4 + ("PIVOTS_INSUFFICIENT",) + ("STALE",) * 3
        with patch("tools.mfx_p930_h4_deficit.pretrigger_structure", return_value=states):
            result = pivot_input_deficit(commits, h4_history(1))
        self.assertEqual(result["short_contiguous_history"], 1)
        self.assertEqual(sum(result.values()), 1)

    def test_p934_blocker_matrix_preserves_all_setup_identities(self):
        from tools.mfx_p930_h4_deficit import joint_blocker_matrix
        result = joint_blocker_matrix(m5_clocks(8), h4_history(1))
        self.assertEqual(result["setups"], 8)
        self.assertEqual(sum(result["matrix"].values()), 8)
        self.assertFalse(result["source_admission"])

    def test_p935_probe_recovery_is_separate_from_original_context(self):
        from tools.mfx_p930_h4_deficit import probe_recovery
        from unittest.mock import patch
        commits = m5_clocks(1)
        with patch("tools.mfx_p930_h4_deficit.pretrigger_structure", return_value=("STALE",)), patch(
            "tools.mfx_p930_h4_deficit._structure_at",
            side_effect=("DRAFT_STRUCTURE", "STALE"),
        ) as observe:
            result = probe_recovery(commits, ())
        self.assertEqual(result["transitions"], {"STALE|DRAFT_STRUCTURE|STALE": 1})
        self.assertFalse(result["original_eligibility_changed"])
        self.assertEqual(observe.call_args_list[0].kwargs["cutoff"], START + HOUR / 2)
        self.assertEqual(observe.call_args_list[1].kwargs["cutoff"], START + HOUR * 3 / 4)

    def test_p936_retrospective_match_does_not_imply_causal_parity(self):
        from tools.mfx_p930_h4_deficit import anchor_parity_coverage
        from tools.mfx_p920_full_h4_readiness import full_parity
        from test_mfx_p920_full_h4_readiness import raw_hours
        from test_a04_p66_readonly_m5_h4_live_parity import NOW
        commits = m5_clocks(8)
        late = commits[:3] + ((START + H4 + timedelta(minutes=20), commits[3][1]),) + commits[4:]
        history = h4_history(1)
        _, parity = full_parity(raw_hours(), history, now=NOW)
        result = anchor_parity_coverage(late, history, parity)
        self.assertEqual(result["match_m5_late"], 1)
        self.assertEqual(result["match_both_visible"], 3)
        self.assertEqual(result["no_native_anchor"], 4)

    def test_p937_numeric_coverage_uses_exact_joint_seed_cohort(self):
        from tools.mfx_p930_h4_deficit import joint_numeric_ema
        from test_mfx_p920_full_h4_readiness import raw_hours
        from unittest.mock import patch
        commits = m5_clocks(60)
        with patch("tools.mfx_p930_h4_deficit.pretrigger_structure",
                   return_value=("DRAFT_STRUCTURE",) * len(commits)):
            result = joint_numeric_ema(raw_hours(60), commits, ())
        self.assertGreater(result["clock_eligible"], 0)
        self.assertEqual(result["numeric_short"] + result["zero_tr"], result["clock_eligible"])
        self.assertEqual(result["paired_clock_eligible"], 0)

    def test_p938_full_followup_never_backfills_late_native_commit(self):
        from tools.mfx_p930_h4_deficit import full_h4_followup
        from unittest.mock import patch
        commits = m5_clocks(8)
        with patch("tools.mfx_p930_h4_deficit.pretrigger_structure",
                   return_value=("NO_ARCHIVE",) * 7 + ("DRAFT_STRUCTURE",)):
            result = full_h4_followup(commits, h4_history(2))
        self.assertEqual((result["due_slots"], result["missing_slots"]), (1, 1))
        self.assertEqual(result["all_due_missing"], 1)
