"""Live private D1 source-evidence diagnostics; never select canonical prices."""
from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Any, Callable

from mfx_research.p219_m5_archive_time_prefixes import _metadata_index
from mfx_research.p254_d1_research_vintage import select_private_d1_research_vintage
from tools.audit_mfx_p209_d1_private_cache import PrivateSnapshot, audit_snapshot_records

History = tuple[tuple[datetime, PrivateSnapshot], ...]


def read_history(store: Any, *, original: Any, now: datetime,
                 metadata: Callable[[], tuple[Any, ...]]) -> History:
    """Bind independently SHA-verified records to stable current Drive clocks."""
    before = metadata()
    records = audit_snapshot_records(store, original=original, now_utc=now)
    index = _metadata_index(tuple(item[1] for item in before),
                            tuple(name for name, _ in records), now)
    history = tuple((index[name].created_utc, snap) for name, snap in records)
    select_private_d1_research_vintage(history, cutoff=now)
    if metadata() != before:
        raise ValueError("P890_METADATA_DRIFT")
    return history


def active_history(history: History, *, cutoff: datetime) -> History:
    """Only archive-visible P254 active transitions, never backdated."""
    select_private_d1_research_vintage(history, cutoff=cutoff)
    active: list[tuple[datetime, PrivateSnapshot]] = []
    for clock in sorted({created for created, _ in history if created <= cutoff}):
        chosen = select_private_d1_research_vintage(history, cutoff=clock)
        if chosen is None:
            raise ValueError("P891_VISIBLE_VINTAGE_REQUIRED")
        if not active or chosen != active[-1][1]:
            active.append((clock, chosen))
    return tuple(active)


def availability(history: History, *, cutoff: datetime) -> dict[str, int]:
    active = active_history(history, cutoff=cutoff)
    visible = sum(created <= cutoff for created, _ in history)
    return {"visible_objects": visible, "active_transitions": len(active),
            "visible_objects_never_active": visible-len(active)}


def age_exposure(active: History) -> dict[str, list[int]]:
    """P279 age bins, now with all overlap denominators and exact changes."""
    from mfx_research.p278_d1_vintage_research import _age_bin
    exposed = [0]*6
    changed = [0]*6
    for (_, before), (_, after) in zip(active, active[1:]):
        a = {r.native_open_label: r.sha256() for r in before.rows}
        b = {r.native_open_label: r.sha256() for r in after.rows}
        for label in a.keys() & b.keys():
            bin_id = _age_bin(label, after.observed)
            exposed[bin_id] += 1
            changed[bin_id] += int(a[label] != b[label])
    return {"overlap_exposures_by_age_bin": exposed,
            "changed_overlaps_by_age_bin": changed}


def archive_delay(history: History, *, cutoff: datetime) -> dict[str, int | None]:
    select_private_d1_research_vintage(history, cutoff=cutoff)
    delays = sorted((created-snap.observed) // timedelta(seconds=1)
                    for created, snap in history if created <= cutoff)
    n = len(delays)
    return {"visible_delay_samples": n,
            "minimum_seconds": delays[0] if n else None,
            "median_lower_seconds": delays[(n-1)//2] if n else None,
            "maximum_seconds": delays[-1] if n else None,
            "delayed_at_least_one_hour": sum(v >= 3600 for v in delays)}


def label_continuity(active: History) -> dict[str, int]:
    """Count missing/restored labels without treating gaps as market closures."""
    seen: set[str] = set()
    prior: set[str] = set()
    removed: set[str] = set()
    reinstated: set[str] = set()
    removal_events = restore_events = 0
    for _, snap in active:
        labels = {r.native_open_label for r in snap.rows}
        lost = prior-labels
        restored = (labels-prior) & seen
        removed.update(lost)
        reinstated.update(restored)
        removal_events += len(lost)
        restore_events += len(restored)
        seen.update(labels)
        prior = labels
    return {"labels_ever_removed": len(removed),
            "labels_ever_reinstated": len(reinstated),
            "removal_events": removal_events, "reinstatement_events": restore_events,
            "previously_seen_labels_missing_in_latest": len(seen-prior)}


def variant_churn(active: History) -> dict[str, int]:
    """Distinguish repeated edits and returns to an earlier observed value."""
    variants: dict[str, set[str]] = {}
    latest: dict[str, str] = {}
    changes: dict[str, int] = {}
    reversions = 0
    for _, snap in active:
        for r in snap.rows:
            label, sha = r.native_open_label, r.sha256()
            history = variants.setdefault(label, set())
            if label in latest and sha != latest[label]:
                changes[label] = changes.get(label, 0)+1
                reversions += int(sha in history)
            latest[label] = sha
            history.add(sha)
    return {"labels_with_multiple_variants": sum(len(v)>1 for v in variants.values()),
            "labels_changed_more_than_once": sum(v>1 for v in changes.values()),
            "return_to_previously_observed_variant_events": reversions,
            "distinct_label_variant_pairs": sum(map(len, variants.values()))}


def stable_followup(active: History) -> dict[str, int | None]:
    """Observed unchanged spans only; no extrapolation past last witness."""
    last: dict[str, tuple[str, datetime, datetime]] = {}
    seen: set[str] = set()
    for clock, snap in active:
        current: dict[str, tuple[str, datetime, datetime]] = {}
        for r in snap.rows:
            label, sha = r.native_open_label, r.sha256()
            prior = last.get(label)
            start = prior[1] if prior is not None and prior[0] == sha else clock
            current[label] = (sha, start, clock)
            seen.add(label)
        last = current
    durations = sorted((end-start)//timedelta(seconds=1)
                       for _, start, end in last.values())
    positive = [d for d in durations if d > 0]
    return {"latest_labels": len(durations),
            "latest_labels_without_unchanged_followup": len(durations)-len(positive),
            "latest_labels_with_unchanged_followup": len(positive),
            "previously_seen_labels_absent": len(seen)-len(last),
            "minimum_positive_followup_seconds": positive[0] if positive else None,
            "maximum_observed_followup_seconds": durations[-1] if durations else None}


def revision_episode_followup(active: History) -> dict[str, Any]:
    """Account for every uninterrupted observed variant episode, not maturity.

    A revision ends the prior episode at its last unchanged witness, not at
    the revision clock. Removal and final observation are censoring, not
    evidence of a future unchanged price. A return starts a new episode.
    """
    from collections import Counter
    opened: dict[str, tuple[str, datetime, datetime]] = {}
    counts: Counter[str] = Counter()
    spans: dict[str, list[int]] = {
        "revised": [], "removed": [], "last_visible": [],
    }

    def finish(episode: tuple[str, datetime, datetime], kind: str) -> None:
        _, first, last = episode
        seconds = (last - first) // timedelta(seconds=1)
        if seconds < 0:
            raise ValueError("P1147_EPISODE_CLOCK")
        spans[kind].append(seconds)
        counts[kind + "_with_unchanged_followup"] += int(last > first)

    previous_clock: datetime | None = None
    for clock, snap in active:
        if previous_clock is not None and clock <= previous_clock:
            raise ValueError("P1147_EPISODE_CLOCK")
        previous_clock = clock
        current = {r.native_open_label: r.sha256() for r in snap.rows}
        for label in opened.keys() - current.keys():
            finish(opened[label], "removed")
        following: dict[str, tuple[str, datetime, datetime]] = {}
        for label, sha in current.items():
            prior = opened.get(label)
            if prior is not None and prior[0] == sha:
                following[label] = (sha, prior[1], clock)
                counts["unchanged_overlap_witnesses"] += 1
            else:
                if prior is not None:
                    finish(prior, "revised")
                following[label] = (sha, clock, clock)
                counts["episodes_started"] += 1
        opened = following
    for episode in opened.values():
        finish(episode, "last_visible")
    if counts["episodes_started"] != sum(map(len, spans.values())):
        raise ValueError("P1147_EPISODE_DENOMINATOR")
    return {
        "episodes_started": counts["episodes_started"],
        "unchanged_overlap_witnesses": counts["unchanged_overlap_witnesses"],
        "outcomes": {
            kind: {"episodes": len(values),
                   "with_unchanged_followup": counts[kind + "_with_unchanged_followup"],
                   "maximum_observed_unchanged_seconds": max(values, default=None)}
            for kind, values in spans.items()
        },
        "removal_and_last_visible_are_censored": True,
        "maturity_policy_selected": False,
        "source_admission": False,
    }


def terminal_sensitivity(active: History) -> dict[str, int | bool]:
    """Compare structural capacity, not directions or a selected filter."""
    from mfx_research.p278_d1_vintage_research import _capacity, _prices
    full = {1: 0, 2: 0}
    excluded = {1: 0, 2: 0}
    lost = {1: 0, 2: 0}
    for _, snap in active:
        prices = _prices(snap)
        for width in (1, 2):
            before = _capacity(prices, width)
            after = _capacity(prices[:-1], width)
            full[width] += int(before)
            excluded[width] += int(after)
            lost[width] += int(before and not after)
    return {"vintages_evaluated": len(active),
            "one_one_full_capacity": full[1],
            "one_one_without_terminal_capacity": excluded[1],
            "one_one_capacity_lost": lost[1],
            "two_two_full_capacity": full[2],
            "two_two_without_terminal_capacity": excluded[2],
            "two_two_capacity_lost": lost[2],
            "terminal_exclusion_policy_selected": False}


def calendar_coverage(active: History) -> dict[str, int | bool]:
    """Latest whole vintage only; no weekday/session assumption."""
    if not active:
        return {"observed_rows": 0, "civil_date_span": 0, "missing_civil_dates": 0,
                "missing_weekday_dates": 0, "observed_weekend_dates": 0,
                "market_session_calendar_verified": False}
    days = {date.fromisoformat(r.native_open_label) for r in active[-1][1].rows}
    start, end = min(days), max(days)
    span = (end-start).days+1
    if not 1 <= span <= 3660:
        raise ValueError("P898_BOUNDED_CALENDAR_SPAN_REQUIRED")
    missing = {start+timedelta(days=i) for i in range(span)}-days
    return {"observed_rows": len(days), "civil_date_span": span,
            "missing_civil_dates": len(missing),
            "missing_weekday_dates": sum(d.weekday()<5 for d in missing),
            "observed_weekend_dates": sum(d.weekday()>=5 for d in days),
            "market_session_calendar_verified": False}


def current_evidence(history: History, *, cutoff: datetime) -> dict[str, Any]:
    """Existing P278/P279 oracle plus new live evidence; redacted counts only."""
    from mfx_research.p278_d1_vintage_research import study_native_vintages
    active = active_history(history, cutoff=cutoff)
    study = study_native_vintages(history, cutoff=cutoff)
    exposure = age_exposure(active)
    sensitivity = terminal_sensitivity(active)
    continuity = label_continuity(active)
    episodes = revision_episode_followup(active)
    stable = stable_followup(active)
    if (len(active) != study.distinct_active_vintages
            or sum(exposure["overlap_exposures_by_age_bin"]) != study.overlap_comparisons
            or sum(exposure["changed_overlaps_by_age_bin"]) != study.changed_overlap_rows
            or tuple(exposure["changed_overlaps_by_age_bin"]) !=
                study.revision_profile.observed_age_bins
            or continuity["removal_events"] != study.removed_rows
            or episodes["outcomes"]["revised"]["episodes"] != study.changed_overlap_rows
            or episodes["outcomes"]["removed"]["episodes"] != study.removed_rows
            or episodes["unchanged_overlap_witnesses"] != study.overlap_comparisons - study.changed_overlap_rows
            or episodes["outcomes"]["last_visible"]["episodes"] != stable["latest_labels"]
            or episodes["outcomes"]["last_visible"]["with_unchanged_followup"] !=
                stable["latest_labels_with_unchanged_followup"]
            or sensitivity["one_one_full_capacity"] != study.one_one_capacity_vintages
            or sensitivity["two_two_full_capacity"] != study.two_two_capacity_vintages):
        raise ValueError("P899_INDEPENDENT_VINTAGE_RECONCILIATION_FAILED")
    return {
        "status": "PRIVATE_D1_CURRENT_EVIDENCE_NO_SOURCE_ADMISSION",
        "availability": availability(history, cutoff=cutoff),
        "archive_delay": archive_delay(history, cutoff=cutoff),
        "native_vintage_research": study.public_summary(),
        "revision_age_exposure": exposure,
        "age_bin_order": ["before_end", "0_to_lt3", "3_to_lt6", "6_to_lt12",
                          "12_to_lt24", "24_or_more"],
        "label_continuity": continuity,
        "variant_churn": variant_churn(active),
        "stable_followup": stable,
        "revision_episode_followup": episodes,
        "terminal_sensitivity": sensitivity,
        "calendar_coverage": calendar_coverage(active),
        "current_metadata_proxy_only": True,
        "maturity_policy_selected": False,
        "historical_oos_qualified": False,
        "source_admission": False,
        "publisher_first_known_verified": False,
        "may_publish_buy_sell": False,
        "action": "NO_SIGNAL",
        "provider_price_requests": 0, "drive_writes": 0, "broker_orders": 0,
    }
