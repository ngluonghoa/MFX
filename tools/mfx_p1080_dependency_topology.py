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


def dependency_components(edges):
    """Private bipartite components; slot and witness namespaces remain disjoint."""
    forward, reverse = neighborhoods(edges)
    unseen = set(forward)
    result = []
    while unseen:
        pending = {next(iter(unseen))}
        slots, witnesses = set(), set()
        while pending:
            slot = pending.pop()
            if slot in slots:
                continue
            slots.add(slot)
            for witness in forward[slot] - witnesses:
                witnesses.add(witness)
                pending.update(reverse[witness] - slots)
        unseen.difference_update(slots)
        result.append((frozenset(slots), frozenset(witnesses)))
    return tuple(result)


def component_profile(edges):
    forward, _ = neighborhoods(edges)
    counts = Counter()
    for slots, witnesses in dependency_components(edges):
        size = sum(len(forward[s]) for s in slots)
        counts[(len(slots), len(witnesses), size)] += 1
    return [{"slots": a, "witnesses": b, "edges": c, "components": n}
            for (a, b, c), n in sorted(counts.items())]


def pair_overlap(adjacency):
    """Exact all-pairs intersection sizes, including zero-overlap pairs."""
    hist = Counter(len(a & b) for a, b in combinations(adjacency.values(), 2))
    return {str(k): v for k, v in sorted(hist.items())}


def witness_overlap(edges):
    _, reverse = neighborhoods(edges)
    return pair_overlap(reverse)


def equivalent_neighborhoods(adjacency):
    """Count equal neighbor sets, not just equal degrees."""
    classes = Counter(frozenset(v) for v in adjacency.values())
    hist = Counter(classes.values())
    return {"classes": len(classes),
            "class_sizes": {str(k): v for k, v in sorted(hist.items())}}


def slot_equivalence(edges):
    forward, _ = neighborhoods(edges)
    return equivalent_neighborhoods(forward)


def witness_equivalence(edges):
    """Repeated witness dependency profiles are not independent patterns."""
    _, reverse = neighborhoods(edges)
    return equivalent_neighborhoods(reverse)


def slot_overlap(edges):
    """Count shared witnesses for every pair of physical deficit slots."""
    forward, _ = neighborhoods(edges)
    return pair_overlap(forward)


def edge_kind_overlap(relations):
    """Separate typed edge exposures from the exact physical edge union."""
    if set(relations) != set(KINDS):
        raise ValueError("P1080_KIND_GRID")
    union = set().union(*relations.values())
    membership = Counter("+".join(k for k in KINDS if edge in relations[k])
                         for edge in union)
    return {"unique_edges": len(union),
            "typed_edges": sum(map(len, relations.values())),
            "membership": dict(sorted(membership.items()))}
