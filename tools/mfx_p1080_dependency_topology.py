"""Private dependency topology; all public results are aggregate counts only."""
from collections import Counter, defaultdict
from itertools import combinations

KINDS = ("fixed_absent", "fixed_late", "added_absent", "added_late")


def edge_relation(links):
    """Keep each exact slot-witness edge once within its own deficit kind."""
    if set(links) != set(KINDS):
        raise ValueError("P1080_KIND_GRID")
    result = {}
    for kind in KINDS:
        edges = set()
        for slot, witnesses in links[kind].items():
            unique = set(witnesses)
            if not unique:
                raise ValueError("P1080_EMPTY_NEIGHBORHOOD")
            edges.update((slot, witness) for witness in unique)
        result[kind] = frozenset(edges)
    return result


def neighborhoods(edges):
    """Private forward and reverse adjacency, never serialized as evidence."""
    forward, reverse = defaultdict(set), defaultdict(set)
    for slot, witness in edges:
        forward[slot].add(witness)
        reverse[witness].add(slot)
    return dict(forward), dict(reverse)


def degree_histogram(adjacency):
    return {str(k): v for k, v in sorted(Counter(map(len, adjacency.values())).items())}


def reverse_burden(edges):
    _, reverse = neighborhoods(edges)
    return {"witnesses": len(reverse), "edges": len(edges),
            "slots_per_witness": degree_histogram(reverse)}
