"""Read-only Validation-mode exchange of verified synthetic evidence, never a signal."""
from __future__ import annotations

from collections import Counter
import json
from re import fullmatch
from typing import Any

from mfx_research.p757_sim_integrated_validation import (
    SimIntegratedValidation, compute_integrated_validation,
)
from mfx_research.unified_modes import MfxMode, require_candidate_mode


def require_validation_artifact_mode(mode: MfxMode) -> None:
    """Research may compute candidates; only Validation may export this contract."""
    require_candidate_mode(mode)
    if mode is not MfxMode.VALIDATION:
        raise ValueError("P767_VALIDATION_MODE_REQUIRED")


def _identities(report: SimIntegratedValidation) -> dict[str, str]:
    """Bind every report, not just the outer seal."""
    values = {"evidence": report.evidence_sha256, "integrated": report.receipt_sha256,
              "comparison": report.comparison.receipt_sha256,
              "sensitivity": report.sensitivity.receipt_sha256,
              "magnitude": report.magnitude.receipt_sha256,
              "overlap": report.overlap.receipt_sha256}
    if any(type(v) is not str or not fullmatch(r"[0-9a-f]{64}", v) for v in values.values()):
        raise ValueError("P768_EXACT_EVIDENCE_DIGESTS")
    return values


_SUPPORT = ("ABSENT", "EMPTY", "MATCHED", "UNRESOLVED_ONLY")


def _support_inventory(report: SimIntegratedValidation, period: str) -> dict[str, int]:
    if period not in ("development", "holdout"):
        raise ValueError("P769_EXACT_PERIOD")
    counts = Counter(getattr(r.support, period + "_status") for r in report.key_rows)
    if not set(counts) <= set(_SUPPORT):
        raise ValueError("P769_UNKNOWN_SUPPORT")
    return {name: counts[name] for name in _SUPPORT}


_OPPORTUNITY_FIELDS = ("selected_members", "complete_members", "unique_selected", "unique_complete",
                       "multi_label_events", "opposing_selected_events", "component_count",
                       "largest_component")


def _opportunity_inventory(report: SimIntegratedValidation, period: str) -> dict[str, int]:
    if period not in ("development", "holdout"):
        raise ValueError("P770_EXACT_PERIOD")
    concentration = getattr(report.overlap, period).concentration
    values = {name: getattr(concentration, name) for name in _OPPORTUNITY_FIELDS}
    if any(type(v) is not int or v < 0 for v in values.values()):
        raise ValueError("P770_NONNEGATIVE_COUNTS")
    if (values["unique_complete"] > values["unique_selected"]
            or values["complete_members"] > values["selected_members"]
            or values["unique_selected"] > values["selected_members"]
            or values["unique_complete"] > values["complete_members"]
            or any(values[k] > values["unique_selected"] for k in
                   ("multi_label_events", "opposing_selected_events", "component_count", "largest_component"))):
        raise ValueError("P770_OPPORTUNITY_CONSERVATION")
    return values


def _caveat_inventory(report: SimIntegratedValidation) -> dict[str, int]:
    counts = Counter(flag for row in report.key_rows for flag in row.support_caveats)
    return dict(sorted(counts.items()))


_SCHEMA = "mfx.sim.validation-artifact.v1"


def _manifest(report: SimIntegratedValidation) -> dict[str, object]:
    if (type(report) is not SimIntegratedValidation or report.action != "NO_SIGNAL"
            or report.parameter_selection_authorized is not False
            or report.market_oos_verified is not False or report.release_ready is not False):
        raise ValueError("P772_NO_VALIDATION_RELEASE_AUTHORITY")
    return {
        "schema": _SCHEMA, "mode": "VALIDATION",
        "scope": "SYNTHETIC_DESCRIPTIVE_ONLY_NO_RANKING",
        "digests": _identities(report),
        "key_count": len(report.key_rows), "label_count": len(report.label_rows),
        "development_support": _support_inventory(report, "development"),
        "holdout_support": _support_inventory(report, "holdout"),
        "development_opportunities": _opportunity_inventory(report, "development"),
        "holdout_opportunities": _opportunity_inventory(report, "holdout"),
        "support_caveats": _caveat_inventory(report),
        "overlap_interpretation": "NOT_INDEPENDENT_SAMPLE_SIZE",
        "magnitude_interpretation": "MID_DISPLACEMENT_NOT_PNL",
        "action": "NO_SIGNAL", "market_oos_verified": False, "release_ready": False,
        "parameter_selection_authorized": False,
    }


_MAX_ARTIFACT_BYTES = 16_384


def _encode_artifact(manifest: dict[str, object]) -> bytes:
    encoded = json.dumps(manifest, sort_keys=True, separators=(",", ":"),
                         ensure_ascii=True, allow_nan=False).encode("ascii")
    if len(encoded) > _MAX_ARTIFACT_BYTES:
        raise ValueError("P773_ARTIFACT_TOO_LARGE")
    return encoded


def _decode_artifact(payload: bytes) -> dict[str, object]:
    if type(payload) is not bytes or not 0 < len(payload) <= _MAX_ARTIFACT_BYTES:
        raise ValueError("P774_BOUNDED_EXACT_BYTES")
    try:
        manifest = json.loads(payload.decode("ascii"))
        if type(manifest) is not dict or manifest.get("schema") != _SCHEMA:
            raise ValueError("P774_SCHEMA")
        if _encode_artifact(manifest) != payload:
            raise ValueError("P774_NONCANONICAL")
    except (UnicodeError, ValueError, RecursionError) as exc:
        raise ValueError("P774_INVALID_ARTIFACT") from exc
    return manifest


def run_validation_artifact(mode: MfxMode, *args: Any) -> bytes:
    """Compute from the exact upstream evidence arguments; no imported report trust."""
    require_validation_artifact_mode(mode)
    return _encode_artifact(_manifest(compute_integrated_validation(*args)))


def verify_validation_artifact(candidate: bytes, mode: MfxMode, *args: Any) -> bytes:
    """Recompute from evidence; syntax and claimed digests alone confer no trust."""
    require_validation_artifact_mode(mode)
    _decode_artifact(candidate)
    expected = run_validation_artifact(mode, *args)
    if candidate != expected:
        raise ValueError("P776_EXACT_ARTIFACT_REBUILD_MISMATCH")
    return expected
