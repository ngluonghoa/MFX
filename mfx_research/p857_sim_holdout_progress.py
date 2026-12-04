"""Cutoff-by-cutoff synthetic holdout progress, not survival or fill estimates."""
from __future__ import annotations

import hashlib
import json

from mfx_research import p847_sim_holdout_maturity as maturity


def _stock(paths: dict, position: int, positions: int) -> dict:
    if type(position) is not int or not 0 <= position < positions:
        raise ValueError("P857_POSITION")
    selected = complete = 0
    for first, done in paths.values():
        if type(first) is not int or not 0 <= first < positions:
            raise ValueError("P857_SELECTION_POSITION")
        if done is not None and (type(done) is not int or not first <= done < positions):
            raise ValueError("P857_COMPLETION_POSITION")
        selected += first <= position
        complete += done is not None and done <= position
    return {"selected": selected, "complete": complete, "pending": selected - complete}

def _flow(paths: dict, position: int, positions: int) -> dict:
    current = _stock(paths, position, positions)
    prior = _stock(paths, position - 1, positions) if position else {
        "selected": 0, "complete": 0, "pending": 0}
    new_immediate = sum(first == position == done for first, done in paths.values())
    new_pending = sum(first == position and done != position for first, done in paths.values())
    prior_completed = sum(first < position == done for first, done in paths.values())
    if (current["selected"] != prior["selected"] + new_immediate + new_pending
            or current["complete"] != prior["complete"] + new_immediate + prior_completed
            or current["pending"] != prior["pending"] - prior_completed + new_pending
            or prior_completed > prior["pending"]):
        raise ValueError("P858_FLOW_CONSERVATION")
    return {"position": position, "prior_pending": prior["pending"],
            "new_immediate": new_immediate, "new_pending": new_pending,
            "prior_completed": prior_completed, "stock": current,
            "initial_left_censored": position == 0}

def _parallel_flows(paths: dict, positions: int) -> tuple:
    events = maturity._unique_event_paths(paths)
    rows = []
    for i in range(positions):
        members, distinct = _flow(paths, i, positions), _flow(events, i, positions)
        if any(distinct["stock"][key] > members["stock"][key]
               for key in ("selected", "complete", "pending")):
            raise ValueError("P859_DISTINCT_STOCK")
        rows.append({"position": i, "memberships": members, "distinct_events": distinct})
    return tuple(rows)

def _vintages(paths: dict, positions: int) -> tuple:
    _stock(paths, 0, positions)
    rows = []
    for vintage in range(positions):
        cohort = {key: (first, done) for key, (first, done) in paths.items()
                  if first == vintage}
        observations = tuple({"position": i, **_stock(cohort, i, positions)}
                             for i in range(vintage, positions))
        rows.append({"selected_position": vintage, "members": len(cohort),
                     "observations": observations})
    return tuple(rows)

def _fraction(numerator: int, denominator: int):
    if (type(numerator) is not int or type(denominator) is not int
            or not 0 <= numerator <= denominator):
        raise ValueError("P861_INVALID_FRACTION")
    return None if denominator == 0 else {"numerator": numerator, "denominator": denominator}


def _descriptive_rates(flow: dict) -> dict:
    stock = flow["stock"]
    return {"prior_pending_observed_completion": _fraction(
                flow["prior_completed"], flow["prior_pending"]),
            "new_selection_already_complete": _fraction(
                flow["new_immediate"], flow["new_immediate"] + flow["new_pending"]),
            "cumulative_observed_completion": _fraction(stock["complete"], stock["selected"])}

def _group_rows(paths: dict, reports: tuple) -> tuple:
    present = []
    for report in reports:
        groups = [(r.fold_index, r.label, r.role) for r in report.cohorts]
        if len(groups) != len(set(groups)) or (present and not present[-1] <= set(groups)):
            raise ValueError("P862_GROUP_PRESENCE")
        present.append(set(groups))
    if not present or not {key[:3] for key in paths} <= present[-1]:
        raise ValueError("P862_FOREIGN_GROUP")
    rows = []
    for group in sorted(present[-1]):
        subset = {key: path for key, path in paths.items() if key[:3] == group}
        observations = []
        for i, groups in enumerate(present):
            flow = _flow(subset, i, len(present))
            if group not in groups and flow["stock"]["selected"]:
                raise ValueError("P862_SELECTION_IN_ABSENT_GROUP")
            observations.append({"position": i, "present": group in groups,
                                 "flow": flow if group in groups else None})
        rows.append({"group": group, "observations": tuple(observations)})
    return tuple(rows)

def _event_origin_rows(paths: dict, origins: dict, positions: int) -> tuple:
    _stock(paths, 0, positions)
    if any(type(i) is not int or not 0 <= i < positions for i in origins.values()):
        raise ValueError("P863_EVENT_POSITION")
    distinct = maturity._unique_event_paths(paths)
    if not distinct.keys() <= origins.keys():
        raise ValueError("P863_UNKNOWN_EVENT")
    if any(origins[key] > first for key, (first, _) in distinct.items()):
        raise ValueError("P863_SELECTION_BEFORE_EVENT")
    rows = []
    for i in range(positions):
        observed = sum(first <= i for first in origins.values())
        selected = _stock(distinct, i, positions)["selected"]
        newly_selected = [key for key, (first, _) in distinct.items() if first == i]
        new_event = sum(origins[key] == i for key in newly_selected)
        rows.append({"position": i, "observed_events": observed,
                     "observed_not_selected": observed - selected,
                     "newly_selected_distinct_events": len(newly_selected),
                     "selected_at_event_first_observation": new_event,
                     "previously_observed_then_selected": len(newly_selected) - new_event,
                     "initial_left_censored": i == 0})
    return tuple(rows)

