"""Deterministic human review of independently rebuilt SIM Validation evidence."""
from __future__ import annotations

import json
from hashlib import sha256
from re import fullmatch

from mfx_research.p807_sim_validation_bundle import verify_validation_bundle


def _verified_bundle(candidate: bytes, mode, previous: bytes, current: bytes,
                     previous_args: tuple, current_args: tuple) -> dict:
    exact = verify_validation_bundle(candidate, mode, previous, current,
                                     previous_args, current_args)
    report = json.loads(exact)
    if (report["schema"] != "mfx.sim.validation-comparison-bundle.v1"
            or report["action"] != "NO_SIGNAL"
            or report["market_oos_verified"] is not False
            or report["release_ready"] is not False
            or report["parameter_selection_authorized"] is not False):
        raise ValueError("P817_REVIEW_AUTHORITY")
    return report
