"""Read-only source-specific pivot obstruction evidence; no source promotion."""
from tools.mfx_p970_civil_day_evidence import day_index
from tools.mfx_p980_civil_day_deficit import day_state


def counterpart_day_states(window, rows, clocks, *, cutoff, step):
    """Classify every required counterpart day, checking full-row custody."""
    indexed = day_index(rows)
    result = []
    for witness in window:
        state = day_state(clocks, witness.day, cutoff, step)
        row = indexed.get(witness.day)
        if state in ("COMPLETE_VISIBLE", "FULL_GRID_NOT_YET_SEALED"):
            if row is None or (row.known <= cutoff) != (state == "COMPLETE_VISIBLE"):
                raise ValueError("P1010_GRID_DRIFT")
        elif row is not None:
            raise ValueError("P1010_GRID_DRIFT")
        result.append(state)
    return tuple(result)


def eventual_window(window, rows, width):
    """Only exact required days, no bridging or substituting neighboring bars."""
    from tools.mfx_p990_daily_pivot_deficit import candidate_reasons
    indexed = day_index(rows)
    if type(width) is not int or width not in (1, 2) or len(window) != 2*width+1:
        raise ValueError("P1011_WINDOW")
    if any(r.day not in indexed for r in window):
        return "INCOMPLETE", None
    counterpart = tuple(indexed[r.day] for r in window)
    reason = candidate_reasons(counterpart, width)[width]
    relation = ("EXACT" if tuple(r.prices for r in window) ==
                tuple(r.prices for r in counterpart) else "OHLC_DIFF")
    return relation, reason


def local_window_visibility(window, rows, width, *, cutoff):
    """Never replace suffix rules with local-window availability."""
    from tools.mfx_p1000_pivot_witness_census import candidate_windows
    indexed = day_index(rows)
    relation, reason = eventual_window(window, rows, width)
    if relation == "INCOMPLETE":
        return "INCOMPLETE", relation, reason
    counterpart = tuple(indexed[r.day] for r in window)
    if any(r.known > cutoff for r in counterpart):
        return "UNSEALED", relation, reason
    candidate = candidate_windows(rows, width, cutoff=cutoff).get(window[width].day)
    if candidate is None:
        return "SUFFIX_BLOCKED", relation, reason
    if candidate != (reason, counterpart):
        raise ValueError("P1012_LOCAL_DRIFT")
    return "SUFFIX_VISIBLE", relation, reason


def suffix_obstruction(window, rows, clocks, width, *, cutoff, step):
    """Report whether the missing suffix predecessor is after or within the window."""
    from tools.mfx_p980_civil_day_deficit import previous_day, source_boundary
    state, _, _ = local_window_visibility(window, rows, width, cutoff=cutoff)
    if state != "SUFFIX_BLOCKED":
        return "NOT_BLOCKED"
    length, reason = source_boundary(clocks, rows, cutoff, step)
    from datetime import timedelta
    boundary = previous_day(cutoff)-length*timedelta(days=1)
    if boundary <= window[-1].day:
        raise ValueError("P1013_BOUNDARY_DRIFT")
    return reason


def unmatched_profile(witness, rows, clocks, width, *, cutoff, step):
    """Retrospective diagnostics only; never admit an unmatched source."""
    reason, window = witness
    states = counterpart_day_states(window, rows, clocks, cutoff=cutoff, step=step)
    visibility, relation, other_reason = local_window_visibility(
        window, rows, width, cutoff=cutoff)
    blocker = suffix_obstruction(window, rows, clocks, width, cutoff=cutoff, step=step)
    if visibility == "SUFFIX_VISIBLE" and other_reason == reason:
        raise ValueError("P1014_MATCHED_WITNESS")
    return (reason, visibility, relation, other_reason or "NONE", blocker, states)


def unmatched_census(first, second, second_clocks, width, cutoffs, *, step):
    from collections import Counter
    from tools.mfx_p1000_pivot_witness_census import candidate_windows
    keys, profiles, exposure = set(), set(), Counter()
    for cutoff in cutoffs:
        a, b = (candidate_windows(rows, width, cutoff=cutoff)
                for rows in (first, second))
        for day, witness in a.items():
            if witness[0] not in ("HIGH", "LOW") or (
                    day in b and b[day][0] == witness[0]):
                continue
            key = (day, witness[0])
            profile = unmatched_profile(witness, second, second_clocks, width,
                                        cutoff=cutoff, step=step)
            label = "|".join(profile[:5]+profile[5])
            keys.add(key)
            profiles.add((key, label))
            exposure[label] += 1
    unique = Counter(label for _, label in profiles)
    return {"unique_witnesses": len(keys), "exposures": sum(exposure.values()),
            "unique_profile_counts": dict(sorted(unique.items())),
            "exposure_profiles": dict(sorted(exposure.items()))}


def unmatched_decision(first, second, width, original, decision):
    """Original source-only identity may later match, disappear or remain unmatched."""
    from tools.mfx_p1000_pivot_witness_census import candidate_windows
    if decision < original:
        raise ValueError("P1016_CLOCK_ORDER")
    a, b = (candidate_windows(rows, width, cutoff=original)
            for rows in (first, second))
    c, d = (candidate_windows(rows, width, cutoff=decision)
            for rows in (first, second))
    out = {}
    for day, witness in a.items():
        reason = witness[0]
        if reason not in ("HIGH", "LOW") or (day in b and b[day][0] == reason):
            continue
        first_present = day in c and c[day][0] == reason
        second_present = day in d and d[day][0] == reason
        if first_present and c[day] != witness:
            raise ValueError("P1016_WITNESS_DRIFT")
        state = ("BOTH" if first_present and second_present else
                 "FIRST_ONLY" if first_present else
                 "SECOND_ONLY" if second_present else "NEITHER")
        out[(day, reason)] = state
    return out


def unmatched_transition_census(first, second, width, pairs):
    from collections import Counter
    keys, states, exposures = set(), set(), Counter()
    setups = 0
    for original, decision in pairs:
        setups += 1
        for key, state in unmatched_decision(first, second, width, original,
                                             decision).items():
            label = key[1]+"|"+state
            keys.add(key)
            states.add((key, label))
            exposures[label] += 1
    unique = Counter(label for _, label in states)
    return {"setups": setups, "unique_witnesses": len(keys),
            "exposures": sum(exposures.values()),
            "unique_transitions": dict(sorted(unique.items())),
            "exposure_transitions": dict(sorted(exposures.items()))}


def obstruction_cohorts(commits, first, second, second_clocks, width, *, step):
    """Use the same actual M5 eligibility and decision clock as P1009."""
    from mfx_research.p232_delayed_middle_pairs import (
        MAX_FULL_HOURS, middle_pair_clock_census, decision_clock_coverage,
    )
    from tools.mfx_p940_full_d1_joint import M15
    census = middle_pair_clock_census(commits, max_hours=MAX_FULL_HOURS)
    decisions = decision_clock_coverage(commits, max_hours=MAX_FULL_HOURS)
    eligible = {i for i in census.private_eligible_indices if decisions[i].complete}
    pairs = tuple((end-3*M15, known) for known, end in commits)
    result = {}
    for label, clocks in (("full", pairs),
                          ("m5_joint", tuple(p for i, p in enumerate(pairs)
                                             if i in eligible))):
        original = unmatched_census(first, second, second_clocks, width,
                                    tuple(a for a, _ in clocks), step=step)
        transition = unmatched_transition_census(first, second, width, clocks)
        if (original["exposures"] != transition["exposures"] or
                original["unique_witnesses"] != transition["unique_witnesses"]):
            raise ValueError("P1018_DENOMINATOR")
        result[label] = {"original": original, "transition": transition}
    return result


def source_obstruction_evidence(raw, commits, native, m5, h4, *, prior):
    """Exact original-source denominators from P1009; emit aggregate profiles only."""
    from tools.mfx_p980_civil_day_deficit import HOUR, H4, m5_slot_clocks, h4_slot_clocks
    m5_clocks = m5_slot_clocks(raw, commits)
    h4_clocks = h4_slot_clocks(native)
    result = {}
    for width in (1, 2):
        key = str(width)
        old = prior["widths"][key]["cross_source"]
        cohorts = {}
        for label, first, second, clocks, step in (
                ("m5_only", m5, h4, h4_clocks, H4),
                ("h4_only", h4, m5, m5_clocks, HOUR)):
            value = obstruction_cohorts(commits, first, second, clocks, width,
                                        step=step)
            if value["full"]["original"]["exposures"] != old["exposures"].get(label, 0):
                raise ValueError("P1019_SOURCE_DRIFT")
            if value["full"]["original"]["unique_witnesses"] > old[
                    "m5_unique" if label == "m5_only" else "h4_unique"]:
                raise ValueError("P1019_UNIQUE_DRIFT")
            for cohort_name, cohort in value.items():
                if cohort["transition"]["setups"] != prior["widths"][key][
                        "transitions"][cohort_name]["setups"]:
                    raise ValueError("P1019_COHORT_DRIFT")
            cohorts[label] = value
        result[key] = cohorts
    return {"widths": result, "counterfactual_source_selected": False,
            "original_setup_reclassified": False, "source_admission": False,
            "numeric_policy_approved": False, "native_d1_calendar_qualified": False,
            "publisher_first_known_verified": False, "action": "NO_SIGNAL"}
