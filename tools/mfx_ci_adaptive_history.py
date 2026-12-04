"""Read-only rolling CI profile candidate from independently verified receipts.

Source descriptors must be supplied by the caller from exact successful main CI
verification. This module does not certify GitHub run status, publish weights,
modify official CI, or grant acceptance authority.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import re

from tools import mfx_ci_adaptive_profile as adaptive
from tools import mfx_ci_shard_benchmark as bench

MAX_HISTORY = 5


def _hex(value, length):
    return type(value) is str and re.fullmatch("[0-9a-f]{" + str(length) + "}", value) is not None


def _positive_id(value):
    return type(value) is str and re.fullmatch("[1-9][0-9]{0,19}", value) is not None


def validate_descriptor(source):
    bench.require(type(source) is dict and set(source) == {
        "sha", "tree", "run", "attempt", "versions"}, "HISTORY_DESCRIPTOR_SHAPE")
    bench.require(_hex(source["sha"], 40) and _hex(source["tree"], 40)
                  and _positive_id(source["run"]) and _positive_id(source["attempt"]),
                  "HISTORY_SOURCE_IDENTITY")
    versions = source["versions"]
    bench.require(type(versions) is dict and set(versions) == set(adaptive.VERSIONS),
                  "HISTORY_VERSION_INVENTORY")
    for record in versions.values():
        bench.require(type(record) is dict and set(record) == {
            "discovery_sha256", "outcomes_sha256", "weights_sha256", "weights"},
            "HISTORY_VERSION_SHAPE")
        bench.require(all(_hex(record[key], 64) for key in (
            "discovery_sha256", "outcomes_sha256", "weights_sha256")),
            "HISTORY_VERIFIER_IDENTITY")
        weights = record["weights"]
        bench.require(type(weights) is dict and bool(weights)
                      and all(type(k) is str and bool(k) and type(v) is int
                              and 1 <= v <= 3600000 for k, v in weights.items()),
                      "HISTORY_WEIGHTS_INVALID")
        bench.require(bench.digest(weights) == record["weights_sha256"],
                      "HISTORY_WEIGHT_DIGEST")


def build_candidate(sources, root, fallback):
    """Revalidate each exact partition, outcome digest and timing inventory."""
    bench.require(type(sources) is list and 1 <= len(sources) <= MAX_HISTORY,
                  "HISTORY_COUNT")
    for source in sources:
        validate_descriptor(source)
    runs = [int(s["run"]) for s in sources]
    bench.require(runs == sorted(set(runs)), "HISTORY_RUN_ORDER_OR_DUPLICATE")
    bench.require(len({s["sha"] for s in sources}) == len(sources),
                  "HISTORY_DUPLICATE_CHECKOUT")
    bench.require(type(fallback) is dict and bool(fallback)
                  and all(type(k) is str and bool(k) and type(v) is int
                          and 1 <= v <= 3600000 for k, v in fallback.items()),
                  "HISTORY_FALLBACK_INVALID")
    history = {v: [] for v in adaptive.VERSIONS}
    provenance = []
    for source in sources:
        identity = {k: source[k] for k in ("sha", "tree", "run", "attempt")}
        evidence_root = root / source["run"] / source["attempt"]
        receipt_digests = {}
        for version in adaptive.VERSIONS:
            record = source["versions"][version]
            expected = {**identity, "python": version}
            receipts, _ = adaptive.read_evidence(evidence_root, "mfx-shadow", version, expected)
            sample = adaptive.profile_sample(
                receipts, expected, record["weights"], record["discovery_sha256"],
                record["outcomes_sha256"])
            history[version].append(sample)
            receipt_digests[version] = {
                "discovery_sha256": record["discovery_sha256"],
                "outcomes_sha256": record["outcomes_sha256"],
                "weights_sha256": record["weights_sha256"],
                "receipts_sha256": bench.digest(receipts),
            }
        provenance.append({**identity, "versions": receipt_digests})
    versions = {}
    for version, samples in history.items():
        weights = adaptive.rolling_weights(samples, fallback)
        versions[version] = {
            "module_milliseconds": weights,
            "sample_counts": {m: sum(m in s for s in samples) for m in sorted(weights)},
            "weights_sha256": bench.digest(weights),
        }
    return {
        "schema": "mfx.ci.rolling-profile.candidate.v1",
        "sources": provenance,
        "fallback_sha256": bench.digest(fallback),
        "versions": versions,
        "source_native_status_verified_here": False,
        "publication_authority": False,
        "acceptance_authority": False,
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("descriptors", type=Path)
    parser.add_argument("evidence_root", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    sources = json.loads(args.descriptors.read_text())
    fallback = json.loads(adaptive.STATIC.read_text())["module_milliseconds"]
    candidate = build_candidate(sources, args.evidence_root, fallback)
    # A candidate is a new local artifact, never an overwrite of official
    # weights or an existing profile.
    with args.output.open("x") as f:
        json.dump(candidate, f, sort_keys=True)
        f.write("\n")
    print("MFX_ROLLING_PROFILE_CANDIDATE " + json.dumps({
        "sha256": bench.digest(candidate), "source_count": len(sources),
        "publication_authority": False, "acceptance_authority": False},
        sort_keys=True))


if __name__ == "__main__":
    main()
