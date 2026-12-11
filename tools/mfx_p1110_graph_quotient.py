"""Lossless private graph quotient diagnostics; never export private identities."""
from collections import Counter, defaultdict
from tools.mfx_p1080_dependency_topology import KINDS, neighborhoods, dependency_components


def twin_classes(adjacency):
    groups=defaultdict(set)
    for node,neighbors in adjacency.items():
        groups[frozenset(neighbors)].add(node)
    return tuple(frozenset(nodes) for nodes in groups.values())


def class_index(classes):
    return {node:i for i,group in enumerate(classes) for node in group}


def private_quotient(edges):
    forward,reverse=neighborhoods(edges)
    slots,witnesses=twin_classes(forward),twin_classes(reverse)
    si,wi=class_index(slots),class_index(witnesses)
    blocks=Counter((si[s],wi[w]) for s,w in edges)
    if any(n!=len(slots[i])*len(witnesses[j]) for (i,j),n in blocks.items()):
        raise ValueError("P1111_INCOMPLETE_BLOCK")
    return slots,witnesses,dict(blocks)
