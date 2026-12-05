"""Offline measured replay of four runner jobs, with two lanes on the pinned hot job."""
from collections import Counter
import hashlib
import json
import math
from pathlib import Path
import zipfile

MODULE = "test_mfx_p667_sim_multi_horizon_study"
MODULE_BLOB = "ce309ece793c7ab3c2921d7828c900e74a5a5261"
IDENTITY = {"run": "47485626576", "attempt": "1", "sha": "9972d803b9b8c39abb954e8535501baed2418296",
            "tree": "5f2b75c36b569c58add8aa886fccc0b618323cef"}
PINS = {
    "3.11": ("1c1fa1080c71272c1d5cb25748d8ed1cef412976ebe3e5e01eb112ea4dfe645b",
             "25e2914572761923ee1a7aaa7eb8966011c56f575c655d7ef3321c38381c65f5",
             "3185bcc3e5a324491d1c197304534cf949aa1a1d8b9c812358c827b8032ef152",
             "cf5d5864ca7a4c212c4ec59c5630ba0fc34d15527989ea2b9963a736934619ea"),
    "3.12": ("2d42858a99ee3520d0d403139f5bf3f161ed6f292f8e559b3652aea37aad939e",
             "09a12913957fd8c04ba1e28f497d1ecd359666aa321feda05bdc4285e258128e",
             "7da4f761d775d56e10f57401acbd16cf11d71c4b302adf49cf52a8c84db1f6c5",
             "d12eb07c93fc210965ca1068abd4c2d7e778d337d0bb77eb6eca694d31a3ab07")}
DISCOVERY = "3f8e9441acc09bdf4294bbf969098153e9ccdd60824e3048bb00b719af8aa957"
OUTCOMES = "66e1ae8e6702e392e3981fe87fc83f711683836ed2f7d91430975ee9e14ec2be"


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def read_history(root, version):
    """Only the exact completed equal-cap baseline ZIPs, not arbitrary timings."""
    require(version in PINS, "REBALANCE_VERSION")
    inventory = groups = bins = None
    timings, outcomes, walls = {}, {}, []
    for i, pin in enumerate(PINS[version]):
        path = Path(root) / f"mfx-v2-baseline-{version.replace('.', '')}-{i}.zip"
        require(hashlib.sha256(path.read_bytes()).hexdigest() == pin, "REBALANCE_ZIP_PIN")
        with zipfile.ZipFile(path) as z:
            r = json.loads(z.read("receipt.json"))
            require(hashlib.sha256(z.read(".coverage")).hexdigest() == r["coverage_sha256"],
                    "REBALANCE_COVERAGE_PIN")
        require(r["identity"] == {**IDENTITY, "python": version} and r["mode"] == "baseline"
                and r["part"] == str(i), "REBALANCE_IDENTITY")
        if inventory is None:
            inventory, groups, bins = r["inventory"], r["groups"], r["bins"]
        require((r["inventory"], r["groups"], r["bins"]) == (inventory, groups, bins)
                and r["selected"] == bins[str(i)] and set(r["selected"]) == set(r["test_seconds"])
                == set(r["outcomes"]) and not set(timings) & set(r["selected"]), "REBALANCE_PARTITION")
        require(all(type(v) in (int, float) and math.isfinite(v) and 0 <= v <= 3600
                    for v in r["test_seconds"].values()), "REBALANCE_TIMING")
        timings.update({k: max(1, round(v * 1000)) for k, v in r["test_seconds"].items()})
        outcomes.update(r["outcomes"])
        walls.append(r["elapsed_seconds"])
    require(len(inventory) == 5208 and digest(inventory) == DISCOVERY and digest(outcomes) == OUTCOMES
            and set(timings) == set(inventory), "REBALANCE_HISTORY_DRIFT")
    return inventory, groups, timings, walls


def plan(inventory, groups, timings, module_blob, fixture_verified, inner_penalty_bps=11000):
    """Replay only: reserve two lanes of runner 0 for P667, keep other modules whole."""
    require(module_blob == MODULE_BLOB and fixture_verified is True, "REBALANCE_FIXTURE_GUARD")
    require(type(inner_penalty_bps) is int and 10000 <= inner_penalty_bps <= 20000, "REBALANCE_PENALTY")
    require(len(inventory) == len(set(inventory)) and all(groups.values()) and
            Counter(k for ids in groups.values() for k in ids) == Counter(inventory)
            and MODULE in groups and len(groups[MODULE]) == 20 and len(groups) >= 4,
            "REBALANCE_INVENTORY")
    require(set(timings) == set(inventory) and all(type(v) is int and v > 0 for v in timings.values()),
            "REBALANCE_WEIGHTS")
    lane_keys = ("0:0", "0:1", "1:0", "2:0", "3:0")
    lanes = {k: [] for k in lane_keys}
    loads = dict.fromkeys(lane_keys, 0)

    def put(ids, eligible):
        work = sum(timings[k] for k in ids)
        def cost(lane):
            return (work * inner_penalty_bps + 9999) // 10000 if lane.startswith("0:") else work
        target = min(eligible, key=lambda k: (loads[k] + cost(k), k))
        lanes[target].extend(ids)
        loads[target] += cost(target)

    for k in sorted(groups[MODULE], key=lambda k: (-timings[k], k)):
        put([k], lane_keys[:2])
    for name in sorted(set(groups) - {MODULE}, key=lambda n: (-sum(timings[k] for k in groups[n]), n)):
        put(groups[name], lane_keys)
    position = {k: i for i, k in enumerate(inventory)}
    lanes = {k: sorted(ids, key=position.__getitem__) for k, ids in lanes.items()}
    require(all(lanes.values()) and Counter(k for ids in lanes.values() for k in ids) == Counter(inventory),
            "REBALANCE_LANE_PARTITION")
    require(all(any(set(ids) <= set(keys) for keys in lanes.values())
                for m, ids in groups.items() if m != MODULE), "REBALANCE_MODULE_DRIFT")
    outer = {str(i): sorted([k for lane, ids in lanes.items() if lane.startswith(f"{i}:") for k in ids],
                            key=position.__getitem__) for i in range(4)}
    result = {"lanes": lanes, "outer": outer, "loads_ms": loads, "estimated_makespan_ms": max(loads.values()),
              "inner_penalty_bps": inner_penalty_bps, "dispatch_authority": False, "acceptance_authority": False}
    return {**result, "plan_sha256": digest(result)}
