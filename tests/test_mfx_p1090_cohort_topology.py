"""Regression witnesses for cross-cohort dependency topology."""
from unittest import TestCase


class P1090Tests(TestCase):
    def test_joint_edge_subset_rejects_wrong_witness_at_same_slot(self):
        from tools.mfx_p1090_cohort_topology import edge_partition
        full = {(1, "a"), (1, "b"), (2, "a")}
        self.assertEqual(edge_partition(full, {(1, "a")}),
                         {"full_edges": 3, "joint_edges": 1, "full_only_edges": 2})
        with self.assertRaisesRegex(ValueError, "P1090_COHORT_EDGE_DRIFT"):
            edge_partition(full, {(2, "b")})


class P1091Tests(TestCase):
    def test_witness_retention_keeps_absent_joint_witnesses_in_denominator(self):
        from tools.mfx_p1090_cohort_topology import witness_retention
        full = {(1, "a"), (2, "a"), (2, "b")}
        self.assertEqual(witness_retention(full, {(1, "a")}), [
            {"full_degree": 1, "joint_degree": 0, "nodes": 1},
            {"full_degree": 2, "joint_degree": 1, "nodes": 1}])


class P1092Tests(TestCase):
    def test_slot_retention_includes_slots_with_zero_joint_neighbors(self):
        from tools.mfx_p1090_cohort_topology import slot_retention
        full = {(1, "a"), (1, "b"), (2, "a"), (3, "b")}
        self.assertEqual(slot_retention(full, {(1, "b"), (2, "a")}), [
            {"full_degree": 1, "joint_degree": 0, "nodes": 1},
            {"full_degree": 1, "joint_degree": 1, "nodes": 1},
            {"full_degree": 2, "joint_degree": 1, "nodes": 1}])


class P1093Tests(TestCase):
    def test_removed_bridge_fragments_one_full_component(self):
        from tools.mfx_p1090_cohort_topology import component_retention
        full = {(1, "a"), (2, "a"), (2, "b"), (3, "b")}
        joint = {(1, "a"), (3, "b")}
        self.assertEqual(component_retention(full, joint), [
            {"full_slots": 3, "full_witnesses": 2, "full_edges": 4,
             "joint_components": 2, "joint_slots": 2, "joint_witnesses": 2,
             "components": 1}])
        self.assertEqual(component_retention(full, set())[0]["joint_components"], 0)


class P1094Tests(TestCase):
    def test_widths_preserve_both_directions_of_non_nested_edge_difference(self):
        from tools.mfx_p1090_cohort_topology import width_edge_partition
        self.assertEqual(width_edge_partition({(1, "a"), (2, "b")}, {(1, "a"), (3, "c")}),
                         {"common_edges": 1, "narrow_only_edges": 1,
                          "wide_only_edges": 1, "union_edges": 3})


class P1095Tests(TestCase):
    def test_shared_slot_can_have_equal_degree_but_disjoint_witnesses(self):
        from tools.mfx_p1090_cohort_topology import width_slot_profile
        self.assertEqual(width_slot_profile({(1, "a"), (2, "a")}, {(1, "b"), (3, "a")}), [
            {"narrow_degree": 0, "wide_degree": 1, "shared_neighbors": 0, "nodes": 1},
            {"narrow_degree": 1, "wide_degree": 0, "shared_neighbors": 0, "nodes": 1},
            {"narrow_degree": 1, "wide_degree": 1, "shared_neighbors": 0, "nodes": 1}])


class P1096Tests(TestCase):
    def test_shared_witness_can_have_different_physical_dependencies(self):
        from tools.mfx_p1090_cohort_topology import width_witness_profile
        self.assertEqual(width_witness_profile(
            {(1, "a"), (2, "a"), (3, "b")}, {(2, "a"), (4, "a"), (3, "b")}), [
            {"narrow_degree": 1, "wide_degree": 1, "shared_neighbors": 1, "nodes": 1},
            {"narrow_degree": 2, "wide_degree": 2, "shared_neighbors": 1, "nodes": 1}])


class P1097Tests(TestCase):
    def test_shared_edge_can_move_between_dependency_kinds(self):
        from tools.mfx_p1080_dependency_topology import KINDS
        from tools.mfx_p1090_cohort_topology import width_kind_membership
        a, b = ({k: set() for k in KINDS} for _ in range(2))
        a["added_absent"] = {(1, "a"), (2, "b")}
        b["fixed_absent"] = {(1, "a"), (3, "c")}
        self.assertEqual(width_kind_membership(a, b), [
            {"narrow_kinds": "none", "wide_kinds": "fixed_absent", "edges": 1},
            {"narrow_kinds": "added_absent", "wide_kinds": "none", "edges": 1},
            {"narrow_kinds": "added_absent", "wide_kinds": "fixed_absent", "edges": 1}])


class P1098Tests(TestCase):
    def test_cohort_comparison_keeps_source_grids_separate_and_reconciles_topology(self):
        from tools.mfx_p1080_dependency_topology import KINDS, topology_profile
        from tools.mfx_p1090_cohort_topology import cohort_profile
        relations = {w: {s: {c: {k: set() for k in KINDS}
                            for c in ("full", "m5_joint")}
                         for s in ("m5_only", "h4_only")} for w in ("1", "2")}
        relations["1"]["m5_only"]["full"]["fixed_late"] = {(1, "a"), (2, "a")}
        relations["1"]["h4_only"]["full"]["fixed_absent"] = {(1, "a")}
        prior = {"widths": {w: {s: {c: topology_profile(r) for c, r in cs.items()}
                                for s, cs in ss.items()} for w, ss in relations.items()}}
        result = cohort_profile(relations, prior)
        self.assertEqual(result["m5_only"]["nested_cohorts"]["1"]["fixed_late"]["partition"],
                         {"full_edges": 2, "joint_edges": 0, "full_only_edges": 2})
        self.assertEqual(result["h4_only"]["nested_cohorts"]["1"]["fixed_late"]["partition"],
                         {"full_edges": 0, "joint_edges": 0, "full_only_edges": 0})
        prior["widths"]["1"]["m5_only"]["full"]["edge_kind_overlap"]["unique_edges"] += 1
        with self.assertRaisesRegex(ValueError, "P1098_TOPOLOGY_DRIFT"):
            cohort_profile(relations, prior)


class P1099Tests(TestCase):
    def test_integrated_cohort_topology_is_redacted_and_cannot_promote_source(self):
        import json
        from test_mfx_p970_civil_day_evidence import START, H, source
        from tools.mfx_p970_civil_day_evidence import evidence
        raw, commits = source(24)
        report = evidence(raw, commits, (), (), now=START + 25 * H)
        result = report["cohort_dependency_topology"]
        self.assertTrue(result["prior_topology_reconciled"])
        self.assertTrue(result["cross_source_slot_identity_not_compared"])
        self.assertEqual(set(result["sources"]), {"m5_only", "h4_only"})
        self.assertFalse(result["source_admission"])
        self.assertEqual(result["action"], "NO_SIGNAL")
        self.assertNotIn(START.isoformat(), json.dumps(result))
