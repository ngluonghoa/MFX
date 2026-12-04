"""Synthetic nested cutoff progress accounting; no market claims."""
from dataclasses import replace
from datetime import timedelta
from types import SimpleNamespace as ns
import unittest
from unittest.mock import patch

from mfx_research import p857_sim_holdout_progress as progress
from mfx_research.unified_modes import MfxMode


class TestHoldoutProgress(unittest.TestCase):
    def test_p857_stock_preserves_left_censoring_and_rejects_impossible_paths(self):
        paths = {"a": (0, 0), "b": (0, 2), "c": (1, None)}
        self.assertEqual([progress._stock(paths, i, 3) for i in range(3)], [
            {"selected": 2, "complete": 1, "pending": 1},
            {"selected": 3, "complete": 1, "pending": 2},
            {"selected": 3, "complete": 2, "pending": 1}])
        for bad in ({"a": (1, 0)}, {"a": (0, 3)}, {"a": (True, None)}):
            with self.assertRaisesRegex(ValueError, "P857"):
                progress._stock(bad, 0, 3)

    def test_p858_flow_separates_new_selection_from_prior_pending_completion(self):
        paths = {"a": (0, 1), "b": (0, 0), "c": (1, 1), "d": (1, None)}
        first, second = [progress._flow(paths, i, 2) for i in range(2)]
        self.assertTrue(first["initial_left_censored"])
        self.assertEqual([first[k] for k in ("new_immediate", "new_pending", "prior_completed")],
                         [1, 1, 0])
        self.assertEqual([second[k] for k in ("prior_pending", "new_immediate",
                         "new_pending", "prior_completed")], [1, 1, 1, 1])
        self.assertEqual(second["stock"], {"selected": 4, "complete": 3, "pending": 1})

    def test_p859_distinct_events_do_not_recomplete_on_a_second_label(self):
        paths = {(2, "B2", "LONG", "a"): (0, 1),
                 (2, "B3", "LONG", "a"): (0, 2),
                 (3, "B2", "LONG", "a"): (1, None)}
        rows = progress._parallel_flows(paths, 3)
        self.assertEqual(rows[1]["distinct_events"]["prior_completed"], 1)
        self.assertEqual(rows[2]["distinct_events"]["prior_completed"], 0)
        self.assertEqual(rows[2]["memberships"]["prior_completed"], 1)
        self.assertEqual(rows[2]["distinct_events"]["stock"]["selected"], 2)

    def test_p860_vintages_keep_empty_selections_and_no_preselection_observation(self):
        rows = progress._vintages({"a": (0, 2), "b": (2, None)}, 3)
        self.assertEqual([r["members"] for r in rows], [1, 0, 1])
        self.assertEqual([o["position"] for o in rows[2]["observations"]], [2])
        self.assertEqual([o["complete"] for o in rows[0]["observations"]], [0, 0, 1])
        self.assertEqual(rows[1]["observations"][0]["selected"], 0)

    def test_p861_exact_rates_keep_undefined_denominators_and_no_rounding(self):
        first = progress._flow({"a": (0, 1), "b": (0, 0), "c": (0, None)}, 0, 2)
        rates = progress._descriptive_rates(first)
        self.assertIsNone(rates["prior_pending_observed_completion"])
        self.assertEqual(rates["new_selection_already_complete"],
                         {"numerator": 1, "denominator": 3})
        self.assertEqual(progress._fraction(0, 4), {"numerator": 0, "denominator": 4})
        with self.assertRaisesRegex(ValueError, "P861"):
            progress._fraction(3, 2)

    def test_p862_group_absence_differs_from_empty_group_and_cannot_hide_members(self):
        a, b = ns(fold_index=2, label="B2", role="LONG"), ns(fold_index=2, label="B3", role="LONG")
        reports = (ns(cohorts=(a,)), ns(cohorts=(a, b)))
        rows = progress._group_rows({(2, "B2", "LONG", "a"): (0, 1)}, reports)
        self.assertIsNone(rows[1]["observations"][0]["flow"])
        self.assertEqual(rows[1]["observations"][1]["flow"]["stock"]["selected"], 0)
        with self.assertRaisesRegex(ValueError, "P862"):
            progress._group_rows({(2, "B3", "LONG", "a"): (0, 1)}, reports)
        with self.assertRaisesRegex(ValueError, "P862"):
            progress._group_rows({}, tuple(reversed(reports)))

    def test_p863_event_census_separates_unselected_and_later_selected_observations(self):
        paths = {(2, "B2", "LONG", "a"): (1, 1),
                 (2, "B3", "LONG", "a"): (1, None),
                 (2, "B2", "LONG", "b"): (1, None)}
        origins = {(2, "a"): 0, (2, "b"): 1, (2, "c"): 0}
        rows = progress._event_origin_rows(paths, origins, 2)
        self.assertEqual(rows[0]["observed_not_selected"], 2)
        self.assertEqual(rows[1]["observed_not_selected"], 1)
        self.assertEqual(rows[1]["newly_selected_distinct_events"], 2)
        self.assertEqual(rows[1]["previously_observed_then_selected"], 1)
        self.assertEqual(rows[1]["selected_at_event_first_observation"], 1)
        with self.assertRaisesRegex(ValueError, "P863"):
            progress._event_origin_rows(paths, {(2, "a"): 0}, 2)

    def test_p864_snapshot_group_edge_and_final_totals_must_reconcile(self):
        a = (2, "B2", "LONG", "a")
        paths = {a: (0, 1)}
        inventories = ({a: False}, {a: True})
        group = ns(fold_index=2, label="B2", role="LONG")
        reports = (ns(cohorts=(group,)), ns(cohorts=(group,)))
        flows = progress._parallel_flows(paths, 2)
        groups = progress._group_rows(paths, reports)
        totals = {"ever_selected": 1, "ever_observed_complete": 1, "unresolved_at_end": 0}
        previous = {"member_totals": totals, "unique_event_totals": totals,
                    "edge_reconciliation": ({"position": 1, "new_complete_memberships": 1,
                                             "first_complete_unique_events": 1},)}
        progress._reconcile(flows, groups, inventories, previous)
        with self.assertRaisesRegex(ValueError, "P864_SNAPSHOT"):
            progress._reconcile(flows, groups, ({}, inventories[1]), previous)
        with self.assertRaisesRegex(ValueError, "P864_GROUP"):
            progress._reconcile(flows, (), inventories, previous)
        with self.assertRaisesRegex(ValueError, "P864_EDGE"):
            progress._reconcile(flows, groups, inventories, {**previous, "edge_reconciliation":
                ({"position": 1, "new_complete_memberships": 0, "first_complete_unique_events": 1},)})

    def test_p865_integrated_nested_sim_progress_reconciles_real_synthetic_pipeline(self):
        from mfx_research.p707_sim_fixed_holdout import seal_holdout_freeze, compute_holdout_evidence
        from mfx_research.p767_sim_validation_artifact import run_validation_artifact
        from test_mfx_p607_sim_m5_source import m5_source
        from test_mfx_p717_sim_holdout_comparison import TestHoldoutComparison
        old = TestHoldoutComparison()._actual()
        window = replace(old[2], end=old[2].end + timedelta(minutes=5))
        freeze = seal_holdout_freeze(window, *old[3:12])
        later = m5_source(319)
        evidence = compute_holdout_evidence(freeze, window, *old[3:12], later, old[13])
        new = (evidence, freeze, window, *old[3:12], later, old[13])
        arguments = (old, new)
        artifacts = tuple(run_validation_artifact(MfxMode.VALIDATION, *args) for args in arguments)
        result = progress.compare_holdout_progress(MfxMode.VALIDATION, artifacts, arguments)
        final = new[0].holdout_report
        last = result["cutoff_flows"][-1]["memberships"]["stock"]
        self.assertEqual(last["selected"], sum(len(r.selected) for r in final.cohorts))
        self.assertEqual(last["complete"], sum(len(r.complete) for r in final.cohorts))
        self.assertEqual(result["event_origins"][-1]["observed_events"], len(final.events))
        for event in final.events:
            self.assertNotIn(event.event_id, str(result))
        self.assertEqual(result["action"], "NO_SIGNAL")
        self.assertFalse(result["market_oos_verified"] or result["release_ready"]
                         or result["parameter_selection_authorized"])

    def test_p866_export_verification_rebuilds_and_rejects_mutated_or_unbounded_evidence(self):
        report = {"action": "NO_SIGNAL", "release_ready": False, "member_count": 2}
        args = (MfxMode.VALIDATION, (b"a", b"b"), ((), ()))
        expected = progress._encode_progress(report)
        with patch.object(progress, "compare_holdout_progress", return_value=report) as build:
            self.assertEqual(progress.verify_holdout_progress(expected, *args), expected)
            build.assert_called_once_with(*args)
            for changed in (expected + b" ", expected.replace(b"false", b"true"),
                            expected.replace(b'"member_count":2', b'"member_count":3')):
                with self.assertRaisesRegex(ValueError, "P866_EXACT"):
                    progress.verify_holdout_progress(changed, *args)
            for bad in (b"", bytearray(expected), b"x" * (progress._MAX_PROGRESS_BYTES + 1)):
                with self.assertRaisesRegex(ValueError, "P866_BOUNDED"):
                    progress.verify_holdout_progress(bad, *args)
        with self.assertRaisesRegex(ValueError, "P866_PROGRESS_TOO_LARGE"):
            progress._encode_progress({"x": "a" * progress._MAX_PROGRESS_BYTES})
