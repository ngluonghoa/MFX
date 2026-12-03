"""Read-only comparison of independently rebuilt SIM validation runs."""
from __future__ import annotations

from mfx_research.p767_sim_validation_artifact import (
    _decode_artifact, verify_validation_artifact,
)
from mfx_research.unified_modes import MfxMode


def _verified_pair(mode: MfxMode, previous: bytes, current: bytes,
                   previous_args: tuple, current_args: tuple) -> tuple[dict, dict]:
    """Both inputs must independently match their original evidence."""
    if type(previous_args) is not tuple or type(current_args) is not tuple:
        raise ValueError("P777_EXACT_EVIDENCE_ARGUMENTS")
    left = verify_validation_artifact(previous, mode, *previous_args)
    right = verify_validation_artifact(current, mode, *current_args)
    return _decode_artifact(left), _decode_artifact(right)


def _identity_changes(previous: dict, current: dict) -> dict[str, dict]:
    """Do not confuse equal aggregate counts with equal evidence."""
    return {name: {"previous": digest, "current": current["digests"][name],
                   "changed": digest != current["digests"][name]}
            for name, digest in sorted(previous["digests"].items())}


def _count_changes(previous: dict, current: dict) -> dict[str, dict]:
    if previous.keys() != current.keys():
        raise ValueError("P779_COUNT_INVENTORY_MISMATCH")
    return {key: {"previous": value, "current": current[key],
                  "delta": current[key] - value}
            for key, value in sorted(previous.items())}


def _support_changes(previous: dict, current: dict) -> dict[str, dict]:
    return {period: _count_changes(previous[period + "_support"],
                                   current[period + "_support"])
            for period in ("development", "holdout")}


def _opportunity_changes(previous: dict, current: dict) -> dict[str, dict]:
    return {period: _count_changes(previous[period + "_opportunities"],
                                   current[period + "_opportunities"])
            for period in ("development", "holdout")}


def _caveat_changes(previous: dict, current: dict) -> dict[str, dict]:
    left, right = previous["support_caveats"], current["support_caveats"]
    result = {}
    for flag in sorted(left.keys() | right.keys()):
        old, new = left.get(flag, 0), right.get(flag, 0)
        status = "NEW" if not old else "RESOLVED" if not new else "PERSISTENT"
        result[flag] = {"previous": old, "current": new, "delta": new - old,
                        "status": status}
    return result


def _fraction(numerator: int, denominator: int) -> tuple[int, int] | None:
    if not 0 <= numerator <= denominator:
        raise ValueError("P782_INVALID_RATE_COUNTS")
    return (numerator, denominator) if denominator else None


def _support_rates(previous: dict, current: dict) -> dict[str, dict]:
    return {period: {
        "previous": _fraction(previous[period + "_support"]["MATCHED"], previous["key_count"]),
        "current": _fraction(current[period + "_support"]["MATCHED"], current["key_count"]),
    } for period in ("development", "holdout")}


def _period_rates(counts: dict) -> dict[str, tuple[int, int] | None]:
    return {
        "completion": _fraction(counts["unique_complete"], counts["unique_selected"]),
        "multi_label": _fraction(counts["multi_label_events"], counts["unique_selected"]),
        "opposing": _fraction(counts["opposing_selected_events"], counts["unique_selected"]),
        "largest_component": _fraction(counts["largest_component"], counts["unique_selected"]),
    }


def _overlap_rates(previous: dict, current: dict) -> dict[str, dict]:
    return {period: {"previous": _period_rates(previous[period + "_opportunities"]),
                     "current": _period_rates(current[period + "_opportunities"])}
            for period in ("development", "holdout")}


def compare_validation_runs(mode: MfxMode, previous: bytes, current: bytes,
                            previous_args: tuple, current_args: tuple) -> dict:
    left, right = _verified_pair(mode, previous, current, previous_args, current_args)
    return _compare_verified_artifacts(left, right, previous == current)


def _compare_verified_artifacts(left: dict, right: dict, same: bool) -> dict:
    return {
        "schema": "mfx.sim.validation-transition.v1",
        "mode": "VALIDATION", "scope": "SYNTHETIC_DESCRIPTIVE_ONLY_NO_RANKING",
        "same_artifact": same,
        "identities": _identity_changes(left, right),
        "support_changes": _support_changes(left, right),
        "opportunity_changes": _opportunity_changes(left, right),
        "caveat_changes": _caveat_changes(left, right),
        "support_rates": _support_rates(left, right),
        "overlap_rates": _overlap_rates(left, right),
        "overlap_interpretation": "NOT_INDEPENDENT_SAMPLE_SIZE",
        "caveat_interpretation": "AGGREGATE_FLAG_ABSENCE_NOT_SAME_COHORT_RESOLUTION",
        "comparison_interpretation": "NOT_PAIRED_PERFORMANCE_OR_PARAMETER_SELECTION",
        "action": "NO_SIGNAL", "market_oos_verified": False, "release_ready": False,
        "parameter_selection_authorized": False,
    }


def _encode_transition(report: dict) -> bytes:
    import json
    encoded = json.dumps(report, sort_keys=True, separators=(",", ":"),
                         ensure_ascii=True, allow_nan=False).encode("ascii")
    if len(encoded) > 32768:
        raise ValueError("P785_TRANSITION_TOO_LARGE")
    return encoded


def export_validation_transition(mode: MfxMode, previous: bytes, current: bytes,
                                 previous_args: tuple, current_args: tuple) -> bytes:
    return _encode_transition(compare_validation_runs(mode, previous, current,
                                                      previous_args, current_args))


def verify_validation_transition(candidate: bytes, mode: MfxMode, previous: bytes,
                                 current: bytes, previous_args: tuple,
                                 current_args: tuple) -> bytes:
    if type(candidate) is not bytes or not 0 < len(candidate) <= 32768:
        raise ValueError("P786_BOUNDED_EXACT_BYTES")
    expected = export_validation_transition(mode, previous, current, previous_args, current_args)
    if candidate != expected:
        raise ValueError("P786_EXACT_TRANSITION_REBUILD_MISMATCH")
    return expected
