"""Regressions for ordered synthetic Validation series evidence."""
import unittest
from unittest.mock import patch

from mfx_research import p827_sim_validation_series as series
from mfx_research.unified_modes import MfxMode

ARGS = (None,) * 14


class TestValidationSeries(unittest.TestCase):
    def test_p827_exact_bounded_inventory_and_validation_only(self):
        mode = MfxMode.VALIDATION
        series._inventory(mode, (b"a", b"b"), (ARGS, ARGS))
        for artifacts, args in (((b"a",), (ARGS,)), ((b"a", b"b"), (ARGS,)),
                                ([b"a", b"b"], (ARGS, ARGS)),
                                ((b"a", bytearray(b"b")), (ARGS, ARGS)),
                                ((b"a", b""), (ARGS, ARGS)),
                                ((b"a", b"b"*16385), (ARGS, ARGS)),
                                ((b"a",)*9, (ARGS,)*9),
                                ((b"a", b"b"), (ARGS, ()))):
            with self.subTest(artifacts=type(artifacts)), self.assertRaisesRegex(ValueError, "P827"):
                series._inventory(mode, artifacts, args)
        with self.assertRaises(ValueError):
            series._inventory(MfxMode.RESEARCH, (b"a", b"b"), (ARGS, ARGS))


    def test_p828_each_position_is_rebuilt_even_for_repeated_bytes(self):
        mode = MfxMode.VALIDATION
        with patch.object(series, "_verified_run", side_effect=("one", "two", "three")) as verify, patch.object(
                series, "_manifest", side_effect=({"i": 1}, {"i": 2}, {"i": 3})):
            result = series._rebuild_series(mode, (b"a", b"b", b"a"), (ARGS, ARGS, ARGS))
        self.assertEqual(result, (("one", {"i": 1}), ("two", {"i": 2}), ("three", {"i": 3})))
        self.assertEqual([c.args for c in verify.call_args_list],
                         [(mode, b"a", ARGS), (mode, b"b", ARGS), (mode, b"a", ARGS)])


    def test_p829_nodes_bind_exact_order_scope_and_artifact_bytes(self):
        from hashlib import sha256
        args = (ARGS, ARGS)
        manifests = ((None, {"digests": {"integrated": "a"}, "key_count": 1}),
                     (None, {"digests": {"integrated": "b"}, "key_count": 2}))
        with patch.object(series, "_run_scope", side_effect=({"window": "first"}, {"window": "second"})):
            nodes = series._nodes((b"a", b"b"), args, manifests)
        self.assertEqual(nodes[1], {"position": 1, "artifact_sha256": sha256(b"b").hexdigest(),
                                    "digests": {"integrated": "b"}, "scope": {"window": "second"},
                                    "key_count": 2})
        with self.assertRaisesRegex(ValueError, "P829"):
            series._nodes((b"a",), args, manifests)


    def test_p830_nonadjacent_recurrence_not_independent_samples(self):
        nodes = tuple({"position": i, "artifact_sha256": d} for i, d in enumerate(("a", "b", "a", "a")))
        result = series._recurrences(nodes)
        self.assertEqual(result["distinct_artifacts"], 2)
        self.assertEqual(result["repeated_positions"], 2)
        self.assertEqual(result["repeated_artifacts"], ({"sha256": "a", "positions": (0, 2, 3)},))
        self.assertEqual(result["interpretation"], "DISTINCT_ARTIFACTS_NOT_INDEPENDENT_SAMPLES")


    def test_p831_adjacent_edges_reuse_verified_views_and_check_all_boundaries(self):
        from contextlib import ExitStack
        from hashlib import sha256
        b = series.bundle
        aggregate = {"a": 1}
        keys = {"k": 2}
        cohorts = {"same_schedule_namespace": False, "periods": {
            p: {"changed_unique_opportunities": None} for p in series._PERIODS}}
        with ExitStack() as stack:
            agg = stack.enter_context(patch.object(b, "_aggregate_view", return_value=aggregate))
            key = stack.enter_context(patch.object(b, "_key_view", return_value=keys))
            stack.enter_context(patch.object(b, "_cohort_view", return_value=cohorts))
            checks = [stack.enter_context(patch.object(b, name)) for name in
                      ("_check_views", "_check_support", "_check_opportunities", "_check_caveats")]
            edge = series._edge(0, (b"a", b"b"), (ARGS, ARGS), (("l", {}), ("r", {})))
            for check in checks:
                check.assert_called_once()
        agg.assert_called_once_with({}, {}, False)
        key.assert_called_once_with("l", "r", ARGS, ARGS)
        self.assertEqual(edge["view_sha256"], sha256(b._encode_bundle(
            {"aggregate": aggregate, "keys": keys, "cohorts": cohorts})).hexdigest())
        self.assertEqual(edge["changed_unique_opportunities"], {"development": None, "holdout": None})


    def test_p832_support_paths_keep_nonadjacent_missing_and_reject_role_drift(self):
        from types import SimpleNamespace as ns
        def row(role, status):
            return ns(key=ns(label="B2", role=role, horizon=3),
                      support=ns(development_status=status, holdout_status="EMPTY"))
        a, b = row("BUY", "MATCHED"), row("BUY", "ABSENT")
        maps = series._key_maps(((ns(key_rows=(a,)), {}), (ns(key_rows=()), {}),
                                 (ns(key_rows=(b,)), {})))
        self.assertEqual(series._support_paths(maps), ({"key": ("B2", "BUY", 3), "periods": {
            "development": ("MATCHED", "NOT_IN_RUN", "ABSENT"),
            "holdout": ("EMPTY", "NOT_IN_RUN", "EMPTY")}},))
        for bad in ((a, a), (row("SELL", "MATCHED"),)):
            with self.assertRaisesRegex(ValueError, "P832"):
                series._key_maps(((ns(key_rows=(a,)), {}), (ns(key_rows=()), {}),
                                  (ns(key_rows=bad), {})))


    def test_p833_caveat_paths_distinguish_missing_empty_and_returning_flag(self):
        from types import SimpleNamespace as ns
        key = ("B2", "BUY", 3)
        flagged = ns(support_caveats=("LOW_SUPPORT",), deletion_stability=ns(status="UNRESOLVED"))
        empty = ns(support_caveats=(), deletion_stability=ns(status="STABLE"))
        paths = series._caveat_paths(({key: flagged}, {}, {key: empty}, {key: flagged}))
        self.assertEqual(paths, ({"key": key, "flags_by_position": (("LOW_SUPPORT",), None, (), ("LOW_SUPPORT",)),
                                 "deletion_by_position": ("UNRESOLVED", None, "STABLE", "UNRESOLVED")},))


    def test_p834_endpoint_delta_refuses_discontinuity_and_is_not_pooled_count(self):
        from copy import deepcopy
        def manifest(n):
            return {p+"_"+k: {"count": n} for p in series._PERIODS for k in ("support", "opportunities")}
        def edge(i, start, end):
            return {"previous_position": i, "current_position": i+1, "aggregate": {
                field: {p: {"count": {"previous": start, "current": end, "delta": end-start}}
                        for p in series._PERIODS}
                for field in ("support_changes", "opportunity_changes")}}
        rebuilt = tuple((None, manifest(n)) for n in (2, 7, 3))
        edges = (edge(0, 2, 7), edge(1, 7, 3))
        self.assertEqual(series._endpoint_counts(rebuilt, edges)["opportunities"]["holdout"]["count"],
                         {"first": 2, "last": 3, "delta": 1})
        for bad in ((edge(0, 2, 7), edge(1, 6, 3)), (edge(0, 2, 7), edge(1, 7, 4)),
                    (edge(1, 2, 7), edge(0, 7, 3)), edges[:1]):
            with self.assertRaisesRegex(ValueError, "P834"):
                series._endpoint_counts(rebuilt, bad)
        corrupt = deepcopy(edges)
        corrupt[0]["aggregate"]["support_changes"]["holdout"]["count"]["delta"] = 99
        with self.assertRaisesRegex(ValueError, "P834"):
            series._endpoint_counts(rebuilt, corrupt)


    def test_p835_actual_three_positions_bind_two_distinct_runs_and_exact_recurrence(self):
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
        a, b = (run_validation_artifact(mode, *args) for args in (old, new))
        with patch.object(series, "_verified_run", wraps=series._verified_run) as verify:
            report = series.compare_validation_series(mode, (a, b, a), (old, new, old))
        self.assertEqual(verify.call_count, 3)
        self.assertEqual(report["recurrence"]["distinct_artifacts"], 2)
        self.assertEqual(report["recurrence"]["repeated_artifacts"][0]["positions"], (0, 2))
        self.assertEqual(len(report["edges"]), 2)
        self.assertEqual(len(report["support_paths"]), 32)
        self.assertTrue(all(row["delta"] == 0 for group in report["endpoint_counts"].values()
                            for period in group.values() for row in period.values()))
        self.assertEqual(report["action"], "NO_SIGNAL")
        self.assertFalse(report["market_oos_verified"] or report["release_ready"]
                         or report["parameter_selection_authorized"])


    def test_p836_bounded_canonical_series_rebuild_rejects_reorder_or_authority(self):
        report = {"action": "NO_SIGNAL", "nodes": [{"position": 0}, {"position": 1}], "release_ready": False}
        args = (MfxMode.VALIDATION, (b"a", b"b"), (ARGS, ARGS))
        expected = series._encode_series(report)
        with patch.object(series, "compare_validation_series", return_value=report) as build:
            self.assertEqual(series.verify_validation_series(expected, *args), expected)
            build.assert_called_once_with(*args)
            for bad in (expected+b" ", expected.replace(b"false", b"true"),
                        expected.replace(b'"position":0', b'"position":2')):
                with self.assertRaisesRegex(ValueError, "P836_EXACT"):
                    series.verify_validation_series(bad, *args)
            for bad in (bytearray(expected), b"", b"x"*(series._MAX_SERIES_BYTES+1)):
                with self.assertRaisesRegex(ValueError, "P836_BOUNDED"):
                    series.verify_validation_series(bad, *args)
        with self.assertRaisesRegex(ValueError, "P836_SERIES_TOO_LARGE"):
            series._encode_series({"x": "a"*series._MAX_SERIES_BYTES})
