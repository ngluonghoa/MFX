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

