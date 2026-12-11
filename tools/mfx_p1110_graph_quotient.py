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


def quotient_slot_profile(slots,witnesses,blocks):
    counts=Counter()
    for i,group in enumerate(slots):
        neighbors=[j for a,j in blocks if a==i]
        counts[(len(group),len(neighbors),sum(len(witnesses[j]) for j in neighbors))]+=1
    return [{"slot_class_size":a,"witness_classes":b,"physical_witnesses":c,"classes":n}
            for (a,b,c),n in sorted(counts.items())]


def quotient_witness_profile(slots,witnesses,blocks):
    counts=Counter()
    for j,group in enumerate(witnesses):
        neighbors=[i for i,b in blocks if b==j]
        counts[(len(group),len(neighbors),sum(len(slots[i]) for i in neighbors))]+=1
    return [{"witness_class_size":a,"slot_classes":b,"physical_slots":c,"classes":n}
            for (a,b,c),n in sorted(counts.items())]


def quotient_component_profile(slots,witnesses,blocks):
    counts=Counter()
    for sc,wc in dependency_components(set(blocks)):
        expanded_slots=sum(len(slots[i]) for i in sc)
        expanded_witnesses=sum(len(witnesses[j]) for j in wc)
        weights=[n for (i,j),n in blocks.items() if i in sc and j in wc]
        counts[(len(sc),len(wc),len(weights),expanded_slots,expanded_witnesses,sum(weights))]+=1
    return [{"slot_classes":a,"witness_classes":b,"blocks":c,"physical_slots":d,
             "physical_witnesses":e,"physical_edges":f,"components":n}
            for (a,b,c,d,e,f),n in sorted(counts.items())]


def quotient_redundancy(slots,witnesses,blocks):
    components=len(dependency_components(set(blocks)))
    physical=sum(blocks.values())
    vertices=sum(map(len,slots))+sum(map(len,witnesses))
    quotient_rank=len(blocks)-len(slots)-len(witnesses)+components
    expanded_rank=physical-vertices+components
    if not 0<=quotient_rank<=expanded_rank:
        raise ValueError("P1115_CYCLE_RANK")
    return {"physical_edges":physical,"quotient_blocks":len(blocks),
            "physical_cycle_rank":expanded_rank,"quotient_cycle_rank":quotient_rank,
            "cycle_rank_difference":expanded_rank-quotient_rank}


def typed_neighborhoods(relations):
    if set(relations)!=set(KINDS):
        raise ValueError("P1116_KIND_GRID")
    forward,reverse=defaultdict(set),defaultdict(set)
    for kind,edges in relations.items():
        for slot,witness in edges:
            forward[slot].add((kind,witness))
            reverse[witness].add((kind,slot))
    return dict(forward),dict(reverse)


def typed_class_profile(relations):
    forward,reverse=typed_neighborhoods(relations)
    return {label:{str(k):v for k,v in sorted(Counter(map(len,twin_classes(side))).items())}
            for label,side in (("slot_class_sizes",forward),("witness_class_sizes",reverse))}


def typed_block_profile(relations):
    forward,reverse=typed_neighborhoods(relations)
    slots,witnesses=twin_classes(forward),twin_classes(reverse)
    si,wi=class_index(slots),class_index(witnesses)
    edges=defaultdict(set)
    for kind,items in relations.items():
        for s,w in items:
            edges[(si[s],wi[w],s,w)].add(kind)
    cells=defaultdict(Counter)
    for (i,j,s,w),kinds in edges.items():
        cells[(i,j)]["+".join(k for k in KINDS if k in kinds)]+=1
    counts=Counter()
    for (i,j),membership in cells.items():
        if len(membership)!=1 or sum(membership.values())!=len(slots[i])*len(witnesses[j]):
            raise ValueError("P1117_TYPED_BLOCK_DRIFT")
        kind,n=next(iter(membership.items()))
        counts[(len(slots[i]),len(witnesses[j]),kind,n)]+=1
    return [{"slot_class_size":a,"witness_class_size":b,"kinds":c,
             "physical_edges_per_block":d,"blocks":n}
            for (a,b,c,d),n in sorted(counts.items())]


def compression_profile(relations,prior):
    from tools.mfx_p1080_dependency_topology import topology_profile,component_profile
    if topology_profile(relations)!=prior:
        raise ValueError("P1118_TOPOLOGY_DRIFT")
    def profile(edges):
        q=private_quotient(edges)
        components=quotient_component_profile(*q)
        expanded=Counter()
        for row in components:
            expanded[(row["physical_slots"],row["physical_witnesses"],row["physical_edges"])]+=row["components"]
        original=[{"slots":a,"witnesses":b,"edges":c,"components":n}
                  for (a,b,c),n in sorted(expanded.items())]
        if original!=component_profile(edges):
            raise ValueError("P1118_COMPONENT_DRIFT")
        return {"slots":quotient_slot_profile(*q),"witnesses":quotient_witness_profile(*q),
                "components":components,"redundancy":quotient_redundancy(*q)}
    return {"by_kind":{k:profile(relations[k]) for k in KINDS},
            "physical_union":profile(set().union(*relations.values())),
            "typed_classes":typed_class_profile(relations),"typed_blocks":typed_block_profile(relations)}


def quotient_evidence(raw,commits,native,m5,h4,*,incidence,topology):
    from tools.mfx_p1080_dependency_topology import evidence_relations
    relations=evidence_relations(raw,commits,native,m5,h4,prior=incidence)
    return {"widths":{w:{s:{c:compression_profile(r,topology["widths"][w][s][c])
                            for c,r in cs.items()} for s,cs in ss.items()}
                      for w,ss in relations.items()},
            "prior_topology_reconciled":True,"quotient_blocks_are_not_independent_setups":True,
            "missing_slots_backfilled":False,"source_admission":False,
            "numeric_policy_approved":False,"publisher_first_known_verified":False,
            "native_d1_calendar_qualified":False,"original_setup_reclassified":False,
            "action":"NO_SIGNAL"}
