"""Native isolated full / pinned persistent incremental parity, diagnostic only."""
import json
import subprocess
import sys
import time
from pathlib import Path

from tools.mfx_cep002_batch import api, ledger_snapshot, verify, native_review
from tools.mfx_cep002_hosted import full_audit
from tools.mfx_cep002_compare import compare_reports
from tools.mfx_cep002_runtime import (
    audit_with_reader, runtime_reader, verifier_identity, REVIEW_FILE,
)

MAIN = "1ed1ebf26497adda94b943a3cb4316946fde5b6d"
HEAD = "67805948229d2f7386ac12b2faa6a09f85654f1c"
FINGERPRINT = "483051e2634be79205b830e30aae2b5ae3f073c212d42b56678a8db992b14a60"
RUNTIME_FIELDS = {"runtime_review_revalidated", "runtime_preflight_api_requests",
                  "runtime_artifact_download_attempts", "runtime_acceptance_authority"}


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def git(*args):
    return subprocess.check_output(["git", *args], text=True).strip()


def validate(report):
    require(report["main_sha"] == MAIN and report["ledger_fingerprint"] == FINGERPRINT
            and report["completed"] == 590 and report["record_count"] == 92
            and report["group_count"] == 53 and report["next_checkpoint"] == 889
            and report["bcg"] == "PASS" and report["pre_end"] == "REVIEW_REQUIRED"
            and report["acceptance_authority"] is False, "TRANSPORT_PROOF_SNAPSHOT")


def sample(mode, dest):
    require(git("rev-parse", "HEAD^") == HEAD, "TRANSPORT_PROOF_PARENT")
    require(verifier_identity() == json.loads(REVIEW_FILE.read_bytes())["verifier_sha"],
            "TRANSPORT_PROOF_VERIFIER_IDENTITY")
    start = time.perf_counter()
    if mode == "full":
        result = full_audit(api, 304, ledger_snapshot, verify, native_review)
        route = "ORIGINAL_FRESH_GET"
    elif mode == "incremental":
        reader, route = runtime_reader()
        require(route == "PINNED_PERSISTENT_GET", "TRANSPORT_PROOF_PIN")
        with reader as get:
            result = audit_with_reader(get, 304)
        require(result["runtime_review_revalidated"] is True
                and result["all_mutable_receipt_checks_live"] is True
                and result["runtime_acceptance_authority"] is False
                and result["runtime_artifact_download_attempts"] == 1
                and result["runtime_preflight_api_requests"] == 6,
                "TRANSPORT_PROOF_PROVENANCE")
    else:
        raise ValueError("TRANSPORT_PROOF_MODE")
    elapsed = time.perf_counter() - start
    validate(result)
    require(not git("status", "--porcelain", "--untracked-files=no"),
            "TRANSPORT_PROOF_SOURCE_DRIFT")
    Path(dest).write_text(json.dumps({"mode": mode, "route": route, "report": result,
                                     "seconds": elapsed, "checkout": git("rev-parse", "HEAD"),
                                     "verifier": verifier_identity()}, sort_keys=True))


def compare(full_path, incremental_path, dest):
    full, inc = [json.loads(Path(path).read_text()) for path in (full_path, incremental_path)]
    require(full["mode"] == "full" and inc["mode"] == "incremental"
            and full["route"] == "ORIGINAL_FRESH_GET" and inc["route"] == "PINNED_PERSISTENT_GET"
            and full["checkout"] == inc["checkout"] == git("rev-parse", "HEAD")
            and full["verifier"] == inc["verifier"] == verifier_identity(),
            "TRANSPORT_PROOF_PAIR_IDENTITY")
    for row in (full, inc):
        require(type(row["seconds"]) in (float, int) and 0 < row["seconds"] < float("inf"),
                "TRANSPORT_PROOF_TIME")
        validate(row["report"])
    require(RUNTIME_FIELDS <= inc["report"].keys()
            and inc["report"]["runtime_review_revalidated"] is True
            and inc["report"]["runtime_acceptance_authority"] is False, "TRANSPORT_PROOF_RUNTIME")
    result = compare_reports(full["report"], {k: v for k, v in inc["report"].items()
                                              if k not in RUNTIME_FIELDS})
    result.update({"full_seconds": full["seconds"], "incremental_seconds": inc["seconds"],
                   "same_mode_speed_claim": False, "transport_qualified": True,
                   "acceptance_authority": False})
    Path(dest).write_text(json.dumps(result, sort_keys=True))
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    if sys.argv[1] == "sample":
        sample(*sys.argv[2:])
    elif sys.argv[1] == "compare":
        compare(*sys.argv[2:])
    else:
        raise ValueError("TRANSPORT_PROOF_ACTION")
