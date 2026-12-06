"""Rooted D1/H4/M5 availability research; no canonical source authority."""
from __future__ import annotations

from collections import Counter
from datetime import date, datetime, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo

from mfx_research.p232_delayed_middle_pairs import (
    MAX_FULL_HOURS, middle_pair_clock_census, decision_clock_coverage,
)
from mfx_research.p254_d1_research_vintage import select_private_d1_research_vintage
from mfx_research.p278_d1_vintage_research import _prices, _capacity
from mfx_research.six_tf_readonly_context import MAX_D1_SESSION_DATE_AGE
from tools.audit_mfx_p209_d1_private_cache import PrivateSnapshot

M15 = timedelta(minutes=15)
UTC = timezone.utc


def vintage_pairs(commits, history):
    """P254 exact whole-snapshot selection at original clocks, never stitched."""
    middle_pair_clock_census(commits, max_hours=MAX_FULL_HOURS)
    if commits:
        select_private_d1_research_vintage(history, cutoff=commits[-1][0])
    for _, snap in history:
        _prices(snap)
    return tuple((select_private_d1_research_vintage(history, cutoff=end - 3 * M15),
                  select_private_d1_research_vintage(history, cutoff=decision))
                 for decision, end in commits)


def d1_state(snap: PrivateSnapshot | None, *, cutoff: datetime) -> str:
    """Exactly P228 civil-date proxy; a visible vintage is not a qualified D1."""
    if snap is None:
        return "NO_ARCHIVE"
    _prices(snap)
    today = cutoff.astimezone(ZoneInfo("Australia/Sydney")).date()
    age = (today - date.fromisoformat(snap.rows[-1].native_open_label)).days
    if not 1 <= age <= MAX_D1_SESSION_DATE_AGE:
        return "STALE"
    if len(snap.rows) < 5:
        return "HISTORY_INSUFFICIENT"
    return "VINTAGE_PRESENT_CALENDAR_UNQUALIFIED"


def setup_d1_states(commits, history):
    pairs = vintage_pairs(commits, history)
    return tuple(d1_state(a, cutoff=end - 3 * M15)
                 for (_, end), (a, _) in zip(commits, pairs))


def setup_calendar_exposure(commits, history) -> dict[str, int | bool]:
    """Reuse P898 calendar census for each original selected whole vintage."""
    from tools.mfx_p890_d1_live_evidence import calendar_coverage
    pairs = vintage_pairs(commits, history)
    result = dict.fromkeys(("visible_setups", "distinct_vintages", "row_exposures",
                            "missing_civil_date_exposures", "missing_weekday_exposures",
                            "setups_with_civil_gaps"), 0)
    seen = set()
    for (decision, _), (snap, _) in zip(commits, pairs):
        if snap is None:
            continue
        counts = calendar_coverage(((decision, snap),))
        result["visible_setups"] += 1
        result["row_exposures"] += counts["observed_rows"]
        result["missing_civil_date_exposures"] += counts["missing_civil_dates"]
        result["missing_weekday_exposures"] += counts["missing_weekday_dates"]
        result["setups_with_civil_gaps"] += int(counts["missing_civil_dates"] > 0)
        seen.add(snap.identity)
    result["distinct_vintages"] = len(seen)
    return {**result, "market_session_calendar_verified": False,
            "weekend_gap_waiver_selected": False}


def setup_capacity_exposure(commits, history) -> dict[str, int | bool]:
    """P278 ordinal capacity weighted by original setups, not directional decisions."""
    result = dict.fromkeys(("visible_setups", "one_one_full", "one_one_without_terminal",
                            "one_one_lost", "two_two_full", "two_two_without_terminal",
                            "two_two_lost"), 0)
    for selected, _ in vintage_pairs(commits, history):
        if selected is None:
            continue
        result["visible_setups"] += 1
        prices = _prices(selected)
        for width, name in ((1, "one_one"), (2, "two_two")):
            before = _capacity(prices, width)
            after = _capacity(prices[:-1], width)
            result[name + "_full"] += int(before)
            result[name + "_without_terminal"] += int(after)
            result[name + "_lost"] += int(before and not after)
    return {**result, "terminal_exclusion_policy_selected": False,
            "d1_trend_qualified": False}


def decision_transitions(commits, history) -> dict[str, Any]:
    """Compare real setup and decision clocks without replacing frozen context."""
    counts: Counter[str] = Counter()
    for (decision, end), (a, b) in zip(commits, vintage_pairs(commits, history)):
        if a is not None and (b is None or b.observed < a.observed):
            raise ValueError("P944_ACTIVE_VINTAGE_REGRESSION")
        kind = ("no_archive" if b is None else "newly_visible" if a is None else
                "same_vintage" if a == b else "new_vintage")
        counts["|".join((d1_state(a, cutoff=end - 3 * M15),
                         d1_state(b, cutoff=decision), kind))] += 1
    if sum(counts.values()) != len(commits):
        raise ValueError("P944_TRANSITION_DENOMINATOR")
    return {"setups": len(commits), "transitions": dict(sorted(counts.items())),
            "frozen_setup_replaced": False}


def setup_decision_revision_exposure(commits, history) -> dict[str, int]:
    """Distinguish terminal/older edits and membership changes, per setup."""
    result = dict.fromkeys(("paired_setups", "changed_vintage_setups", "overlap_rows",
                            "changed_rows", "terminal_changed_rows", "older_changed_rows",
                            "added_rows", "removed_rows"), 0)
    for a, b in vintage_pairs(commits, history):
        if a is None or b is None:
            continue
        result["paired_setups"] += 1
        result["changed_vintage_setups"] += int(a != b)
        before = {row.native_open_label: row.sha256() for row in a.rows}
        after = {row.native_open_label: row.sha256() for row in b.rows}
        terminal = a.rows[-1].native_open_label
        common = before.keys() & after.keys()
        changed = {label for label in common if before[label] != after[label]}
        result["overlap_rows"] += len(common)
        result["changed_rows"] += len(changed)
        result["terminal_changed_rows"] += int(terminal in changed)
        result["older_changed_rows"] += len(changed - {terminal})
        result["added_rows"] += len(after.keys() - before.keys())
        result["removed_rows"] += len(before.keys() - after.keys())
    if (result["terminal_changed_rows"] + result["older_changed_rows"] != result["changed_rows"]
            or result["changed_rows"] > result["overlap_rows"]):
        raise ValueError("P945_REVISION_PARTITION")
    return result


def probe_d1_transitions(commits, history) -> dict[str, Any]:
    """Use actual probe-clock availability, never reassign the original setup."""
    pairs = vintage_pairs(commits, history)
    states: Counter[str] = Counter()
    first_changed = second_changed = later_changed = 0
    for (_, end), (original, decision) in zip(commits, pairs):
        cutoff = end - 3 * M15
        first_clock, second_clock = end - 2 * M15, end - M15
        first = select_private_d1_research_vintage(history, cutoff=first_clock)
        second = select_private_d1_research_vintage(history, cutoff=second_clock)
        observed = [s.observed for s in (original, first, second, decision) if s is not None]
        if observed != sorted(observed):
            raise ValueError("P946_VINTAGE_ORDER")
        states["|".join((d1_state(original, cutoff=cutoff),
                         d1_state(first, cutoff=first_clock),
                         d1_state(second, cutoff=second_clock)))] += 1
        first_changed += int(first != original)
        second_changed += int(second != first)
        later_changed += int(decision != second)
    if sum(states.values()) != len(commits):
        raise ValueError("P946_PROBE_DENOMINATOR")
    return {"setups": len(commits), "state_transitions": dict(sorted(states.items())),
            "first_probe_vintage_changes": first_changed,
            "second_probe_vintage_changes": second_changed,
            "later_before_decision_changes": later_changed,
            "original_context_replaced": False}


def joint_d1_coverage(commits, h4_history, d1_history) -> dict[str, Any]:
    """Exact P929 nested cohorts, D1 presence/capacity only, never qualification."""
    from tools.mfx_p920_full_h4_readiness import pretrigger_structure
    from tools.mfx_p910_full_m5_readiness import seed_states
    census = middle_pair_clock_census(commits, max_hours=MAX_FULL_HOURS)
    decisions = decision_clock_coverage(commits, max_hours=MAX_FULL_HOURS)
    h4 = pretrigger_structure(commits, h4_history)
    seeds = seed_states(commits)
    pairs = vintage_pairs(commits, d1_history)
    states = setup_d1_states(commits, d1_history)
    if not len(h4) == len(seeds) == len(states) == len(pairs) == len(commits):
        raise ValueError("P947_JOINT_DENOMINATOR")
    m5 = {i for i in census.private_eligible_indices if decisions[i].complete}
    h4_joint = {i for i in m5 if h4[i] == "DRAFT_STRUCTURE"}
    ema = {i for i in h4_joint if seeds[i] == "COMPLETE"}
    if not ema <= h4_joint <= m5:
        raise ValueError("P947_NESTING")

    def summarize(indices):
        counts: Counter[str] = Counter(states[i] for i in indices)
        capacity = fresh_capacity = 0
        for i in indices:
            selected = pairs[i][0]
            if selected is None:
                continue
            available = _capacity(_prices(selected), 1)
            capacity += int(available)
            fresh_capacity += int(available and states[i] == "VINTAGE_PRESENT_CALENDAR_UNQUALIFIED")
        if sum(counts.values()) != len(indices):
            raise ValueError("P947_PARTITION")
        return {"setups": len(indices), "d1_states": dict(sorted(counts.items())),
                "ordinal_one_one_capacity": capacity, "fresh_capacity_unqualified": fresh_capacity}
    return {"full": summarize(set(range(len(commits)))), "m5_joint": summarize(m5),
            "h4_joint": summarize(h4_joint), "ema_joint": summarize(ema),
            "d1_trend_qualified": False, "signal_eligibility_assessed": False}


def terminal_witness_exposure(commits, history) -> dict[str, int | bool]:
    """Consecutive active-vintage observations only; missing labels reset witnesses."""
    from tools.mfx_p890_d1_live_evidence import active_history
    pairs = vintage_pairs(commits, history)
    result = dict.fromkeys(("visible_setups", "no_archive", "terminal_without_followup",
                            "terminal_with_followup", "max_witness_seconds"), 0)
    active = active_history(history, cutoff=commits[-1][1] - 3 * M15) if commits else ()
    for (_, end), (selected, _) in zip(commits, pairs):
        if selected is None:
            result["no_archive"] += 1
            continue
        prefix = tuple((clock, snap) for clock, snap in active if clock <= end - 3 * M15)
        if not prefix or prefix[-1][1] != selected:
            raise ValueError("P948_ACTIVE_SELECTION_DRIFT")
        terminal = selected.rows[-1]
        label, sha = terminal.native_open_label, terminal.sha256()
        last = first = prefix[-1][0]
        for clock, snap in reversed(prefix[:-1]):
            if not any(r.native_open_label == label and r.sha256() == sha for r in snap.rows):
                break
            first = clock
        span = (last - first) // timedelta(seconds=1)
        result["visible_setups"] += 1
        result["terminal_with_followup" if span else "terminal_without_followup"] += 1
        result["max_witness_seconds"] = max(result["max_witness_seconds"], span)
    if (result["visible_setups"] + result["no_archive"] != len(commits)
            or result["terminal_with_followup"] + result["terminal_without_followup"] != result["visible_setups"]):
        raise ValueError("P948_WITNESS_PARTITION")
    return {**result, "maturity_policy_selected": False}


class RevisedD1MetadataStore:
    """Read exact enumerated quarantine IDs without any writer capability."""

    def __init__(self, session: Any, entries: tuple[Any, ...]) -> None:
        from mfx_cache.p209_d1_revision_snapshot_cache import PREFIX
        from mfx_research.p219_m5_archive_time_prefixes import ObservedObjectTime
        from tools.mfx_native_htf_drive_seal import MAX_NATIVE_FILES
        if type(entries) is not tuple or len(entries) > MAX_NATIVE_FILES:
            raise ValueError("P949_D1_METADATA_BOUND")
        self.session = session
        self.ids: dict[str, str] = {}
        seen: set[str] = set()
        for ident, item in entries:
            if (type(ident) is not str or not ident or ident in seen
                    or type(item) is not ObservedObjectTime or not item.name.startswith(PREFIX)
                    or item.name in self.ids):
                raise ValueError("P949_D1_METADATA_ID")
            seen.add(ident)
            self.ids[item.name] = ident
        if list(self.ids) != sorted(self.ids):
            raise ValueError("P949_D1_METADATA_ORDER")

    def list_names(self, bucket: str) -> tuple[str, ...]:
        if bucket != "chunk":
            raise ValueError("P949_D1_BUCKET")
        return tuple(self.ids)

    def read(self, bucket: str, name: str) -> dict[str, Any]:
        from tools.run_a04_p45_cloud_twelve_data_cache import _drive_get
        if bucket != "chunk" or name not in self.ids:
            raise ValueError("P949_D1_OBJECT")
        body = _drive_get(self.session, self.ids[name])
        if type(body) is not dict:
            raise ValueError("P949_D1_BODY")
        return body


def _original_root(session):
    from mfx_cache.native_d1_epoch_20261118 import PrivateD1FreshEpochStore, audit_fresh_epoch
    from mfx_cache.td_m5_codec import digest
    from tools.audit_mfx_p209_d1_private_cache import _parent
    from tools.mfx_native_htf_drive_seal import PrivateNativeDriveStore, audit_native_archive
    legacy = audit_native_archive(
        PrivateNativeDriveStore(session, symbol="EUR/USD", interval="1day"),
        symbol="EUR/USD", interval="1day",
    )
    if legacy.last_manifest is None or legacy.uncommitted_chunk_names:
        raise ValueError("P949_LEGACY_D1_ROOT")
    sha = digest(legacy.last_manifest)
    original = audit_fresh_epoch(PrivateD1FreshEpochStore(session), origin_v1_sha=sha)
    _parent(original)
    return sha, original


def read_full_d1_joint(session: Any, *, now: datetime, m5_pins=None, h4_pin=None) -> dict[str, Any]:
    """Independently reconstruct all three private archives and recheck custody."""
    from tools.mfx_private_observed_replay_drive import _metadata
    from tools.mfx_p901_m5_full_evidence import (
        MetadataBoundStore, full_pinned_archive, commit_clocks, OBSERVED_PINS,
    )
    from tools.mfx_p910_full_m5_readiness import _validate_raw
    from tools.mfx_p920_full_h4_readiness import (
        H4MetadataStore, H4_ROLLBACK_PIN, full_native_history, joint_structure_coverage,
    )
    from tools.mfx_p890_d1_live_evidence import read_history
    scopes = ("m5_manifests", "m5_chunks", "h4_manifests", "h4_chunks", "revised_d1_times")

    def capture():
        return {key: _metadata(session, key) for key in scopes}

    before = capture()
    ids = [ident for items in before.values() for ident, _ in items]
    if len(ids) != len(set(ids)):
        raise ValueError("P949_CROSS_SCOPE_ID_DRIFT")
    m5 = MetadataBoundStore(session, {"manifest": before["m5_manifests"],
                                     "chunk": before["m5_chunks"]})
    h4 = H4MetadataStore(session, {"manifest": before["h4_manifests"],
                                 "chunk": before["h4_chunks"]})
    root = _original_root(session)
    raw, proof = full_pinned_archive(m5, now=now,
                                     pins=OBSERVED_PINS if m5_pins is None else m5_pins)
    commits = commit_clocks(m5, now=now)
    _validate_raw(raw, commits)
    native = full_native_history(h4, now=now,
                                 pin=H4_ROLLBACK_PIN if h4_pin is None else h4_pin)
    d1 = read_history(RevisedD1MetadataStore(session, before["revised_d1_times"]),
                      original=root[1], now=now, metadata=lambda: _metadata(session, "revised_d1_times"))
    baseline = joint_structure_coverage(commits, native)
    joint = joint_d1_coverage(commits, native, d1)
    if (joint["full"]["setups"] != baseline["setups"]
            or joint["m5_joint"]["setups"] != baseline["m5_precursor_decision"]
            or joint["h4_joint"]["setups"] != baseline["m5_joint_and_h4_structure"]
            or joint["ema_joint"]["setups"] != baseline["m5_joint_h4_structure_and_ema_seed"]):
        raise ValueError("P949_BASELINE_RECONCILIATION")
    report = {
        "status": "FULL_ROOTED_D1_H4_M5_RESEARCH_NO_SOURCE_ADMISSION",
        "m5_pairs": proof["m5_manifest_chunk_pairs_full_sha_verified"],
        "m5_rows": len(raw), "native_h4_pairs": len(native),
        "native_h4_rows": sum(len(bars) for _, bars in native),
        "d1_snapshot_objects": len(d1),
        "setup_calendar_exposure": setup_calendar_exposure(commits, d1),
        "setup_capacity_exposure": setup_capacity_exposure(commits, d1),
        "decision_transitions": decision_transitions(commits, d1),
        "revision_exposure": setup_decision_revision_exposure(commits, d1),
        "probe_transitions": probe_d1_transitions(commits, d1),
        "joint_d1_coverage": joint,
        "terminal_witness_exposure": terminal_witness_exposure(commits, d1),
        "publisher_first_known_verified": False, "source_admission": False,
        "native_h4_replacement_authorized": False, "canonical_d1_revision_approved": False,
        "numeric_policy_approved": False, "historical_oos_qualified": False,
        "may_publish_buy_sell": False, "may_trade": False, "action": "NO_SIGNAL",
        "provider_price_requests": 0, "drive_writes": 0, "broker_orders": 0,
    }
    if _original_root(session) != root or capture() != before:
        raise ValueError("P949_LIVE_CUSTODY_CHANGED")
    return report


def authorized(settings: dict[str, str]) -> bool:
    from tools.mfx_p920_full_h4_readiness import authorized as h4_gate
    return h4_gate(settings) and settings.get("MFX_D1_OWNER_CUTOFF_20261118") == "true"


def main() -> None:
    import json
    import os
    from tools.run_a04_p45_cloud_twelve_data_cache import (
        _drive_auth_info, _require_oauth_cache_folders, _session,
    )
    from tools.run_mfx_v1_manual_drive_six_tf import GetOnlyDriveSession
    if not authorized(dict(os.environ)):
        raise SystemExit("P949_HOSTED_READONLY_GATE_DENIED")
    try:
        auth = _drive_auth_info()
        _require_oauth_cache_folders(auth)
        session = GetOnlyDriveSession(_session(auth))
        report = read_full_d1_joint(session, now=datetime.now(UTC))
        report["drive_gets"] = session.get_count
        encoded = json.dumps(report, sort_keys=True)
    except Exception:
        raise RuntimeError("P949_FULL_JOINT_D1_AUDIT_FAILED_CLOSED") from None
    print("MFX_P949_FULL_D1_JOINT_READONLY_RESULT")
    print(encoded)


if __name__ == "__main__":
    main()
