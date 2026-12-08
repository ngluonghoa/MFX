"""Private causal civil-day witness census; no source promotion or trade signal."""
from collections import Counter

from tools.mfx_p970_civil_day_evidence import visible_day_suffix
from tools.mfx_p990_daily_pivot_deficit import candidate_reasons


def candidate_windows(rows, width, *, cutoff):
    """Map each causal interior day to its immutable full window and reason."""
    suffix = visible_day_suffix(rows, cutoff=cutoff)
    return {suffix[i].day: (reason, suffix[i-width:i+width+1])
            for i, reason in candidate_reasons(suffix, width).items()}


def unique_candidates(rows, width, cutoffs):
    """Private unique-day inventory with exposure multiplicity, never future fill."""
    seen = {}
    counts = Counter()
    for cutoff in cutoffs:
        for day, witness in candidate_windows(rows, width, cutoff=cutoff).items():
            if day in seen and seen[day] != witness:
                raise ValueError("P1001_WITNESS_DRIFT")
            seen[day] = witness
            counts[day] += 1
    return seen, counts


def candidate_multiplicity(rows, width, cutoffs):
    seen, counts = unique_candidates(rows, width, cutoffs)
    unique, exposures = Counter(), Counter()
    for day, (reason, _) in seen.items():
        unique[reason] += 1
        exposures[reason] += counts[day]
    return {"unique_days": len(seen), "exposures": sum(counts.values()),
            "unique_reasons": dict(sorted(unique.items())),
            "exposure_reasons": dict(sorted(exposures.items())),
            "max_repetitions": max(counts.values(), default=0)}

def low_witness_profile(window, width):
    """Exact strict low inequalities by flank; a dual extreme remains rejected."""
    if type(width) is not int or width not in (1, 2) or len(window) != 2*width+1:
        raise ValueError("P1002_WINDOW")
    center = window[width].prices
    left, right = window[:width], window[width+1:]
    def flank(rows):
        if any(row.prices[2] < center[2] for row in rows):
            return "LOWER"
        if any(row.prices[2] == center[2] for row in rows):
            return "TIE"
        return "STRICT"
    a, b = flank(left), flank(right)
    high = all(center[1] > row.prices[1] for row in left+right)
    return a, b, "DUAL" if a == b == "STRICT" and high else "NOT_DUAL"

def low_blocker_census(rows, width, cutoffs):
    seen, counts = unique_candidates(rows, width, cutoffs)
    unique, exposures = Counter(), Counter()
    for day, (reason, window) in seen.items():
        left, right, dual = low_witness_profile(window, width)
        strict = left == right == "STRICT"
        if (reason == "LOW") != (strict and dual == "NOT_DUAL") or (
                (reason == "DUAL_EXTREME") != (dual == "DUAL")):
            raise ValueError("P1003_LOW_REASON_DRIFT")
        key = "|".join((left, right, dual))
        unique[key] += 1
        exposures[key] += counts[day]
    return {"unique_days": len(seen), "exposures": sum(counts.values()),
            "unique_profiles": dict(sorted(unique.items())),
            "exposure_profiles": dict(sorted(exposures.items()))}

def witness_relation(first, second):
    """Same pivot key does not establish matching witness OHLC."""
    if (first[0] != second[0] or
            tuple(r.day for r in first[1]) != tuple(r.day for r in second[1])):
        raise ValueError("P1004_WITNESS_KEY")
    same = tuple(r.prices for r in first[1]) == tuple(r.prices for r in second[1])
    a, b = max(r.known for r in first[1]), max(r.known for r in second[1])
    return ("EXACT" if same else "OHLC_DIFF",
            "M5_EARLIER" if a < b else "H4_EARLIER" if b < a else "SAME_SEAL")

def source_witness_census(m5, h4, width, cutoffs):
    """Count co-visible identities, not merely keys seen at different clocks."""
    observed = [set(), set()]
    matched = {}
    counts = Counter()
    exposures = Counter()
    for cutoff in cutoffs:
        a, b = ({(day, w[0]): w for day, w in
                 candidate_windows(rows, width, cutoff=cutoff).items()
                 if w[0] in ("HIGH", "LOW")} for rows in (m5, h4))
        observed[0].update(a)
        observed[1].update(b)
        exposures.update({"m5_only": len(a.keys()-b.keys()),
                          "h4_only": len(b.keys()-a.keys()),
                          "common": len(a.keys() & b.keys())})
        for key in a.keys() & b.keys():
            relation = witness_relation(a[key], b[key])
            if key in matched and matched[key] != relation:
                raise ValueError("P1005_RELATION_DRIFT")
            matched[key] = relation
            counts["|".join(relation)] += 1
    unique = Counter("|".join(v) for v in matched.values())
    return {"m5_unique": len(observed[0]), "h4_unique": len(observed[1]),
            "ever_shared_unique": len(observed[0] & observed[1]),
            "co_visible_unique": len(matched),
            "unique_relations": dict(sorted(unique.items())),
            "exposure_relations": dict(sorted(counts.items())),
            "exposures": dict(sorted(exposures.items()))}

def unique_witness_delays(rows, width, cutoffs):
    """Only sealed causal pivot windows; count each independent delay once."""
    from datetime import timedelta
    seen, counts = unique_candidates(rows, width, cutoffs)
    unit = timedelta(microseconds=1)
    unique, weighted = [], []
    for day, (reason, window) in seen.items():
        if reason not in ("HIGH", "LOW"):
            continue
        lag = (max(r.known for r in window)-day-timedelta(days=width+1))//unit
        if lag < 0:
            raise ValueError("P1006_PREMATURE_WITNESS")
        unique.append(lag)
        weighted.append(lag*counts[day])
    return {"unique_pivots": len(unique),
            "unique_lag_min_microseconds": min(unique, default=None),
            "unique_lag_max_microseconds": max(unique, default=None),
            "unique_lag_sum_microseconds": sum(unique),
            "exposure_lag_sum_microseconds": sum(weighted),
            "publisher_first_known_verified": False}

def window_transition(rows, width, original, decision):
    """Private original/decision pivot sets without relabeling original setup."""
    if decision < original:
        raise ValueError("P1007_CLOCK_ORDER")
    a, b = ({day: w for day, w in candidate_windows(rows, width, cutoff=t).items()
             if w[0] in ("HIGH", "LOW")} for t in (original, decision))
    for key in a.keys() & b.keys():
        if a[key] != b[key]:
            raise ValueError("P1007_WITNESS_DRIFT")
    return {"retained": set(a) & set(b), "gained": set(b)-set(a),
            "lost": set(a)-set(b)}

def transition_census(rows, width, clock_pairs):
    """A witness can be gained at one cutoff and retained or lost at another."""
    unique = {key: set() for key in ("retained", "gained", "lost")}
    exposures = Counter({key: 0 for key in unique})
    setups = 0
    for original, decision in clock_pairs:
        out = window_transition(rows, width, original, decision)
        setups += 1
        for key, days in out.items():
            unique[key].update(days)
            exposures[key] += len(days)
    return {"setups": setups,
            "unique_by_transition": {key: len(days) for key, days in unique.items()},
            "unique_any_transition": len(set().union(*unique.values())),
            "exposures": dict(sorted(exposures.items()))}

def pivot_witness_evidence(commits, m5, h4, *, prior):
    """Reconcile unique evidence to P999 without emitting dates or raw windows."""
    from mfx_research.p232_delayed_middle_pairs import (
        MAX_FULL_HOURS, middle_pair_clock_census, decision_clock_coverage,
    )
    from tools.mfx_p940_full_d1_joint import M15
    from tools.mfx_p970_civil_day_evidence import agreed_days
    census = middle_pair_clock_census(commits, max_hours=MAX_FULL_HOURS)
    decisions = decision_clock_coverage(commits, max_hours=MAX_FULL_HOURS)
    eligible = {i for i in census.private_eligible_indices if decisions[i].complete}
    pairs = tuple((end-3*M15, known) for known, end in commits)
    cutoffs = tuple(a for a, _ in pairs)
    joint_pairs = tuple(pair for i, pair in enumerate(pairs) if i in eligible)
    agreed = agreed_days(m5, h4)
    result = {}
    for width, name in ((1, "one_one"), (2, "two_two")):
        key = str(width)
        candidates, blockers = {}, {}
        for label, rows in (("m5", m5), ("h4", h4), ("agreed", agreed)):
            candidates[label] = candidate_multiplicity(rows, width, cutoffs)
            blockers[label] = low_blocker_census(rows, width, cutoffs)
            old = prior["candidate_census"][label][key]
            new = candidates[label]
            low = blockers[label]
            if (new["exposures"] != old["interior_exposures"] or
                    new["exposure_reasons"] != old["reasons"] or
                    low["unique_days"] != new["unique_days"] or
                    low["exposures"] != new["exposures"]):
                raise ValueError("P1009_CANDIDATE_DRIFT")
        matched = source_witness_census(m5, h4, width, cutoffs)
        old_match = prior["source_identity"][name]
        if any(matched["exposures"].get(k, 0) != old_match.get(k, 0)
               for k in ("m5_only", "h4_only", "common")):
            raise ValueError("P1009_SOURCE_DRIFT")
        for label, old_key in (("M5_EARLIER", "m5_earlier"),
                               ("H4_EARLIER", "h4_earlier"),
                               ("SAME_SEAL", "same_seal")):
            if sum(n for k, n in matched["exposure_relations"].items()
                   if k.endswith("|"+label)) != old_match.get(old_key, 0):
                raise ValueError("P1009_SOURCE_DRIFT")
        delays = unique_witness_delays(agreed, width, cutoffs)
        if (delays["exposure_lag_sum_microseconds"] !=
                prior["witness_delays"][name]["archive_lag_sum_microseconds"]):
            raise ValueError("P1009_DELAY_DRIFT")
        cohorts = {}
        for label, clocks in (("full", pairs), ("m5_joint", joint_pairs)):
            summary = transition_census(agreed, width, clocks)
            old = prior["cohort_attribution"]["widths"][key][label]
            if (summary["setups"] != old["setups"] or
                    any(n != old["pivots"].get(k, 0)
                        for k, n in summary["exposures"].items())):
                raise ValueError("P1009_TRANSITION_DRIFT")
            cohorts[label] = summary
        result[key] = {"candidate_multiplicity": candidates,
                       "low_blockers": blockers, "cross_source": matched,
                       "agreed_delays": delays, "transitions": cohorts}
    return {"widths": result, "original_setup_reclassified": False,
            "source_admission": False, "numeric_policy_approved": False,
            "native_d1_calendar_qualified": False,
            "publisher_first_known_verified": False, "action": "NO_SIGNAL"}
