"""Experimental rolling-profile consumer; never a publisher or acceptance gate."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import re

from tools import mfx_ci_shard_benchmark as bench

VERSIONS = ("3.11", "3.12")
SCHEMA = "mfx.ci.rolling-profile.candidate.v1"
MIN_SAMPLES = 2
DEFAULT_MS = 1000


def hex64(value):
    return type(value) is str and re.fullmatch(r"[0-9a-f]{64}", value) is not None


def valid_weights(weights):
    return type(weights) is dict and bool(weights) and all(
        type(k) is str and bool(k) and type(v) is int and 1 <= v <= 3600000
        for k, v in weights.items())


def unique_json(pairs):
    result = {}
    for key, value in pairs:
        bench.require(key not in result, "PROFILE_DUPLICATE_JSON_KEY")
        result[key] = value
    return result


def validate_candidate(candidate, expected_digest, fallback):
    bench.require(hex64(expected_digest) and type(candidate) is dict
                  and bench.digest(candidate) == expected_digest, "PROFILE_DIGEST")
    bench.require(set(candidate) == {"schema", "sources", "fallback_sha256",
        "versions", "source_native_status_verified_here", "publication_authority",
        "acceptance_authority"} and candidate["schema"] == SCHEMA,
        "PROFILE_SCHEMA")
    bench.require(all(candidate[k] is False for k in (
        "source_native_status_verified_here", "publication_authority",
        "acceptance_authority")), "PROFILE_AUTHORITY")
    bench.require(candidate["fallback_sha256"] == bench.digest(fallback),
                  "PROFILE_STATIC_DRIFT")
    sources = candidate["sources"]
    bench.require(type(sources) is list and 1 <= len(sources) <= 5,
                  "PROFILE_HISTORY_COUNT")
    for s in sources:
        bench.require(type(s) is dict and set(s) == {
            "run", "attempt", "sha", "tree", "versions"}, "PROFILE_SOURCE_SHAPE")
        for key in ("run", "attempt"):
            bench.require(type(s[key]) is str and re.fullmatch(
                r"[1-9][0-9]{0,19}", s[key]) is not None, "PROFILE_SOURCE_ID")
        for key in ("sha", "tree"):
            bench.require(type(s[key]) is str and re.fullmatch(
                r"[0-9a-f]{40}", s[key]) is not None, "PROFILE_SOURCE_SHA")
        bench.require(type(s["versions"]) is dict and set(s["versions"]) == set(VERSIONS),
                      "PROFILE_SOURCE_VERSIONS")
        for v in s["versions"].values():
            bench.require(type(v) is dict and set(v) == {
                "discovery_sha256", "outcomes_sha256", "weights_sha256",
                "receipts_sha256"} and all(hex64(x) for x in v.values()),
                "PROFILE_SOURCE_RECEIPTS")
    runs = [int(s["run"]) for s in sources]
    bench.require(runs == sorted(set(runs)) and
        len({s["sha"] for s in sources}) == len(sources), "PROFILE_SOURCE_DUPLICATE")
    versions = candidate["versions"]
    bench.require(type(versions) is dict and set(versions) == set(VERSIONS),
                  "PROFILE_VERSION_SET")
    for record in versions.values():
        bench.require(type(record) is dict and set(record) == {
            "module_milliseconds", "sample_counts", "weights_sha256"},
            "PROFILE_VERSION_SHAPE")
        weights, counts = record["module_milliseconds"], record["sample_counts"]
        bench.require(valid_weights(weights) and
            record["weights_sha256"] == bench.digest(weights), "PROFILE_WEIGHTS")
        bench.require(type(counts) is dict and set(counts) == set(weights)
            and all(type(n) is int and 0 <= n <= len(sources) for n in counts.values()),
            "PROFILE_SAMPLE_COUNTS")
        bench.require(all(counts[m] or (m in fallback and weights[m] == fallback[m])
            for m in weights), "PROFILE_ZERO_SAMPLE_FALLBACK")


def prepare_plan(inventory, groups, identity, fallback, fallback_digest,
                 candidate_path=None, expected_digest=None):
    """Bind a single reproducible plan to fresh exact discovery and CI identity.

    Missing, corrupt or unpinned optional profiles use static weights. A corrupt
    static baseline or discovery is fatal. This experiment does not activate CI.
    """
    bench.require(valid_weights(fallback) and hex64(fallback_digest)
        and bench.digest(fallback) == fallback_digest, "STATIC_BASELINE_INVALID")
    bench.require(type(identity) is dict and identity.get("python") in VERSIONS,
                  "PLAN_PYTHON_IDENTITY")
    bench.require(type(inventory) is list and bool(inventory)
        and all(type(k) is str for k in inventory)
        and len(inventory) == len(set(inventory)), "PLAN_INVENTORY")
    bench.require(type(groups) is dict and bool(groups)
        and all(type(m) is str and bool(m) and type(ids) is list and bool(ids)
                and all(type(k) is str for k in ids)
                for m, ids in groups.items()), "PLAN_GROUPS")
    grouped = [key for ids in groups.values() for key in ids]
    bench.require(len(grouped) == len(inventory) and set(grouped) == set(inventory),
                  "PLAN_DISCOVERY_PARTITION")
    weights = {m: fallback.get(m, DEFAULT_MS) for m in groups}
    used = {m: "static" if m in fallback else "default" for m in groups}
    selected_digest = None
    reason = "PROFILE_NOT_PINNED"
    if candidate_path is not None and hex64(expected_digest):
        try:
            candidate = json.loads(candidate_path.read_text(), object_pairs_hook=unique_json)
            validate_candidate(candidate, expected_digest, fallback)
        except OSError:
            reason = "PROFILE_UNAVAILABLE"
        except (ValueError, TypeError, KeyError, OverflowError, RecursionError):
            reason = "PROFILE_REJECTED"
        else:
            selected_digest = expected_digest
            reason = "VERIFIED_PROFILE_CANDIDATE"
            record = candidate["versions"][identity["python"]]
            for m in groups:
                if record["sample_counts"].get(m, 0) >= MIN_SAMPLES:
                    weights[m] = record["module_milliseconds"][m]
                    used[m] = "rolling"
    bins, loads = bench.plan(groups, weights)
    flattened = [m for part in bench.PARTS for m in bins[part]]
    bench.require(len(flattened) == len(groups) and set(flattened) == set(groups)
        and all(bins[p] for p in bench.PARTS), "PLAN_SHARD_PARTITION")
    return {"schema": "mfx.ci.adaptive.plan.experimental.v1",
        "identity": identity, "discovery_sha256": bench.digest(inventory),
        "groups_sha256": bench.digest(groups), "static_sha256": fallback_digest,
        "profile_sha256": selected_digest, "selection_reason": reason,
        "mode": "rolling" if "rolling" in used.values() else "static",
        "weights": weights, "weight_sources": used, "bins": bins, "loads_ms": loads,
        "plan_sha256": bench.digest([groups, bins]), "acceptance_authority": False,
        "publication_authority": False}


def verify_plan(received, *args, **kwargs):
    """Recompute the entire plan, rejecting identity or partition drift."""
    expected = prepare_plan(*args, **kwargs)
    bench.require(received == expected, "PLAN_REBUILD_DRIFT")
    return expected


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("profile", type=Path)
    parser.add_argument("profile_digest")
    parser.add_argument("static_digest")
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    fallback = json.loads(bench.WEIGHTS.read_text())["module_milliseconds"]
    inventory, groups = bench.discover()
    inputs = (list(inventory), groups, bench.identity(), fallback, args.static_digest)
    result = prepare_plan(*inputs, candidate_path=args.profile,
                          expected_digest=args.profile_digest)
    with args.output.open("x") as f:
        json.dump(result, f, sort_keys=True)
        f.write("\n")
    verify_plan(json.loads(args.output.read_text()), *inputs,
                candidate_path=args.profile, expected_digest=args.profile_digest)
    static = prepare_plan(*inputs)
    from collections import Counter
    print("MFX_ADAPTIVE_PLAN_CANDIDATE " + json.dumps({
        "identity": result["identity"], "test_count": len(inventory),
        "module_count": len(groups), "mode": result["mode"],
        "profile_sha256": result["profile_sha256"],
        "selection_reason": result["selection_reason"],
        "weight_sources": dict(Counter(result["weight_sources"].values())),
        "static_plan_sha256": static["plan_sha256"],
        "adaptive_plan_sha256": result["plan_sha256"],
        "discovery_sha256": result["discovery_sha256"],
        "plan_rebuild_verified": True, "acceptance_authority": False,
        "publication_authority": False}, sort_keys=True))
    bench.require(result["mode"] == "rolling", "EXPERIMENT_ROLLING_NOT_SELECTED")


if __name__ == "__main__":
    main()
