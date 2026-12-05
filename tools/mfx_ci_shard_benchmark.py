"""Experimental CI-only duration-balanced unittest benchmark; never acceptance."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time
import unittest

PARTS = ("0", "1", "2", "3")
WEIGHTS = Path("docs/MFX_CI_SHARD_TIMINGS.json")
OUT = Path("benchmark-out")
ROLLING_PROFILE = Path("docs/MFX_CI_ROLLING_PROFILE.json")
ROLLING_DIGEST = "268f2272c212008dee3b3703a195dffa9ea35424e8117283d54b44ff4496eb21"
STATIC_DIGEST = "103d88e87c5f8b5a0853fc176f26ba3f20a68011bb66c3636dc42963c9555049"


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def flatten(suite):
    for item in suite:
        if isinstance(item, unittest.TestSuite):
            yield from flatten(item)
        else:
            yield item


def plan(groups, weights):
    """Keep every module's fixture scope intact; stable LPT with unknown weights."""
    loads = [0] * len(PARTS)
    bins = {p: [] for p in PARTS}
    costs = {name: max(1, weights.get(name, 1000), len(ids))
             for name, ids in groups.items()}
    for name in sorted(groups, key=lambda n: (-costs[n], n)):
        index = min(range(len(PARTS)), key=lambda i: (loads[i], i))
        bins[PARTS[index]].append(name)
        loads[index] += costs[name]
    return bins, loads


def enumerate_occurrences(tests):
    """Preserve every existing discovery occurrence, including imported test classes."""
    groups = defaultdict(list)
    counts = Counter()
    inventory = {}
    for test in tests:
        raw = test.id()
        counts[raw] += 1
        key = f"{raw}#{counts[raw]}"
        require(key not in inventory, "OCCURRENCE_COLLISION:" + key)
        inventory[key] = test
        groups[test.__class__.__module__].append(key)
    return inventory, dict(groups)


def discover():
    loader = unittest.TestLoader()
    tests = list(flatten(loader.discover("tests")))
    require(not loader.errors and tests, "DISCOVERY_FAILED")
    return enumerate_occurrences(tests)


class RecordedResult(unittest.TextTestResult):
    def __init__(self, *args, expected, **kwargs):
        super().__init__(*args, **kwargs)
        self.outcomes = {}
        self.elapsed = {}
        self.started = {}
        self.expected = iter(expected)
        self.active = None

    def startTest(self, test):
        require(self.active is None, "CONCURRENT_TEST_IN_SERIAL_SHARD")
        item = next(self.expected, None)
        require(item is not None and item[1] is test, "DISCOVERY_EXECUTION_ORDER_DRIFT")
        key = item[0]
        require(key not in self.started, "DUPLICATE_OCCURRENCE_EXECUTION:" + key)
        self.active = item
        self.started[key] = time.perf_counter()
        super().startTest(test)

    def active_key(self, test):
        require(self.active is not None and self.active[1] is test,
                "UNACCOUNTED_FIXTURE_OR_TEST_OUTCOME")
        return self.active[0]

    def stopTest(self, test):
        key = self.active_key(test)
        self.elapsed[key] = round(time.perf_counter() - self.started[key], 6)
        self.active = None
        super().stopTest(test)

    def mark(self, test, status, detail=""):
        key = self.active_key(test)
        require(key not in self.outcomes, "DUPLICATE_OUTCOME:" + key)
        self.outcomes[key] = [status, detail]

    def addSuccess(self, test):
        self.mark(test, "PASS")
        super().addSuccess(test)

    def addSkip(self, test, reason):
        self.mark(test, "SKIP", reason)
        super().addSkip(test, reason)

    def addFailure(self, test, err):
        self.mark(test, "FAIL")
        super().addFailure(test, err)

    def addError(self, test, err):
        self.mark(test, "ERROR")
        super().addError(test, err)

    def addExpectedFailure(self, test, err):
        self.mark(test, "EXPECTED_FAILURE")
        super().addExpectedFailure(test, err)

    def addUnexpectedSuccess(self, test):
        self.mark(test, "UNEXPECTED_SUCCESS")
        super().addUnexpectedSuccess(test)


def identity():
    sha = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
    require(sha == os.environ["GITHUB_SHA"], "CHECKOUT_SHA_MISMATCH")
    tree = subprocess.check_output(["git", "rev-parse", "HEAD^{tree}"], text=True).strip()
    return {"sha": sha, "tree": tree, "run": os.environ["GITHUB_RUN_ID"],
            "attempt": os.environ["GITHUB_RUN_ATTEMPT"],
            "python": f"{sys.version_info.major}.{sys.version_info.minor}"}


def scheduling_plan(inventory, groups, expected):
    """Independent, checkout-bound scheduling hint; never changes QA authority."""
    from tools.mfx_ci_adaptive_consumer import prepare_plan, unique_json
    fallback = json.loads(WEIGHTS.read_text(), object_pairs_hook=unique_json)["module_milliseconds"]
    return prepare_plan(list(inventory), groups, expected, fallback, STATIC_DIGEST,
                        candidate_path=ROLLING_PROFILE, expected_digest=ROLLING_DIGEST)


def schedule_evidence(schedule):
    return {"mode": schedule["mode"], "profile_sha256": schedule["profile_sha256"],
            "selection_reason": schedule["selection_reason"],
            "plan_receipt_sha256": digest(schedule),
            "weights_sha256": digest(schedule["weights"])}


def run(part):
    inventory, groups = discover()
    expected_identity = identity()
    schedule = scheduling_plan(inventory, groups, expected_identity)
    bins, loads = schedule["bins"], schedule["loads_ms"]
    assigned = set(inventory) if part == "serial" else {
        key for module in bins[part] for key in groups[module]}
    selected = [key for key in inventory if key in assigned]
    require(bool(selected), "EMPTY_PART")
    expected = [(key, inventory[key]) for key in selected]
    started = time.perf_counter()
    result = unittest.TextTestRunner(
        verbosity=2, resultclass=lambda *args: RecordedResult(*args, expected=expected)
    ).run(unittest.TestSuite(test for _, test in expected))
    duration = time.perf_counter() - started
    require(result.wasSuccessful(), "REGRESSION_FAILED")
    require(set(result.outcomes) == set(selected) == set(result.started),
            "MISSING_OR_EXTRA_TEST_OUTCOME")
    require(result.testsRun == len(selected), "TEST_COUNT_MISMATCH")
    OUT.mkdir(exist_ok=True)
    require(identity() == expected_identity, "SCHEDULING_IDENTITY_DRIFT")
    receipt = {"identity": expected_identity, "part": part, "inventory": list(inventory),
               "schedule": schedule_evidence(schedule),
               "groups": groups, "bins": bins, "estimated_ms": loads,
               "plan_sha256": digest([groups, bins]), "selected": selected,
               "outcomes": result.outcomes, "elapsed_seconds": duration,
               "test_seconds": result.elapsed}
    (OUT / "receipt.json").write_text(json.dumps(receipt, sort_keys=True))


def seal():
    p = OUT / "receipt.json"
    receipt = json.loads(p.read_text())
    require(receipt["identity"] == identity(), "SEAL_IDENTITY")
    receipt["coverage_sha256"] = hashlib.sha256((OUT / ".coverage").read_bytes()).hexdigest()
    p.write_text(json.dumps(receipt, sort_keys=True))


def validate(serial, shards, expected):
    require(serial["identity"] == expected and serial["part"] == "serial", "BASELINE_IDENTITY")
    require(set(shards) == set(PARTS), "MISSING_SHARD")
    inventory = serial["inventory"]
    require(len(inventory) == len(set(inventory)) and set(inventory) == set(serial["outcomes"]),
            "BASELINE_INVENTORY")
    groups, bins = serial["groups"], serial["bins"]
    grouped = [key for ids in groups.values() for key in ids]
    require(len(grouped) == len(inventory) and set(grouped) == set(inventory)
            and len(grouped) == len(set(grouped)), "GROUP_OCCURRENCE_INVENTORY")
    require(serial["plan_sha256"] == digest([groups, bins]), "BASELINE_PLAN_DIGEST")
    require(len([m for part in bins.values() for m in part]) == len(groups)
            and set(m for part in bins.values() for m in part) == set(groups), "MODULE_PARTITION")
    require(serial["selected"] == inventory, "SERIAL_SELECTION")
    seen = {}
    for part, shard in shards.items():
        require(shard["identity"] == expected and shard["part"] == part, "SHARD_IDENTITY")
        for field in ("inventory", "groups", "bins", "plan_sha256"):
            require(shard[field] == serial[field], "SHARD_PLAN_DRIFT:" + field)
        assigned = {k for m in bins[part] for k in groups[m]}
        require(len(shard["selected"]) == len(assigned)
                and set(shard["selected"]) == assigned == set(shard["outcomes"]), "SHARD_INVENTORY")
        require(not seen.keys() & shard["outcomes"].keys(), "DUPLICATE_SHARD_TEST")
        seen.update(shard["outcomes"])
    require(seen == serial["outcomes"], "REGRESSION_OUTCOME_DRIFT")
    return len(seen)


def coverage_signature(report):
    require(report["meta"]["branch_coverage"] is True
            and report["meta"]["version"] == "7.10.7", "COVERAGE_IDENTITY")
    return {"files": report["files"], "totals": report["totals"]}


def compare(version, root):
    expected = identity()
    require(expected["python"] == version, "PYTHON_IDENTITY")
    receipts, coverage_paths = {}, {}
    for part in ("serial", *PARTS):
        folder = root / f"mfx-shard-benchmark-{expected['attempt']}-{version}-{part}"
        r = json.loads((folder / "receipt.json").read_text())
        data = folder / ".coverage"
        require(hashlib.sha256(data.read_bytes()).hexdigest() == r["coverage_sha256"], "COVERAGE_HASH")
        receipts[part], coverage_paths[part] = r, data
    count = validate(receipts["serial"], {p: receipts[p] for p in PARTS}, expected)
    def cov(*args):
        subprocess.run([sys.executable, "-m", "coverage", *args], check=True)
    cov("json", "--data-file", str(coverage_paths["serial"]), "-o", "serial-coverage.json")
    env = os.environ.copy()
    env["COVERAGE_FILE"] = ".coverage-combined"
    subprocess.run([sys.executable, "-m", "coverage", "combine", "--keep",
                    *(str(coverage_paths[p]) for p in PARTS)], env=env, check=True)
    cov("json", "--data-file", ".coverage-combined", "-o", ".ci-a03-coverage.json")
    serial = json.loads(Path("serial-coverage.json").read_text())
    sharded = json.loads(Path(".ci-a03-coverage.json").read_text())
    require(coverage_signature(serial) == coverage_signature(sharded), "EXACT_COVERAGE_DRIFT")
    from tools.check_a03_coverage import evaluate_report, BASELINE
    evaluate_report(sharded, json.loads(BASELINE.read_text()))
    baseline = receipts["serial"]["elapsed_seconds"]
    times = [receipts[p]["elapsed_seconds"] for p in PARTS]
    print("MFX_SHARD_BENCHMARK " + json.dumps({
        "identity": expected, "test_count": count, "serial_seconds": baseline,
        "shard_seconds": times, "longest_shard_seconds": max(times),
        "aggregate_shard_seconds": sum(times), "regression_speedup": baseline / max(times),
        "exact_coverage_equal": True, "all_test_outcomes_equal": True,
        "acceptance_authority": False}, sort_keys=True))


def main():
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="action", required=True)
    run_parser = sub.add_parser("run")
    run_parser.add_argument("part", choices=("serial", *PARTS))
    sub.add_parser("seal")
    check = sub.add_parser("compare")
    check.add_argument("version")
    check.add_argument("root", type=Path)
    args = parser.parse_args()
    if args.action == "run":
        run(args.part)
    elif args.action == "seal":
        seal()
    else:
        compare(args.version, args.root)


if __name__ == "__main__":
    main()
