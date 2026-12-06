"""Persistent measured timing hints with exact independent discovery; no QA authority."""
from collections import Counter
import json
from pathlib import Path
import re
import subprocess

from tools import mfx_ci_shard_benchmark as bench
from tools import mfx_ci_adaptive_consumer as v1
from tools import mfx_ci_v2_rebalance as replay
from tools import mfx_ci_v2_selective as selective
from tools import mfx_ci_v2_rebalanced_runner as runner
from tools import mfx_ci_v2_multilane_policy as multilane

PROFILE = Path("docs/MFX_CI_REBALANCE_PROFILE.json")
PROFILE_DIGEST = "60fbab7d8b2e50ed8149235700a052a977488f798dda9b26d19c895e4eb1c66d"
PROFILE_SCHEMA = "mfx.ci.rebalanced.timing.v1"


def validate_profile(record, expected_digest=PROFILE_DIGEST):
    bench.require(bench.digest(record) == expected_digest and
                  record["schema"] == PROFILE_SCHEMA and
                  record["module_blob"] == replay.MODULE_BLOB and
                  record["run"] == replay.IDENTITY["run"] and
                  record["sha"] == replay.IDENTITY["sha"] and
                  record["tree"] == replay.IDENTITY["tree"] and
                  record["discovery_sha256"] == replay.DISCOVERY and
                  record["outcomes_sha256"] == replay.OUTCOMES and
                  record["artifact_sha256"] == {k: list(v) for k, v in replay.PINS.items()},
                  "PROFILE_V2_IDENTITY")
    for field, length in (("modules", 298), ("hot", 20)):
        rows = record[field]
        bench.require(type(rows) is list and len(rows) == length and
                      all(type(r) is list and len(r) == 3 and type(r[0]) is str and
                          re.fullmatch(r"[0-9a-f]{16}", r[0]) and
                          all(type(v) is int and 0 < v <= 3600000 for v in r[1:]) for r in rows) and
                      len({r[0] for r in rows}) == length, "PROFILE_V2_ROWS")
    return record


def weights_for(inventory, groups, version, record):
    bench.require(version in ("3.11", "3.12"), "PROFILE_V2_VERSION")
    bench.require(len(inventory) == len(set(inventory)) and
                  Counter(k for ids in groups.values() for k in ids) == Counter(inventory) and
                  all(groups.values()), "PROFILE_V2_DISCOVERY")
    hot_ids = groups[replay.MODULE]
    bench.require(bench.digest(hot_ids) == record["hot_group_sha256"] and len(hot_ids) == 20,
                  "PROFILE_V2_HOT_GROUP")
    column = 1 if version == "3.11" else 2
    module_costs = {r[0]: r[column] for r in record["modules"]}
    hot_costs = {r[0]: r[column] for r in record["hot"]}
    keys = [bench.digest(ids)[:16] for ids in groups.values()]
    bench.require(len(set(keys)) == len(keys), "PROFILE_V2_HINT_COLLISION")
    bench.require({bench.digest(k)[:16] for k in hot_ids} == set(hot_costs),
                  "PROFILE_V2_HOT_KEYS")
    weights, unknown = {}, []
    for name, ids in groups.items():
        if name == replay.MODULE:
            weights.update({k: hot_costs[bench.digest(k)[:16]] for k in ids})
            continue
        cost = module_costs.get(bench.digest(ids)[:16])
        if cost is None:
            unknown.append(name)
            weights.update(dict.fromkeys(ids, 1000))
        else:
            bench.require(cost >= len(ids), "PROFILE_V2_MODULE_COST")
            # The planner keeps a module together: only its total affects scheduling.
            weights.update(dict.fromkeys(ids, 1))
            weights[ids[0]] += cost - len(ids)
    bench.require(set(weights) == set(inventory), "PROFILE_V2_COMPLETE")
    return weights, sorted(unknown)


def multilane_candidate(inventory, groups, weights, plan):
    """An optional scheduling choice only; never retry a failed regression."""
    try:
        return multilane.select(inventory, groups, weights, plan)
    except (ValueError, TypeError, KeyError, AttributeError):
        return None


def prepare(inventory, groups, identity, profile_path=PROFILE, expected_digest=PROFILE_DIGEST):
    """Rebuild deterministically. Unavailable hints or changed split eligibility select V1."""
    baseline, baseline_loads = selective.plan_for("baseline", inventory, groups, identity, Path("."))
    try:
        record = validate_profile(json.loads(profile_path.read_text(), object_pairs_hook=v1.unique_json),
                                  expected_digest)
        selective.check_split_eligibility(inventory, groups)
        weights, unknown = weights_for(list(inventory), groups, identity["python"], record)
        result = replay.plan(list(inventory), groups, weights, replay.MODULE_BLOB, True)
    except (OSError, ValueError, TypeError, KeyError, AttributeError, subprocess.CalledProcessError):
        return {"mode": "v1", "reason": "PROFILE_OR_FIXTURE_UNAVAILABLE", "baseline": baseline,
                "baseline_loads": baseline_loads}
    modeled = {part: sum(weights[k] for k in ids) for part, ids in baseline.items()}
    if result["estimated_makespan_ms"] >= max(modeled.values()):
        return {"mode": "v1", "reason": "MODELED_NO_IMPROVEMENT", "baseline": baseline,
                "baseline_loads": baseline_loads}
    advisory = {"rebalance": result, "identity": identity, "profile_sha256": expected_digest,
                "unknown_modules": unknown, "modeled_baseline_ms": modeled}
    advisory["preflight_sha256"] = bench.digest(advisory)
    plan = runner.worker_plan(list(inventory), groups, advisory)
    candidate = multilane_candidate(list(inventory), groups, weights, plan)
    reason = "VERIFIED_MEASURED_PROFILE"
    if candidate is not None:
        plan, _ = candidate
        reason = "VERIFIED_MULTILANE_PROFILE"
    return {"mode": "hybrid", "reason": reason, "plan": plan,
            "baseline": baseline, "baseline_loads": baseline_loads, "unknown_modules": unknown,
            "modeled_baseline_ms": modeled,
            "loads": [max(plan["workers"][p]["estimated_ms"]) for p in bench.PARTS]}


def main():
    inventory, groups = bench.discover()
    identity = bench.identity()
    result = prepare(inventory, groups, identity)
    print("MFX_V2_PERSISTENT_PROFILE " + json.dumps({"identity": identity,
          "test_count": len(inventory), "discovery_sha256": bench.digest(list(inventory)),
          "mode": result["mode"], "reason": result["reason"],
          "unknown_modules": result.get("unknown_modules"),
          "plan_sha256": result.get("plan", {}).get("plan_sha256"),
          "modeled_baseline_ms": result.get("modeled_baseline_ms"), "loads_ms": result.get("loads"),
          "acceptance_authority": False}, sort_keys=True))
    bench.require(result["mode"] == "hybrid", "PROFILE_V2_EXPERIMENT_NOT_SELECTED")


if __name__ == "__main__":
    main()
