"""Exact private dependency topology regressions."""
from unittest import TestCase


class P1080Tests(TestCase):
    def test_edge_relation_deduplicates_only_within_kind(self):
        from tools.mfx_p1080_dependency_topology import KINDS, edge_relation
        links = {kind: {} for kind in KINDS}
        links["fixed_absent"] = {1: ["a", "a", "b"]}
        links["added_absent"] = {1: ["a"]}
        result = edge_relation(links)
        self.assertEqual(result["fixed_absent"], {(1, "a"), (1, "b")})
        self.assertEqual(result["added_absent"], {(1, "a")})
        links["fixed_late"] = {2: []}
        with self.assertRaisesRegex(ValueError, "P1080_EMPTY_NEIGHBORHOOD"):
            edge_relation(links)
        del links["fixed_late"]
        with self.assertRaisesRegex(ValueError, "P1080_KIND_GRID"):
            edge_relation(links)


class P1081Tests(TestCase):
    def test_reverse_burden_preserves_asymmetric_witness_degrees(self):
        from tools.mfx_p1080_dependency_topology import reverse_burden
        edges = {(1, "a"), (1, "b"), (2, "a"), (3, "a")}
        self.assertEqual(reverse_burden(edges), {"witnesses": 2, "edges": 4,
                         "slots_per_witness": {"1": 1, "3": 1}})
        self.assertEqual(reverse_burden(set())["slots_per_witness"], {})


class P1082Tests(TestCase):
    def test_components_do_not_conflate_equal_slot_and_witness_identifiers(self):
        from tools.mfx_p1080_dependency_topology import component_profile
        edges = {(1, 2), (3, 2), (2, 4), (2, 5)}
        self.assertEqual(component_profile(edges), [
            {"slots": 1, "witnesses": 2, "edges": 2, "components": 1},
            {"slots": 2, "witnesses": 1, "edges": 2, "components": 1}])
        self.assertEqual(component_profile(set()), [])


class P1083Tests(TestCase):
    def test_witness_pair_overlap_includes_disjoint_pairs(self):
        from tools.mfx_p1080_dependency_topology import witness_overlap
        edges = {(1, "a"), (2, "a"), (1, "b"), (3, "c")}
        self.assertEqual(witness_overlap(edges), {"0": 2, "1": 1})
        self.assertEqual(witness_overlap({(1, "a")}), {})


class P1084Tests(TestCase):
    def test_equal_degree_is_not_equal_slot_neighborhood(self):
        from tools.mfx_p1080_dependency_topology import slot_equivalence
        edges = {(1, "a"), (2, "a"), (3, "b"), (4, "a"), (4, "b")}
        self.assertEqual(slot_equivalence(edges),
                         {"classes": 3, "class_sizes": {"1": 2, "2": 1}})


class P1085Tests(TestCase):
    def test_witness_equivalence_requires_identical_slots_not_degree(self):
        from tools.mfx_p1080_dependency_topology import witness_equivalence
        edges = {(1, "a"), (1, "b"), (2, "c"), (3, "d"), (4, "d")}
        self.assertEqual(witness_equivalence(edges),
                         {"classes": 3, "class_sizes": {"1": 2, "2": 1}})


class P1086Tests(TestCase):
    def test_slot_pair_overlap_distinguishes_joint_and_disjoint_deficits(self):
        from tools.mfx_p1080_dependency_topology import slot_overlap
        edges = {(1, "a"), (1, "b"), (2, "a"), (2, "b"), (3, "c")}
        self.assertEqual(slot_overlap(edges), {"0": 2, "2": 1})


class P1087Tests(TestCase):
    def test_edge_kind_overlap_counts_same_edge_once_in_union(self):
        from tools.mfx_p1080_dependency_topology import KINDS, edge_kind_overlap
        relations = {kind: set() for kind in KINDS}
        relations["fixed_absent"] = {(1, "a"), (2, "b")}
        relations["added_absent"] = {(1, "a"), (1, "b")}
        self.assertEqual(edge_kind_overlap(relations), {
            "unique_edges": 3, "typed_edges": 4, "membership": {
                "added_absent": 1, "fixed_absent": 1,
                "fixed_absent+added_absent": 1}})


class P1088Tests(TestCase):
    def test_reconstructed_graph_matches_prior_fanout_and_rejects_drift(self):
        from test_mfx_p970_civil_day_evidence import H
        from test_mfx_p990_daily_pivot_deficit import rows_for
        from tools.mfx_p1060_dependency_seal_burden import burden_census
        from tools.mfx_p1070_dependency_slot_incidence import incidence_census
        from tools.mfx_p1080_dependency_topology import collect_relations, topology_profile
        rows = rows_for((13, 14, 13), (7, 7, 7))
        index = {r.day + i * H: (r.known, r.prices) for r in rows[:2] for i in range(24)}
        cutoff = rows[-1].known
        pairs = ((cutoff, cutoff), (cutoff + H, cutoff + H))
        burden = burden_census(rows, rows[:2], index, {}, 1, pairs, step=H)
        old = incidence_census(rows, rows[:2], index, {}, 1, pairs, step=H, prior=burden)
        relations = collect_relations(rows, rows[:2], index, {}, 1, pairs, step=H, prior=old)
        self.assertEqual(len(relations["fixed_absent"]), 24)
        self.assertEqual(topology_profile(relations)["by_kind"]["fixed_absent"]["components"],
                         [{"slots": 24, "witnesses": 1, "edges": 24, "components": 1}])
        old["deficit_witness_fanout"]["fixed_absent"]["exposures"] += 1
        with self.assertRaisesRegex(ValueError, "P1088_INCIDENCE_DRIFT"):
            collect_relations(rows, rows[:2], index, {}, 1, pairs, step=H, prior=old)


class P1089Tests(TestCase):
    def test_integrated_topology_reconciles_p1079_and_never_exports_private_edges(self):
        import json
        from test_mfx_p970_civil_day_evidence import START, H, source
        from tools.mfx_p970_civil_day_evidence import evidence, m5_days
        from tools.mfx_p1080_dependency_topology import topology_evidence
        raw, commits = source(24)
        report = evidence(raw, commits, (), (), now=START + 25 * H)
        result = report["dependency_topology"]
        self.assertTrue(result["prior_incidence_reconciled"])
        self.assertTrue(result["graph_components_are_not_independent_setups"])
        self.assertEqual(result["action"], "NO_SIGNAL")
        self.assertFalse(result["source_admission"])
        self.assertNotIn(START.isoformat(), json.dumps(result))
        prior = report["dependency_slot_incidence"]
        prior["widths"]["1"]["m5_only"]["full"]["unique_witnesses"] += 1
        with self.assertRaisesRegex(ValueError, "P1088_INCIDENCE_DRIFT"):
            topology_evidence(raw, commits, (), m5_days(raw, commits), (), prior=prior)
