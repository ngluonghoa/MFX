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
