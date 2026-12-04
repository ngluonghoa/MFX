"""Bounded elapsed-deadline ascertainment for verified nested SIM holdouts.

Counts describe conditional observation evidence, not fill latency or an
estimated probability. No parameter selection, source admission or release.
"""
from __future__ import annotations

import hashlib
import json

from mfx_research import p847_sim_holdout_maturity as maturity
from mfx_research import p867_sim_holdout_observation_age as age


_MAX_HORIZON_US = 2**63 - 1


def _horizons(values: tuple) -> tuple:
    if type(values) is not tuple or not 1 <= len(values) <= 8:
        raise ValueError("P877_BOUNDED_HORIZONS")
    if any(type(value) is not int or not 0 < value <= _MAX_HORIZON_US
           for value in values):
        raise ValueError("P877_EXACT_POSITIVE_HORIZON")
    if values != tuple(sorted(set(values))):
        raise ValueError("P877_CANONICAL_HORIZONS")
    return values


def _complete_state(row: dict, horizon: int) -> str:
    lower, upper = row["elapsed_lower_bound_us"], row["elapsed_upper_bound_us"]
    left = row["initial_left_censored"]
    if (type(lower) is not int or lower < 0 or type(left) is not bool
            or (upper is None) != left
            or (upper is not None and (type(upper) is not int or upper < lower))):
        raise ValueError("P878_INVALID_COMPLETION_BOUND")
    if upper is not None and upper <= horizon:
        return "definite_by"
    if lower > horizon:
        return "definite_not_by"
    return "indeterminate"


def _pending_state(row: dict, horizon: int) -> str:
    elapsed = row["observed_pending_age_us"]
    if type(elapsed) is not int or elapsed < 0 or type(row["initial_left_censored"]) is not bool:
        raise ValueError("P879_INVALID_PENDING_AGE")
    # Still pending at the final observed cutoff: completion, if any, is later.
    return "definite_not_by" if elapsed >= horizon else "indeterminate"


_STATES = ("definite_by", "definite_not_by", "indeterminate")


def _state_counts(rows: tuple, horizon: int, classify) -> dict:
    result = dict.fromkeys(_STATES, 0)
    for row in rows:
        count = row["members"]
        if type(count) is not int or count <= 0:
            raise ValueError("P880_INVALID_MULTIPLICITY")
        result[classify(row, horizon)] += count
    return result


def _deadline_rows(windows: tuple, buckets: tuple, horizons: tuple) -> tuple:
    result = []
    for horizon in horizons:
        completed = _state_counts(windows, horizon, _complete_state)
        pending = _state_counts(buckets, horizon, _pending_state)
        total = {key: completed[key] + pending[key] for key in _STATES}
        result.append({"horizon_us": horizon, "completed_observations": completed,
                       "pending_observations": pending, "total": total,
                       "selected": sum(total.values())})
    return tuple(result)


def _axis_rows(timeline: dict, horizons: tuple) -> tuple:
    final = timeline["cutoffs"][-1]
    buckets = final["age_buckets"]
    rows = _deadline_rows(timeline["completion_windows"], buckets, horizons)
    for row in rows:
        if sum(row["pending_observations"].values()) != final["summary"]["pending"]:
            raise ValueError("P881_PENDING_CENSUS")
    return rows


def _parallel_rows(timelines: dict, horizons: tuple) -> dict:
    members = _axis_rows(timelines["memberships"], horizons)
    events = _axis_rows(timelines["distinct_events"], horizons)
    if any(e["selected"] > m["selected"] for m, e in zip(members, events, strict=True)):
        raise ValueError("P881_EVENT_CENSUS")
    return {"memberships": members, "distinct_events": events}


def _group_rows(groups: tuple, paths: dict, times: tuple, horizons: tuple) -> tuple:
    result = []
    for group in groups:
        key = group["group"]
        subset = {member: value for member, value in paths.items() if member[:3] == key}
        final = group["observations"][-1]
        buckets = age._pending_ages(subset, times, len(times) - 1)
        rows = _deadline_rows(group["completion_windows"], buckets, horizons)
        expected_pending = final["summary"]["pending"] if final["present"] else 0
        for row in rows:
            if (sum(row["pending_observations"].values()) != expected_pending
                    or row["selected"] != len(subset)):
                raise ValueError("P882_GROUP_CENSUS")
        result.append({"group": key, "present_at_final_cutoff": final["present"],
                       "historical_selected": len(subset), "horizons": rows})
    return tuple(result)


_COUNT_AXES = ("completed_observations", "pending_observations", "total")


def _check_monotone(rows: tuple) -> None:
    for earlier, later in zip(rows, rows[1:]):
        if earlier["selected"] != later["selected"] or earlier["horizon_us"] >= later["horizon_us"]:
            raise ValueError("P883_HORIZON_INVENTORY")
        for axis in _COUNT_AXES:
            a, b = earlier[axis], later[axis]
            if (a["definite_by"] > b["definite_by"]
                    or a["definite_not_by"] < b["definite_not_by"]
                    or sum(a.values()) != sum(b.values())):
                raise ValueError("P883_HORIZON_MONOTONICITY")


def _reconcile(axes: dict, groups: tuple) -> None:
    for rows in axes.values():
        _check_monotone(rows)
    for group in groups:
        _check_monotone(group["horizons"])
    for i, row in enumerate(axes["memberships"]):
        group_rows = tuple(g["horizons"][i] for g in groups)
        if any(g["horizon_us"] != row["horizon_us"] for g in group_rows):
            raise ValueError("P883_GROUP_HORIZON")
        for axis in _COUNT_AXES:
            for status in _STATES:
                if sum(g[axis][status] for g in group_rows) != row[axis][status]:
                    raise ValueError("P883_GROUP_RECONCILIATION")


def compare_holdout_deadline_bounds(mode, artifacts: tuple, arguments: tuple,
                                    horizons_us: tuple) -> dict:
    horizons = _horizons(horizons_us)
    prior = age.compare_holdout_observation_age(mode, artifacts, arguments)
    times = age._cutoffs(tuple(args[2].end for args in arguments))
    reports = tuple(args[0].holdout_report for args in arguments)
    paths = maturity._member_paths(tuple(maturity._member_index(report) for report in reports))
    axes = _parallel_rows(prior["timelines"], horizons)
    groups = _group_rows(prior["groups"], paths, times, horizons)
    _reconcile(axes, groups)
    return {"schema": "mfx.sim.holdout-deadline-bounds.v1",
            "observation_age_sha256": hashlib.sha256(age._encode_observation_age(prior)).hexdigest(),
            "nodes": prior["nodes"], "horizons_us": horizons, "axes": axes, "groups": groups,
            "horizon_scope": "CALLER_DECLARED_DESCRIPTIVE_NOT_PARAMETER_SELECTION",
            "interpretation": "CONDITIONAL_OBSERVATION_BOUNDS_NOT_ACTUAL_COMPLETION_LATENCY",
            "event_axis": "FIRST_OBSERVED_SELECTION_AND_FIRST_OBSERVED_COMPLETION_ACROSS_LABELS",
            "human_nonexposure_verified": False, "market_oos_verified": False,
            "action": "NO_SIGNAL", "release_ready": False,
            "parameter_selection_authorized": False}


_MAX_DEADLINE_BYTES = 262144


def _encode_deadline_bounds(report: dict) -> bytes:
    data = json.dumps(report, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=True, allow_nan=False).encode("ascii")
    if len(data) > _MAX_DEADLINE_BYTES:
        raise ValueError("P885_DEADLINE_REPORT_TOO_LARGE")
    return data


def export_holdout_deadline_bounds(mode, artifacts: tuple, arguments: tuple,
                                   horizons_us: tuple) -> bytes:
    return _encode_deadline_bounds(
        compare_holdout_deadline_bounds(mode, artifacts, arguments, horizons_us))


def verify_holdout_deadline_bounds(candidate: bytes, mode, artifacts: tuple,
                                   arguments: tuple, horizons_us: tuple) -> bytes:
    if type(candidate) is not bytes or not 0 < len(candidate) <= _MAX_DEADLINE_BYTES:
        raise ValueError("P886_BOUNDED_EXACT_DEADLINE_REPORT")
    _horizons(horizons_us)
    expected = export_holdout_deadline_bounds(mode, artifacts, arguments, horizons_us)
    if candidate != expected:
        raise ValueError("P886_EXACT_DEADLINE_REBUILD")
    return expected
