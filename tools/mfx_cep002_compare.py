"""Compare two independently acquired Controller reports; diagnostic only."""
import argparse
import json
import re
from pathlib import Path

HEX40 = re.compile(r"[0-9a-f]{40}")
HEX64 = re.compile(r"[0-9a-f]{64}")
COMMON_METRICS = {"audit_mode", "api_requests", "immutable_commit_cache_hits"}
INC_METRICS = {"immutable_workflow_cache_hits", "baseline_records", "new_records",
               "all_mutable_receipt_checks_live"}


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def integer(value, minimum=0):
    return type(value) is int and value >= minimum


def unique(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, "COMPARISON_DUPLICATE_KEY")
        result[key] = value
    return result


def compare_reports(full, incremental):
    """No approval authority: archive/run identity must be verified separately."""
    require(isinstance(full, dict) and isinstance(incremental, dict), "COMPARISON_SHAPE")
    require(full.get("audit_mode") == "FULL_LIVE_GITHUB" and
            incremental.get("audit_mode") == "INCREMENTAL_IMMUTABLE_CANDIDATE",
            "COMPARISON_MODES")
    require(INC_METRICS.isdisjoint(full) and INC_METRICS <= incremental.keys(),
            "COMPARISON_METRIC_SHAPE")
    for report in (full, incremental):
        require(report.get("acceptance_authority") is False and
                report.get("incremental_baseline_authorized") is False and
                report.get("bcg") == "PASS" and report.get("pre_end") == "REVIEW_REQUIRED",
                "COMPARISON_AUTHORITY_OR_GATE")
        require(isinstance(report.get("main_sha"), str) and HEX40.fullmatch(report["main_sha"]) and
                isinstance(report.get("ledger_fingerprint"), str) and
                HEX64.fullmatch(report["ledger_fingerprint"]) and
                integer(report.get("record_count"), 1) and integer(report.get("completed"), 1) and
                integer(report.get("api_requests"), 1) and
                integer(report.get("immutable_commit_cache_hits")), "COMPARISON_IDENTITY_OR_METRIC")
    require(incremental["all_mutable_receipt_checks_live"] is True and
            integer(incremental["immutable_workflow_cache_hits"]) and
            integer(incremental["baseline_records"], 1) and integer(incremental["new_records"]) and
            incremental["baseline_records"] + incremental["new_records"] == incremental["record_count"],
            "COMPARISON_INCREMENTAL_METRIC")
    # Every non-instrumentation field must match, including future fields. Strict
    # JSON comparison avoids Python's bool/int equality and ordering ambiguities.
    def canonical(report, excluded):
        return json.dumps({k: v for k, v in report.items() if k not in excluded},
                          sort_keys=True, separators=(",", ":"), allow_nan=False)
    require(canonical(full, COMMON_METRICS) == canonical(incremental, COMMON_METRICS | INC_METRICS),
            "COMPARISON_SEMANTIC_DRIFT")
    f, i = full["api_requests"], incremental["api_requests"]
    return {"schema": "mfx.cep002.audit.comparison.diagnostic.v1",
            "main_sha": full["main_sha"], "ledger_fingerprint": full["ledger_fingerprint"],
            "record_count": full["record_count"], "completed": full["completed"],
            "semantic_parity": True, "full_api_requests": f, "incremental_api_requests": i,
            "api_requests_saved": f-i, "api_request_reduction_fraction": (f-i)/f,
            "acceptance_authority": False, "incremental_baseline_authorized": False,
            "native_archive_identity_verified_by_this_tool": False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("full", type=Path)
    parser.add_argument("incremental", type=Path)
    args = parser.parse_args()
    def read(path):
        return json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=unique)
    print(json.dumps(compare_reports(read(args.full), read(args.incremental)), sort_keys=True))


if __name__ == "__main__":
    main()
