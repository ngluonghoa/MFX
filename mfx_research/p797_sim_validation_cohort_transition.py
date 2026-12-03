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
