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
