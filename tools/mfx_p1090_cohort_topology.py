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


def cohort_profile(relations, prior):
    """Compare only the same source grid; reconcile each P1089 graph first."""
    from tools.mfx_p1080_dependency_topology import topology_profile
    if set(relations) != {"1", "2"} or set(prior.get("widths", {})) != {"1", "2"}:
        raise ValueError("P1098_TOPOLOGY_GRID")
    sources = ("m5_only", "h4_only")
    cohorts = ("full", "m5_joint")
    for width in ("1", "2"):
        if set(relations[width]) != set(sources):
            raise ValueError("P1098_TOPOLOGY_GRID")
        for source in sources:
            if set(relations[width][source]) != set(cohorts):
                raise ValueError("P1098_TOPOLOGY_GRID")
            for cohort in cohorts:
                if topology_profile(relations[width][source][cohort]) != (
                        prior["widths"][width][source][cohort]):
                    raise ValueError("P1098_TOPOLOGY_DRIFT")
    result = {}
    for source in sources:
        nested = {}
        for width in ("1", "2"):
            full, joint = (relations[width][source][name] for name in cohorts)
            nested[width] = {k: {"partition": edge_partition(full[k], joint[k]),
                                 "witness_retention": witness_retention(full[k], joint[k]),
                                 "slot_retention": slot_retention(full[k], joint[k]),
                                 "component_retention": component_retention(full[k], joint[k])}
                             for k in KINDS}
        widths = {}
        for cohort in cohorts:
            narrow, wide = (relations[w][source][cohort] for w in ("1", "2"))
            widths[cohort] = {
                "by_kind": {k: {"partition": width_edge_partition(narrow[k], wide[k]),
                                "slot_profile": width_slot_profile(narrow[k], wide[k]),
                                "witness_profile": width_witness_profile(narrow[k], wide[k])}
                            for k in KINDS},
                "kind_membership": width_kind_membership(narrow, wide)}
        result[source] = {"nested_cohorts": nested, "cross_width": widths}
    return result


def cohort_topology_evidence(raw, commits, native, m5, h4, *, incidence, topology):
    """Independently reconcile exact graphs before reporting cohort comparisons."""
    from tools.mfx_p1080_dependency_topology import evidence_relations
    relations = evidence_relations(raw, commits, native, m5, h4, prior=incidence)
    return {"sources": cohort_profile(relations, topology),
            "prior_topology_reconciled": True,
            "cross_source_slot_identity_not_compared": True,
            "different_widths_are_not_independent_setups": True,
            "missing_slots_backfilled": False, "source_admission": False,
            "numeric_policy_approved": False, "publisher_first_known_verified": False,
            "native_d1_calendar_qualified": False, "original_setup_reclassified": False,
            "action": "NO_SIGNAL"}
