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


TURN_START = "MFX-CEP-002 TURN START\n"
TURN_END = "MFX-CEP-002 TURN END\n"
TURN_MINIMUM = 10
# Only the ten previously accepted MFX-P289-001 receipts may predate turn registration.
# New batches receive no unregistered credit. The historic receipt IDs are pinned.
TURN_LEGACY_RECEIPTS = {"MFX-P289-001": (
    (289, 289, "05a7acdf0830eae47940c04ae2efe1847a25b712"),
    (290, 290, "f9ba3063de9877044522f5eab92076221706a593"),
    (291, 291, "db5fdea23ec301665ad05fdd1d730468f46f52cc"),
    (292, 294, "b9fb0b8c0be280dad13456363c37d1b8146d9c8b"),
    (293, 295, "c4d77ad3a7d802d843a7f6db23a43d83658f0ea2"),
    (294, 296, "32d872c2389b9ca57c6da6772ccfca8e98d21426"),
    (295, 297, "128edec4ad01f0613e148c95a69c694c76fd8a91"),
    (296, 298, "0c2f074aa1d33e69bb891f0d4baf3dee4cd2817c"),
    (297, 300, "dedcdd246f1f44c0d580f1cfcef21e1fce0394ae"),
    (298, 301, "669cebc0d737f902dd2365291584e122042dded8"),
)}
TURN_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,79}")
START_FIELDS = {"batch_id", "turn_id", "start_completed", "remaining_scope", "scope_ref"}
END_FIELDS = {"batch_id", "turn_id", "completed_in_turn", "batch_completed",
              "turn_target", "reason", "next_checkpoint", "scope_exhausted"}


def legacy_turn_prefix(state, records, complete=False):
    allowed = TURN_LEGACY_RECEIPTS.get(state["batch_id"], ())
    actual = tuple((r["checkpoint"], r["pr"], r["merge"]) for r in records)
    require(len(actual) <= len(allowed) and actual == allowed[:len(actual)]
            and (not complete or actual == allowed), "CEP002_UNREGISTERED_RECEIPT")


def turn_start(payload, state, records, turns):
    if not turns:
        legacy_turn_prefix(state, records, complete=True)
    require(isinstance(payload, dict) and set(payload) == START_FIELDS
            and payload["batch_id"] == state["batch_id"], "CEP002_TURN_START_FIELDS")
    identity = payload["turn_id"]
    require(isinstance(identity, str) and TURN_ID.fullmatch(identity) is not None
            and identity not in turns, "CEP002_TURN_ID")
    require(not turns or list(turns.values())[-1]["end"] is not None,
            "CEP002_PREVIOUS_TURN_NOT_RECONCILED")
    require(type(payload["start_completed"]) is int
            and payload["start_completed"] == len(records), "CEP002_TURN_START_COUNT")
    scope, ref = payload["remaining_scope"], payload["scope_ref"]
    require((scope is None and ref is None)
            or (type(scope) is int and 0 <= scope < TURN_MINIMUM
                and isinstance(ref, str) and bool(ref.strip())), "CEP002_TURN_SCOPE")
    turns[identity] = {"start": payload, "end": None}


def turn_target(start):
    scope = start["remaining_scope"]
    return TURN_MINIMUM if scope is None else scope


def turn_end(payload, state, records, turns):
    require(isinstance(payload, dict) and set(payload) == END_FIELDS
            and payload["batch_id"] == state["batch_id"] and bool(turns),
            "CEP002_TURN_END_FIELDS")
    identity = list(turns)[-1]
    turn = turns[identity]
    require(payload["turn_id"] == identity and turn["end"] is None, "CEP002_TURN_END_ID")
    start = turn["start"]
    expected = {"completed_in_turn": len(records) - start["start_completed"],
                "batch_completed": len(records), "turn_target": turn_target(start),
                "next_checkpoint": state["start"] + len(records)}
    require(all(type(payload[k]) is int and payload[k] == v for k, v in expected.items()),
            "CEP002_TURN_END_COUNTS")
    require(isinstance(payload["reason"], str) and bool(payload["reason"].strip())
            and type(payload["scope_exhausted"]) is bool, "CEP002_TURN_END_REASON")
    turn["end"] = payload


def turn_review(batch, turns, identity):
    """Separate turn evidence; chat boundary is operator attested."""
    result = dict(batch)
    result["batch_pre_end"] = batch["pre_end"]
    if identity is None:
        result.update(turn_gate="UNVERIFIED", pre_end="NOT_MET",
                      directive="REGISTER_CURRENT_TURN_BEFORE_EXECUTION",
                      completed_in_turn=None, turn_target=TURN_MINIMUM)
        return result
    require(bool(turns) and identity == list(turns)[-1], "CEP002_CURRENT_TURN_REQUIRED")
    turn = turns[identity]
    start, end = turn["start"], turn["end"]
    count = batch["completed"] - start["start_completed"]
    require(count >= 0, "CEP002_TURN_NEGATIVE_COUNT")
    target = turn_target(start)
    gate = ("PASS" if count >= TURN_MINIMUM else
            "SHORT_SCOPE_REVIEW_REQUIRED" if start["remaining_scope"] is not None
            and count >= target else "NOT_MET")
    ready = (gate in ("PASS", "SHORT_SCOPE_REVIEW_REQUIRED")
             and batch["pre_end"] == "REVIEW_REQUIRED" and end is None)
    result.update(turn_id=identity, turn_start_completed=start["start_completed"],
                  completed_in_turn=count, turn_target=target, turn_gate=gate,
                  remaining_in_turn=max(0, target-count), turn_closed=end is not None,
                  scope_ref=start["scope_ref"], end_report=end,
                  pre_end="REVIEW_REQUIRED" if ready else "NOT_MET",
                  directive=(("REVIEW_SHORT_SCOPE_AND_PRE_END" if gate == "SHORT_SCOPE_REVIEW_REQUIRED"
                              else "REVIEW_PRE_END") if ready else
                             "HISTORICAL_TURN_ONLY" if end is not None else
                             "CONTINUE_OR_REPORT_REAL_BLOCKER"),
                  turn_boundary="OPERATOR_ATTESTED_NOT_CHAT_PLATFORM_VERIFIED")
    return result


def ledger_snapshot(get, issue_number):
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
    legacy_turn_prefix(state, records)
    turns = {}
    page = 1
    while True:
        comments = get(f"/issues/{issue_number}/comments?per_page=100&page={page}")
        for comment in comments:
            body = comment["body"]
            if body.startswith(TURN_START):
                turn_start(fenced_json(body), state, records, turns)
                continue
            if body.startswith(TURN_END):
                turn_end(fenced_json(body), state, records, turns)
                continue
            if not body.startswith("MFX-CEP-002 RECEIPT\n"):
                continue
            require(not turns or list(turns.values())[-1]["end"] is None,
                    "CEP002_RECEIPT_WITHOUT_ACTIVE_TURN")
            payload = fenced_json(body)
            require(isinstance(payload, dict) and payload.get("batch_id") == state["batch_id"]
                    and set(payload) == {"batch_id", "record"}, "CEP002_RECEIPT_BATCH")
            records.append(payload["record"])
            if not turns:
                legacy_turn_prefix(state, records)
        if len(comments) < 100:
            break
        page += 1
    # Detect truncated or concurrently changing comment reads. GitHub issue is
    # append-only by project policy, not an immutable or CAS-backed database.
    again = get("/issues/" + str(issue_number))
    require(again["body"] == issue["body"] and again["state"] == issue["state"]
            and again["comments"] == issue["comments"]
            and again["updated_at"] == issue["updated_at"], "CEP002_LEDGER_CHANGED")
    if not turns:
        legacy_turn_prefix(state, records, complete=True)
    return state, records, turns


def ledger(get, issue_number):
    state, records, _ = ledger_snapshot(get, issue_number)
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
    parser.add_argument("--turn-id", help="Latest registered foreground functional turn")
    args = parser.parse_args()
    try:
        state, records, turns = ledger_snapshot(api, args.issue)
        result = turn_review(verify(api, state, records), turns, args.turn_id)
    except (ValueError, KeyError, TypeError, OSError, HTTPException) as exc:
        print(json.dumps({"bcg": "UNVERIFIED", "turn_gate": "UNVERIFIED", "pre_end": "NOT_MET", "error": str(exc)}))
        return 2
    print(json.dumps(result, sort_keys=True))
    return 0 if result["pre_end"] == "REVIEW_REQUIRED" else 1


if __name__ == "__main__":
    raise SystemExit(main())
