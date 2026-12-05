"""Isolated hybrid planner: unchanged four outer shards, selected inner workers."""
from __future__ import annotations

from collections import Counter
from hashlib import sha256
import json

MODULE = "test_mfx_p667_sim_multi_horizon_study"
MODULE_BLOB = "ce309ece793c7ab3c2921d7828c900e74a5a5261"
PARTS = ("0", "1", "2", "3")


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def digest(value):
    return sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def cpu_budget(affinity, quota=None):
    """No quota inference from CPU count; unknown quota is an explicit uncertainty."""
    require(type(affinity) is int and affinity > 0, "HYBRID_CPU_AFFINITY")
    if quota is None:
        return {"affinity": affinity, "quota": None, "effective_whole_cpus": None}
    require(type(quota) is str and len(quota.split()) == 2, "HYBRID_CPU_QUOTA")
    amount, period = quota.split()
    require(period.isdecimal() and int(period) > 0 and
            (amount == "max" or (amount.isdecimal() and int(amount) > 0)), "HYBRID_CPU_QUOTA")
    effective = affinity if amount == "max" else min(affinity, int(amount) // int(period))
    return {"affinity": affinity, "quota": quota, "effective_whole_cpus": effective}


def plan(inventory, groups, outer, timings, module_blob, fixture_verified, workers):
    """Only the exact pinned fixture-free module can be split. Never change outer bins."""
    require(type(workers) is int and workers in (1, 2), "HYBRID_WORKERS")
    require(module_blob == MODULE_BLOB and fixture_verified is True, "HYBRID_MODULE_GUARD")
    require(set(outer) == set(PARTS) and all(outer.values()), "HYBRID_OUTER_PARTS")
    require(len(inventory) == len(set(inventory)) and all(groups.values()) and
            Counter(k for ids in groups.values() for k in ids) == Counter(inventory),
            "HYBRID_INVENTORY")
    require(MODULE in groups and len(groups[MODULE]) == 20, "HYBRID_SPLIT_INVENTORY")
    require(Counter(k for ids in outer.values() for k in ids) == Counter(inventory),
            "HYBRID_OUTER_PARTITION")
    owner = {}
    for p in PARTS:
        owner.update({k: p for k in outer[p]})
    require(all(len({owner[k] for k in ids}) == 1 for ids in groups.values()),
            "HYBRID_OUTER_MODULE_DRIFT")
    require(all(type(v) is int and v > 0 and type(k) is str for k, v in timings.items()),
            "HYBRID_TIMINGS")
    positions = {k: i for i, k in enumerate(inventory)}
    hot = owner[groups[MODULE][0]]
    result = {}
    for part in PARTS:
        count = workers if part == hot else 1
        units = {}
        for module, keys in groups.items():
            if owner[keys[0]] != part:
                continue
            if module == MODULE and count > 1:
                units.update({("test", k): [k] for k in keys})
            else:
                units[("module", module)] = keys
        loads = [0] * count
        bins = {str(i): [] for i in range(count)}
        costs = {u: sum(timings.get(k, 1000) for k in keys) for u, keys in units.items()}
        for unit in sorted(units, key=lambda u: (-costs[u], u)):
            lane = min(range(count), key=lambda i: (loads[i], i))
            bins[str(lane)].extend(units[unit])
            loads[lane] += costs[unit]
        bins = {p: sorted(ids, key=positions.__getitem__) for p, ids in bins.items()}
        require(all(bins.values()) and Counter(k for ids in bins.values() for k in ids) ==
                Counter(outer[part]), "HYBRID_INNER_PARTITION")
        result[part] = {"bins": bins, "estimated_ms": loads}
    for module, ids in groups.items():
        if module != MODULE:
            require(any(set(ids) <= set(keys) for keys in result[owner[ids[0]]]["bins"].values()),
                    "HYBRID_NONSPLIT_FIXTURE_DRIFT")
    evidence = {"inventory": list(inventory), "outer": outer, "groups": groups,
                "workers": result, "hot_part": hot, "module_blob": module_blob}
    return {**evidence, "plan_sha256": digest(evidence), "acceptance_authority": False,
            "dispatch_authority": False}
