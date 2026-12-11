"""Regression tests for cross-width graph coupling."""
from unittest import TestCase


class P1120Tests(TestCase):
    def test_union_component_preserves_disjoint_width_edges_on_shared_slot(self):
        from tools.mfx_p1120_cross_width_coupling import union_edge_profile
        self.assertEqual(union_edge_profile({(1, "a"), (2, "c")}, {(1, "b")}), [
            {"narrow_only": 1, "wide_only": 0, "common": 0, "components": 1},
            {"narrow_only": 1, "wide_only": 1, "common": 0, "components": 1}])


class P1121Tests(TestCase):
    def test_shared_slots_do_not_imply_shared_witnesses(self):
        from tools.mfx_p1120_cross_width_coupling import union_node_profile
        self.assertEqual(union_node_profile({(1, "a"), (2, "a")}, {(1, "b")}), [
            {"narrow_only_slots": 1, "wide_only_slots": 0, "common_slots": 1,
             "narrow_only_witnesses": 1, "wide_only_witnesses": 1,
             "common_witnesses": 0, "components": 1}])


class P1122Tests(TestCase):
    def test_slot_contact_counts_zero_and_nonzero_component_pairs(self):
        from tools.mfx_p1120_cross_width_coupling import slot_contact_histogram
        self.assertEqual(slot_contact_histogram({(1, "a"), (2, "b")},
                                                {(1, "c"), (3, "d")}),
                         {"0": 3, "1": 1})


class P1123Tests(TestCase):
    def test_witness_contact_can_join_components_without_common_slots(self):
        from tools.mfx_p1120_cross_width_coupling import witness_contact_histogram
        self.assertEqual(witness_contact_histogram({(1, "a"), (2, "b")},
                                                   {(3, "a"), (4, "d")}),
                         {"0": 3, "1": 1})


class P1124Tests(TestCase):
    def test_both_vertex_types_can_overlap_without_an_exact_shared_edge(self):
        from tools.mfx_p1120_cross_width_coupling import contact_mechanisms
        narrow = {(1, "a"), (2, "a"), (2, "b")}
        wide = {(1, "b"), (3, "b"), (3, "a")}
        self.assertEqual(contact_mechanisms(narrow, wide), [
            {"shared_slots": 1, "shared_witnesses": 2,
             "shared_edges": 0, "component_pairs": 1}])


class P1125Tests(TestCase):
    def test_transitive_contact_merges_multiple_components_and_keeps_isolates(self):
        from tools.mfx_p1120_cross_width_coupling import coupling_census
        narrow = {(1, "a"), (2, "b"), (9, "z")}
        wide = {(1, "x"), (2, "x")}
        self.assertEqual(coupling_census(narrow, wide), {
            "narrow_components": 3, "wide_components": 1, "contact_pairs": 2,
            "coupled_components": 1, "isolated_narrow": 1, "isolated_wide": 0,
            "union_components": 2})


class P1126Tests(TestCase):
    def test_coalescence_reports_many_to_one_and_uncoupled_components(self):
        from tools.mfx_p1120_cross_width_coupling import coalescence_profile
        self.assertEqual(coalescence_profile({(1, "a"), (2, "b")},
                                             {(1, "x"), (2, "x"), (3, "z")}), [
            {"narrow_components": 0, "wide_components": 1, "union_components": 1},
            {"narrow_components": 2, "wide_components": 1, "union_components": 1}])


class P1127Tests(TestCase):
    def test_joint_selection_can_remove_cross_width_connector(self):
        from tools.mfx_p1120_cross_width_coupling import union_cohort_retention
        narrow = {(1, "a"), (2, "a")}
        wide = {(2, "b"), (3, "b")}
        self.assertEqual(union_cohort_retention(narrow, wide, {(1, "a")}, {(3, "b")}), [
            {"slots": 3, "witnesses": 2, "narrow_edges": 2, "wide_edges": 2,
             "joint_narrow_edges": 1, "joint_wide_edges": 1,
             "joint_fragments": 2, "components": 1}])
        with self.assertRaisesRegex(ValueError, "P1127_COHORT_DRIFT"):
            union_cohort_retention(narrow, wide, {(9, "x")}, set())


class P1128Tests(TestCase):
    def test_reconciled_cross_width_coupling_preserves_separate_source_grids(self):
        from tools.mfx_p1080_dependency_topology import KINDS, topology_profile
        from tools.mfx_p1090_cohort_topology import cohort_profile
        from tools.mfx_p1120_cross_width_coupling import coupled_cohort_profile
        relations = {w: {s: {c: {k: set() for k in KINDS}
                              for c in ("full", "m5_joint")}
                         for s in ("m5_only", "h4_only")} for w in ("1", "2")}
        relations["1"]["h4_only"]["full"]["fixed_absent"] = {(1, "a")}
        relations["2"]["h4_only"]["full"]["fixed_absent"] = {(1, "b")}
        topology = {"widths": {w: {s: {c: topology_profile(g)
                                        for c, g in cs.items()}
                                    for s, cs in ss.items()}
                                for w, ss in relations.items()}}
        comparison = {"sources": cohort_profile(relations, topology)}
        result = coupled_cohort_profile(relations, topology, comparison)
        self.assertEqual(result["h4_only"]["physical_union"]["full"]["coupling"]
                         ["coupled_components"], 1)
        self.assertEqual(result["m5_only"]["physical_union"]["full"]["coupling"]
                         ["union_components"], 0)
        comparison["sources"] = {}
        with self.assertRaisesRegex(ValueError, "P1128_COHORT_TOPOLOGY_DRIFT"):
            coupled_cohort_profile(relations, topology, comparison)


class P1129Tests(TestCase):
    def test_integrated_coupling_is_redacted_and_non_authoritative(self):
        import json
        from test_mfx_p970_civil_day_evidence import START, H, source
        from tools.mfx_p970_civil_day_evidence import evidence
        raw, commits = source(24)
        result = evidence(raw, commits, (), (), now=START+25*H)["cross_width_coupling"]
        self.assertTrue(result["prior_cohort_topology_reconciled"])
        self.assertTrue(result["coupled_components_are_not_independent_setups"])
        self.assertFalse(result["source_admission"])
        self.assertFalse(result["missing_slots_backfilled"])
        self.assertEqual(result["action"], "NO_SIGNAL")
        self.assertNotIn(START.isoformat(), json.dumps(result))

