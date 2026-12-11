"""Descriptive graph resilience; no slot recovery or trading authority."""
from collections import Counter
from itertools import combinations
from tools.mfx_p1080_dependency_topology import KINDS, neighborhoods, dependency_components


def containment_profile(adjacency):
    """Distinguish strict containment, equality and incomparable neighbor sets."""
    counts = Counter()
    for a, b in combinations(adjacency.values(), 2):
        if a == b:
            counts["equal"] += 1
        elif a < b or b < a:
            counts["strict_containment"] += 1
        elif a & b:
            counts["partial_overlap"] += 1
        else:
            counts["disjoint"] += 1
    return dict(sorted(counts.items()))


def slot_containment(edges):
    return containment_profile(neighborhoods(edges)[0])


def witness_containment(edges):
    return containment_profile(neighborhoods(edges)[1])
