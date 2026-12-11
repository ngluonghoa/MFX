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
