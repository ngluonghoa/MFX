"""Longitudinal selected-cohort evidence on strict nested synthetic holdouts."""
from __future__ import annotations

from collections import Counter
import json

from mfx_research import p837_sim_holdout_extension as extension


def _event_index(report) -> dict:
    rows = {(r.fold_index, r.event_id): r.decision for r in report.events}
    if len(rows) != len(report.events):
        raise ValueError("P847_DUPLICATE_EVENT")
    return rows


def _event_origins(reports: tuple) -> dict:
    first, prior = {}, {}
    for position, report in enumerate(reports):
        current = _event_index(report)
        if not prior.keys() <= current.keys():
            raise ValueError("P847_REMOVED_EVENT")
        for key, clock in current.items():
            if key in prior and prior[key] != clock:
                raise ValueError("P847_CHANGED_EVENT_CLOCK")
            first.setdefault(key, position)
        prior = current
    return first
