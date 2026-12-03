"""Cross-run SIM cohort membership diagnostics, not paired performance."""
from __future__ import annotations

from mfx_research.p787_sim_validation_key_transition import _verified_run
from mfx_research.p527_sim_catalog_suite import _fingerprint


def _event_index(report) -> dict:
    rows = {row.event_id: row for row in report.events}
    if len(rows) != len(report.events):
        raise ValueError("P797_DUPLICATE_EVENT")
    return rows


def _namespace(args: tuple) -> tuple:
    freeze, plan = args[1], args[8]
    return freeze.template_sha256, plan.cadence.anchor, plan.stride


def _same_namespace(previous: tuple, current: tuple) -> bool:
    return _namespace(previous) == _namespace(current)


def _event_state(old, new) -> str:
    if old is None:
        return "ADDED_ID"
    if new is None:
        return "REMOVED_ID"
    if old.decision != new.decision:
        return "DECISION_CLOCK_DRIFT"
    if old.fold_index != new.fold_index:
        return "FOLD_DRIFT"
    if old.partition != new.partition:
        return "PARTITION_DRIFT"
    return "RETAINED_ID_SAME_PARTITION"


def _event_changes(previous, current) -> tuple:
    left, right = _event_index(previous), _event_index(current)
    return tuple((identity, _event_state(left.get(identity), right.get(identity)))
                 for identity in sorted(left.keys() | right.keys()))


def _member_index(period, events: dict) -> dict:
    rows = {}
    for row in period.members:
        key = (row.event_id, row.label.label, row.label.role)
        event = events.get(row.event_id)
        if key in rows or event is None or (event.fold_index, event.decision) != (row.fold_index, row.decision):
            raise ValueError("P800_MEMBER_EVENT_BINDING")
        rows[key] = row
    return rows


def _member_state(old, new, event_state: str) -> str:
    if old is None:
        return "ADDED_SELECTED_MEMBER"
    if new is None:
        return "REMOVED_SELECTED_MEMBER"
    if event_state != "RETAINED_ID_SAME_PARTITION":
        return "MEMBER_CONTEXT_CHANGED"
    if old.complete != new.complete:
        return "NOW_COMPLETE" if new.complete else "NOW_UNRESOLVED"
    return "STILL_COMPLETE" if old.complete else "STILL_UNRESOLVED"


def _member_changes(previous: dict, current: dict, event_changes: dict) -> tuple:
    return tuple((key, _member_state(previous.get(key), current.get(key), event_changes[key[0]]))
                 for key in sorted(previous.keys() | current.keys()))


def _counts(changes: tuple, previous_count: int, current_count: int,
            added: str, removed: str) -> dict:
    from collections import Counter
    counts = Counter(state for _, state in changes)
    total = len(changes)
    if total-counts[added] != previous_count or total-counts[removed] != current_count:
        raise ValueError("P802_TRANSITION_CENSUS_DRIFT")
    return dict(sorted(counts.items()))


def _label_summary(changes: tuple) -> tuple:
    from collections import Counter
    rows = {}
    for (_, label, role), state in changes:
        rows.setdefault((label, role), Counter())[state] += 1
    return tuple({"label": key[0], "role": key[1], "counts": dict(sorted(counts.items()))}
                 for key, counts in sorted(rows.items()))


def _changed_opportunities(changes: tuple) -> int:
    return len({key[0] for key, state in changes
                if state not in ("STILL_COMPLETE", "STILL_UNRESOLVED")})


def _period_diagnostics(previous, current, left_overlap, right_overlap, comparable: bool) -> dict:
    left_events, right_events = _event_index(previous), _event_index(current)
    left_members = _member_index(left_overlap, left_events)
    right_members = _member_index(right_overlap, right_events)
    result = {"previous_events": len(left_events), "current_events": len(right_events),
              "previous_members": len(left_members), "current_members": len(right_members)}
    if not comparable:
        return dict(result, event_counts=None, member_counts=None, label_counts=None,
                    changed_unique_opportunities=None, transition_sha256=None)
    events = _event_changes(previous, current)
    members = _member_changes(left_members, right_members, dict(events))
    return dict(result, event_counts=_counts(events, len(left_events), len(right_events),
                                            "ADDED_ID", "REMOVED_ID"),
                member_counts=_counts(members, len(left_members), len(right_members),
                                      "ADDED_SELECTED_MEMBER", "REMOVED_SELECTED_MEMBER"),
                label_counts=_label_summary(members),
                changed_unique_opportunities=_changed_opportunities(members),
                transition_sha256=_fingerprint(("MFX:SIM:COHORT:TRANSITION:V1", events, members)))


def compare_validation_cohorts(mode, previous: bytes, current: bytes,
                               previous_args: tuple, current_args: tuple) -> dict:
    left = _verified_run(mode, previous, previous_args)
    right = _verified_run(mode, current, current_args)
    return _compare_verified_cohorts(left, right, previous_args, current_args)


def _compare_verified_cohorts(left, right, previous_args: tuple, current_args: tuple) -> dict:
    comparable = _same_namespace(previous_args, current_args)
    periods = {}
    for period in ("development", "holdout"):
        periods[period] = _period_diagnostics(
            getattr(previous_args[0], period+"_report"), getattr(current_args[0], period+"_report"),
            getattr(left.overlap, period), getattr(right.overlap, period), comparable)
    return {
        "schema": "mfx.sim.validation-cohort-transition.v1",
        "previous_integrated": left.receipt_sha256, "current_integrated": right.receipt_sha256,
        "same_schedule_namespace": comparable, "periods": periods,
        "interpretation": "SYNTHETIC_ID_OVERLAP_NOT_IDENTICAL_RAW_SOURCE_OR_PAIRED_PERFORMANCE",
        "action": "NO_SIGNAL", "market_oos_verified": False, "release_ready": False,
        "parameter_selection_authorized": False,
    }


def _encode_cohort_report(report: dict) -> bytes:
    import json
    payload = json.dumps(report, sort_keys=True, separators=(",", ":"),
                         ensure_ascii=True, allow_nan=False).encode("ascii")
    if len(payload) > 65536:
        raise ValueError("P806_COHORT_REPORT_TOO_LARGE")
    return payload


def export_validation_cohorts(mode, previous: bytes, current: bytes,
                              previous_args: tuple, current_args: tuple) -> bytes:
    return _encode_cohort_report(compare_validation_cohorts(mode, previous, current,
                                                            previous_args, current_args))


def verify_validation_cohorts(candidate: bytes, mode, previous: bytes, current: bytes,
                              previous_args: tuple, current_args: tuple) -> bytes:
    if type(candidate) is not bytes or not 0 < len(candidate) <= 65536:
        raise ValueError("P806_BOUNDED_EXACT_BYTES")
    expected = export_validation_cohorts(mode, previous, current, previous_args, current_args)
    if candidate != expected:
        raise ValueError("P806_EXACT_COHORT_REBUILD")
    return expected
