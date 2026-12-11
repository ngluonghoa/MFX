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
