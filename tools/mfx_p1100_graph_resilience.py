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


def slot_deletion_profile(edges):
    """Hypothetical graph deletion only; account for witnesses losing all edges."""
    forward, reverse = neighborhoods(edges)
    counts = Counter()
    for slot, witnesses in forward.items():
        remaining = {e for e in edges if e[0] != slot}
        lost = sum(len(reverse[w]) == 1 for w in witnesses)
        counts[(len(witnesses), lost, len(dependency_components(remaining)))] += 1
    return [{"removed_edges": a, "isolated_witnesses": b, "remaining_components": c, "slots": n}
            for (a,b,c),n in sorted(counts.items())]


def witness_deletion_profile(edges):
    """Hypothetical witness exclusion, not source or setup reclassification."""
    forward, reverse = neighborhoods(edges)
    counts = Counter()
    for witness, slots in reverse.items():
        remaining = {e for e in edges if e[1] != witness}
        lost = sum(len(forward[s]) == 1 for s in slots)
        counts[(len(slots), lost, len(dependency_components(remaining)))] += 1
    return [{"removed_edges": a, "isolated_slots": b, "remaining_components": c, "witnesses": n}
            for (a,b,c),n in sorted(counts.items())]


def edge_bridge_profile(edges):
    """Include isolated endpoint vertices in connectivity after an edge removal."""
    forward, reverse = neighborhoods(edges)
    initial = len(dependency_components(edges))
    bridges = 0
    for slot,witness in edges:
        remaining = edges - {(slot,witness)}
        components = len(dependency_components(remaining))
        components += int(len(forward[slot]) == 1) + int(len(reverse[witness]) == 1)
        bridges += components > initial
    return {"edges":len(edges), "bridges":bridges, "nonbridges":len(edges)-bridges}


def cycle_rank_profile(edges):
    """Cycle rank describes structural redundancy, not independent setups."""
    forward, reverse = neighborhoods(edges)
    components = dependency_components(edges)
    rank = len(edges)-len(forward)-len(reverse)+len(components)
    if rank < 0:
        raise ValueError("P1105_NEGATIVE_CYCLE_RANK")
    return {"edges":len(edges),"vertices":len(forward)+len(reverse),
            "components":len(components),"cycle_rank":rank}


def component_saturation(edges):
    """Possible within-component pairs are a topology denominator only."""
    forward,_=neighborhoods(edges)
    counts=Counter()
    for slots,witnesses in dependency_components(edges):
        observed=sum(len(forward[s]) for s in slots)
        possible=len(slots)*len(witnesses)
        counts[(len(slots),len(witnesses),observed,possible-observed)]+=1
    return [{"slots":a,"witnesses":b,"observed_edges":c,"unobserved_pairs":d,"components":n}
            for (a,b,c,d),n in sorted(counts.items())]


def node_kind_membership(relations):
    """Classify slot and witness identity separately across deficit kinds."""
    if set(relations)!=set(KINDS):
        raise ValueError("P1107_KIND_GRID")
    result={}
    for index,label in ((0,"slots"),(1,"witnesses")):
        nodes={kind:{e[index] for e in edges} for kind,edges in relations.items()}
        union=set().union(*nodes.values())
        counts=Counter("+".join(k for k in KINDS if node in nodes[k]) for node in union)
        result[label]=dict(sorted(counts.items()))
    return result


def resilience_profile(relations, prior):
    from tools.mfx_p1080_dependency_topology import topology_profile
    if topology_profile(relations)!=prior:
        raise ValueError("P1108_TOPOLOGY_DRIFT")
    def profile(edges):
        return {"slot_containment":slot_containment(edges),
                "witness_containment":witness_containment(edges),
                "slot_deletion":slot_deletion_profile(edges),
                "witness_deletion":witness_deletion_profile(edges),
                "edge_bridges":edge_bridge_profile(edges),
                "cycle_rank":cycle_rank_profile(edges),
                "component_saturation":component_saturation(edges)}
    return {"by_kind":{k:profile(relations[k]) for k in KINDS},
            "physical_union":profile(set().union(*relations.values())),
            "node_kind_membership":node_kind_membership(relations)}


def resilience_evidence(raw,commits,native,m5,h4,*,incidence,topology):
    from tools.mfx_p1080_dependency_topology import evidence_relations
    relations=evidence_relations(raw,commits,native,m5,h4,prior=incidence)
    return {"widths":{w:{s:{c:resilience_profile(r,topology["widths"][w][s][c])
                            for c,r in cs.items()} for s,cs in ss.items()}
                      for w,ss in relations.items()},
            "prior_topology_reconciled":True,
            "deletion_is_descriptive_only":True,
            "graph_cycles_are_not_independent_setups":True,
            "missing_slots_backfilled":False,"source_admission":False,
            "numeric_policy_approved":False,"publisher_first_known_verified":False,
            "native_d1_calendar_qualified":False,"original_setup_reclassified":False,
            "action":"NO_SIGNAL"}
