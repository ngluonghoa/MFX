"""Strict nested synthetic holdout extension, not proof of human non-exposure."""
from __future__ import annotations

from collections import Counter
import json

from mfx_research.p035_owner_proposal_intake import _same_typed_receipt
from mfx_research.p627_sim_m5_archive_replay import _seal_archive, _require_archive_extension
from mfx_research import p827_sim_validation_series as series

_FIXED = ("development_archive_sha256", "development_report_sha256",
          "development_design_sha256", "development_plan_sha256", "template_sha256", "first_index")


def _fixed_scope(left: tuple, right: tuple) -> None:
    old, new = left[2], right[2]
    if (old.frozen_at != new.frozen_at or old.start != new.start
            or new.end <= old.end):
        raise ValueError("P837_STRICT_NESTED_HOLDOUT_CLOCK")
    if (any(getattr(left[1], name) != getattr(right[1], name) for name in _FIXED)
            or not _same_typed_receipt(left[3:12], right[3:12])):
        raise ValueError("P837_FIXED_DEVELOPMENT_SCOPE")


def _archive_link(left: tuple, right: tuple) -> None:
    old, new = _seal_archive(left[12]), _seal_archive(right[12])
    _require_archive_extension(old, new)
    if (old.decision != left[2].end or new.decision != right[2].end
            or len(new.bars) <= len(old.bars)):
        raise ValueError("P838_EXACT_GROWING_ARCHIVE")


def _input_link(left: tuple, right: tuple) -> None:
    old, new = left[13], right[13]
    if (len(old) != left[1].event_count or len(new) != right[1].event_count
            or not _same_typed_receipt(new[:len(old)], old)):
        raise ValueError("P839_EXACT_HOLDOUT_INPUT_PREFIX")
    if any(item.decision < left[2].end for item in new[len(old):]):
        raise ValueError("P839_RETROACTIVE_HOLDOUT_INPUT")


def _event_link(old, new, previous_end) -> tuple:
    prior, current = old.events, new.events
    if len(current) < len(prior):
        raise ValueError("P840_EVENT_CENSUS_REMOVED")
    for a, b in zip(prior, current):
        if (a.fold_index, a.event_id, a.decision) != (b.fold_index, b.event_id, b.decision):
            raise ValueError("P840_EVENT_IDENTITY_DRIFT")
        if a.partition == "VALIDATION" and b.partition != "VALIDATION":
            raise ValueError("P840_COMPLETE_EVENT_REGRESSION")
    if any(row.decision < previous_end for row in current[len(prior):]):
        raise ValueError("P840_RETROACTIVE_EVENT")
    return tuple(zip(prior, current))


def _label_link(old, new) -> None:
    def index(rows):
        result = {(r.fold_index, r.event_id, r.label): r for r in rows}
        if len(result) != len(rows):
            raise ValueError("P841_DUPLICATE_LABEL")
        return result
    prior, current = index(old.labels), index(new.labels)
    old_events = {(e.fold_index, e.event_id) for e in old.events}
    if (not prior.keys() <= current.keys()
            or any(k[:2] in old_events for k in current.keys() - prior.keys())):
        raise ValueError("P841_HISTORICAL_LABEL_CENSUS")
    for key, a in prior.items():
        b = current[key]
        if ((a.decision, a.role, a.state) != (b.decision, b.role, b.state)
                or len(a.signed_mid) != len(b.signed_mid)):
            raise ValueError("P841_HISTORICAL_LABEL_STATE")
        if any(x is not None and not _same_typed_receipt(x, y)
               for x, y in zip(a.signed_mid, b.signed_mid)):
            raise ValueError("P841_COMPLETE_OUTCOME_CHANGED")


def _cohort_link(old, new) -> dict:
    def index(rows):
        result = {(r.fold_index, r.label, r.role): r for r in rows}
        if len(result) != len(rows):
            raise ValueError("P842_DUPLICATE_COHORT")
        return result
    prior, current = index(old.cohorts), index(new.cohorts)
    if not prior.keys() <= current.keys():
        raise ValueError("P842_COHORT_REMOVED")
    for key, a in prior.items():
        b = current[key]
        if (b.selected[:len(a.selected)] != a.selected
                or b.overlap_excluded[:len(a.overlap_excluded)] != a.overlap_excluded
                or not set(a.complete) <= set(b.complete)):
            raise ValueError("P842_HISTORICAL_COHORT_CHANGED")
    old_complete = {(k, event) for k, row in prior.items() for event in row.complete}
    new_complete = {(k, event) for k, row in current.items() for event in row.complete}
    added = new_complete - old_complete
    return {"new_complete_memberships": len(added),
            "new_complete_unique_events": len({event for _, event in added})}


def _partition_summary(pairs: tuple, added: tuple) -> dict:
    changes = Counter((a.partition, b.partition) for a, b in pairs)
    appended = Counter(row.partition for row in added)
    return {"retained_events": len(pairs), "appended_events": len(added),
            "partition_transitions": tuple({"before": a, "after": b, "count": n}
                                           for (a,b), n in sorted(changes.items())),
            "appended_partitions": dict(sorted(appended.items()))}


def _link(left: tuple, right: tuple) -> dict:
    _fixed_scope(left, right)
    _archive_link(left, right)
    _input_link(left, right)
    old, new = left[0].holdout_report, right[0].holdout_report
    pairs = _event_link(old, new, left[2].end)
    _label_link(old, new)
    cohorts = _cohort_link(old, new)
    return {"events": _partition_summary(pairs, new.events[len(old.events):]),
            "cohorts": cohorts,
            "previous_end_utc": left[2].end.isoformat(),
            "current_end_utc": right[2].end.isoformat()}


def _verified_links(mode, artifacts: tuple, arguments: tuple) -> tuple:
    rebuilt = series._rebuild_series(mode, artifacts, arguments)
    nodes = series._nodes(artifacts, arguments, rebuilt)
    links = tuple(_link(left, right) for left, right in zip(arguments, arguments[1:]))
    return nodes, links


def compare_holdout_extension(mode, artifacts: tuple, arguments: tuple) -> dict:
    """Require a strictly growing fixed-origin synthetic holdout, not arbitrary comparisons."""
    nodes, links = _verified_links(mode, artifacts, arguments)
    return {"schema": "mfx.sim.holdout-extension.v1", "nodes": nodes, "links": links,
            "clock_interpretation": "VERIFIED_SYNTHETIC_NESTED_CUTOFFS_ONLY",
            "count_interpretation": "EDGE_LOCAL_COUNTS_NOT_POOLED_INDEPENDENT_SAMPLES",
            "human_nonexposure_verified": False, "action": "NO_SIGNAL",
            "market_oos_verified": False, "release_ready": False,
            "parameter_selection_authorized": False}


_MAX_EXTENSION_BYTES = 262144


def _encode_extension(report: dict) -> bytes:
    payload = json.dumps(report,sort_keys=True,separators=(",",":"),
                         ensure_ascii=True,allow_nan=False).encode("ascii")
    if len(payload)>_MAX_EXTENSION_BYTES:
        raise ValueError("P846_EXTENSION_TOO_LARGE")
    return payload


def export_holdout_extension(mode, artifacts: tuple, arguments: tuple) -> bytes:
    return _encode_extension(compare_holdout_extension(mode,artifacts,arguments))


def verify_holdout_extension(candidate: bytes, mode, artifacts: tuple, arguments: tuple) -> bytes:
    if type(candidate) is not bytes or not 0<len(candidate)<=_MAX_EXTENSION_BYTES:
        raise ValueError("P846_BOUNDED_EXACT_EXTENSION")
    expected=export_holdout_extension(mode,artifacts,arguments)
    if candidate!=expected:
        raise ValueError("P846_EXACT_EXTENSION_REBUILD")
    return expected
