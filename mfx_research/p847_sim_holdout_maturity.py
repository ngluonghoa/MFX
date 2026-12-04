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


def _member_index(report) -> dict:
    events = _event_index(report)
    result, cohorts = {}, set()
    for row in report.cohorts:
        group = (row.fold_index, row.label, row.role)
        selected, complete = set(row.selected), set(row.complete)
        unresolved = set(row.unresolved)
        if (group in cohorts or len(selected) != len(row.selected)
                or len(complete) != len(row.complete) or len(unresolved) != len(row.unresolved)
                or complete & unresolved or complete | unresolved != selected):
            raise ValueError("P848_MEMBERSHIP_CONSERVATION")
        cohorts.add(group)
        for event in row.selected:
            if (row.fold_index,event) not in events:
                raise ValueError("P848_FOREIGN_EVENT")
            result[(*group,event)] = event in complete
    return result


def _member_paths(inventories: tuple) -> dict:
    paths, prior = {}, {}
    for position, current in enumerate(inventories):
        if not prior.keys() <= current.keys():
            raise ValueError("P849_REMOVED_SELECTION")
        for key, complete in current.items():
            if type(complete) is not bool or (prior.get(key) is True and not complete):
                raise ValueError("P849_COMPLETION_REGRESSION")
            selected_at, completed_at = paths.get(key, (position,None))
            if complete and completed_at is None:
                completed_at = position
            paths[key] = (selected_at,completed_at)
        prior = current
    return paths


def _origin_classes(paths: dict, origins: dict) -> dict:
    classes = {}
    for key,(selected,completed) in paths.items():
        event_at = origins[(key[0],key[3])]
        if event_at > selected:
            raise ValueError("P850_SELECTION_BEFORE_EVENT")
        if selected == 0:
            origin = "INITIAL_SELECTION"
        elif event_at == selected:
            origin = "NEW_EVENT_SELECTION"
        else:
            origin = "PREVIOUS_EVENT_LATER_SELECTION"
        outcome = "UNRESOLVED_AT_END" if completed is None else (
            "COMPLETE_AT_FIRST_SELECTION" if selected == completed else "LATER_OBSERVED_COMPLETE")
        classes[key] = (origin,outcome)
    return classes


def _completion_windows(paths: dict, cutoffs: tuple) -> tuple:
    if not cutoffs or any(a >= b for a,b in zip(cutoffs,cutoffs[1:])):
        raise ValueError("P851_STRICT_CUTOFFS")
    counts = Counter(completed for _,completed in paths.values())
    if any(i is not None and not 0 <= i < len(cutoffs) for i in counts):
        raise ValueError("P851_COMPLETION_POSITION")
    rows = []
    for i, cutoff in enumerate(cutoffs):
        rows.append({"position":i,"previous_cutoff_utc":None if i==0 else cutoffs[i-1],
                     "observed_by_utc":cutoff,"members":counts[i],
                     "interpretation":"INITIAL_LEFT_CENSORED" if i==0 else "FIRST_OBSERVED_IN_SERIES"})
    return (*rows,{"position":None,"previous_cutoff_utc":cutoffs[-1],
                   "observed_by_utc":None,"members":counts[None],
                   "interpretation":"UNRESOLVED_AT_LAST_OBSERVATION"})


def _group_summary(paths: dict, classes: dict, reports: tuple) -> tuple:
    groups, counts = {}, {}
    for position, report in enumerate(reports):
        for row in report.cohorts:
            group = (row.fold_index,row.label,row.role)
            groups.setdefault(group, []).append(position)
    for key, category in classes.items():
        counts.setdefault(key[:3],Counter())[category] += 1
    if paths.keys() != classes.keys() or not counts.keys() <= groups.keys():
        raise ValueError("P852_GROUP_INVENTORY")
    return tuple({"group":group,"present_positions":tuple(positions),
                  "members":sum(counts.get(group,{}).values()),
                  "origin_outcomes":tuple({"origin":a,"outcome":b,"members":n}
                      for (a,b),n in sorted(counts.get(group,{}).items()))}
                 for group,positions in sorted(groups.items()))


def _unique_event_paths(paths: dict) -> dict:
    result = {}
    for key,(selected,completed) in paths.items():
        identity = (key[0],key[3])
        first,done = result.get(identity,(selected,None))
        if completed is not None:
            done = completed if done is None else min(done,completed)
        result[identity] = (min(first,selected),done)
    return result


def _path_totals(paths: dict) -> dict:
    complete = sum(done is not None for _,done in paths.values())
    return {"ever_selected":len(paths),"ever_observed_complete":complete,
            "unresolved_at_end":len(paths)-complete}


def _edge_reconciliation(paths: dict, events: dict, links: tuple) -> tuple:
    rows = []
    for position,link in enumerate(links,1):
        members = {key for key,(_,done) in paths.items() if done == position}
        changed = {(key[0],key[3]) for key in members}
        first = sum(done == position for _,done in events.values())
        expected = {"new_complete_memberships":len(members),
                    "new_complete_unique_events":len(changed)}
        if link["cohorts"] != expected or first > len(changed):
            raise ValueError("P854_EDGE_COMPLETION_RECONCILIATION")
        rows.append({"position":position,**expected,"first_complete_unique_events":first})
    return tuple(rows)


def compare_holdout_maturity(mode, artifacts: tuple, arguments: tuple) -> dict:
    """Observe cohort completion across verified nested cutoffs; never infer an exact time."""
    nodes,links = extension._verified_links(mode,artifacts,arguments)
    reports = tuple(args[0].holdout_report for args in arguments)
    cutoffs = tuple(args[2].end.isoformat() for args in arguments)
    origins = _event_origins(reports)
    inventories = tuple(_member_index(report) for report in reports)
    paths = _member_paths(inventories)
    classes = _origin_classes(paths,origins)
    events = _unique_event_paths(paths)
    observed = Counter(origins.values())
    return {"schema":"mfx.sim.holdout-maturity.v1","nodes":nodes,
            "observed_events_by_position":tuple(observed[i] for i in range(len(nodes))),
            "member_totals":_path_totals(paths),"unique_event_totals":_path_totals(events),
            "group_summary":_group_summary(paths,classes,reports),
            "member_completion_windows":_completion_windows(paths,cutoffs),
            "unique_event_completion_windows":_completion_windows(events,cutoffs),
            "edge_reconciliation":_edge_reconciliation(paths,events,links),
            "clock_interpretation":"OBSERVATION_CUTOFFS_NOT_EXACT_COMPLETION_OR_FILL_TIMES",
            "count_interpretation":"NESTED_MEMBERS_AND_DISTINCT_EVENTS_NOT_INDEPENDENT_SAMPLES",
            "human_nonexposure_verified":False,"action":"NO_SIGNAL",
            "market_oos_verified":False,"release_ready":False,"parameter_selection_authorized":False}


_MAX_MATURITY_BYTES = 262144


def _encode_maturity(report: dict) -> bytes:
    payload = json.dumps(report,sort_keys=True,separators=(",",":"),
                         ensure_ascii=True,allow_nan=False).encode("ascii")
    if len(payload) > _MAX_MATURITY_BYTES:
        raise ValueError("P856_MATURITY_TOO_LARGE")
    return payload


def export_holdout_maturity(mode, artifacts: tuple, arguments: tuple) -> bytes:
    return _encode_maturity(compare_holdout_maturity(mode,artifacts,arguments))


def verify_holdout_maturity(candidate: bytes, mode, artifacts: tuple, arguments: tuple) -> bytes:
    if type(candidate) is not bytes or not 0 < len(candidate) <= _MAX_MATURITY_BYTES:
        raise ValueError("P856_BOUNDED_EXACT_MATURITY")
    expected = export_holdout_maturity(mode,artifacts,arguments)
    if candidate != expected:
        raise ValueError("P856_EXACT_MATURITY_REBUILD")
    return expected
