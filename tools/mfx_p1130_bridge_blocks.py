"""Descriptive bridge-block and articulation evidence, not source recovery."""
from collections import Counter
from tools.mfx_p1080_dependency_topology import KINDS


def _adjacency(edges):
    graph = {}
    for slot, witness in edges:
        a, b = (0, slot), (1, witness)
        graph.setdefault(a, set()).add(b)
        graph.setdefault(b, set()).add(a)
    return graph


def _reachable(graph, start, *, removed_edge=None, removed_node=None):
    if start == removed_node:
        return set()
    seen, pending = {start}, [start]
    while pending:
        a = pending.pop()
        for b in graph[a]:
            if b == removed_node or b in seen:
                continue
            if removed_edge is not None and (a, b) in removed_edge:
                continue
            seen.add(b)
            pending.append(b)
    return seen


def bridge_edges(edges):
    """Return exact private bridge identities, including leaf edges."""
    graph = _adjacency(edges)
    result = set()
    for s, w in edges:
        a, b = (0, s), (1, w)
        if b not in _reachable(graph, a, removed_edge={(a, b), (b, a)}):
            result.add((s, w))
    return result


def bridge_blocks(edges):
    """Partition all original tagged vertices after deleting every bridge."""
    graph = _adjacency(edges)
    bridges = bridge_edges(edges)
    removed = set()
    for s, w in bridges:
        a, b = (0, s), (1, w)
        removed.update(((a, b), (b, a)))
    remaining = set(graph)
    blocks = []
    while remaining:
        block = _reachable(graph, next(iter(remaining)), removed_edge=removed)
        remaining -= block
        blocks.append(frozenset(block))
    return tuple(blocks)


def _block_counts(block, edges):
    slots = {node for side, node in block if side == 0}
    witnesses = {node for side, node in block if side == 1}
    count = sum(s in slots and w in witnesses for s, w in edges)
    return len(slots), len(witnesses), count


def block_profile(edges):
    counts = Counter()
    for block in bridge_blocks(edges):
        s, w, e = _block_counts(block, edges)
        rank = e - s - w + 1
        if rank < 0:
            raise ValueError("P1132_BLOCK_RANK")
        counts[s, w, e, rank] += 1
    return [{"slots": s, "witnesses": w, "internal_edges": e,
             "cycle_rank": r, "blocks": n}
            for (s, w, e, r), n in sorted(counts.items())]


def bridge_forest_profile(edges):
    from tools.mfx_p1080_dependency_topology import dependency_components
    blocks = bridge_blocks(edges)
    membership = {node: i for i, block in enumerate(blocks) for node in block}
    degrees = Counter()
    links = set()
    for s, w in bridge_edges(edges):
        a, b = membership[0, s], membership[1, w]
        link = frozenset((a, b))
        if a == b or link in links:
            raise ValueError("P1133_BRIDGE_FOREST_DRIFT")
        links.add(link)
        degrees.update((a, b))
    components = len(dependency_components(edges))
    if len(links) != len(blocks) - components:
        raise ValueError("P1133_BRIDGE_FOREST_DRIFT")
    return {"blocks": len(blocks), "bridges": len(links), "components": components,
            "block_degree_histogram": {str(k): v for k, v in
                                       sorted(Counter(degrees[i] for i in range(len(blocks))).items())}}


def bridge_split_profile(edges):
    graph = _adjacency(edges)
    counts = Counter()
    for s, w in bridge_edges(edges):
        a, b = (0, s), (1, w)
        removed = {(a, b), (b, a)}
        left = _reachable(graph, a, removed_edge=removed)
        right = _reachable(graph, b, removed_edge=removed)
        if left & right or left | right != _reachable(graph, a):
            raise ValueError("P1134_CUT_DRIFT")
        counts[_block_counts(left, edges) + _block_counts(right, edges)] += 1
    return [{"slot_side_slots": a, "slot_side_witnesses": b, "slot_side_edges": c,
             "witness_side_slots": d, "witness_side_witnesses": e,
             "witness_side_edges": f, "bridges": n}
            for (a, b, c, d, e, f), n in sorted(counts.items())]


def _vertex_cut_profile(edges, side):
    graph = _adjacency(edges)
    counts = Counter()
    for node in graph:
        if node[0] != side:
            continue
        remaining = _reachable(graph, node) - {node}
        pieces = []
        while remaining:
            piece = _reachable(graph, next(iter(remaining)), removed_node=node)
            remaining -= piece
            pieces.append(piece)
        if len(pieces) > 1:
            sizes = tuple(sorted(_block_counts(piece, edges) for piece in pieces))
            counts[sizes] += 1
    return [{"pieces": [{"slots": s, "witnesses": w, "edges": e} for s, w, e in sizes],
             "articulations": n} for sizes, n in sorted(counts.items())]


def slot_articulation_profile(edges):
    return _vertex_cut_profile(edges, 0)


def witness_articulation_profile(edges):
    return _vertex_cut_profile(edges, 1)


def bridge_kind_profile(relations):
    if set(relations) != set(KINDS):
        raise ValueError("P1137_KIND_GRID")
    union = set().union(*relations.values())
    physical = bridge_edges(union)
    by_kind = {k: bridge_edges(relations[k]) for k in KINDS}
    counts = Counter()
    for edge in union:
        memberships = "+".join(k for k in KINDS if edge in relations[k])
        typed_bridges = "+".join(k for k in KINDS if edge in by_kind[k])
        counts[memberships, typed_bridges, edge in physical] += 1
    return [{"kinds": k, "bridge_kinds": b, "physical_bridge": p, "edges": n}
            for (k, b, p), n in sorted(counts.items())]


def bridge_transition_profile(full, joint):
    if not joint <= full:
        raise ValueError("P1138_COHORT_DRIFT")
    before, after = bridge_edges(full), bridge_edges(joint)
    counts = Counter(("bridge" if e in before else "nonbridge",
                      "excluded" if e not in joint else
                      ("bridge" if e in after else "nonbridge")) for e in full)
    return [{"full": a, "joint": b, "edges": n}
            for (a, b), n in sorted(counts.items())]


def reconciled_graph_profile(edges, prior):
    from tools.mfx_p1100_graph_resilience import edge_bridge_profile, cycle_rank_profile
    bridge = edge_bridge_profile(edges)
    rank = cycle_rank_profile(edges)
    blocks = block_profile(edges)
    forest = bridge_forest_profile(edges)
    if (bridge != prior["edge_bridges"] or rank != prior["cycle_rank"]
            or forest["bridges"] != bridge["bridges"]
            or sum(x["internal_edges"] * x["blocks"] for x in blocks) != bridge["nonbridges"]
            or sum(x["cycle_rank"] * x["blocks"] for x in blocks) != rank["cycle_rank"]
            or sum((x["slots"] + x["witnesses"]) * x["blocks"] for x in blocks) != rank["vertices"]):
        raise ValueError("P1138_RESILIENCE_DRIFT")
    return {"blocks": blocks, "forest": forest,
            "bridge_splits": bridge_split_profile(edges),
            "slot_articulations": slot_articulation_profile(edges),
            "witness_articulations": witness_articulation_profile(edges)}


def reconciled_cohort_profile(relations, prior):
    result = {}
    for width, sources in relations.items():
        result[width] = {}
        for source, cohorts in sources.items():
            item = {}
            for cohort, graph in cohorts.items():
                old = prior["widths"][width][source][cohort]
                item[cohort] = {
                    "by_kind": {k: reconciled_graph_profile(graph[k], old["by_kind"][k])
                                for k in KINDS},
                    "physical_union": reconciled_graph_profile(set().union(*graph.values()),
                                                               old["physical_union"]),
                    "bridge_kind_membership": bridge_kind_profile(graph)}
            full, joint = cohorts["full"], cohorts["m5_joint"]
            item["cohort_bridge_transitions"] = {
                "by_kind": {k: bridge_transition_profile(full[k], joint[k]) for k in KINDS},
                "physical_union": bridge_transition_profile(set().union(*full.values()),
                                                            set().union(*joint.values()))}
            result[width][source] = item
    return result


def bridge_block_evidence(raw, commits, native, m5, h4, *, incidence, resilience):
    from tools.mfx_p1080_dependency_topology import evidence_relations
    relations = evidence_relations(raw, commits, native, m5, h4, prior=incidence)
    return {"widths": reconciled_cohort_profile(relations, resilience),
            "prior_resilience_reconciled": True,
            "bridge_cuts_are_descriptive_only": True,
            "articulation_is_not_source_recovery": True,
            "missing_slots_backfilled": False, "source_admission": False,
            "numeric_policy_approved": False, "publisher_first_known_verified": False,
            "native_d1_calendar_qualified": False, "original_setup_reclassified": False,
            "action": "NO_SIGNAL"}
