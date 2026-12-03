"""Synthetic cohort transition regressions."""
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from mfx_research import p797_sim_validation_cohort_transition as cohort
from mfx_research.unified_modes import MfxMode

_T = datetime(2026, 1, 1, tzinfo=timezone.utc)


def _event(identity, fold=0, minute=0, partition="VALIDATION"):
    from mfx_research.p697_sim_walk_validation_report import SimValidationEvent
    return SimValidationEvent(fold, identity, _T+timedelta(minutes=minute), partition)


def _report(*events):
    return SimpleNamespace(events=events)


class TestCohortTransition(unittest.TestCase):
    def test_p797_event_index_preserves_purged_and_unresolved_and_rejects_duplicate(self):
        a, b = _event("SIM:A"), _event("SIM:B", partition="PURGED_VALIDATION_BOUNDARY")
        self.assertEqual(cohort._event_index(_report(b, a)), {"SIM:A": a, "SIM:B": b})
        with self.assertRaisesRegex(ValueError, "P797_DUPLICATE"):
            cohort._event_index(_report(a, replace(a, fold_index=1)))

    def test_p798_identity_namespace_requires_same_template_anchor_and_stride(self):
        freeze = SimpleNamespace(template_sha256="a")
        plan = SimpleNamespace(cadence=SimpleNamespace(anchor=_T), stride=timedelta(hours=1))
        args = (None, freeze, None, None, None, None, None, None, plan)
        self.assertTrue(cohort._same_namespace(args, args))
        for changed in (SimpleNamespace(cadence=plan.cadence, stride=timedelta(hours=2)),
                        SimpleNamespace(cadence=SimpleNamespace(anchor=_T+timedelta(hours=1)),
                                        stride=plan.stride)):
            self.assertFalse(cohort._same_namespace(args, (*args[:8], changed)))
        self.assertFalse(cohort._same_namespace(args, (None, SimpleNamespace(template_sha256="b"), *args[2:])))

    def test_p799_event_changes_distinguish_clock_fold_partition_and_missing(self):
        a, b, c, d = (_event("SIM:"+i) for i in "ABCD")
        result = dict(cohort._event_changes(_report(a, b, c, d),
            _report(replace(a, decision=_T+timedelta(minutes=5)),
                    replace(b, fold_index=2), replace(c, partition="VALIDATION_UNRESOLVED"),
                    _event("SIM:E"))))
        self.assertEqual(result, {"SIM:A": "DECISION_CLOCK_DRIFT", "SIM:B": "FOLD_DRIFT",
            "SIM:C": "PARTITION_DRIFT", "SIM:D": "REMOVED_ID", "SIM:E": "ADDED_ID"})

    def test_p800_members_reject_duplicate_or_foreign_event_and_clock(self):
        from mfx_research.p747_sim_cross_label_overlap import SimOverlapLabel, SimOverlapMember
        a = _event("SIM:A")
        row = SimOverlapMember(SimOverlapLabel("B4", "ENTRY_LONG_CANDIDATE"), 0, a.event_id, a.decision, True)
        events = {a.event_id: a}
        self.assertEqual(len(cohort._member_index(SimpleNamespace(members=(row,)), events)), 1)
        for rows in ((row, row), (replace(row, event_id="SIM:B"),), (replace(row, fold_index=1),)):
            with self.assertRaisesRegex(ValueError, "P800_MEMBER"):
                cohort._member_index(SimpleNamespace(members=rows), events)

    def test_p801_membership_change_does_not_confuse_context_drift_with_completion(self):
        a, b = SimpleNamespace(complete=True), SimpleNamespace(complete=False)
        same = "RETAINED_ID_SAME_PARTITION"
        self.assertEqual(cohort._member_state(b, a, same), "NOW_COMPLETE")
        self.assertEqual(cohort._member_state(a, b, same), "NOW_UNRESOLVED")
        self.assertEqual(cohort._member_state(a, b, "FOLD_DRIFT"), "MEMBER_CONTEXT_CHANGED")
        self.assertEqual(cohort._member_state(None, b, same), "ADDED_SELECTED_MEMBER")
        self.assertEqual(cohort._member_state(a, None, same), "REMOVED_SELECTED_MEMBER")

    def test_p802_transition_count_conservation_refuses_filtered_inventory(self):
        rows = (("A", "ADDED_ID"), ("B", "REMOVED_ID"), ("C", "PARTITION_DRIFT"))
        result = cohort._counts(rows, 2, 2, "ADDED_ID", "REMOVED_ID")
        self.assertEqual(result, {"ADDED_ID": 1, "PARTITION_DRIFT": 1, "REMOVED_ID": 1})
        with self.assertRaisesRegex(ValueError, "P802_TRANSITION"):
            cohort._counts(rows[:-1], 2, 2, "ADDED_ID", "REMOVED_ID")

    def test_p803_label_summary_retains_opposing_and_multi_label_members(self):
        changes = ((("SIM:A", "B4", "ENTRY_LONG_CANDIDATE"), "STILL_COMPLETE"),
                   (("SIM:A", "S4", "ENTRY_SHORT_CANDIDATE"), "NOW_UNRESOLVED"),
                   (("SIM:B", "B4", "ENTRY_LONG_CANDIDATE"), "REMOVED_SELECTED_MEMBER"))
        result = cohort._label_summary(changes)
        self.assertEqual(result[0]["counts"], {"REMOVED_SELECTED_MEMBER": 1, "STILL_COMPLETE": 1})
        self.assertEqual(result[1]["counts"], {"NOW_UNRESOLVED": 1})

    def test_p804_deduplicates_changed_members_and_disables_incompatible_matching(self):
        a = _event("SIM:A")
        from mfx_research.p747_sim_cross_label_overlap import SimOverlapLabel, SimOverlapMember
        long = SimOverlapMember(SimOverlapLabel("B4", "ENTRY_LONG_CANDIDATE"), 0, a.event_id, a.decision, True)
        short = replace(long, label=SimOverlapLabel("S4", "ENTRY_SHORT_CANDIDATE"))
        old, new = SimpleNamespace(members=()), SimpleNamespace(members=(long, short))
        result = cohort._period_diagnostics(_report(a), _report(a), old, new, True)
        self.assertEqual(result["member_counts"], {"ADDED_SELECTED_MEMBER": 2})
        self.assertEqual(result["changed_unique_opportunities"], 1)
        self.assertEqual(len(result["transition_sha256"]), 64)
        refused = cohort._period_diagnostics(_report(a), _report(a), old, new, False)
        self.assertIsNone(refused["member_counts"])
        self.assertIsNone(refused["transition_sha256"])
        self.assertEqual(refused["current_members"], 2)

    def test_p805_distinct_pipeline_runs_keep_separate_periods_and_exact_aggregate_evidence(self):
        from mfx_research.p707_sim_fixed_holdout import seal_holdout_freeze, compute_holdout_evidence
        from mfx_research.p767_sim_validation_artifact import run_validation_artifact
        from mfx_research.p777_sim_validation_transition import compare_validation_runs
        from test_mfx_p607_sim_m5_source import m5_source
        from test_mfx_p717_sim_holdout_comparison import TestHoldoutComparison
        old = TestHoldoutComparison()._actual()
        window = replace(old[2], end=old[2].end+timedelta(minutes=5))
        freeze = seal_holdout_freeze(window, *old[3:12])
        later = m5_source(319)
        evidence = compute_holdout_evidence(freeze, window, *old[3:12], later, old[13])
        new = (evidence, freeze, window, *old[3:12], later, old[13])
        mode = MfxMode.VALIDATION
        previous, current = (run_validation_artifact(mode, *args) for args in (old, new))
        result = cohort.compare_validation_cohorts(mode, previous, current, old, new)
        self.assertTrue(result["same_schedule_namespace"])
        self.assertNotEqual(result["previous_integrated"], result["current_integrated"])
        self.assertEqual(set(result["periods"]), {"development", "holdout"})
        self.assertEqual(result["periods"]["holdout"]["event_counts"],
                         {"RETAINED_ID_SAME_PARTITION": 1})
        self.assertEqual(result["action"], "NO_SIGNAL")
        self.assertFalse(result["release_ready"] or result["market_oos_verified"])
        aggregate = compare_validation_runs(mode, previous, current, old, new)
        self.assertFalse(aggregate["same_artifact"])
        self.assertTrue(any(x["changed"] for x in aggregate["identities"].values()))

    def test_p806_bounded_rebuild_rejects_changed_authority_and_noncanonical_bytes(self):
        args = (MfxMode.VALIDATION, b"old", b"new", (), ())
        report = {"action": "NO_SIGNAL", "periods": {"development": {"previous_events": 2}}}
        expected = cohort._encode_cohort_report(report)
        with patch.object(cohort, "compare_validation_cohorts", return_value=report) as rebuild:
            self.assertEqual(cohort.verify_validation_cohorts(expected, *args), expected)
            rebuild.assert_called_once_with(*args)
            for invalid in (expected+b" ", expected.replace(b"NO_SIGNAL", b"BUY")):
                with self.assertRaisesRegex(ValueError, "P806_EXACT"):
                    cohort.verify_validation_cohorts(invalid, *args)
            with self.assertRaisesRegex(ValueError, "P806_BOUNDED"):
                cohort.verify_validation_cohorts(bytearray(expected), *args)
        with self.assertRaisesRegex(ValueError, "P806_COHORT_REPORT"):
            cohort._encode_cohort_report({"x": "a"*65536})
