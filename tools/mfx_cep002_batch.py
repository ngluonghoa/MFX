"""CEP-002 foreground, read-only batch evidence verifier. No scheduler or writes."""
import argparse
import json
import os
import re
from http.client import HTTPSConnection, HTTPException

REPO = "ngluonghoa/MFX"
SCHEMA = "MFX_CEP_002_V1"
WORKFLOW = ".github/workflows/ci.yml"
CONTEXT = "mfx/main-push-full-ci"
DIAGNOSTIC_JOB = "P0.37 read-only diagnosis of latest main-push CI run"
PUBLISH_JOB = "Publish independently readable main-push CI status (NO release)"
MAIN_JOBS = frozenset(("python-unittest (3.11)", "python-unittest (3.12)",
                       "Cross-Python wheel parity (3.11 / 3.12)", PUBLISH_JOB,
                       DIAGNOSTIC_JOB))
SHA = re.compile(r"[0-9a-f]{40}")
FENCE = re.compile(r"```json\s*\n(.*?)\n```", re.S)
RECORD_FIELDS = {"checkpoint", "pr", "pr_run", "main_run", "merge", "handoff_receipt"}


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def positive(value):
    return type(value) is int and value > 0


def sha(value):
    return isinstance(value, str) and SHA.fullmatch(value) is not None


def api(path):
    # Fixed repository, GET only; never send credentials to a caller-provided host.
    headers = {"Accept": "application/vnd.github+json", "User-Agent": "MFX-CEP-002"}
    token = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")
    if token:
        headers["Authorization"] = "Bearer " + token
    require(isinstance(path, str) and path.startswith("/") and not path.startswith("//")
            and not any(ch in path for ch in "\r\n"), "CEP002_API_PATH")
    connection = HTTPSConnection("api.github.com", timeout=30)
    try:
        connection.request("GET", "/repos/" + REPO + path, headers=headers)
        response = connection.getresponse()
        require(response.status == 200, "CEP002_GITHUB_HTTP_" + str(response.status))
        return json.load(response)
    finally:
        connection.close()


def fenced_json(body):
    matches = FENCE.findall(body)
    require(len(matches) == 1, "CEP002_EXPECT_ONE_JSON_BLOCK")
    def unique(pairs):
        result = {}
        for key, value in pairs:
            require(key not in result, "CEP002_DUPLICATE_JSON_KEY")
            result[key] = value
        return result
    return json.loads(matches[0], object_pairs_hook=unique)


def ledger(get, issue_number):
    require(positive(issue_number), "CEP002_ISSUE_ID")
    issue = get("/issues/" + str(issue_number))
    require("pull_request" not in issue, "CEP002_NOT_ISSUE")
    require(issue.get("state") == "open", "CEP002_LEDGER_NOT_OPEN")
    state = fenced_json(issue["body"])
    require(isinstance(state, dict) and state.get("schema") == SCHEMA,
            "CEP002_SCHEMA")
    require(isinstance(state.get("batch_id"), str) and state["batch_id"].strip(),
            "CEP002_BATCH_ID")
    require(positive(state.get("start")) and positive(state.get("target"))
            and state["target"] >= 10 and sha(state.get("anchor")),
            "CEP002_TARGET_OR_ANCHOR")
    require(isinstance(state.get("records"), list), "CEP002_RECORDS")
    records = list(state["records"])
    page = 1
    while True:
        comments = get(f"/issues/{issue_number}/comments?per_page=100&page={page}")
        for comment in comments:
            body = comment["body"]
            if not body.startswith("MFX-CEP-002 RECEIPT\n"):
                continue
            payload = fenced_json(body)
            require(isinstance(payload, dict) and payload.get("batch_id") == state["batch_id"]
                    and set(payload) == {"batch_id", "record"}, "CEP002_RECEIPT_BATCH")
            records.append(payload["record"])
        if len(comments) < 100:
            break
        page += 1
    # Detect truncated or concurrently changing comment reads. GitHub issue is
    # append-only by project policy, not an immutable or CAS-backed database.
    again = get("/issues/" + str(issue_number))
    require(again["body"] == issue["body"] and again["state"] == issue["state"]
            and again["comments"] == issue["comments"]
            and again["updated_at"] == issue["updated_at"], "CEP002_LEDGER_CHANGED")
    return state, records


def successful_run(get, run_id, event, head):
    run = get("/actions/runs/" + str(run_id))
    require(run.get("id") == run_id and run.get("event") == event
            and run.get("head_sha") == head and run.get("path") == WORKFLOW
            and run.get("status") == "completed" and run.get("conclusion") == "success",
            "CEP002_EXACT_CI_REQUIRED")
    if event == "push":
        require(run.get("head_branch") == "main", "CEP002_MAIN_BRANCH")


def main_status(get, commit, run_id):
    """Bind the full main-push job set to native GitHub Actions evidence."""
    payload = get(f"/actions/runs/{run_id}/jobs?filter=latest&per_page=100")
    jobs = payload["jobs"]
    require(payload["total_count"] == len(jobs) == len(MAIN_JOBS)
            and {j["name"] for j in jobs} == MAIN_JOBS, "CEP002_MAIN_JOB_SET")
    ids = set()
    for job in jobs:
        expected = "skipped" if job["name"] == DIAGNOSTIC_JOB else "success"
        require(positive(job.get("id")) and job["id"] not in ids
                and job.get("run_id") == run_id and job.get("head_sha") == commit
                and job.get("status") == "completed" and job.get("conclusion") == expected,
                "CEP002_MAIN_JOB_EVIDENCE")
        ids.add(job["id"])
    # Other workflows (including scheduled cache writers) may share the SHA.
    # Only exact job IDs from the selected CI run count. Bound pagination and
    # fail closed when the matching native checks cannot be found.
    matched = {}
    for page in range(1, 101):
        doc = get(f"/commits/{commit}/check-runs?filter=all&per_page=100&page={page}")
        checks = doc["check_runs"]
        require(isinstance(checks, list) and len(checks) <= 100,
                "CEP002_NATIVE_CHECK_PAGE")
        for check in checks:
            if check.get("id") in ids:
                require(check["id"] not in matched, "CEP002_DUPLICATE_NATIVE_CHECK")
                matched[check["id"]] = check
        if len(matched) == len(ids) or len(checks) < 100:
            break
    for job in jobs:
        check = matched.get(job["id"], {})
        target = f"https://github.com/{REPO}/actions/runs/{run_id}/job/{job['id']}"
        require(check.get("name") == job["name"] and check.get("head_sha") == commit
                and check.get("status") == "completed"
                and check.get("conclusion") == job["conclusion"]
                and check.get("app", {}).get("slug") == "github-actions"
                and check.get("details_url") == target, "CEP002_NATIVE_MAIN_STATUS")
    statuses = get("/commits/" + commit + "/status")["statuses"]
    matches = [s for s in statuses if s.get("context") == CONTEXT]
    target = f"https://github.com/{REPO}/actions/runs/{run_id}"
    require(len(matches) == 1 and matches[0].get("state") == "success"
            and matches[0].get("target_url") == target,
            "CEP002_EXACT_MAIN_PUBLISHER_STATUS")


def verify(get, state, records):
    seen_pr, seen_runs, seen_merge = set(), set(), set()
    previous = state["anchor"]
    for offset, record in enumerate(records):
        require(isinstance(record, dict) and set(record) == RECORD_FIELDS,
                "CEP002_RECORD_FIELDS")
        number = state["start"] + offset
        require(type(record["checkpoint"]) is int and record["checkpoint"] == number,
                "CEP002_NON_SEQUENTIAL_CHECKPOINT")
        pr_id, pr_run, main_run = (record[k] for k in ("pr", "pr_run", "main_run"))
        merge = record["merge"]
        require(all(positive(x) for x in (pr_id, pr_run, main_run))
                and pr_id not in seen_pr and pr_run != main_run
                and not ({pr_run, main_run} & seen_runs)
                and sha(merge) and merge not in seen_merge, "CEP002_DUPLICATE_OR_BAD_ID")
        require(isinstance(record["handoff_receipt"], str)
                and bool(record["handoff_receipt"].strip()), "CEP002_HANDOFF_ATTESTATION")
        pr = get("/pulls/" + str(pr_id))
        require(pr.get("number") == pr_id and pr.get("merged") is True
                and pr.get("merge_commit_sha") == merge
                and pr["base"]["ref"] == "main", "CEP002_MERGED_PR_REQUIRED")
        head, base = pr["head"]["sha"], pr["base"]["sha"]
        require(sha(head) and sha(base), "CEP002_PR_SHA")
        successful_run(get, pr_run, "pull_request", head)
        successful_run(get, main_run, "push", merge)
        commit = get("/commits/" + merge)
        source = get("/commits/" + head)
        require(commit.get("sha") == merge and source.get("sha") == head
                and [p["sha"] for p in commit["parents"]] == [base]
                and commit["commit"]["tree"]["sha"] == source["commit"]["tree"]["sha"],
                "CEP002_SQUASH_PARENT_TREE")
        if base != previous:
            # A separately authorized governance PR may intervene. This proves
            # ancestry only, not authorization or absence of other changes.
            comparison = get("/compare/" + previous + "..." + base)
            require(comparison.get("status") == "ahead"
                    and comparison["merge_base_commit"]["sha"] == previous,
                    "CEP002_CHAIN_ANCESTRY")
        main_status(get, merge, main_run)
        previous = merge
        seen_pr.add(pr_id)
        seen_runs.update((pr_run, main_run))
        seen_merge.add(merge)
    head = get("/branches/main")["commit"]["sha"]
    require(sha(head), "CEP002_MAIN_SHA")
    if head != previous:
        comparison = get("/compare/" + previous + "..." + head)
        require(comparison.get("status") == "ahead"
                and comparison["merge_base_commit"]["sha"] == previous,
                "CEP002_MAIN_ANCESTRY")
    open_prs = get("/pulls?state=open&per_page=1")
    count = len(records)
    numeric = count >= state["target"]
    ready = numeric and not open_prs and head == previous
    if ready:
        main_status(get, head, records[-1]["main_run"])
    return {"batch_id": state["batch_id"], "completed": count,
            "target": state["target"], "remaining": max(0, state["target"] - count),
            "next_checkpoint": state["start"] + count, "main_sha": head,
            "bcg": "PASS" if numeric else "NOT_MET",
            "pre_end": "REVIEW_REQUIRED" if ready else "NOT_MET",
            "directive": "REVIEW_PRE_END" if ready else "CONTINUE_OR_REPORT_REAL_BLOCKER",
            "handoff": "OPERATOR_ATTESTED_NOT_INDEPENDENT_DRIVE_VERIFICATION",
            "may_close_automatically": False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--issue", required=True, type=int)
    args = parser.parse_args()
    try:
        state, records = ledger(api, args.issue)
        result = verify(api, state, records)
    except (ValueError, KeyError, TypeError, OSError, HTTPException) as exc:
        print(json.dumps({"bcg": "UNVERIFIED", "pre_end": "NOT_MET", "error": str(exc)}))
        return 2
    print(json.dumps(result, sort_keys=True))
    return 0 if result["pre_end"] == "REVIEW_REQUIRED" else 1


if __name__ == "__main__":
    raise SystemExit(main())
