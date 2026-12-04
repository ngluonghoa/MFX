"""Ordered synthetic Validation evidence series; not a chronological or trade claim."""
from __future__ import annotations

from hashlib import sha256
import json

from mfx_research.p767_sim_validation_artifact import _manifest, require_validation_artifact_mode
from mfx_research.p787_sim_validation_key_transition import _verified_run, _run_scope
from mfx_research import p807_sim_validation_bundle as bundle

_MAX_RUNS = 8
_MAX_ARTIFACT_BYTES = 16384
_PERIODS = ("development", "holdout")


def _inventory(mode, artifacts: tuple, arguments: tuple) -> None:
    require_validation_artifact_mode(mode)
    if (type(artifacts) is not tuple or type(arguments) is not tuple
            or not 2 <= len(artifacts) <= _MAX_RUNS or len(artifacts) != len(arguments)):
        raise ValueError("P827_EXACT_BOUNDED_RUN_INVENTORY")
    if any(type(a) is not bytes or not 0 < len(a) <= _MAX_ARTIFACT_BYTES for a in artifacts):
        raise ValueError("P827_EXACT_ARTIFACT_BYTES")
    if any(type(args) is not tuple or len(args) != 14 for args in arguments):
        raise ValueError("P827_EXACT_RUN_ARGUMENTS")


def _rebuild_series(mode, artifacts: tuple, arguments: tuple) -> tuple:
    _inventory(mode, artifacts, arguments)
    return tuple((report, _manifest(report))
                 for artifact, args in zip(artifacts, arguments)
                 for report in (_verified_run(mode, artifact, args),))


def _nodes(artifacts: tuple, arguments: tuple, rebuilt: tuple) -> tuple:
    if not len(artifacts) == len(arguments) == len(rebuilt):
        raise ValueError("P829_NODE_INVENTORY")
    return tuple({"position": i, "artifact_sha256": sha256(artifact).hexdigest(),
                  "digests": dict(manifest["digests"]), "scope": _run_scope(args),
                  "key_count": manifest["key_count"]}
                 for i, (artifact, args, (_, manifest)) in enumerate(zip(artifacts, arguments, rebuilt)))


def _recurrences(nodes: tuple) -> dict:
    positions = {}
    for node in nodes:
        positions.setdefault(node["artifact_sha256"], []).append(node["position"])
    return {"run_positions": len(nodes), "distinct_artifacts": len(positions),
            "repeated_positions": len(nodes) - len(positions),
            "repeated_artifacts": tuple({"sha256": digest, "positions": tuple(indices)}
                                        for digest, indices in sorted(positions.items())
                                        if len(indices) > 1),
            "interpretation": "DISTINCT_ARTIFACTS_NOT_INDEPENDENT_SAMPLES"}


def _edge(position: int, artifacts: tuple, arguments: tuple, rebuilt: tuple) -> dict:
    left, lm = rebuilt[position]
    right, rm = rebuilt[position+1]
    la, ra = arguments[position:position+2]
    aggregate = bundle._aggregate_view(lm, rm, artifacts[position] == artifacts[position+1])
    keys = bundle._key_view(left, right, la, ra)
    cohorts = bundle._cohort_view(left, right, la, ra)
    bundle._check_views(aggregate, keys, cohorts)
    bundle._check_support(aggregate, keys)
    bundle._check_opportunities(aggregate, cohorts)
    bundle._check_caveats(aggregate, keys)
    # Exact view digest; not a claim that this compact edge is the full bundle.
    view_bytes = bundle._encode_bundle({"aggregate": aggregate, "keys": keys, "cohorts": cohorts})
    return {"previous_position": position, "current_position": position+1,
            "view_sha256": sha256(view_bytes).hexdigest(), "aggregate": aggregate,
            "same_schedule_namespace": cohorts["same_schedule_namespace"],
            "changed_unique_opportunities": {
                period: cohorts["periods"][period]["changed_unique_opportunities"] for period in _PERIODS}}


def _key_maps(rebuilt: tuple) -> tuple:
    maps, roles = [], {}
    for report, _ in rebuilt:
        index = {}
        for row in report.key_rows:
            key = (row.key.label, row.key.role, row.key.horizon)
            if key in index or roles.setdefault(key[0], key[1]) != key[1]:
                raise ValueError("P832_SERIES_KEY_OR_ROLE_DRIFT")
            index[key] = row
        maps.append(index)
    return tuple(maps)


def _support_paths(maps: tuple) -> tuple:
    keys = sorted(set().union(*(set(index) for index in maps)))
    return tuple({"key": key, "periods": {
        period: tuple("NOT_IN_RUN" if key not in index else
                      getattr(index[key].support, period + "_status") for index in maps)
        for period in _PERIODS}} for key in keys)


def _caveat_paths(maps: tuple) -> tuple:
    keys = sorted(set().union(*(set(index) for index in maps)))
    return tuple({"key": key,
                  "flags_by_position": tuple(None if key not in index else
                                             tuple(sorted(index[key].support_caveats)) for index in maps),
                  "deletion_by_position": tuple(None if key not in index else
                                                index[key].deletion_stability.status for index in maps)}
                 for key in keys)


def _endpoint_counts(rebuilt: tuple, edges: tuple) -> dict:
    if len(edges) != len(rebuilt) - 1:
        raise ValueError("P834_EDGE_INVENTORY")
    old, new = rebuilt[0][1], rebuilt[-1][1]
    result = {}
    for kind in ("support", "opportunities"):
        result[kind] = {}
        for period in _PERIODS:
            left, right = old[period+"_"+kind], new[period+"_"+kind]
            if left.keys() != right.keys():
                raise ValueError("P834_ENDPOINT_COUNT_INVENTORY")
            changes = {}
            for name, start in sorted(left.items()):
                end, cursor = right[name], start
                for i, edge in enumerate(edges):
                    if (edge["previous_position"], edge["current_position"]) != (i, i+1):
                        raise ValueError("P834_EDGE_ORDER")
                    field = "support_changes" if kind == "support" else "opportunity_changes"
                    step = edge["aggregate"][field][period][name]
                    if step["previous"] != cursor or step["delta"] != step["current"] - cursor:
                        raise ValueError("P834_EDGE_COUNT_DISCONTINUITY")
                    cursor = step["current"]
                if cursor != end:
                    raise ValueError("P834_ENDPOINT_COUNT_DISCONTINUITY")
                changes[name] = {"first": start, "last": end, "delta": end-start}
            result[kind][period] = changes
    return result


def compare_validation_series(mode, artifacts: tuple, arguments: tuple) -> dict:
    rebuilt = _rebuild_series(mode, artifacts, arguments)
    nodes = _nodes(artifacts, arguments, rebuilt)
    maps = _key_maps(rebuilt)
    edges = tuple(_edge(i, artifacts, arguments, rebuilt) for i in range(len(nodes)-1))
    return {"schema": "mfx.sim.validation-series.v1", "nodes": nodes, "edges": edges,
            "recurrence": _recurrences(nodes), "support_paths": _support_paths(maps),
            "caveat_paths": _caveat_paths(maps), "endpoint_counts": _endpoint_counts(rebuilt, edges),
            "order_interpretation": "CALLER_ORDER_NOT_PROOF_OF_CHRONOLOGY",
            "count_interpretation": "ENDPOINT_DELTA_NOT_POOLED_OR_INDEPENDENT_OPPORTUNITIES",
            "caveat_interpretation": "MISSING_OR_ABSENT_FLAG_NOT_RESOLUTION",
            "action": "NO_SIGNAL", "market_oos_verified": False,
            "release_ready": False, "parameter_selection_authorized": False}


_MAX_SERIES_BYTES = 1048576


def _encode_series(report: dict) -> bytes:
    encoded = json.dumps(report, sort_keys=True, separators=(",", ":"),
                         ensure_ascii=True, allow_nan=False).encode("ascii")
    if len(encoded) > _MAX_SERIES_BYTES:
        raise ValueError("P836_SERIES_TOO_LARGE")
    return encoded


def export_validation_series(mode, artifacts: tuple, arguments: tuple) -> bytes:
    return _encode_series(compare_validation_series(mode, artifacts, arguments))


def verify_validation_series(candidate: bytes, mode, artifacts: tuple, arguments: tuple) -> bytes:
    if type(candidate) is not bytes or not 0 < len(candidate) <= _MAX_SERIES_BYTES:
        raise ValueError("P836_BOUNDED_EXACT_SERIES_BYTES")
    expected = export_validation_series(mode, artifacts, arguments)
    if candidate != expected:
        raise ValueError("P836_EXACT_SERIES_REBUILD")
    return expected
