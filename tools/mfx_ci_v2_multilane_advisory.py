"""Diagnostic-only multi-lane scheduling; no official CI or acceptance authority."""
from hashlib import sha256
import json

HOT_MODULE = "test_mfx_p667_sim_multi_horizon_study"
HOT_BLOB = "ce309ece793c7ab3c2921d7828c900e74a5a5261"


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def digest(value):
    return sha256(json.dumps(value, sort_keys=True, separators=(",", ":"),
                             ensure_ascii=True, allow_nan=False).encode("ascii")).hexdigest()


def plan(inventory, groups, weights_ms, lane_counts, *, hot_blob=None,
         fixture_verified=False, parallel_penalty_bps=11000):
    """Deterministic exact partition. Capacity must be independently measured.

    Whole discovery groups stay together, except the one already proven
    exact-blob split candidate. Estimates are not measured CI speed.
    """
    require(isinstance(inventory, list) and bool(inventory)
            and all(isinstance(x, str) and bool(x) for x in inventory)
            and len(set(inventory)) == len(inventory), "MULTILANE_INVENTORY")
    require(isinstance(groups, dict) and bool(groups)
            and all(isinstance(k, str) and bool(k) and isinstance(v, list) and bool(v)
                    and all(isinstance(x, str) and bool(x) for x in v)
                    for k, v in groups.items()), "MULTILANE_GROUPS")
    flat = [x for rows in groups.values() for x in rows]
    require(len(flat) == len(inventory) and set(flat) == set(inventory),
            "MULTILANE_GROUP_PARTITION")
    require(isinstance(weights_ms, dict) and set(weights_ms) == set(inventory)
            and all(type(w) is int and w > 0 for w in weights_ms.values()),
            "MULTILANE_WEIGHTS")
    require(isinstance(lane_counts, (tuple, list)) and len(lane_counts) == 4
            and all(type(n) is int and n in (1, 2) for n in lane_counts),
            "MULTILANE_CAPACITY")
    require(type(parallel_penalty_bps) is int
            and 10000 <= parallel_penalty_bps <= 20000, "MULTILANE_PENALTY")
    require(type(fixture_verified) is bool, "MULTILANE_FIXTURE_EVIDENCE")
    if fixture_verified:
        require(hot_blob == HOT_BLOB and HOT_MODULE in groups, "MULTILANE_HOT_IDENTITY")
    units = []
    for module, rows in groups.items():
        if module == HOT_MODULE and fixture_verified:
            units.extend((weights_ms[x], [x]) for x in sorted(rows))
        else:
            units.append((sum(weights_ms[x] for x in rows), sorted(rows)))
    lanes = {(outer, lane): {"ids": [], "load_ms": 0}
             for outer, count in enumerate(lane_counts) for lane in range(count)}

    def cost(key, extra=0):
        factor = parallel_penalty_bps if lane_counts[key[0]] == 2 else 10000
        return ((lanes[key]["load_ms"] + extra) * factor + 9999) // 10000

    for weight, rows in sorted(units, key=lambda x: (-x[0], x[1])):
        key = min(lanes, key=lambda k: (cost(k, weight), lanes[k]["load_ms"], k))
        lanes[key]["ids"].extend(rows)
        lanes[key]["load_ms"] += weight
    out = {"schema": "mfx.ci.multilane.advisory.v1", "lane_counts": list(lane_counts),
           "parallel_penalty_bps": parallel_penalty_bps,
           "inventory_sha256": digest(sorted(inventory)),
           "groups_sha256": digest({k: sorted(v) for k, v in groups.items()}),
           "weights_sha256": digest(weights_ms),
           "split_hot": fixture_verified, "hot_blob": hot_blob if fixture_verified else None,
           "lanes": {f"{outer}/{lane}": {"ids": sorted(row["ids"]), "load_ms": row["load_ms"],
                                      "projected_ms": cost((outer, lane))}
                     for (outer, lane), row in lanes.items()},
           "projected_critical_ms": max(cost(k) for k in lanes),
           "acceptance_authority": False, "native_speed_measured": False}
    out["plan_sha256"] = digest(out)
    return out


def verify(candidate, inventory, groups, weights_ms, lane_counts, **kwargs):
    """Require exact canonical independent reconstruction, never a QA waiver."""
    expected = plan(inventory, groups, weights_ms, lane_counts, **kwargs)
    require(isinstance(candidate, dict) and digest(candidate) == digest(expected),
            "MULTILANE_PLAN_DRIFT")
    return expected
