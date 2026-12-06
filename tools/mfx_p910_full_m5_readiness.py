"""Hosted audit-only aggregation of pinned research; never authorize signals."""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any
from mfx_research.p232_delayed_middle_pairs import (
    MAX_HOURS, MAX_FULL_HOURS, middle_pair_clock_census, decision_clock_coverage,
    summarize_decision_clocks,
)
from mfx_research.p263_private_ema_watch import (
    SEED, SENSITIVITY_SEED, SEED_CLOCK_STATES, _seed_clock_state,
)
from mfx_research.six_tf_readonly_context import _expected_last_closed
from mfx_cache.td_m5_codec import ClosedM5Bar
from mfx_research.p227_pretrigger_h1 import _calculate_archive_h1_at_cutoff
from mfx_research.p229_pretrigger_m15 import _calculate_archive_geometry, early_observation_coverage
from mfx_cache.v2_engine import derive_intraday
from mfx_research.p263_private_ema_watch import (
    _observe_archive_ema, ema_observation_available, ema_seed_comparison_available,
)

HOUR = timedelta(hours=1)
M15 = timedelta(minutes=15)


def clock_cohorts(commits: tuple[tuple[datetime, datetime], ...]) -> dict[str, Any]:
    """Compare the same suffix against its former bounded raw universe."""
    full = middle_pair_clock_census(commits, max_hours=MAX_FULL_HOURS)
    decisions = decision_clock_coverage(commits, max_hours=MAX_FULL_HOURS)
    tail = middle_pair_clock_census(commits[-MAX_HOURS:])
    tail_decisions = decision_clock_coverage(commits[-MAX_HOURS:])
    offset = len(commits)-tail.verified_hours
    full_indices = set(full.private_eligible_indices)
    tail_indices = {offset+i for i in tail.private_eligible_indices}
    if (not tail_indices <= full_indices or decisions[offset:] != tail_decisions):
        raise ValueError("P912_SAME_SUFFIX_RECONCILIATION_FAILED")
    return {
        "full": summarize_decision_clocks(decisions, full),
        "legacy_tail": summarize_decision_clocks(tail_decisions, tail),
        "older_hours_outside_legacy_tail": offset,
        "same_suffix_precursor_contexts_recovered": len(
            {i for i in full_indices if i >= offset}-tail_indices),
        "older_precursor_contexts": sum(i < offset for i in full_indices),
        "same_suffix_decision_grid_equal": True,
    }


def _targets(cutoff: datetime, width: int) -> tuple[datetime, ...]:
    expected = _expected_last_closed(cutoff, 60)
    return tuple(expected-i*HOUR for i in reversed(range(width)))


def seed_states(commits: tuple[tuple[datetime, datetime], ...],
                width: int = SEED) -> tuple[str, ...]:
    """Every sealed hour contributes its original pretrigger clock, no price selection."""
    if type(width) is not int or width not in (SEED, SENSITIVITY_SEED):
        raise ValueError("P913_PINNED_SEED_WIDTH_REQUIRED")
    middle_pair_clock_census(commits, max_hours=MAX_FULL_HOURS)
    return tuple(_seed_clock_state(commits, _targets(end-3*M15,width), end-3*M15)
                 for _,end in commits)


def seed_partition(states: tuple[str, ...]) -> dict[str, int]:
    if type(states) is not tuple or any(s not in SEED_CLOCK_STATES[:-1] for s in states):
        raise ValueError("P913_SEED_STATE_DRIFT")
    return {s: states.count(s) for s in SEED_CLOCK_STATES[:-1]}


def seed_comparison(commits: tuple[tuple[datetime, datetime], ...]) -> dict[str, Any]:
    short, long = seed_states(commits), seed_states(commits,SENSITIVITY_SEED)
    if any(b == "COMPLETE" and a != "COMPLETE" for a,b in zip(short,long)):
        raise ValueError("P914_LONG_WITHOUT_SHORT")
    conditional = tuple(b for a,b in zip(short,long) if a == "COMPLETE")
    return {"short_clock_partition": seed_partition(short),
            "long_clock_partition": seed_partition(long),
            "long_given_short_complete": seed_partition(conditional),
            "paired_clock_complete": conditional.count("COMPLETE")}


def late_seed_arrivals(commits: tuple[tuple[datetime, datetime], ...]) -> dict[str, int]:
    """Original P268 clocks; never recompute or extend eligibility after setup."""
    states = seed_states(commits)
    by_end = {end: known for known,end in commits}
    first = second = later = 0
    for (decision,end),state in zip(commits,states):
        if state != "LATE_HOUR":
            continue
        cutoff = end-3*M15
        ready = max(by_end[t] for t in _targets(cutoff,SEED))
        if not cutoff < ready <= decision:
            raise ValueError("P915_LATE_SEED_CLOCK_DRIFT")
        if ready <= end-2*M15:
            first += 1
        elif ready <= end-M15:
            second += 1
        else:
            later += 1
    if first+second+later != states.count("LATE_HOUR"):
        raise ValueError("P915_LATE_SEED_PARTITION_DRIFT")
    return {"by_first_probe_close":first,"by_second_probe_close":second,
            "after_pair_through_archive_decision":later,"late_only":first+second+later}


def joint_clock_readiness(commits: tuple[tuple[datetime, datetime], ...]) -> dict[str, int]:
    precursor = set(middle_pair_clock_census(
        commits,max_hours=MAX_FULL_HOURS).private_eligible_indices)
    decision = {i for i,r in enumerate(decision_clock_coverage(
        commits,max_hours=MAX_FULL_HOURS)) if r.complete}
    short = {i for i,s in enumerate(seed_states(commits)) if s == "COMPLETE"}
    long = {i for i,s in enumerate(seed_states(commits,SENSITIVITY_SEED)) if s == "COMPLETE"}
    if not long <= short <= precursor:
        raise ValueError("P916_NESTED_CLOCK_COVERAGE_DRIFT")
    return {"verified_hours":len(commits),"precursor_and_decision":len(precursor&decision),
            "short_and_decision":len(short&decision),"long_and_decision":len(long&decision),
            "short_without_decision":len(short-decision),
            "long_without_decision":len(long-decision)}


def _validate_raw(raw: tuple[ClosedM5Bar, ...],
                  commits: tuple[tuple[datetime, datetime], ...]) -> None:
    middle_pair_clock_census(commits,max_hours=MAX_FULL_HOURS)
    if (type(raw) is not tuple or len(raw) != 12*len(commits)
            or any(type(raw[12*i+j]) is not ClosedM5Bar
                   or datetime.fromisoformat(raw[12*i+j].start_utc) !=
                      end-HOUR+timedelta(minutes=5*j)
                   for i,(_,end) in enumerate(commits) for j in range(12))):
        raise ValueError("P917_RAW_HOUR_JOIN_DRIFT")


def draft_geometry_coverage(raw: tuple[ClosedM5Bar, ...],
                            commits: tuple[tuple[datetime, datetime], ...]) -> dict[str, int]:
    """Only evaluate existing P160/P227/P229 drafts on exact prior four hours."""
    _validate_raw(raw,commits)
    census = middle_pair_clock_census(commits,max_hours=MAX_FULL_HOURS)
    decisions = decision_clock_coverage(commits,max_hours=MAX_FULL_HOURS)
    h1_count = geometry = early = joint = 0
    for i in census.private_eligible_indices:
        known,end = commits[i]
        cutoff = end-3*M15
        start = i-4
        prefix = raw[12*start:12*(i+1)]
        prior = commits[start:i+1]
        h1 = _calculate_archive_h1_at_cutoff(prefix,prior,cutoff=cutoff,decision_utc=known)
        m15 = _calculate_archive_geometry(
            prefix,prior,h1,trigger_raw=prefix[-9:-3],
            latest_m15_open=end-2*M15,decision=known)
        if (h1.action != "NO_SIGNAL" or h1.may_trade or h1.may_publish_buy_sell
                or h1.numeric_policy_approved or h1.publisher_first_known_verified):
            raise ValueError("P917_DRAFT_H1_AUTHORITY_DRIFT")
        h1_count += int(h1.status == "PRETRIGGER_H1_DRAFT_CONTEXT_COMPUTED")
        available = m15.status == "PRIVATE_M15_DRAFT_GEOMETRY_COMPUTED"
        geometry += int(available)
        early += int(early_observation_coverage(m15,h1))
        joint += int(available and decisions[i].complete)
    return {"clock_eligible":len(census.private_eligible_indices),
            "h1_draft_contexts":h1_count,"m15_draft_geometry":geometry,
            "early_observation_coverage":early,"geometry_and_decision_clock":joint}


def actual_ema_coverage(raw: tuple[ClosedM5Bar, ...],
                        commits: tuple[tuple[datetime, datetime], ...]) -> dict[str, int]:
    _validate_raw(raw,commits)
    short,long = seed_states(commits),seed_states(commits,SENSITIVITY_SEED)
    observed = paired = zero_range = 0
    for i,state in enumerate(short):
        if state != "COMPLETE":
            continue
        known,end = commits[i]
        cutoff = end-3*M15
        start = max(0,i-SENSITIVITY_SEED)
        prefix = raw[12*start:12*(i+1)]
        prior = commits[start:i+1]
        probe, = derive_intraday(prefix[-9:-6],"M15",asof_utc=known).candles
        value = _observe_archive_ema(prefix,prior,probe,cutoff=cutoff,decision=known)
        if (value.seed_clock_state != "COMPLETE"
                or (value.long_seed_clock_state == "COMPLETE") != (long[i] == "COMPLETE")):
            raise ValueError("P918_FULL_SEED_RECONCILIATION_FAILED")
        observed += int(ema_observation_available(value,cutoff))
        paired += int(ema_seed_comparison_available(value,cutoff))
        zero_range += int(value.status == "ZERO_TR")
    if observed+zero_range != short.count("COMPLETE") or paired > observed:
        raise ValueError("P918_EMA_COVERAGE_DRIFT")
    return {"short_clock_complete":short.count("COMPLETE"),
            "short_numeric_observation_coverage":observed,"zero_tr":zero_range,
            "paired_numeric_observation_coverage":paired}


def full_readiness(raw: tuple[ClosedM5Bar, ...],
                   commits: tuple[tuple[datetime, datetime], ...]) -> dict[str, Any]:
    """Redacted counts only; actual P909 reads remain the sole source boundary."""
    _validate_raw(raw,commits)
    return {"clock_cohorts":clock_cohorts(commits),
            "seed_comparison":seed_comparison(commits),
            "late_seed_arrivals":late_seed_arrivals(commits),
            "joint_clock_readiness":joint_clock_readiness(commits),
            "draft_geometry":draft_geometry_coverage(raw,commits),
            "actual_ema":actual_ema_coverage(raw,commits),
            "current_metadata_proxy_only":True,"publisher_first_known_verified":False,
            "numeric_policy_approved":False,"historical_oos_qualified":False,
            "source_admission":False,"may_publish_buy_sell":False,"may_trade":False,
            "action":"NO_SIGNAL"}
