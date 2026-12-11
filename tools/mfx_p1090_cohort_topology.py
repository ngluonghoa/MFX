"""Exact private cohort graph comparisons; aggregate evidence only."""
from collections import Counter
from tools.mfx_p1080_dependency_topology import KINDS, neighborhoods, dependency_components


def edge_partition(full, joint):
    """Joint is a subset of full for each exact deficit kind."""
    if not joint <= full:
        raise ValueError("P1090_COHORT_EDGE_DRIFT")
    return {"full_edges": len(full), "joint_edges": len(joint),
            "full_only_edges": len(full - joint)}


def retention_histogram(full, joint):
    """Joint neighbors are subsets, including nodes with no retained edges."""
    if any(node not in full or not edges <= full[node] for node, edges in joint.items()):
        raise ValueError("P1090_COHORT_EDGE_DRIFT")
    counts = Counter((len(edges), len(joint.get(node, set())))
                     for node, edges in full.items())
    return [{"full_degree": a, "joint_degree": b, "nodes": n}
            for (a, b), n in sorted(counts.items())]


def witness_retention(full, joint):
    _, a = neighborhoods(full)
    _, b = neighborhoods(joint)
    return retention_histogram(a, b)


def slot_retention(full, joint):
    """Distinct physical-slot neighbors, including slots excluded by cohort."""
    a, _ = neighborhoods(full)
    b, _ = neighborhoods(joint)
    return retention_histogram(a, b)


def component_retention(full, joint):
    """Count retained connected fragments per original connected component."""
    edge_partition(full, joint)
    counts = Counter()
    forward, _ = neighborhoods(full)
    retained = dependency_components(joint)
    for slots, witnesses in dependency_components(full):
        fragments = [pair for pair in retained if pair[0] <= slots and pair[1] <= witnesses]
        joint_slots = set().union(*(p[0] for p in fragments))
        joint_witnesses = set().union(*(p[1] for p in fragments))
        counts[(len(slots), len(witnesses), sum(len(forward[s]) for s in slots),
                len(fragments), len(joint_slots), len(joint_witnesses))] += 1
    return [{"full_slots": a, "full_witnesses": b, "full_edges": c,
             "joint_components": d, "joint_slots": e, "joint_witnesses": f,
             "components": n} for (a, b, c, d, e, f), n in sorted(counts.items())]


def width_edge_partition(narrow, wide):
    """Unlike a nested cohort, different pivot widths need not be subsets."""
    return {"common_edges": len(narrow & wide), "narrow_only_edges": len(narrow - wide),
            "wide_only_edges": len(wide - narrow), "union_edges": len(narrow | wide)}


def cross_width_neighbor_profile(narrow, wide):
    """Separate shared node identity from the exact retained neighbor identity."""
    counts = Counter()
    for node in narrow.keys() | wide.keys():
        a, b = narrow.get(node, set()), wide.get(node, set())
        counts[(len(a), len(b), len(a & b))] += 1
    return [{"narrow_degree": a, "wide_degree": b, "shared_neighbors": c, "nodes": n}
            for (a, b, c), n in sorted(counts.items())]


def width_slot_profile(narrow, wide):
    a, _ = neighborhoods(narrow)
    b, _ = neighborhoods(wide)
    return cross_width_neighbor_profile(a, b)


def width_witness_profile(narrow, wide):
    _, a = neighborhoods(narrow)
    _, b = neighborhoods(wide)
    return cross_width_neighbor_profile(a, b)


def width_kind_membership(narrow, wide):
    """A shared physical edge may have different deficit kinds at each width."""
    if set(narrow) != set(KINDS) or set(wide) != set(KINDS):
        raise ValueError("P1097_KIND_GRID")
    union = set().union(*narrow.values(), *wide.values())
    counts = Counter(("+".join(k for k in KINDS if edge in narrow[k]),
                      "+".join(k for k in KINDS if edge in wide[k]))
                     for edge in union)
    return [{"narrow_kinds": a or "none", "wide_kinds": b or "none", "edges": n}
            for (a, b), n in sorted(counts.items())]
