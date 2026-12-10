"""Private physical-slot incidence and multiplicity evidence; no source authority."""
from collections import Counter, defaultdict
from tools.mfx_p980_civil_day_deficit import DAY, HOUR, H4
from tools.mfx_p1060_dependency_seal_burden import dependency_slot_burden


def slot_partition(deps, clocks, cutoff, step):
    """Exact private slot identities, reconciled to the accepted day-level custody."""
    expected = dependency_slot_burden(deps, clocks, cutoff, step)
    slots = {}
    for day, _, _ in deps:
        for i in range(DAY // step):
            stamp = day + i * step
            if stamp in slots:
                raise ValueError("P1070_DUPLICATE_SLOT")
            slots[stamp] = ("absent" if stamp not in clocks else
                            "visible" if clocks[stamp] <= cutoff else "later_sealed")
    counts = Counter(slots.values())
    if len(slots) != expected["expected"] or any(
            counts[k] != expected[k] for k in ("absent", "visible", "later_sealed")):
        raise ValueError("P1070_PARTITION_DRIFT")
    return slots


def fixed_slot_transition(before, after):
    """A fixed physical slot may clear late custody, never change archive existence."""
    if before.keys() != after.keys():
        raise ValueError("P1071_SLOT_IDENTITY_DRIFT")
    allowed = {("visible", "visible"): "visible",
               ("later_sealed", "later_sealed"): "still_late",
               ("later_sealed", "visible"): "cleared",
               ("absent", "absent"): "absent"}
    result = {}
    for stamp, state in before.items():
        pair = state, after[stamp]
        if pair not in allowed:
            raise ValueError("P1071_SLOT_TRANSITION_DRIFT")
        result[stamp] = allowed[pair]
    return result


def horizon_slot_maps(rows, window, clocks, original, decision, step):
    """Private before/after maps: added slots cannot masquerade as cleared fixed slots."""
    from tools.mfx_p1050_suffix_dependencies import fixed_horizon_dependencies
    if decision < original:
        raise ValueError("P1072_CLOCK_ORDER")
    local, bridge = fixed_horizon_dependencies(window, rows, clocks, original, step)
    later_local, later_bridge = fixed_horizon_dependencies(window, rows, clocks, decision, step)
    fixed, added = later_bridge[:len(bridge)], later_bridge[len(bridge):]
    a = {"local": slot_partition(local, clocks, original, step),
         "bridge": slot_partition(bridge, clocks, original, step)}
    b = {"local": slot_partition(later_local, clocks, decision, step),
         "bridge": slot_partition(fixed, clocks, decision, step),
         "added": slot_partition(added, clocks, decision, step)}
    transitions = {role: fixed_slot_transition(a[role], b[role]) for role in a}
    if sum(len(v) for v in b.values()) != len(set().union(*(set(v) for v in b.values()))):
        raise ValueError("P1072_ROLE_OVERLAP")
    return a, b, transitions, local, bridge


def incidence_histogram(counts):
    """Redacted distribution of exact positive identity multiplicities."""
    if any(type(n) is not int or n <= 0 for n in counts.values()):
        raise ValueError("P1073_INCIDENCE_COUNT")
    hist = Counter(counts.values())
    return {"unique": len(counts), "exposures": sum(counts.values()),
            "multiplicity": {str(n): hist[n] for n in sorted(hist)}}


def role_overlap(roles):
    """A slot may change dependency role across setups, but counts once in the union."""
    order = ("local", "bridge", "added")
    if set(roles) != set(order):
        raise ValueError("P1074_ROLE_GRID")
    universe = set().union(*(set(roles[role]) for role in order))
    counts = Counter("+".join(role for role in order if stamp in roles[role])
                     for stamp in universe)
    if sum(counts.values()) != len(universe):
        raise ValueError("P1074_ROLE_DRIFT")
    return {"unique": len(universe), "membership": dict(sorted(counts.items()))}


def slot_trajectories(observations):
    """Collapse repeated cutoff observations without losing late-to-visible chronology."""
    from itertools import groupby
    allowed = {("absent",), ("visible",), ("later_sealed",), ("later_sealed", "visible")}
    paths = Counter()
    for samples in observations.values():
        by_cutoff = {}
        for cutoff, state in samples:
            if cutoff in by_cutoff and by_cutoff[cutoff] != state:
                raise ValueError("P1075_CLOCK_STATE_DRIFT")
            by_cutoff[cutoff] = state
        path = tuple(state for state, _ in groupby(by_cutoff[t] for t in sorted(by_cutoff)))
        if path not in allowed:
            raise ValueError("P1075_TRAJECTORY_DRIFT")
        paths[">".join(path)] += 1
    return dict(sorted(paths.items()))


def witness_fanout(links):
    """Per-slot distinct witness count, independent of repeated setup occurrences."""
    witness_sets = {stamp: set(witnesses) for stamp, witnesses in links.items()}
    if any(not witnesses for witnesses in witness_sets.values()):
        raise ValueError("P1076_EMPTY_WITNESS_SET")
    result = incidence_histogram({stamp: len(w) for stamp, w in witness_sets.items()})
    result["unique_witnesses"] = len(set().union(*witness_sets.values()))
    return result


def seal_cohort_incidence(snapshots):
    """Unique private seal identity multiplicity and independently counted role-day exposures."""
    from tools.mfx_p1060_dependency_seal_burden import seal_cohorts
    all_seals = Counter()
    states = defaultdict(Counter)
    days = Counter()
    for local, bridge, original, decision in snapshots:
        if decision < original:
            raise ValueError("P1077_CLOCK_ORDER")
        for seal, counts in seal_cohorts(local, bridge).items():
            all_seals[seal] += 1
            status = ("already_visible" if seal <= original else
                      "cleared" if seal <= decision else "still_late")
            states[status][seal] += 1
            for role in ("local", "bridge"):
                days[role] += counts[role]
    return {"all": incidence_histogram(all_seals),
            "by_clearance": {k: incidence_histogram(v) for k, v in sorted(states.items())},
            "sealed_role_day_exposures": dict(sorted(days.items()))}
