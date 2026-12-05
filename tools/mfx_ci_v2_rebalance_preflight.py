"""Fresh-inventory preflight for measured rebalance; no dispatch or acceptance authority."""
from collections import Counter
import json
from pathlib import Path
import sys

from tools import mfx_ci_v2_rebalance as replay


def extend_weights(current, groups, old_inventory, old_groups, old_weights):
    """Reject removals or regrouping; explicitly estimate newly added occurrences."""
    replay.require(len(current) == len(set(current)) and
                   Counter(k for ids in groups.values() for k in ids) == Counter(current),
                   "REBALANCE_CURRENT_PARTITION")
    old_set = set(old_inventory)
    replay.require(len(old_set) == len(old_inventory) and set(old_weights) == old_set and
                   Counter(k for ids in old_groups.values() for k in ids) == Counter(old_inventory) and
                   all(type(v) is int and v > 0 for v in old_weights.values()),
                   "REBALANCE_HISTORY_PARTITION")
    replay.require([k for k in current if k in old_set] == old_inventory,
                   "REBALANCE_HISTORY_ORDER_OR_REMOVAL")
    replay.require({m: [k for k in ids if k in old_set] for m, ids in groups.items()
                    if any(k in old_set for k in ids)} == old_groups, "REBALANCE_HISTORY_REGROUPED")
    # Conservative explicit estimate: at least 1s or historical nearest-rank p95.
    sorted_weights = sorted(old_weights.values())
    replay.require(bool(sorted_weights), "REBALANCE_EMPTY_HISTORY")
    estimate = max(1000, sorted_weights[(95 * len(sorted_weights) + 99) // 100 - 1])
    new = [k for k in current if k not in old_set]
    return {**old_weights, **dict.fromkeys(new, estimate)}, new, estimate


def make_plan(current, groups, historical, baseline_outer, module_blob, fixture_verified):
    old_inventory, old_groups, old_weights, old_walls = historical
    weights, new, estimate = extend_weights(current, groups, old_inventory, old_groups, old_weights)
    replay.require(set(baseline_outer) == {"0", "1", "2", "3"} and
                   Counter(k for ids in baseline_outer.values() for k in ids) == Counter(current),
                   "REBALANCE_BASELINE_PARTITION")
    result = replay.plan(current, groups, weights, module_blob, fixture_verified)
    baseline_cost = {p: sum(weights[k] for k in ids) for p, ids in baseline_outer.items()}
    body = {"inventory_sha256": replay.digest(current), "groups_sha256": replay.digest(groups),
            "history_identity": replay.IDENTITY, "history_discovery_sha256": replay.digest(old_inventory),
            "new_occurrences": new, "estimated_new_weight_ms": estimate,
            "historical_baseline_wall_seconds": old_walls,
            "modeled_baseline_load_ms": baseline_cost, "rebalance": result,
            "acceptance_authority": False, "dispatch_authority": False}
    return {**body, "preflight_sha256": replay.digest(body)}


def main(history):
    from tools import mfx_ci_shard_benchmark as bench
    from tools import mfx_ci_v2_selective as selective
    inventory, groups = bench.discover()
    identity = bench.identity()
    selective.check_split_eligibility(inventory, groups)
    old = replay.read_history(history, identity["python"])
    baseline, _ = selective.plan_for("baseline", inventory, groups, identity, history)
    result = make_plan(list(inventory), groups, old, baseline, selective.MODULE_BLOB, True)
    print("MFX_V2_REBALANCE_FRESH_PREFLIGHT " + json.dumps({"identity": identity, **result}, sort_keys=True))


if __name__ == "__main__":
    main(Path(sys.argv[1]))
