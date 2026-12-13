"""Private cross-width component coupling; only aggregate evidence is public."""
from collections import Counter
from tools.mfx_p1080_dependency_topology import dependency_components


def component_edges(narrow, wide):
    """Each physical union component retains both width-specific edge counts."""
    result = []
    for slots, witnesses in dependency_components(narrow | wide):
        a = {(s, w) for s, w in narrow if s in slots and w in witnesses}
        b = {(s, w) for s, w in wide if s in slots and w in witnesses}
        result.append((slots, witnesses, a, b))
    return tuple(result)


def union_edge_profile(narrow, wide):
    counts = Counter((len(a - b), len(b - a), len(a & b))
                     for _, _, a, b in component_edges(narrow, wide))
    return [{"narrow_only": a, "wide_only": b, "common": c, "components": n}
            for (a, b, c), n in sorted(counts.items())]


def union_node_profile(narrow, wide):
    from tools.mfx_p1080_dependency_topology import neighborhoods
    counts = Counter()
    for _, _, a, b in component_edges(narrow, wide):
        af, ar = neighborhoods(a)
        bf, br = neighborhoods(b)
        counts[(len(af.keys() - bf.keys()), len(bf.keys() - af.keys()),
                len(af.keys() & bf.keys()), len(ar.keys() - br.keys()),
                len(br.keys() - ar.keys()), len(ar.keys() & br.keys()))] += 1
    return [{"narrow_only_slots": a, "wide_only_slots": b, "common_slots": c,
             "narrow_only_witnesses": d, "wide_only_witnesses": e,
             "common_witnesses": f, "components": n}
            for (a, b, c, d, e, f), n in sorted(counts.items())]


def component_contacts(narrow, wide):
    """Private cross-width component contacts; indices are internal only."""
    a, b = dependency_components(narrow), dependency_components(wide)
    contacts = {}
    for i, (sa, wa) in enumerate(a):
        for j, (sb, wb) in enumerate(b):
            contacts[i, j] = (len(sa & sb), len(wa & wb))
    return a, b, contacts


def slot_contact_histogram(narrow, wide):
    _, _, contacts = component_contacts(narrow, wide)
    return {str(k): v for k, v in sorted(Counter(s for s, _ in contacts.values()).items())}


def witness_contact_histogram(narrow, wide):
    _, _, contacts = component_contacts(narrow, wide)
    return {str(k): v for k, v in sorted(Counter(w for _, w in contacts.values()).items())}


def contact_mechanisms(narrow, wide):
    a, b, contacts = component_contacts(narrow, wide)
    counts = Counter()
    for (i, j), (slots, witnesses) in contacts.items():
        sa, wa = a[i]
        sb, wb = b[j]
        shared = sum(s in sa & sb and w in wa & wb for s, w in narrow & wide)
        counts[(slots, witnesses, shared)] += 1
    return [{"shared_slots": s, "shared_witnesses": w, "shared_edges": e,
             "component_pairs": n} for (s, w, e), n in sorted(counts.items())]


def coupling_census(narrow, wide):
    a, b, contacts = component_contacts(narrow, wide)
    linked = {pair for pair, shared in contacts.items() if any(shared)}
    coupled = dependency_components(linked)
    isolated_a = len(a) - len({i for i, _ in linked})
    isolated_b = len(b) - len({j for _, j in linked})
    union_count = len(coupled) + isolated_a + isolated_b
    if union_count != len(dependency_components(narrow | wide)):
        raise ValueError("P1125_COMPONENT_DRIFT")
    return {"narrow_components": len(a), "wide_components": len(b),
            "contact_pairs": len(linked), "coupled_components": len(coupled),
            "isolated_narrow": isolated_a, "isolated_wide": isolated_b,
            "union_components": union_count}


def coalescence_profile(narrow, wide):
    a, b, contacts = component_contacts(narrow, wide)
    linked = {pair for pair, shared in contacts.items() if any(shared)}
    counts = Counter((len(na), len(wb)) for na, wb in dependency_components(linked))
    counts[(1, 0)] += len(a) - len({i for i, _ in linked})
    counts[(0, 1)] += len(b) - len({j for _, j in linked})
    return [{"narrow_components": x, "wide_components": y, "union_components": n}
            for (x, y), n in sorted(counts.items()) if n]


def union_cohort_retention(narrow, wide, narrow_joint, wide_joint):
    if not narrow_joint <= narrow or not wide_joint <= wide:
        raise ValueError("P1127_COHORT_DRIFT")
    counts = Counter()
    for slots, witnesses, a, b in component_edges(narrow, wide):
        retained_a = a & narrow_joint
        retained_b = b & wide_joint
        fragments = dependency_components(retained_a | retained_b)
        counts[(len(slots), len(witnesses), len(a), len(b),
                len(retained_a), len(retained_b), len(fragments))] += 1
    return [{"slots": a, "witnesses": b, "narrow_edges": c, "wide_edges": d,
             "joint_narrow_edges": e, "joint_wide_edges": f,
             "joint_fragments": g, "components": n}
            for (a, b, c, d, e, f, g), n in sorted(counts.items())]


def width_coupling_profile(narrow, wide):
    return {"edge_membership": union_edge_profile(narrow, wide),
            "node_membership": union_node_profile(narrow, wide),
            "slot_contacts": slot_contact_histogram(narrow, wide),
            "witness_contacts": witness_contact_histogram(narrow, wide),
            "contact_mechanisms": contact_mechanisms(narrow, wide),
            "coupling": coupling_census(narrow, wide),
            "coalescence": coalescence_profile(narrow, wide)}


def coupled_cohort_profile(relations, topology, comparison):
    from tools.mfx_p1080_dependency_topology import KINDS
    from tools.mfx_p1090_cohort_topology import cohort_profile
    if cohort_profile(relations, topology) != comparison.get("sources"):
        raise ValueError("P1128_COHORT_TOPOLOGY_DRIFT")
    result = {}
    for source in ("m5_only", "h4_only"):
        def graphs(cohort):
            return tuple(relations[w][source][cohort] for w in ("1", "2"))

        narrow, wide = graphs("full")
        narrow_joint, wide_joint = graphs("m5_joint")
        result[source] = {
            "by_kind": {k: {"full": width_coupling_profile(narrow[k], wide[k]),
                            "m5_joint": width_coupling_profile(narrow_joint[k], wide_joint[k]),
                            "cohort_retention": union_cohort_retention(
                                narrow[k], wide[k], narrow_joint[k], wide_joint[k])}
                        for k in KINDS},
            "physical_union": {"full": width_coupling_profile(
                set().union(*narrow.values()), set().union(*wide.values())),
                "m5_joint": width_coupling_profile(
                    set().union(*narrow_joint.values()), set().union(*wide_joint.values())),
                "cohort_retention": union_cohort_retention(
                    *(set().union(*g.values()) for g in
                      (narrow, wide, narrow_joint, wide_joint)))}}
    return result


def coupling_evidence(raw, commits, native, m5, h4, *, incidence, topology, comparison):
    from tools.mfx_p1080_dependency_topology import evidence_relations
    relations = evidence_relations(raw, commits, native, m5, h4, prior=incidence)
    return {"sources": coupled_cohort_profile(relations, topology, comparison),
            "prior_cohort_topology_reconciled": True,
            "cross_source_slot_identity_not_compared": True,
            "coupled_components_are_not_independent_setups": True,
            "missing_slots_backfilled": False, "source_admission": False,
            "numeric_policy_approved": False, "publisher_first_known_verified": False,
            "native_d1_calendar_qualified": False, "original_setup_reclassified": False,
            "action": "NO_SIGNAL"}

