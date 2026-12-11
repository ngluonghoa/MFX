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


def collect_relations(first, second, m5, h4, width, pairs, *, step, prior):
    """Reconstruct exact deficit graph; fail closed on prior incidence disagreement."""
    from tools.mfx_p980_civil_day_deficit import HOUR, H4
    from tools.mfx_p1000_pivot_witness_census import candidate_windows
    from tools.mfx_p1020_blocking_grid import blocker_events
    from tools.mfx_p1070_dependency_slot_incidence import horizon_slot_maps, witness_fanout
    if step not in (HOUR, H4):
        raise ValueError("P1088_STEP")
    mc, hc = ({k: v[0] for k, v in x.items()} for x in (m5, h4))
    clocks = mc if step == HOUR else hc
    links = {kind: defaultdict(set) for kind in KINDS}
    witnesses = set()
    exposures = blockers = 0
    for original, decision in pairs:
        events = blocker_events(first, second, mc, hc, width, original, step)
        windows = candidate_windows(first, width, cutoff=original)
        for witness, items in events.items():
            witnesses.add(witness)
            exposures += 1
            blockers += len(items)
            window = windows[witness[0]][1]
            before, after, _, _, _ = horizon_slot_maps(
                second, window, clocks, original, decision, step)
            for slots in before.values():
                for slot, state in slots.items():
                    if state != "visible":
                        kind = "fixed_absent" if state == "absent" else "fixed_late"
                        links[kind][slot].add(witness)
            for slot, state in after["added"].items():
                if state != "visible":
                    kind = "added_absent" if state == "absent" else "added_late"
                    links[kind][slot].add(witness)
    expected = {k: witness_fanout(v) for k, v in links.items()}
    counts = {"setups": len(pairs), "witness_exposures": exposures,
              "blocker_exposures": blockers, "unique_witnesses": len(witnesses)}
    if any(prior.get(k) != v for k, v in counts.items()) or (
            prior.get("deficit_witness_fanout") != expected):
        raise ValueError("P1088_INCIDENCE_DRIFT")
    return edge_relation(links)


def topology_profile(relations):
    return {"by_kind": {k: {"reverse_burden": reverse_burden(e),
                            "components": component_profile(e),
                            "witness_overlap": witness_overlap(e),
                            "slot_overlap": slot_overlap(e),
                            "slot_equivalence": slot_equivalence(e),
                            "witness_equivalence": witness_equivalence(e)}
                        for k, e in relations.items()},
            "edge_kind_overlap": edge_kind_overlap(relations)}


def evidence_relations(raw, commits, native, m5, h4, *, prior):
    """Private graphs for exactly the accepted P1079 source and cohort partitions."""
    from tools.mfx_p980_civil_day_deficit import HOUR, H4
    from tools.mfx_p1030_partial_price_evidence import m5_hour_prices, h4_bar_prices
    from tools.mfx_p940_full_d1_joint import M15
    from mfx_research.p232_delayed_middle_pairs import (
        MAX_FULL_HOURS, middle_pair_clock_census, decision_clock_coverage,
    )
    mp, hp = m5_hour_prices(raw, commits), h4_bar_prices(native)
    census = middle_pair_clock_census(commits, max_hours=MAX_FULL_HOURS)
    decisions = decision_clock_coverage(commits, max_hours=MAX_FULL_HOURS)
    eligible = {i for i in census.private_eligible_indices if decisions[i].complete}
    pairs = tuple((end - 3 * M15, known) for known, end in commits)
    joint = tuple(p for i, p in enumerate(pairs) if i in eligible)
    return {str(width): {label: {
        name: collect_relations(first, second, mp, hp, width, clocks, step=step,
                                prior=prior["widths"][str(width)][label][name])
        for name, clocks in (("full", pairs), ("m5_joint", joint))}
        for label, first, second, step in (("m5_only", m5, h4, H4),
                                          ("h4_only", h4, m5, HOUR))}
        for width in (1, 2)}


def topology_evidence(raw, commits, native, m5, h4, *, prior):
    relations = evidence_relations(raw, commits, native, m5, h4, prior=prior)
    return {"widths": {width: {label: {name: topology_profile(r)
                                       for name, r in cohorts.items()}
                               for label, cohorts in sources.items()}
                       for width, sources in relations.items()},
            "prior_incidence_reconciled": True,
            "graph_components_are_not_independent_setups": True,
            "missing_slots_backfilled": False, "source_admission": False,
            "numeric_policy_approved": False, "publisher_first_known_verified": False,
            "native_d1_calendar_qualified": False, "original_setup_reclassified": False,
            "action": "NO_SIGNAL"}
