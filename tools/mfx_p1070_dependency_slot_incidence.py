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


def incidence_census(first, second, m5, h4, width, pairs, *, step, prior):
    """Exact physical incidence over the accepted source-specific witness population."""
    from tools.mfx_p1000_pivot_witness_census import candidate_windows
    from tools.mfx_p1020_blocking_grid import blocker_events
    if step not in (HOUR, H4):
        raise ValueError("P1078_STEP")
    mc, hc = ({k: v[0] for k, v in x.items()} for x in (m5, h4))
    clocks = mc if step == HOUR else hc
    roles = {k: set() for k in ("local", "bridge", "added")}
    role_counts = {k: defaultdict(Counter) for k in roles}
    observations = defaultdict(set)
    links = {k: defaultdict(set) for k in
             ("fixed_absent", "fixed_late", "added_absent", "added_late")}
    witnesses, blocker_days, fixed_days = set(), set(), set()
    snapshots = []
    burden = Counter()
    exposures = blockers = 0
    for original, decision in pairs:
        if decision < original:
            raise ValueError("P1072_CLOCK_ORDER")
        events = blocker_events(first, second, mc, hc, width, original, step)
        windows = candidate_windows(first, width, cutoff=original)
        for witness, items in events.items():
            witnesses.add(witness)
            exposures += 1
            blockers += len(items)
            blocker_days.update(d for _, d, _ in items)
            window = windows[witness[0]][1]
            a, b, transitions, local, bridge = horizon_slot_maps(
                second, window, clocks, original, decision, step)
            fixed_days.update(d for d, _, _ in local + bridge)
            snapshots.append((local, bridge, original, decision))
            for role, deps in (("local", local), ("bridge", bridge)):
                states = Counter(transitions[role].values())
                burden[role + "_day_exposures"] += len(deps)
                burden[role + "_missing_slot_exposures"] += states["absent"]
                burden[role + "_late_slot_exposures"] += states["still_late"] + states["cleared"]
                burden[role + "_newly_visible_slot_exposures"] += states["cleared"]
                for stamp, state in a[role].items():
                    observations[stamp].add((original, state))
                    if state != "visible":
                        key = "fixed_absent" if state == "absent" else "fixed_late"
                        links[key][stamp].add(witness)
            for role, slots in b.items():
                roles[role].update(slots)
                for stamp, state in slots.items():
                    observations[stamp].add((decision, state))
                    label = state if role == "added" else transitions[role][stamp]
                    role_counts[role][label][stamp] += 1
                    if role == "added" and state != "visible":
                        key = "added_absent" if state == "absent" else "added_late"
                        links[key][stamp].add(witness)
    seals = seal_cohort_incidence(snapshots)
    if snapshots:
        burden["fixed_seal_cohort_exposures"] = seals["all"]["exposures"]
    denominators = {"setups": len(pairs), "witness_exposures": exposures,
                    "unique_witnesses": len(witnesses), "blocker_exposures": blockers,
                    "unique_blocker_days": len(blocker_days),
                    "unique_fixed_dependency_days": len(fixed_days),
                    "unique_fixed_seal_cohorts": seals["all"]["unique"]}
    if any(prior.get(k) != v for k, v in denominators.items()) or dict(burden) != prior.get("burden"):
        raise ValueError("P1078_BURDEN_DRIFT")
    overlap = role_overlap(roles)
    paths = slot_trajectories(observations)
    if overlap["unique"] != sum(paths.values()):
        raise ValueError("P1078_SLOT_DENOMINATOR")
    return {**denominators, "prior_burden_reconciled": True,
            "physical_role_overlap": overlap, "physical_custody_paths": paths,
            "role_transition_incidence": {role: {k: incidence_histogram(v)
                                                 for k, v in sorted(counts.items())}
                                          for role, counts in role_counts.items()},
            "deficit_witness_fanout": {k: witness_fanout(v) for k, v in links.items()},
            "fixed_archive_seal_incidence": seals}


def slot_incidence_evidence(raw, commits, native, m5, h4, *, prior):
    """Independent physical-slot denominator for exactly the accepted P1069 cohorts."""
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
    result = {}
    for width in (1, 2):
        out = {}
        for label, first, second, step in (("m5_only", m5, h4, H4), ("h4_only", h4, m5, HOUR)):
            cohorts = {}
            for name, clocks in (("full", pairs), ("m5_joint", joint)):
                old = prior["widths"][str(width)][label][name]
                cohorts[name] = incidence_census(first, second, mp, hp, width, clocks,
                                                 step=step, prior=old)
            out[label] = cohorts
        result[str(width)] = out
    return {"widths": result, "physical_slots_are_not_independent_setups": True,
            "archive_seal_is_not_publisher_first_known": True,
            "missing_slots_backfilled": False, "original_setup_reclassified": False,
            "source_admission": False, "numeric_policy_approved": False,
            "native_d1_calendar_qualified": False, "publisher_first_known_verified": False,
            "action": "NO_SIGNAL"}
