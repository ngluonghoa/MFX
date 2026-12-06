"""Paired live GET transport measurement; deliberately not a batch audit."""
from hashlib import sha256
import json
import time

from tools.mfx_cep002_batch import api
from tools.mfx_cep002_persistent import PersistentGitHubRead
from tools.mfx_cep002_transport import retry_get

MAIN = "3caced1ccdb402c1e3c45ff792cae5ba42c91964"
TREE = "84b6135f0700b549d2b646abfeec0b79bb45c308"
RUN = 47620813660
WORKFLOW = "4d969eeef077e6803c9fc407b842629ff40dbffc"
PATHS = (
    "/branches/main", "/pulls/454", f"/actions/runs/{RUN}",
    f"/actions/runs/{RUN}/jobs?filter=latest&per_page=100",
    f"/commits/{MAIN}/status",
    f"/commits/{MAIN}/check-runs?filter=all&per_page=100&page=1",
    f"/contents/.github/workflows/ci.yml?ref={MAIN}", f"/commits/{MAIN}",
)


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def sample(mode, reader):
    attempts = 0

    def counted(path):
        nonlocal attempts
        attempts += 1
        return reader(path)

    start = time.perf_counter()
    main, pr, run, job_doc, status, checks, workflow, commit = [
        retry_get(counted, path) for path in PATHS]
    seconds = time.perf_counter() - start
    require(attempts == len(PATHS), "TRANSPORT_RETRY_NO_PAIRED_SPEED")
    require(main["commit"]["sha"] == MAIN and pr["merged"] is True
            and pr["merge_commit_sha"] == MAIN and run["id"] == RUN
            and run["head_sha"] == MAIN and run["conclusion"] == "success"
            and run["status"] == "completed" and run["event"] == "push"
            and workflow["sha"] == WORKFLOW and commit["sha"] == MAIN
            and commit["commit"]["tree"]["sha"] == TREE, "TRANSPORT_IDENTITY_DRIFT")
    jobs = sorted((j["id"], j["name"], j["status"], j["conclusion"], j["run_attempt"])
                  for j in job_doc["jobs"])
    ids = {j[0] for j in jobs}
    require(len(ids) == len(jobs) == job_doc["total_count"] == 15, "TRANSPORT_JOB_SET")
    native = sorted((j["id"], j["name"], j["status"], j["conclusion"])
                    for j in checks["check_runs"] if j["id"] in ids)
    require(native == [j[:4] for j in jobs], "TRANSPORT_CHECK_DRIFT")
    publisher = [(s["context"], s["state"], s["target_url"])
                 for s in status["statuses"] if s["context"] == "mfx/main-push-full-ci"]
    require(publisher == [("mfx/main-push-full-ci", "success",
                           f"https://github.com/ngluonghoa/MFX/actions/runs/{RUN}")],
            "TRANSPORT_STATUS_DRIFT")
    proof = [MAIN, TREE, pr["head"]["sha"], RUN, run["run_attempt"], WORKFLOW,
             jobs, native, publisher]
    digest = sha256(json.dumps(proof, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    return {"mode": mode, "seconds": seconds, "live_gets": attempts, "selected_identity_sha256": digest}


def main():
    samples = []
    for mode in ("fresh", "reuse", "reuse", "fresh"):
        if mode == "fresh":
            samples.append(sample(mode, api))
        else:
            with PersistentGitHubRead() as reader:
                samples.append(sample(mode, reader))
    require(len({row["selected_identity_sha256"] for row in samples}) == 1,
            "TRANSPORT_PAIRED_IDENTITY")
    result = {"samples": samples, "same_live_get_count": True,
              "same_selected_identity": True, "full_audit": False,
              "acceptance_authority": False}
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
