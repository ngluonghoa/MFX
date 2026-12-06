"""Full-rooted H4 deficit attribution; private clock research only."""
from __future__ import annotations

from collections import Counter
from datetime import datetime, timedelta, timezone
from typing import Any

from mfx_research.p232_delayed_middle_pairs import (
    MAX_FULL_HOURS, middle_pair_clock_census, decision_clock_coverage,
)
from mfx_research.six_tf_readonly_context import _expected_last_closed, GRACE
from tools.mfx_p920_full_h4_readiness import native_visibility, pretrigger_structure

HOUR = timedelta(hours=1)
H4 = 4 * HOUR
M15 = timedelta(minutes=15)
UTC = timezone.utc


def expected_slot_states(commits, history):
    """At original cutoff distinguish exact due native slot missing from late."""
    middle_pair_clock_census(commits, max_hours=MAX_FULL_HOURS)
    native = native_visibility(history)
    result = []
    for _, end in commits:
        cutoff = end - 3 * M15
        start = _expected_last_closed(cutoff, 240) - H4
        known = native.get(start)
        state = "ABSENT" if known is None else "VISIBLE" if known <= cutoff else "LATE"
        result.append((start, known, state))
    return tuple(result)


def late_due_partition(commits, history) -> dict[str, int]:
    """Late observations are never promoted to the original setup."""
    result = dict.fromkeys(("first_probe", "second_probe", "by_decision", "after_decision"), 0)
    rows = expected_slot_states(commits, history)
    for (decision, end), (_, known, state) in zip(commits, rows):
        if state != "LATE":
            continue
        if known is None or known <= end - 3 * M15:
            raise ValueError("P931_LATE_CLOCK_DRIFT")
        key = ("first_probe" if known <= end - 2 * M15 else
               "second_probe" if known <= end - M15 else
               "by_decision" if known <= decision else "after_decision")
        result[key] += 1
    if sum(result.values()) != sum(row[2] == "LATE" for row in rows):
        raise ValueError("P931_LATE_PARTITION")
    return result


def anchor_rows(commits, history):
    """Retain private anchors, with due-grid distance and actual age, not a session SLA."""
    due = expected_slot_states(commits, history)
    native = native_visibility(history)
    rows = []
    for (_, end), (expected, _, _) in zip(commits, due):
        cutoff = end - 3 * M15
        visible = [start for start, known in native.items()
                   if known <= cutoff and start <= expected]
        anchor = max(visible, default=None)
        if anchor is None:
            rows.append((None, None, None))
            continue
        distance = expected - anchor
        if distance < timedelta(0) or distance % H4:
            raise ValueError("P932_ANCHOR_GRID")
        age = cutoff - anchor - H4
        if age < GRACE:
            raise ValueError("P932_ANCHOR_BEFORE_SETTLEMENT")
        rows.append((anchor, distance // H4, age // timedelta(seconds=1)))
    return tuple(rows)


def anchor_age_summary(commits, history) -> dict[str, int]:
    rows = anchor_rows(commits, history)
    present = [(gap, age) for anchor, gap, age in rows if anchor is not None]
    return {"no_anchor": len(rows) - len(present),
            "anchors_with_due_gap": sum(gap > 0 for gap, _ in present),
            "total_due_gap_slots": sum(gap for gap, _ in present),
            "max_due_gap_slots": max((gap for gap, _ in present), default=0),
            "max_anchor_age_seconds": max((age for _, age in present), default=0)}


def pivot_input_deficit(commits, history) -> dict[str, int]:
    """Describe exact P228 input shape only for its insufficient-pivot cohort."""
    from tools.mfx_h4_source_coverage import _native_label
    states = pretrigger_structure(commits, history)
    result = dict.fromkeys(("tail_has_gap", "short_contiguous_history",
                            "full_contiguous_input"), 0)
    for (_, end), state in zip(commits, states):
        if state != "PIVOTS_INSUFFICIENT":
            continue
        cutoff = end - 3 * M15
        starts = tuple(_native_label(b.native_open_label)
                       for known, bars in history if known <= cutoff
                       for b in bars if _native_label(b.native_open_label) + H4 <= cutoff - GRACE)[-16:]
        if not starts:
            raise ValueError("P933_PIVOT_INPUT_MISSING")
        if any(b - a != H4 for a, b in zip(starts, starts[1:])):
            result["tail_has_gap"] += 1
        elif len(starts) < 16:
            result["short_contiguous_history"] += 1
        else:
            result["full_contiguous_input"] += 1
    if sum(result.values()) != states.count("PIVOTS_INSUFFICIENT"):
        raise ValueError("P933_PIVOT_PARTITION")
    return result


def joint_blocker_matrix(commits, history) -> dict[str, Any]:
    """All original setups, disjoint multidimensional coverage, no price ranking."""
    from tools.mfx_p910_full_m5_readiness import seed_states
    census = middle_pair_clock_census(commits, max_hours=MAX_FULL_HOURS)
    census.public_summary()
    decision = decision_clock_coverage(commits, max_hours=MAX_FULL_HOURS)
    states = pretrigger_structure(commits, history)
    seeds = seed_states(commits)
    if not len(states) == len(seeds) == len(decision) == len(commits):
        raise ValueError("P934_DENOMINATOR")
    allowed = ("NO_ARCHIVE", "STALE", "PIVOTS_INSUFFICIENT", "DRAFT_STRUCTURE")
    if any(s not in allowed for s in states):
        raise ValueError("P934_H4_STATE")
    matrix: Counter[str] = Counter()
    for p, d, h, s in zip(census.private_precursor_states, decision, states, seeds):
        decision_state = ("both_gaps" if d.interior_missing_slots and d.trailing_missing_slots
                          else "interior_only" if d.interior_missing_slots
                          else "trailing_only" if d.trailing_missing_slots else "complete")
        matrix["|".join((p, decision_state, h, s))] += 1
    if sum(matrix.values()) != len(commits):
        raise ValueError("P934_PARTITION")
    return {"setups": len(commits), "matrix": dict(sorted(matrix.items())),
            "action": "NO_SIGNAL", "source_admission": False}


def _structure_at(history, *, cutoff: datetime, decision: datetime) -> str:
    from mfx_research.p228_pretrigger_native import calculate_pretrigger_native
    visible = tuple((known, bars) for known, bars in history if known <= cutoff)
    r = calculate_pretrigger_native(visible, (), cutoff=cutoff, decision=decision)
    if (r.action != "NO_SIGNAL" or r.may_trade or r.may_publish_buy_sell
            or r.numeric_policy_approved or r.publisher_first_known_verified):
        raise ValueError("P935_AUTHORITY_DRIFT")
    states = {"NO_PRETRIGGER_H4_ARCHIVE": "NO_ARCHIVE",
              "PRETRIGGER_H4_STALE": "STALE",
              "PRETRIGGER_H4_PIVOTS_INSUFFICIENT": "PIVOTS_INSUFFICIENT",
              "PRETRIGGER_H4_DRAFT_STRUCTURE_COMPUTED": "DRAFT_STRUCTURE"}
    if r.h4_status not in states or (r.h4_status.endswith("COMPUTED")
                                    and not r.h4_context_sha256):
        raise ValueError("P935_H4_STATUS")
    return states[r.h4_status]


def probe_recovery(commits, history) -> dict[str, Any]:
    """Separate later draft recovery from immutable original readiness."""
    original = pretrigger_structure(commits, history)
    counts: Counter[str] = Counter()
    for (decision, end), state in zip(commits, original):
        if state == "DRAFT_STRUCTURE":
            continue
        first = _structure_at(history, cutoff=end - 2 * M15, decision=decision)
        second = _structure_at(history, cutoff=end - M15, decision=decision)
        counts["|".join((state, first, second))] += 1
    if sum(counts.values()) != len(original) - original.count("DRAFT_STRUCTURE"):
        raise ValueError("P935_RECOVERY_DENOMINATOR")
    return {"original_deficient": sum(counts.values()),
            "transitions": dict(sorted(counts.items())),
            "original_eligibility_changed": False}


def anchor_parity_coverage(commits, history, parity) -> dict[str, int]:
    """Use exact visible native anchor and all four M5 seals; no shadow substitution."""
    from tools.mfx_p920_full_h4_readiness import paired_availability
    paired = {start: (m5, native, state)
              for start, m5, native, state in paired_availability(commits, history, parity)}
    anchors = anchor_rows(commits, history)
    result: Counter[str] = Counter()
    for (_, end), (anchor, _, _) in zip(commits, anchors):
        cutoff = end - 3 * M15
        if anchor is None:
            result["no_native_anchor"] += 1
            continue
        row = paired.get(anchor)
        if row is None:
            result["no_complete_m5_window"] += 1
            continue
        m5, native, status = row
        if native is None or native > cutoff or status not in ("MATCH", "MISMATCH"):
            raise ValueError("P936_VISIBLE_ANCHOR_PARITY_DRIFT")
        result[status.lower() + ("_both_visible" if m5 <= cutoff else "_m5_late")] += 1
    if sum(result.values()) != len(commits):
        raise ValueError("P936_DENOMINATOR")
    return dict(sorted(result.items()))


def joint_numeric_ema(raw, commits, history) -> dict[str, int]:
    """Numeric coverage only on the original P928 intersection, not seed counts alone."""
    from tools.mfx_p910_full_m5_readiness import _validate_raw, seed_states
    from mfx_research.p263_private_ema_watch import (
        SENSITIVITY_SEED, _observe_archive_ema, ema_observation_available,
        ema_seed_comparison_available,
    )
    from mfx_cache.v2_engine import derive_intraday
    _validate_raw(raw, commits)
    precursor = set(middle_pair_clock_census(
        commits, max_hours=MAX_FULL_HOURS).private_eligible_indices)
    decisions = decision_clock_coverage(commits, max_hours=MAX_FULL_HOURS)
    states = pretrigger_structure(commits, history)
    short, long = seed_states(commits), seed_states(commits, SENSITIVITY_SEED)
    result = dict.fromkeys(("clock_eligible", "numeric_short", "zero_tr",
                            "paired_numeric", "paired_clock_eligible"), 0)
    for i in sorted(precursor):
        if not decisions[i].complete or states[i] != "DRAFT_STRUCTURE" or short[i] != "COMPLETE":
            continue
        known, end = commits[i]
        cutoff = end - 3 * M15
        start = max(0, i - SENSITIVITY_SEED)
        prefix, prior = raw[12 * start:12 * (i + 1)], commits[start:i + 1]
        probe, = derive_intraday(prefix[-9:-6], "M15", asof_utc=known).candles
        value = _observe_archive_ema(prefix, prior, probe, cutoff=cutoff, decision=known)
        if (value.seed_clock_state != "COMPLETE"
                or (value.long_seed_clock_state == "COMPLETE") != (long[i] == "COMPLETE")):
            raise ValueError("P937_SEED_CLOCK_DRIFT")
        result["clock_eligible"] += 1
        result["paired_clock_eligible"] += int(long[i] == "COMPLETE")
        result["numeric_short"] += int(ema_observation_available(value, cutoff))
        result["zero_tr"] += int(value.status == "ZERO_TR")
        result["paired_numeric"] += int(ema_seed_comparison_available(value, cutoff))
    if (result["numeric_short"] + result["zero_tr"] != result["clock_eligible"]
            or result["paired_numeric"] > min(result["numeric_short"], result["paired_clock_eligible"])):
        raise ValueError("P937_NUMERIC_PARTITION")
    return result


def full_h4_followup(commits, history) -> dict[str, int]:
    """Expand P244 closed-grid coverage to every rooted H4 draft anchor."""
    native = native_visibility(history)
    states = pretrigger_structure(commits, history)
    anchors = anchor_rows(commits, history)
    result = dict.fromkeys(("no_due_slots", "complete_nonempty", "all_due_missing",
                            "partial_grid", "due_slots", "missing_slots"), 0)
    for (decision, _), state, (anchor, _, _) in zip(commits, states, anchors):
        if state != "DRAFT_STRUCTURE":
            continue
        if anchor is None:
            raise ValueError("P938_DRAFT_ANCHOR_MISSING")
        expected = _expected_last_closed(decision, 240) - H4
        span = expected - anchor
        if span < timedelta(0) or span % H4 or span // H4 > 3660 * 6:
            raise ValueError("P938_FOLLOWUP_GRID")
        due = span // H4
        if not due:
            result["no_due_slots"] += 1
            continue
        slots = tuple(anchor + i * H4 for i in range(1, due + 1))
        missing = sum(t not in native or native[t] > decision for t in slots)
        result["due_slots"] += due
        result["missing_slots"] += missing
        result["complete_nonempty" if not missing else
               "all_due_missing" if missing == due else "partial_grid"] += 1
    if (sum(result[k] for k in ("no_due_slots", "complete_nonempty", "all_due_missing", "partial_grid"))
            != states.count("DRAFT_STRUCTURE") or result["missing_slots"] > result["due_slots"]):
        raise ValueError("P938_FOLLOWUP_PARTITION")
    return result


def read_h4_deficit(session: Any, *, now: datetime, m5_pins=None, h4_pin=None) -> dict[str, Any]:
    """Rebuild both authenticated full archives; no writes or authority."""
    from tools.mfx_private_observed_replay_drive import _metadata
    from tools.mfx_p901_m5_full_evidence import (
        MetadataBoundStore, full_pinned_archive, commit_clocks, OBSERVED_PINS,
    )
    from tools.mfx_p910_full_m5_readiness import _validate_raw
    from tools.mfx_p920_full_h4_readiness import (
        H4MetadataStore, H4_ROLLBACK_PIN, full_native_history, full_parity,
        joint_structure_coverage,
    )
    scopes = ("m5_manifests", "m5_chunks", "h4_manifests", "h4_chunks")

    def capture():
        return {key: _metadata(session, key) for key in scopes}

    before = capture()
    ids = [ident for items in before.values() for ident, _ in items]
    if len(ids) != len(set(ids)):
        raise ValueError("P939_CROSS_SCOPE_ID_DRIFT")
    m5 = MetadataBoundStore(session, {"manifest": before["m5_manifests"],
                                     "chunk": before["m5_chunks"]})
    h4 = H4MetadataStore(session, {"manifest": before["h4_manifests"],
                                 "chunk": before["h4_chunks"]})
    raw, proof = full_pinned_archive(m5, now=now,
                                     pins=OBSERVED_PINS if m5_pins is None else m5_pins)
    commits = commit_clocks(m5, now=now)
    _validate_raw(raw, commits)
    history = full_native_history(h4, now=now,
                                  pin=H4_ROLLBACK_PIN if h4_pin is None else h4_pin)
    _, parity = full_parity(raw, history, now=now)
    baseline = joint_structure_coverage(commits, history)
    due = Counter(row[2] for row in expected_slot_states(commits, history))
    late = late_due_partition(commits, history)
    pivots = pivot_input_deficit(commits, history)
    matrix = joint_blocker_matrix(commits, history)
    recovery = probe_recovery(commits, history)
    numeric = joint_numeric_ema(raw, commits, history)
    followup = full_h4_followup(commits, history)
    if (sum(due.values()) != len(commits) or sum(late.values()) != due["LATE"]
            or sum(pivots.values()) != baseline["h4_pivots_insufficient"]
            or matrix["setups"] != baseline["setups"]
            or recovery["original_deficient"] != len(commits) - baseline["h4_draft_structure"]
            or numeric["clock_eligible"] != baseline["m5_joint_h4_structure_and_ema_seed"]):
        raise ValueError("P939_BASELINE_RECONCILIATION")
    report = {
        "status": "FULL_ROOTED_H4_DEFICIT_RESEARCH_NO_SOURCE_ADMISSION",
        "m5_pairs": proof["m5_manifest_chunk_pairs_full_sha_verified"],
        "m5_rows": len(raw), "native_h4_pairs": len(history),
        "native_h4_rows": sum(len(bars) for _, bars in history),
        "baseline_joint_structure": baseline, "due_slot_states": dict(sorted(due.items())),
        "late_due_arrival": late, "anchor_age": anchor_age_summary(commits, history),
        "pivot_input_deficit": pivots, "joint_blockers": matrix, "probe_recovery": recovery,
        "causal_anchor_parity": anchor_parity_coverage(commits, history, parity),
        "joint_numeric_ema": numeric, "h4_followup": followup,
        "publisher_first_known_verified": False, "source_admission": False,
        "native_h4_replacement_authorized": False, "numeric_policy_approved": False,
        "historical_oos_qualified": False, "may_publish_buy_sell": False,
        "may_trade": False, "action": "NO_SIGNAL",
        "provider_price_requests": 0, "drive_writes": 0, "broker_orders": 0,
    }
    if capture() != before:
        raise ValueError("P939_LIVE_METADATA_CHANGED")
    return report


def main() -> None:
    import json
    import os
    from tools.mfx_p920_full_h4_readiness import authorized
    from tools.run_a04_p45_cloud_twelve_data_cache import (
        _drive_auth_info, _require_oauth_cache_folders, _session,
    )
    from tools.run_mfx_v1_manual_drive_six_tf import GetOnlyDriveSession
    if not authorized(dict(os.environ)):
        raise SystemExit("P939_HOSTED_READONLY_GATE_DENIED")
    try:
        auth = _drive_auth_info()
        _require_oauth_cache_folders(auth)
        session = GetOnlyDriveSession(_session(auth))
        report = read_h4_deficit(session, now=datetime.now(UTC))
        report["drive_gets"] = session.get_count
        encoded = json.dumps(report, sort_keys=True)
    except Exception:
        raise RuntimeError("P939_H4_DEFICIT_AUDIT_FAILED_CLOSED") from None
    print("MFX_P939_FULL_H4_DEFICIT_READONLY_RESULT")
    print(encoded)


if __name__ == "__main__":
    main()
