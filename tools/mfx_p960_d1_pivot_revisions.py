"""Original-clock D1 ordinal geometry and revision attribution; no source authority."""
from collections import Counter

from mfx_research.p278_d1_vintage_research import _prices, _capacity
from mfx_research.shared_pivot_selection import strict_pivot_indices
from tools.mfx_p940_full_d1_joint import M15, vintage_pairs, d1_state


def pivot_keys(snap, width=1):
    if snap is None:
        return frozenset()
    return frozenset((snap.rows[i].native_open_label, kind)
                     for i, kind in strict_pivot_indices(_prices(snap), width, width))


def setup_side_deficit(commits, history):
    """Disjoint original-state and strict-side shortage exposure, not trend."""
    counts = Counter()
    for (_, end), (snap, _) in zip(commits, vintage_pairs(commits, history)):
        state = d1_state(snap, cutoff=end - 3 * M15)
        if snap is None:
            kind = "NO_INPUT"
        else:
            pivots = Counter(kind for _, kind in pivot_keys(snap))
            high_short, low_short = pivots["HIGH"] < 2, pivots["LOW"] < 2
            kind = ("BOTH_SHORT" if high_short and low_short else
                    "HIGH_SHORT" if high_short else "LOW_SHORT" if low_short else "CAPACITY")
            if (kind == "CAPACITY") != _capacity(_prices(snap), 1):
                raise ValueError("P960_CAPACITY_ORACLE_DRIFT")
        counts[state + "|" + kind] += 1
    if sum(counts.values()) != len(commits):
        raise ValueError("P960_DENOMINATOR")
    return {"setups": len(commits), "states": dict(sorted(counts.items())),
            "d1_trend_qualified": False}


def row_capacity_bound(commits, history):
    """Four distinct interior pivots require at least six rows for 1L1R."""
    counts = Counter()
    lengths = Counter()
    for snap, _ in vintage_pairs(commits, history):
        if snap is None:
            counts["missing"] += 1
            continue
        n = len(snap.rows)
        lengths[str(n)] += 1
        capacity = _capacity(_prices(snap), 1)
        if n < 6 and capacity:
            raise ValueError("P961_IMPOSSIBLE_CAPACITY")
        counts["below_minimum" if n < 6 else "capacity" if capacity else
               "enough_rows_but_scarce"] += 1
    if sum(counts.values()) != len(commits):
        raise ValueError("P961_DENOMINATOR")
    return {"setups": len(commits), "counts": dict(sorted(counts.items())),
            "visible_row_lengths": dict(sorted(lengths.items(), key=lambda x: int(x[0]))),
            "minimum_rows_is_necessary_not_sufficient": True}


def input_repetition(commits, history):
    """Separate exact observed content from geometry; no independent samples inferred."""
    contents = Counter()
    geometry = Counter()
    visible = 0
    for snap, _ in vintage_pairs(commits, history):
        if snap is None:
            continue
        visible += 1
        contents[tuple(r.sha256() for r in snap.rows)] += 1
        geometry[tuple((r.native_open_label, hi, low)
                       for r, (hi, low) in zip(snap.rows, _prices(snap)))] += 1
    if len(geometry) > len(contents) or sum(contents.values()) != visible:
        raise ValueError("P962_INPUT_PARTITION")
    return {"setups": len(commits), "visible_setups": visible,
            "distinct_row_inputs": len(contents), "distinct_pivot_geometries": len(geometry),
            "repeated_geometry_exposures": visible - len(geometry),
            "max_setups_per_geometry": max(geometry.values(), default=0),
            "independent_samples_inferred": False}


def pivot_witnesses(snap):
    """Private identity for each selected ordinal pivot and its three row witnesses."""
    if snap is None:
        return {}
    return {(snap.rows[i].native_open_label, kind):
            tuple(r.sha256() for r in snap.rows[i-1:i+2])
            for i, kind in strict_pivot_indices(_prices(snap), 1, 1)}


def terminal_witness_dependency(commits, history):
    counts = Counter()
    for snap, _ in vintage_pairs(commits, history):
        if snap is None:
            continue
        counts["visible_setups"] += 1
        witnesses = pivot_witnesses(snap)
        terminal = snap.rows[-1].sha256()
        counts["pivot_exposures"] += len(witnesses)
        dependent = sum(terminal in neighborhood for neighborhood in witnesses.values())
        counts["terminal_dependent_pivots"] += dependent
        counts["older_only_pivots"] += len(witnesses) - dependent
    keys = ("visible_setups", "pivot_exposures", "terminal_dependent_pivots", "older_only_pivots")
    return {"setups": len(commits), **{k: counts[k] for k in keys},
            "terminal_stability_assumed": False}


def pivot_transition_exposure(commits, history):
    counts = Counter()
    for before, after in vintage_pairs(commits, history):
        if before is None or after is None:
            counts["unpaired"] += 1
            continue
        counts["paired"] += 1
        a, b = pivot_witnesses(before), pivot_witnesses(after)
        common = a.keys() & b.keys()
        counts["retained"] += len(common)
        counts["changed_retained_witness"] += sum(a[k] != b[k] for k in common)
        counts["gained"] += len(b.keys() - a.keys())
        counts["lost"] += len(a.keys() - b.keys())
        counts["setups_with_pivot_change"] += int(a.keys() != b.keys())
    if counts["paired"] + counts["unpaired"] != len(commits):
        raise ValueError("P964_DENOMINATOR")
    keys = ("paired", "unpaired", "retained", "changed_retained_witness",
            "gained", "lost", "setups_with_pivot_change")
    return {"setups": len(commits), **{k: counts[k] for k in keys},
            "original_setup_reclassified": False}


def revision_geometry_exposure(commits, history):
    from decimal import Decimal
    counts = Counter()
    for before, after in vintage_pairs(commits, history):
        if before is None or after is None:
            continue
        counts["paired"] += 1
        a = {r.native_open_label: r for r in before.rows}
        b = {r.native_open_label: r for r in after.rows}
        for label in a.keys() & b.keys():
            first, second = a[label], b[label]
            counts["overlaps"] += 1
            if first.sha256() == second.sha256():
                continue
            counts["changed"] += 1
            geometry = (Decimal(first.high), Decimal(first.low)) != (
                Decimal(second.high), Decimal(second.low))
            counts["geometry_changed" if geometry else "nongeometry_changed"] += 1
            if geometry:
                counts["terminal_geometry_changed" if label == before.rows[-1].native_open_label
                       else "older_geometry_changed"] += 1
    if (counts["geometry_changed"] + counts["nongeometry_changed"] != counts["changed"]
            or counts["terminal_geometry_changed"] + counts["older_geometry_changed"]
            != counts["geometry_changed"]):
        raise ValueError("P965_GEOMETRY_PARTITION")
    keys = ("paired", "overlaps", "changed", "geometry_changed", "nongeometry_changed",
            "terminal_geometry_changed", "older_geometry_changed")
    return {"setups": len(commits), **{k: counts[k] for k in keys}}


def terminal_geometry_sensitivity(commits, history):
    """Replace only terminal geometry hypothetically, never a source or policy selection."""
    counts = Counter()
    for before, after in vintage_pairs(commits, history):
        if before is None or after is None:
            counts["unpaired"] += 1
            continue
        labels = tuple(r.native_open_label for r in before.rows)
        if labels != tuple(r.native_open_label for r in after.rows):
            counts["membership_changed"] += 1
            continue
        old, new = _prices(before), _prices(after)
        if old[-1] == new[-1]:
            counts["terminal_unchanged"] += 1
            continue
        counts["terminal_geometry_changed"] += 1
        actual = set(strict_pivot_indices(new, 1, 1))
        hypothetical = set(strict_pivot_indices(new[:-1] + old[-1:], 1, 1))
        counts["hypothetical_gained"] += len(hypothetical - actual)
        counts["hypothetical_lost"] += len(actual - hypothetical)
        counts["pivot_identity_sensitive"] += int(actual != hypothetical)
        counts["capacity_sensitive"] += int(_capacity(new, 1) !=
                                             _capacity(new[:-1] + old[-1:], 1))
    keys = ("unpaired", "membership_changed", "terminal_unchanged", "terminal_geometry_changed")
    if sum(counts[k] for k in keys) != len(commits):
        raise ValueError("P966_DENOMINATOR")
    return {"setups": len(commits), **{k: counts[k] for k in keys + (
            "hypothetical_gained", "hypothetical_lost", "pivot_identity_sensitive",
            "capacity_sensitive")}, "counterfactual_source_selected": False}


def setup_archive_clock_exposure(commits, history):
    """Observed upload lag and elapsed setup time are distinct, not publisher clocks."""
    from datetime import timedelta
    created = {snap.identity: (clock, snap) for clock, snap in history}
    counts = Counter()
    for (_, end), (selected, _) in zip(commits, vintage_pairs(commits, history)):
        if selected is None:
            counts["missing"] += 1
            continue
        clock, snap = created[selected.identity]
        cutoff = end - 3 * M15
        if snap != selected or not selected.observed <= clock <= cutoff:
            raise ValueError("P967_CAUSAL_ARCHIVE_CLOCK")
        lag = (clock - selected.observed) // timedelta(seconds=1)
        age = (cutoff - clock) // timedelta(seconds=1)
        counts["visible"] += 1
        counts["archive_lag_seconds_sum"] += lag
        counts["setup_since_archive_seconds_sum"] += age
        counts["max_archive_lag_seconds"] = max(counts["max_archive_lag_seconds"], lag)
        counts["max_setup_since_archive_seconds"] = max(counts["max_setup_since_archive_seconds"], age)
    if counts["visible"] + counts["missing"] != len(commits):
        raise ValueError("P967_DENOMINATOR")
    keys = ("visible", "missing", "archive_lag_seconds_sum", "setup_since_archive_seconds_sum",
            "max_archive_lag_seconds", "max_setup_since_archive_seconds")
    return {"setups": len(commits), **{k: counts[k] for k in keys},
            "publisher_first_known_verified": False}


def decision_capacity_cohorts(commits, history):
    from mfx_research.p232_delayed_middle_pairs import (
        MAX_FULL_HOURS, middle_pair_clock_census, decision_clock_coverage,
    )
    pairs = vintage_pairs(commits, history)
    census = middle_pair_clock_census(commits, max_hours=MAX_FULL_HOURS)
    decisions = decision_clock_coverage(commits, max_hours=MAX_FULL_HOURS)
    m5 = {i for i in census.private_eligible_indices if decisions[i].complete}

    def summarize(indices):
        counts = Counter()
        for i in indices:
            before, after = pairs[i]
            a = before is not None and _capacity(_prices(before), 1)
            b = after is not None and _capacity(_prices(after), 1)
            counts["retained_capacity" if a and b else "original_only" if a else
                   "decision_only" if b else "neither"] += 1
            counts["missing_original"] += int(before is None)
            counts["missing_decision"] += int(after is None)
        keys = ("retained_capacity", "original_only", "decision_only", "neither")
        if sum(counts[k] for k in keys) != len(indices):
            raise ValueError("P968_DENOMINATOR")
        return {"setups": len(indices), **{k: counts[k] for k in keys + (
                "missing_original", "missing_decision")}}
    return {"setups": len(commits), "full": summarize(range(len(commits))),
            "m5_joint": summarize(m5), "original_setup_reclassified": False,
            "d1_trend_qualified": False}
