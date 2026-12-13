"""Bridge-block regression: descriptive graph diagnostics only."""
from unittest import TestCase


class P1130Tests(TestCase):
    def test_bridge_identity_distinguishes_leaf_and_cycle_with_tagged_nodes(self):
        from tools.mfx_p1130_bridge_blocks import bridge_edges
        edges = {(1, 1), (1, 2), (2, 1), (2, 2), (3, 1), (4, 4)}
        self.assertEqual(bridge_edges(edges), {(3, 1), (4, 4)})
        self.assertEqual(bridge_edges(set()), set())


class P1131Tests(TestCase):
    def test_bridge_free_partition_keeps_both_isolated_endpoint_types(self):
        from tools.mfx_p1130_bridge_blocks import bridge_blocks
        edges = {(1, "a"), (1, "b"), (2, "a"), (2, "b"), (3, "a"), (4, "z")}
        self.assertEqual(set(bridge_blocks(edges)), {
            frozenset({(0, 1), (0, 2), (1, "a"), (1, "b")}),
            frozenset({(0, 3)}), frozenset({(0, 4)}), frozenset({(1, "z")})})


class P1132Tests(TestCase):
    def test_block_rank_excludes_bridges_and_preserves_singletons(self):
        from tools.mfx_p1130_bridge_blocks import block_profile
        edges = {(1, "a"), (1, "b"), (2, "a"), (2, "b"), (3, "a")}
        self.assertEqual(block_profile(edges), [
            {"slots": 1, "witnesses": 0, "internal_edges": 0, "cycle_rank": 0, "blocks": 1},
            {"slots": 2, "witnesses": 2, "internal_edges": 4, "cycle_rank": 1, "blocks": 1}])


class P1133Tests(TestCase):
    def test_bridge_forest_contraction_keeps_isolated_cyclic_block(self):
        from tools.mfx_p1130_bridge_blocks import bridge_forest_profile
        edges = {(1, "a"), (1, "b"), (2, "a"), (2, "b"),
                 (3, "a"), (3, "c"), (4, "d"), (4, "e"), (5, "d"), (5, "e")}
        self.assertEqual(bridge_forest_profile(edges), {
            "blocks": 4, "bridges": 2, "components": 2,
            "block_degree_histogram": {"0": 1, "1": 2, "2": 1}})


class P1134Tests(TestCase):
    def test_oriented_bridge_split_does_not_count_unrelated_components(self):
        from tools.mfx_p1130_bridge_blocks import bridge_split_profile
        edges = {(1, "a"), (1, "b"), (2, "a"), (2, "b"), (3, "a"), (4, "z")}
        self.assertEqual(bridge_split_profile(edges), [
            {"slot_side_slots": 1, "slot_side_witnesses": 0, "slot_side_edges": 0,
             "witness_side_slots": 0, "witness_side_witnesses": 1,
             "witness_side_edges": 0, "bridges": 1},
            {"slot_side_slots": 1, "slot_side_witnesses": 0, "slot_side_edges": 0,
             "witness_side_slots": 2, "witness_side_witnesses": 2,
             "witness_side_edges": 4, "bridges": 1}])


class P1135Tests(TestCase):
    def test_slot_articulation_preserves_singleton_witness_piece(self):
        from tools.mfx_p1130_bridge_blocks import slot_articulation_profile
        edges = {(1, "a"), (1, "b"), (2, "b"), (3, "z")}
        self.assertEqual(slot_articulation_profile(edges), [{
            "pieces": [{"slots": 0, "witnesses": 1, "edges": 0},
                       {"slots": 1, "witnesses": 1, "edges": 1}],
            "articulations": 1}])


class P1136Tests(TestCase):
    def test_shared_witness_articulation_can_join_two_bridge_free_cycles(self):
        from tools.mfx_p1130_bridge_blocks import bridge_edges, witness_articulation_profile
        edges = {(1, "a"), (1, "b"), (2, "a"), (2, "b"),
                 (3, "a"), (3, "c"), (4, "a"), (4, "c")}
        self.assertEqual(bridge_edges(edges), set())
        self.assertEqual(witness_articulation_profile(edges), [{
            "pieces": [{"slots": 2, "witnesses": 1, "edges": 2},
                       {"slots": 2, "witnesses": 1, "edges": 2}],
            "articulations": 1}])


class P1137Tests(TestCase):
    def test_typed_bridge_may_be_nonbridge_after_physical_union(self):
        from tools.mfx_p1080_dependency_topology import KINDS
        from tools.mfx_p1130_bridge_blocks import bridge_kind_profile
        relations = {k: set() for k in KINDS}
        relations["fixed_absent"] = {(1, "a"), (2, "a")}
        relations["added_absent"] = {(1, "b"), (2, "b"), (1, "a")}
        result = bridge_kind_profile(relations)
        self.assertEqual(sum(x["edges"] for x in result), 4)
        self.assertTrue(all(not x["physical_bridge"] for x in result))
        self.assertEqual(sum(x["edges"] for x in result if "+" in x["bridge_kinds"]), 1)


class P1138Tests(TestCase):
    def test_cohort_bridge_transitions_and_prior_reconciliation_fail_closed(self):
        from tools.mfx_p1100_graph_resilience import cycle_rank_profile, edge_bridge_profile
        from tools.mfx_p1130_bridge_blocks import bridge_transition_profile, reconciled_graph_profile
        full = {(1, "a"), (1, "b"), (2, "a"), (2, "b"), (3, "a")}
        joint = {(1, "a"), (1, "b"), (2, "a")}
        self.assertEqual(bridge_transition_profile(full, joint), [
            {"full": "bridge", "joint": "excluded", "edges": 1},
            {"full": "nonbridge", "joint": "bridge", "edges": 3},
            {"full": "nonbridge", "joint": "excluded", "edges": 1}])
        prior = {"edge_bridges": edge_bridge_profile(full), "cycle_rank": cycle_rank_profile(full)}
        self.assertEqual(reconciled_graph_profile(full, prior)["forest"]["bridges"], 1)
        prior["cycle_rank"]["cycle_rank"] = 2
        with self.assertRaisesRegex(ValueError, "P1138_RESILIENCE_DRIFT"):
            reconciled_graph_profile(full, prior)
        with self.assertRaisesRegex(ValueError, "P1138_COHORT_DRIFT"):
            bridge_transition_profile(full, {(9, "z")})


class P1139Tests(TestCase):
    def test_integrated_bridge_blocks_are_redacted_and_non_authoritative(self):
        import json
        from test_mfx_p970_civil_day_evidence import START, H, source
        from tools.mfx_p970_civil_day_evidence import evidence
        raw, commits = source(24)
        result = evidence(raw, commits, (), (), now=START+25*H)["dependency_bridge_blocks"]
        self.assertTrue(result["prior_resilience_reconciled"])
        self.assertTrue(result["bridge_cuts_are_descriptive_only"])
        self.assertTrue(result["articulation_is_not_source_recovery"])
        self.assertFalse(result["source_admission"])
        self.assertFalse(result["missing_slots_backfilled"])
        self.assertFalse(result["numeric_policy_approved"])
        self.assertEqual(result["action"], "NO_SIGNAL")
        self.assertNotIn(START.isoformat(), json.dumps(result))
