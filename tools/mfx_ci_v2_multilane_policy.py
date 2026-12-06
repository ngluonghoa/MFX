"""Production candidate adapter for the independently measured eight-lane planner."""
from collections import Counter

from tools import mfx_ci_shard_benchmark as bench
from tools import mfx_ci_v2_multilane_advisory as advisory

CAPACITY = (2, 2, 2, 2)
PENALTY_BPS = 11000


def select(inventory, groups, weights, legacy_plan):
    """Keep exact discovery and fixtures. Use the old plan unless modeled better.

    Caller must already have independently validated the pinned profile and
    exact hot-module fixture eligibility. Actual CPU capacity is still checked
    per job by the existing runner; constrained jobs serialize their lanes.
    This function has no regression outcome or acceptance authority.
    """
    model = advisory.plan(inventory, groups, weights, CAPACITY,
                          hot_blob=advisory.HOT_BLOB, fixture_verified=True,
                          parallel_penalty_bps=PENALTY_BPS)
    advisory.verify(model, inventory, groups, weights, CAPACITY,
                    hot_blob=advisory.HOT_BLOB, fixture_verified=True,
                    parallel_penalty_bps=PENALTY_BPS)
    legacy_projected = max(
        (max(sum(weights[k] for k in ids) for ids in row["bins"].values())
         * (PENALTY_BPS if len(row["bins"]) == 2 else 10000) + 9999) // 10000
        for row in legacy_plan["workers"].values())
    if model["projected_critical_ms"] >= legacy_projected:
        return None
    positions = {key: i for i, key in enumerate(inventory)}
    workers, outer = {}, {}
    for part in bench.PARTS:
        lanes = [model["lanes"][part + "/" + worker] for worker in ("0", "1")]
        bins = {str(i): sorted(row["ids"], key=positions.__getitem__)
                for i, row in enumerate(lanes)}
        if not all(bins.values()):
            return None
        workers[part] = {"bins": bins, "estimated_ms": [row["load_ms"] for row in lanes]}
        outer[part] = sorted([key for ids in bins.values() for key in ids],
                             key=positions.__getitem__)
    bench.require(Counter(key for ids in outer.values() for key in ids) == Counter(inventory),
                  "MULTILANE_POLICY_PARTITION")
    body = {"inventory": inventory, "groups": groups, "outer": outer, "workers": workers,
            "advisory_sha256": model["plan_sha256"], "module_blob": advisory.HOT_BLOB}
    plan = {**body, "plan_sha256": bench.digest(body), "acceptance_authority": False,
            "dispatch_authority": False}
    return plan, [max(workers[part]["estimated_ms"]) for part in bench.PARTS]
