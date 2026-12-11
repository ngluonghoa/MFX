"""Exact private cohort graph comparisons; aggregate evidence only."""
from collections import Counter
from tools.mfx_p1080_dependency_topology import KINDS, neighborhoods, dependency_components


def edge_partition(full, joint):
    """Joint is a subset of full for each exact deficit kind."""
    if not joint <= full:
        raise ValueError("P1090_COHORT_EDGE_DRIFT")
    return {"full_edges": len(full), "joint_edges": len(joint),
            "full_only_edges": len(full - joint)}
