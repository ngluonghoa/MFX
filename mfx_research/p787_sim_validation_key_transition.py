"""Key-local diagnostic changes between separately verified synthetic runs."""
from __future__ import annotations

from mfx_research.p757_sim_integrated_validation import compute_integrated_validation
from mfx_research.p767_sim_validation_artifact import (
    _decode_artifact, _encode_artifact, _manifest, require_validation_artifact_mode,
)


def _verified_run(mode, candidate: bytes, args: tuple):
    """Rebuild once and bind the full report to its exact aggregate artifact."""
    require_validation_artifact_mode(mode)
    _decode_artifact(candidate)
    if type(args) is not tuple or len(args) != 14:
        raise ValueError("P787_EXACT_RUN_ARGUMENTS")
    report = compute_integrated_validation(*args)
    if candidate != _encode_artifact(_manifest(report)):
        raise ValueError("P787_EXACT_ARTIFACT_BINDING")
    return report


def _run_scope(args: tuple) -> dict:
    evidence, freeze = args[:2]
    return {
        "freeze": freeze.receipt_sha256,
        "development_archive": freeze.development_archive_sha256,
        "development_design": freeze.development_design_sha256,
        "development_schedule": freeze.development_plan_sha256,
        "template": freeze.template_sha256,
        "holdout_window": freeze.window.window_sha256,
        "holdout_archive": evidence.later_archive_sha256,
        "holdout_schedule": evidence.holdout_plan_sha256,
    }


def _scope_changes(previous: tuple, current: tuple) -> dict:
    left, right = _run_scope(previous), _run_scope(current)
    return {name: {"previous": value, "current": right[name], "same": value == right[name]}
            for name, value in sorted(left.items())}


def _key_index(rows: tuple) -> dict:
    result = {row.key: row for row in rows}
    if len(result) != len(rows):
        raise ValueError("P789_DUPLICATE_KEY")
    return result


def _key_pairs(previous: tuple, current: tuple) -> tuple:
    left, right = _key_index(previous), _key_index(current)
    roles = {}
    for key in (*left, *right):
        if roles.setdefault(key.label, key.role) != key.role:
            raise ValueError("P789_LABEL_ROLE_DRIFT")
    return tuple((key, left.get(key), right.get(key)) for key in sorted(left.keys() | right.keys()))


def _period_support(row, period: str) -> str:
    return "NOT_IN_RUN" if row is None else getattr(row.support, period + "_status")


def _support_pair(previous, current) -> dict:
    return {period: {"previous": _period_support(previous, period),
                     "current": _period_support(current, period)}
            for period in ("development", "holdout")}


_COUNT_FIELDS = ("selected", "matched", "unresolved", "positive", "negative", "flat",
                 "supported_folds")


def _period_counts(row, period: str) -> dict | None:
    counts = None if row is None else getattr(row.support, period)
    if counts is None:
        return None
    return {name: getattr(counts, name) for name in _COUNT_FIELDS}


def _count_pair(previous, current) -> dict:
    result = {}
    for period in ("development", "holdout"):
        old, new = _period_counts(previous, period), _period_counts(current, period)
        delta = None if old is None or new is None else {k: new[k] - v for k, v in old.items()}
        result[period] = {"previous": old, "current": new, "delta": delta}
    return result


def _fraction_pair(old, new) -> dict:
    from fractions import Fraction
    def pair(value):
        return None if value is None else (value.numerator, value.denominator)
    delta = None
    if old is not None and new is not None:
        delta = pair(Fraction(new.numerator, new.denominator) -
                     Fraction(old.numerator, old.denominator))
    return {"previous": pair(old), "current": pair(new), "delta": delta}


def _frequency_pair(previous, current) -> dict:
    return _fraction_pair(None if previous is None else previous.frequency_delta,
                          None if current is None else current.frequency_delta)


def _magnitude_pair(previous, current) -> dict:
    old = None if previous is None else previous.magnitude
    new = None if current is None else current.magnitude
    return {metric: _fraction_pair(None if old is None else getattr(old, metric),
                                   None if new is None else getattr(new, metric))
            for metric in ("mean_delta", "median_delta")}


def _caveat_pair(previous, current) -> dict:
    old = None if previous is None else tuple(sorted(previous.support_caveats))
    new = None if current is None else tuple(sorted(current.support_caveats))
    change = None
    if old is not None and new is not None:
        change = {"added": tuple(sorted(set(new) - set(old))),
                  "absent_now": tuple(sorted(set(old) - set(new))),
                  "persistent": tuple(sorted(set(old) & set(new)))}
    return {"previous": old, "current": new, "change": change,
            "previous_deletion": None if previous is None else previous.deletion_stability.status,
            "current_deletion": None if current is None else current.deletion_stability.status}


def compare_validation_keys(mode, previous: bytes, current: bytes,
                            previous_args: tuple, current_args: tuple) -> dict:
    left = _verified_run(mode, previous, previous_args)
    right = _verified_run(mode, current, current_args)
    return _compare_verified_keys(left, right, previous_args, current_args)


def _compare_verified_keys(left, right, previous_args: tuple, current_args: tuple) -> dict:
    rows = []
    for key, old, new in _key_pairs(left.key_rows, right.key_rows):
        rows.append({"key": (key.label, key.role, key.horizon),
                     "support": _support_pair(old, new), "counts": _count_pair(old, new),
                     "frequency": _frequency_pair(old, new), "magnitude": _magnitude_pair(old, new),
                     "caveats": _caveat_pair(old, new)})
    return {
        "schema": "mfx.sim.validation-key-transition.v1",
        "previous_integrated": left.receipt_sha256, "current_integrated": right.receipt_sha256,
        "scope_changes": _scope_changes(previous_args, current_args),
        "rows": tuple(rows), "interpretation": "DESCRIPTIVE_UNPAIRED_MID_ONLY_NOT_PNL",
        "caveat_interpretation": "ABSENT_FLAG_NOT_PROOF_OF_RESOLUTION",
        "action": "NO_SIGNAL", "market_oos_verified": False, "release_ready": False,
        "parameter_selection_authorized": False,
    }


def _encode_key_report(report: dict) -> bytes:
    import json
    payload = json.dumps(report, sort_keys=True, separators=(",", ":"),
                         ensure_ascii=True, allow_nan=False).encode("ascii")
    if len(payload) > 524288:
        raise ValueError("P796_KEY_REPORT_TOO_LARGE")
    return payload


def export_validation_keys(mode, previous: bytes, current: bytes,
                           previous_args: tuple, current_args: tuple) -> bytes:
    return _encode_key_report(compare_validation_keys(mode, previous, current,
                                                      previous_args, current_args))


def verify_validation_keys(candidate: bytes, mode, previous: bytes, current: bytes,
                           previous_args: tuple, current_args: tuple) -> bytes:
    if type(candidate) is not bytes or not 0 < len(candidate) <= 524288:
        raise ValueError("P796_BOUNDED_EXACT_BYTES")
    expected = export_validation_keys(mode, previous, current, previous_args, current_args)
    if candidate != expected:
        raise ValueError("P796_EXACT_KEY_REBUILD")
    return expected
