"""Single-rebuild bundle and cross-view reconciliation regressions."""
import unittest
from unittest.mock import patch

from mfx_research import p807_sim_validation_bundle as bundle
from mfx_research.unified_modes import MfxMode


class TestValidationBundle(unittest.TestCase):
    def test_p807_each_side_is_rebuilt_once_and_both_manifests_are_bound(self):
        mode = MfxMode.VALIDATION
        a, b = object(), object()
        with patch.object(bundle, "_verified_run", side_effect=(a, b)) as rebuild, patch.object(
                bundle, "_manifest", side_effect=({"left": 1}, {"right": 2})) as manifest:
            result = bundle._verified_pair(mode, b"a", b"b", (1,), (2,))
        self.assertEqual(result, (a, b, {"left": 1}, {"right": 2}))
        self.assertEqual(rebuild.call_count, 2)
        self.assertEqual([c.args for c in rebuild.call_args_list],
                         [(mode, b"a", (1,)), (mode, b"b", (2,))])
        self.assertEqual(manifest.call_count, 2)

    def test_p808_aggregate_view_reuses_verified_manifests_not_raw_replay(self):
        from mfx_research import p777_sim_validation_transition as aggregate
        with patch.object(bundle, "_compare_verified_artifacts", return_value={"action": "NO_SIGNAL"}) as build:
            self.assertEqual(bundle._aggregate_view({"a": 1}, {"a": 2}, False)["action"], "NO_SIGNAL")
            build.assert_called_once_with({"a": 1}, {"a": 2}, False)
        with patch.object(aggregate, "_verified_pair", return_value=({"a": 1}, {"a": 2})), patch.object(
                aggregate, "_compare_verified_artifacts", return_value={"action": "NO_SIGNAL"}) as build:
            aggregate.compare_validation_runs(MfxMode.VALIDATION, b"a", b"b", (), ())
            build.assert_called_once_with({"a": 1}, {"a": 2}, False)

    def test_p809_key_view_reuses_full_reports_and_preserves_scope_arguments(self):
        from mfx_research import p787_sim_validation_key_transition as key
        a, b = object(), object()
        with patch.object(bundle, "_compare_verified_keys", return_value={"rows": ()}) as build:
            self.assertEqual(bundle._key_view(a, b, (1,), (2,)), {"rows": ()})
            build.assert_called_once_with(a, b, (1,), (2,))
        with patch.object(key, "_verified_run", side_effect=(a, b)), patch.object(
                key, "_compare_verified_keys", return_value={"rows": ()}) as build:
            key.compare_validation_keys(MfxMode.VALIDATION, b"a", b"b", (1,), (2,))
            build.assert_called_once_with(a, b, (1,), (2,))

    def test_p810_cohort_view_reuses_reports_and_independent_public_api_delegates(self):
        from mfx_research import p797_sim_validation_cohort_transition as cohort
        a, b = object(), object()
        with patch.object(bundle, "_compare_verified_cohorts", return_value={"periods": {}}) as build:
            self.assertEqual(bundle._cohort_view(a, b, (1,), (2,)), {"periods": {}})
            build.assert_called_once_with(a, b, (1,), (2,))
        with patch.object(cohort, "_verified_run", side_effect=(a, b)), patch.object(
                cohort, "_compare_verified_cohorts", return_value={"periods": {}}) as build:
            cohort.compare_validation_cohorts(MfxMode.VALIDATION, b"a", b"b", (1,), (2,))
            build.assert_called_once_with(a, b, (1,), (2,))

    def test_p811_view_identity_and_authority_must_match_exactly(self):
        flags = dict(action="NO_SIGNAL", market_oos_verified=False, release_ready=False,
                     parameter_selection_authorized=False)
        aggregate = dict(flags, identities={"integrated": {"previous": "a", "current": "b"}})
        detail = dict(flags, previous_integrated="a", current_integrated="b")
        bundle._check_views(aggregate, detail, detail)
        with self.assertRaisesRegex(ValueError, "P811_VIEW_IDENTITY"):
            bundle._check_views(aggregate, detail, dict(detail, current_integrated="c"))
        with self.assertRaisesRegex(ValueError, "P811_VIEW_AUTHORITY"):
            bundle._check_views(aggregate, dict(detail, release_ready=True), detail)

    def test_p812_reconciles_support_without_counting_key_absent_from_run(self):
        inventory = {"MATCHED": {"previous": 1, "current": 0},
                     "ABSENT": {"previous": 0, "current": 1}}
        a = {"support": {"development": {"previous": "MATCHED", "current": "NOT_IN_RUN"}}}
        b = {"support": {"development": {"previous": "NOT_IN_RUN", "current": "ABSENT"}}}
        aggregate = {"support_changes": {"development": inventory}}
        bundle._check_support(aggregate, {"rows": (a, b)})
        with self.assertRaisesRegex(ValueError, "P812_SUPPORT"):
            bundle._check_support(aggregate, {"rows": (a,)})

    def test_p813_reconciles_member_counts_and_distinct_opportunity_bound(self):
        aggregate = {"opportunity_changes": {"holdout": {
            "selected_members": {"previous": 4, "current": 6},
            "unique_selected": {"previous": 2, "current": 3}}}}
        row = {"previous_members": 4, "current_members": 6, "changed_unique_opportunities": 3}
        bundle._check_opportunities(aggregate, {"periods": {"holdout": row}})
        for bad in (dict(row, current_members=5), dict(row, changed_unique_opportunities=6)):
            with self.assertRaisesRegex(ValueError, "P813_"):
                bundle._check_opportunities(aggregate, {"periods": {"holdout": bad}})
        bundle._check_opportunities(aggregate, {"periods": {"holdout": dict(row, changed_unique_opportunities=None)}})

    def test_p814_caveat_inventory_matches_keys_including_missing_rows(self):
        aggregate = {"caveat_changes": {"A": {"previous": 2, "current": 1},
                                       "B": {"previous": 0, "current": 1}}}
        rows = ({"caveats": {"previous": ("A",), "current": None}},
                {"caveats": {"previous": ("A",), "current": ("A", "B")}})
        bundle._check_caveats(aggregate, {"rows": rows})
        with self.assertRaisesRegex(ValueError, "P814_CAVEAT"):
            bundle._check_caveats(aggregate, {"rows": rows[:1]})

    def test_p815_distinct_real_pipeline_reports_share_two_rebuilds_and_reconcile(self):
        from dataclasses import replace
        from datetime import timedelta
        from mfx_research.p707_sim_fixed_holdout import seal_holdout_freeze, compute_holdout_evidence
        from mfx_research.p767_sim_validation_artifact import run_validation_artifact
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
        with patch.object(bundle, "_verified_run", wraps=bundle._verified_run) as rebuild:
            report = bundle.compare_validation_bundle(mode, previous, current, old, new)
        self.assertEqual(rebuild.call_count, 2)
        self.assertFalse(report["aggregate"]["same_artifact"])
        self.assertEqual(len(report["keys"]["rows"]), 32)
        self.assertTrue(report["cohorts"]["same_schedule_namespace"])
        self.assertEqual(report["action"], "NO_SIGNAL")
        self.assertFalse(report["market_oos_verified"] or report["release_ready"])

    def test_p816_bounded_exact_bundle_rebuild_rejects_modified_view(self):
        report = {"action": "NO_SIGNAL", "aggregate": {"same_artifact": False}}
        args = (MfxMode.VALIDATION, b"a", b"b", (), ())
        expected = bundle._encode_bundle(report)
        with patch.object(bundle, "compare_validation_bundle", return_value=report) as build:
            self.assertEqual(bundle.verify_validation_bundle(expected, *args), expected)
            build.assert_called_once_with(*args)
            with self.assertRaisesRegex(ValueError, "P816_EXACT"):
                bundle.verify_validation_bundle(expected.replace(b"false", b"true"), *args)
            with self.assertRaisesRegex(ValueError, "P816_BOUNDED"):
                bundle.verify_validation_bundle(bytearray(expected), *args)
        with self.assertRaisesRegex(ValueError, "P816_BUNDLE"):
            bundle._encode_bundle({"x": "a"*786432})
