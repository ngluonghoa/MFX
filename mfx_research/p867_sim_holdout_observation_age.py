"""Elapsed observation time of nested synthetic holdout cohorts, never fill time."""
from __future__ import annotations

from collections import Counter
from datetime import datetime, timedelta
import hashlib
import json

from mfx_research import p847_sim_holdout_maturity as maturity
from mfx_research import p857_sim_holdout_progress as progress


def _cutoffs(values: tuple) -> tuple:
    if not 2 <= len(values) <= 8:
        raise ValueError("P867_CUTOFF_COUNT")
    for value in values:
        if not isinstance(value, datetime) or value.utcoffset() != timedelta(0):
            raise ValueError("P867_UTC_CUTOFF")
    if any(a >= b for a, b in zip(values, values[1:])):
        raise ValueError("P867_CUTOFF_ORDER")
    return values


def _elapsed(left: datetime, right: datetime) -> int:
    delta = right - left
    if delta < timedelta(0):
        raise ValueError("P867_NEGATIVE_ELAPSED")
    return (delta.days * 86400 + delta.seconds) * 1000000 + delta.microseconds

def _pending_ages(paths: dict, times: tuple, position: int) -> tuple:
    expected = progress._stock(paths, position, len(times))["pending"]
    counts = Counter(first for first, done in paths.values()
                     if first <= position and (done is None or done > position))
    if sum(counts.values()) != expected:
        raise ValueError("P868_PENDING_CENSUS")
    return tuple({"first_selected_position": first,
                  "observed_pending_age_us": _elapsed(times[first], times[position]),
                  "members": count, "initial_left_censored": first == 0}
                 for first, count in sorted(counts.items()))

def _age_summary(rows: tuple) -> dict:
    count = sum(row["members"] for row in rows)
    total = sum(row["members"] * row["observed_pending_age_us"] for row in rows)
    oldest = max((row["observed_pending_age_us"] for row in rows), default=None)
    return {"pending": count, "total_observed_age_us": total,
            "oldest_observed_age_us": oldest,
            "mean_observed_age_us": None if not count else {
                "numerator": total, "denominator": count},
            "left_censored_members": sum(row["members"] for row in rows
                                         if row["initial_left_censored"])}

def _completion_windows(paths: dict, times: tuple) -> tuple:
    progress._stock(paths, 0, len(times))
    counts = Counter((first, done) for first, done in paths.values() if done is not None)
    rows = []
    for (first, done), count in sorted(counts.items()):
        upper = None if first == 0 else _elapsed(times[first - 1], times[done])
        lower = 0 if done == first else _elapsed(times[first], times[done - 1])
        rows.append({"first_selected_position": first, "first_complete_position": done,
                     "members": count, "elapsed_lower_bound_us": lower,
                     "elapsed_upper_bound_us": upper,
                     "initial_left_censored": first == 0})
    return tuple(rows)

def _interval_exposure(paths: dict, times: tuple) -> tuple:
    progress._stock(paths, 0, len(times))
    rows = []
    for i in range(1, len(times)):
        duration = _elapsed(times[i - 1], times[i])
        retained = sum(first < i and (done is None or done > i)
                       for first, done in paths.values())
        cleared = sum(first < i == done for first, done in paths.values())
        incoming = sum(first == i for first, _ in paths.values())
        rows.append({"position": i, "interval_us": duration,
                     "retained_pending": retained, "previous_pending_completed": cleared,
                     "new_selections": incoming,
                     "exposure_lower_member_us": retained * duration,
                     "exposure_upper_member_us": (retained + cleared + incoming) * duration})
    return tuple(rows)

def _timeline(paths: dict, times: tuple) -> dict:
    rows = tuple({"position": i, "cutoff_utc": clock.isoformat(),
                  "age_buckets": buckets, "summary": _age_summary(buckets)}
                 for i, clock in enumerate(times)
                 for buckets in (_pending_ages(paths, times, i),))
    intervals = _interval_exposure(paths, times)
    return {"cutoffs": rows, "completion_windows": _completion_windows(paths, times),
            "interval_exposure": intervals,
            "total_exposure_lower_member_us": sum(r["exposure_lower_member_us"] for r in intervals),
            "total_exposure_upper_member_us": sum(r["exposure_upper_member_us"] for r in intervals),
            "observed_duration_us": _elapsed(times[0], times[-1])}


def _parallel_timeline(paths: dict, times: tuple) -> dict:
    return {"memberships": _timeline(paths, times),
            "distinct_events": _timeline(maturity._unique_event_paths(paths), times)}

def _group_age(paths: dict, times: tuple, group_progress: tuple) -> tuple:
    rows = []
    for group in group_progress:
        key = group["group"]
        subset = {member: path for member, path in paths.items() if member[:3] == key}
        timeline = _timeline(subset, times)
        observations = []
        for row, state in zip(timeline["cutoffs"], group["observations"], strict=True):
            if not state["present"] and row["summary"]["pending"]:
                raise ValueError("P873_ABSENT_GROUP_PENDING")
            observations.append({"position": row["position"], "present": state["present"],
                                 "summary": row["summary"] if state["present"] else None})
        rows.append({"group": key, "observations": tuple(observations),
                     "completion_windows": timeline["completion_windows"],
                     "interval_exposure": timeline["interval_exposure"]})
    return tuple(rows)

def _reconcile_axis(timeline: dict, flows: tuple, axis: str) -> None:
    for row, flow in zip(timeline["cutoffs"], flows, strict=True):
        if row["position"] != flow["position"] or row["summary"]["pending"] != flow[axis]["stock"]["pending"]:
            raise ValueError("P874_PENDING_RECONCILIATION")
    for interval, flow in zip(timeline["interval_exposure"], flows[1:], strict=True):
        stock = flow[axis]
        if (interval["previous_pending_completed"] != stock["prior_completed"]
                or interval["retained_pending"] + stock["prior_completed"] != stock["prior_pending"]
                or interval["new_selections"] != stock["new_immediate"] + stock["new_pending"]):
            raise ValueError("P874_INTERVAL_RECONCILIATION")
    if sum(r["members"] for r in timeline["completion_windows"]) != flows[-1][axis]["stock"]["complete"]:
        raise ValueError("P874_COMPLETION_RECONCILIATION")


def _reconcile_groups(timeline: dict, groups: tuple) -> None:
    for i, row in enumerate(timeline["cutoffs"]):
        summaries = [g["observations"][i]["summary"] for g in groups if g["observations"][i]["present"]]
        for field in ("pending", "total_observed_age_us", "left_censored_members"):
            if sum(s[field] for s in summaries) != row["summary"][field]:
                raise ValueError("P874_GROUP_RECONCILIATION")
    for i, interval in enumerate(timeline["interval_exposure"]):
        for field in ("exposure_lower_member_us", "exposure_upper_member_us"):
            if sum(g["interval_exposure"][i][field] for g in groups) != interval[field]:
                raise ValueError("P874_GROUP_EXPOSURE_RECONCILIATION")

def compare_holdout_observation_age(mode, artifacts: tuple, arguments: tuple) -> dict:
    prior = progress.compare_holdout_progress(mode, artifacts, arguments)
    times = _cutoffs(tuple(args[2].end for args in arguments))
    reports = tuple(args[0].holdout_report for args in arguments)
    paths = maturity._member_paths(tuple(maturity._member_index(report) for report in reports))
    timelines = _parallel_timeline(paths, times)
    groups = _group_age(paths, times, prior["group_progress"])
    for axis, timeline in timelines.items():
        _reconcile_axis(timeline, prior["cutoff_flows"], axis)
    _reconcile_groups(timelines["memberships"], groups)
    return {"schema": "mfx.sim.holdout-observation-age.v1",
            "progress_sha256": hashlib.sha256(progress._encode_progress(prior)).hexdigest(),
            "nodes": prior["nodes"], "timelines": timelines, "groups": groups,
            "elapsed_unit": "INTEGER_MICROSECONDS",
            "interpretation": "OBSERVED_AGE_AND_CONDITIONAL_MONOTONE_PATH_BOUNDS_NOT_ACTUAL_LATENCY",
            "exposure_interpretation": "SYNTHETIC_MEMBER_TIME_NOT_CAPITAL_OR_MARKET_EXPOSURE",
            "human_nonexposure_verified": False, "action": "NO_SIGNAL",
            "market_oos_verified": False, "release_ready": False,
            "parameter_selection_authorized": False}

_MAX_AGE_BYTES = 262144


def _encode_observation_age(report: dict) -> bytes:
    data = json.dumps(report, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=True, allow_nan=False).encode("ascii")
    if len(data) > _MAX_AGE_BYTES:
        raise ValueError("P876_OBSERVATION_AGE_TOO_LARGE")
    return data


def export_holdout_observation_age(mode, artifacts: tuple, arguments: tuple) -> bytes:
    return _encode_observation_age(compare_holdout_observation_age(mode, artifacts, arguments))


def verify_holdout_observation_age(candidate: bytes, mode, artifacts: tuple, arguments: tuple) -> bytes:
    if type(candidate) is not bytes or not 0 < len(candidate) <= _MAX_AGE_BYTES:
        raise ValueError("P876_BOUNDED_EXACT_AGE")
    expected = export_holdout_observation_age(mode, artifacts, arguments)
    if candidate != expected:
        raise ValueError("P876_EXACT_AGE_REBUILD")
    return expected
