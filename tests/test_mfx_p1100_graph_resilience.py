"""Regression tests for private graph resilience profiles."""
from unittest import TestCase


class P1100Tests(TestCase):
    def test_slot_containment_distinguishes_equal_and_strict(self):
        from tools.mfx_p1100_graph_resilience import slot_containment
        self.assertEqual(slot_containment({(1,"a"),(2,"a"),(2,"b"),(3,"a")}),
                         {"equal":1,"strict_containment":2})


class P1101Tests(TestCase):
    def test_witness_containment_distinguishes_disjoint_and_partial(self):
        from tools.mfx_p1100_graph_resilience import witness_containment
        self.assertEqual(witness_containment({(1,"a"),(2,"a"),(2,"b"),(3,"b"),(4,"c")}),
                         {"disjoint":2,"partial_overlap":1})


class P1102Tests(TestCase):
    def test_slot_deletion_counts_isolated_witness_not_recovery(self):
        from tools.mfx_p1100_graph_resilience import slot_deletion_profile
        self.assertEqual(slot_deletion_profile({(1,"a"),(1,"b"),(2,"a")}),[
            {"removed_edges":1,"isolated_witnesses":0,"remaining_components":1,"slots":1},
            {"removed_edges":2,"isolated_witnesses":1,"remaining_components":1,"slots":1}])


class P1103Tests(TestCase):
    def test_witness_deletion_preserves_distinct_physical_slots(self):
        from tools.mfx_p1100_graph_resilience import witness_deletion_profile
        self.assertEqual(witness_deletion_profile({(1,"a"),(1,"b"),(2,"a")}),[
            {"removed_edges":1,"isolated_slots":0,"remaining_components":1,"witnesses":1},
            {"removed_edges":2,"isolated_slots":1,"remaining_components":1,"witnesses":1}])


class P1104Tests(TestCase):
    def test_bridge_counts_leaf_but_not_cycle_edges(self):
        from tools.mfx_p1100_graph_resilience import edge_bridge_profile
        self.assertEqual(edge_bridge_profile({(1,"a"),(1,"b"),(2,"a"),(2,"b"),(3,"a")}),
                         {"edges":5,"bridges":1,"nonbridges":4})


class P1105Tests(TestCase):
    def test_cycle_rank_distinguishes_cycle_from_separate_tree(self):
        from tools.mfx_p1100_graph_resilience import cycle_rank_profile
        self.assertEqual(cycle_rank_profile({(1,"a"),(1,"b"),(2,"a"),(2,"b"),(3,"c")}),
                         {"edges":5,"vertices":6,"components":2,"cycle_rank":1})
        self.assertEqual(cycle_rank_profile(set())["cycle_rank"],0)


class P1106Tests(TestCase):
    def test_component_saturation_keeps_unobserved_pairs_separate(self):
        from tools.mfx_p1100_graph_resilience import component_saturation
        self.assertEqual(component_saturation({(1,"a"),(2,"a"),(2,"b")}),
                         [{"slots":2,"witnesses":2,"observed_edges":3,"unobserved_pairs":1,"components":1}])


class P1107Tests(TestCase):
    def test_membership_is_at_node_level_not_edge_level(self):
        from tools.mfx_p1100_graph_resilience import KINDS,node_kind_membership
        r={k:set() for k in KINDS}
        r["fixed_absent"]={(1,"a"),(1,"b")}
        r["added_absent"]={(1,"c"),(2,"a")}
        self.assertEqual(node_kind_membership(r),{
            "slots":{"fixed_absent+added_absent":1,"added_absent":1},
            "witnesses":{"fixed_absent+added_absent":1,"fixed_absent":1,"added_absent":1}})


class P1108Tests(TestCase):
    def test_reconciliation_and_union_deduplicate_typed_edges(self):
        from tools.mfx_p1080_dependency_topology import KINDS,topology_profile
        from tools.mfx_p1100_graph_resilience import resilience_profile
        r={k:set() for k in KINDS}
        r["fixed_absent"]={(1,"a")}
        r["added_absent"]={(1,"a"),(2,"a")}
        prior=topology_profile(r)
        self.assertEqual(resilience_profile(r,prior)["physical_union"]["cycle_rank"]["edges"],2)
        prior["edge_kind_overlap"]["unique_edges"]+=1
        with self.assertRaisesRegex(ValueError,"P1108_TOPOLOGY_DRIFT"):
            resilience_profile(r,prior)


class P1109Tests(TestCase):
    def test_live_resilience_is_aggregate_and_non_authoritative(self):
        import json
        from test_mfx_p970_civil_day_evidence import START,H,source
        from tools.mfx_p970_civil_day_evidence import evidence
        raw,commits=source(24)
        result=evidence(raw,commits,(),(),now=START+25*H)["dependency_graph_resilience"]
        self.assertTrue(result["prior_topology_reconciled"])
        self.assertTrue(result["deletion_is_descriptive_only"])
        self.assertFalse(result["source_admission"])
        self.assertEqual(result["action"],"NO_SIGNAL")
        self.assertNotIn(START.isoformat(),json.dumps(result))
