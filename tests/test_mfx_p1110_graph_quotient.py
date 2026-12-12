"""Regression witnesses for exact graph quotient compression."""
from unittest import TestCase


class P1110Tests(TestCase):
    def test_twin_classes_require_exact_neighbors_not_equal_degrees(self):
        from tools.mfx_p1110_graph_quotient import twin_classes
        self.assertEqual(set(twin_classes({1:{"a"},2:{"b"},3:{"a"}})),
                         {frozenset({1,3}),frozenset({2})})


class P1111Tests(TestCase):
    def test_quotient_preserves_complete_block_multiplicity(self):
        from tools.mfx_p1110_graph_quotient import private_quotient
        slots,witnesses,blocks=private_quotient({(1,"a"),(1,"b"),(2,"a"),(2,"b")})
        self.assertEqual((list(map(len,slots)),list(map(len,witnesses)),list(blocks.values())),
                         ([2],[2],[4]))


class P1112Tests(TestCase):
    def test_slot_class_preserves_weighted_witness_degree(self):
        from tools.mfx_p1110_graph_quotient import private_quotient,quotient_slot_profile
        q=private_quotient({(1,"a"),(1,"b"),(2,"a"),(2,"b")})
        self.assertEqual(quotient_slot_profile(*q),[
            {"slot_class_size":2,"witness_classes":1,"physical_witnesses":2,"classes":1}])


class P1113Tests(TestCase):
    def test_witness_class_weights_slot_membership(self):
        from tools.mfx_p1110_graph_quotient import private_quotient,quotient_witness_profile
        q=private_quotient({(1,"a"),(2,"a"),(1,"b"),(2,"b"),(3,"c")})
        self.assertEqual(quotient_witness_profile(*q),[
            {"witness_class_size":1,"slot_classes":1,"physical_slots":1,"classes":1},
            {"witness_class_size":2,"slot_classes":1,"physical_slots":2,"classes":1}])


class P1114Tests(TestCase):
    def test_quotient_component_counts_expand_without_merging_disjoint_components(self):
        from tools.mfx_p1110_graph_quotient import private_quotient,quotient_component_profile
        q=private_quotient({(1,"a"),(1,"b"),(2,"a"),(2,"b"),(3,"c")})
        self.assertEqual(quotient_component_profile(*q),[
            {"slot_classes":1,"witness_classes":1,"blocks":1,"physical_slots":1,
             "physical_witnesses":1,"physical_edges":1,"components":1},
            {"slot_classes":1,"witness_classes":1,"blocks":1,"physical_slots":2,
             "physical_witnesses":2,"physical_edges":4,"components":1}])


class P1115Tests(TestCase):
    def test_twin_compression_does_not_report_expanded_cycle_as_quotient_cycle(self):
        from tools.mfx_p1110_graph_quotient import private_quotient,quotient_redundancy
        q=private_quotient({(1,"a"),(1,"b"),(2,"a"),(2,"b")})
        self.assertEqual(quotient_redundancy(*q),{"physical_edges":4,"quotient_blocks":1,
                         "physical_cycle_rank":1,"quotient_cycle_rank":0,"cycle_rank_difference":1})


class P1116Tests(TestCase):
    def test_same_physical_neighbors_with_different_kinds_are_not_typed_twins(self):
        from tools.mfx_p1110_graph_quotient import KINDS,typed_class_profile
        r={k:set() for k in KINDS}
        r["fixed_absent"]={(1,"a")}
        r["added_absent"]={(2,"a")}
        self.assertEqual(typed_class_profile(r),{"slot_class_sizes":{"1":2},"witness_class_sizes":{"1":1}})


class P1117Tests(TestCase):
    def test_typed_block_retains_shared_kind_membership_without_double_count(self):
        from tools.mfx_p1110_graph_quotient import KINDS,typed_block_profile
        r={k:set() for k in KINDS}
        r["fixed_absent"]={(1,"a"),(2,"a")}
        r["added_absent"]={(1,"a"),(2,"a")}
        self.assertEqual(typed_block_profile(r),[
            {"slot_class_size":2,"witness_class_size":1,
             "kinds":"fixed_absent+added_absent","physical_edges_per_block":2,"blocks":1}])


class P1118Tests(TestCase):
    def test_compression_reconciles_original_and_rejects_prior_drift(self):
        from tools.mfx_p1080_dependency_topology import KINDS,topology_profile
        from tools.mfx_p1110_graph_quotient import compression_profile
        r={k:set() for k in KINDS}
        r["fixed_absent"]={(1,"a"),(2,"a")}
        prior=topology_profile(r)
        self.assertEqual(compression_profile(r,prior)["physical_union"]["redundancy"]["physical_edges"],2)
        prior["edge_kind_overlap"]["unique_edges"]+=1
        with self.assertRaisesRegex(ValueError,"P1118_TOPOLOGY_DRIFT"):
            compression_profile(r,prior)


class P1119Tests(TestCase):
    def test_integrated_quotient_is_redacted_and_non_authoritative(self):
        import json
        from test_mfx_p970_civil_day_evidence import START,H,source
        from tools.mfx_p970_civil_day_evidence import evidence
        raw,commits=source(24)
        result=evidence(raw,commits,(),(),now=START+25*H)["dependency_graph_quotient"]
        self.assertTrue(result["prior_topology_reconciled"])
        self.assertTrue(result["quotient_blocks_are_not_independent_setups"])
        self.assertFalse(result["source_admission"])
        self.assertEqual(result["action"],"NO_SIGNAL")
        self.assertNotIn(START.isoformat(),json.dumps(result))
