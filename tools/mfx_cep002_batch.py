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
# New CI schema is exact-content-bound; retain every historic five-job receipt.
SHARDED_WORKFLOW_BLOB = "3a00bc23bb6543975e68a0023419647395db2744"
# Keep exact historical V1 job-schema evidence; no wildcard workflow acceptance.
SHARDED_WORKFLOW_BLOBS = frozenset((SHARDED_WORKFLOW_BLOB, "457e0bf15b985dcbf5f402773d047d51b9c89988"))
PARALLEL_WORKFLOW_BLOB = "4d969eeef077e6803c9fc407b842629ff40dbffc"
WHEEL_PARALLEL_WORKFLOW_BLOB = "5dc1ded29b4365b26ee0a65c01e42c1b89672e9b"
# Exact historical serial workflow blobs from the two MFX CEP-002 ledger chains.
SERIAL_WORKFLOW_BLOBS = frozenset((
    "f292c3ae2f39b6c3f8781cc5ad7fb7448838415c",
    "ed4750b5b8452ea5a6a7ca4af0b9d2ea5ad68670",
    "11e653412594556d6f1d2a85e8a3dde17136a5f0",
    "ae47a765a10363acd2a2079033c5dfb14334a386",
    "d8a80e6cf276ae834728edfe38e4b139deaf8667",
))
SHARDED_MAIN_JOBS = MAIN_JOBS | frozenset(
    f"Regression shard ({version} / {part})"
    for version in ("3.11", "3.12") for part in ("0", "1", "2", "3"))
PARALLEL_MAIN_JOBS = SHARDED_MAIN_JOBS | frozenset(
    f"qa-independent ({version})" for version in ("3.11", "3.12"))
WHEEL_PARALLEL_MAIN_JOBS = PARALLEL_MAIN_JOBS | frozenset(
    f"Reproducible wheel ({version})" for version in ("3.11", "3.12"))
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
NATIVE_START = "MFX-CEP-002 BATCH NATIVE START\n"
GROUP_RECEIPT = "MFX-CEP-002 GROUP RECEIPT\n"
GROUP_FIELDS = (RECORD_FIELDS - {"checkpoint"}) | {"checkpoints", "short_scope_reason"}
ACTIVATION_FIELDS = {"batch_id", "start_completed", "governance_merge",
                     "governance_main_run", "approval"}


def native_activation(payload, state, records, turns):
    require(isinstance(payload, dict) and set(payload) == ACTIVATION_FIELDS
            and payload["batch_id"] == state["batch_id"]
            and type(payload["start_completed"]) is int
            and payload["start_completed"] == len(records)
            and sha(payload["governance_merge"])
            and positive(payload["governance_main_run"])
            and isinstance(payload["approval"], str) and bool(payload["approval"].strip())
            and (not turns or list(turns.values())[-1]["end"] is not None),
            "CEP002_NATIVE_ACTIVATION")
    require("native_activation" not in state, "CEP002_NATIVE_ALREADY_ACTIVE")
    if not turns:
        legacy_turn_prefix(state, records, complete=True)
    state["native_activation"] = payload


def group_items(record, first):
    items = record["checkpoints"]
    require(isinstance(items, list) and bool(items), "CEP002_EMPTY_GROUP")
    reason = record["short_scope_reason"]
    require((len(items) >= TURN_MINIMUM and reason is None)
            or (len(items) < TURN_MINIMUM and isinstance(reason, str)
                and bool(reason.strip())), "CEP002_GROUP_SCOPE")
    seen = set()
    for number, item in enumerate(items, first):
        require(isinstance(item, dict) and set(item) == {"checkpoint", "commit", "tests"}
                and type(item["checkpoint"]) is int and item["checkpoint"] == number
                and sha(item["commit"]) and item["commit"] not in seen
                and isinstance(item["tests"], list) and bool(item["tests"])
                and all(isinstance(t, str) and bool(t.strip()) for t in item["tests"]),
                "CEP002_GROUP_CHECKPOINT")
        seen.add(item["commit"])
    return items


# PR #484 was protected-squash merged with full PR/Main/live QA and an atomic
# receipt, but its immutable titles used a space instead of the required colon.
# Bind only this exact historical base/head, ten SHAs and exact messages.
# All parent, tree, SHA, CI and receipt checks remain mandatory.
PR484_HISTORICAL_TITLES = (
    ("28c89de13a340eead959dbcd52b43fd9902ba0ce",
     "P1080 Canonical distinct typed deficit edges"),
    ("9e34591291fe9773505996dc238d54d07bf86399",
     "P1081 Reverse witness burden independent of slot fanout"),
    ("8c2b46249159b7e833ecdce13b89ce05a1448b0d",
     "P1082 Exact connected dependency components"),
    ("c343a6645f05f03f5e52adda88e29e7aab7932f8",
     "P1083 Pairwise witness shared dependency distribution"),
    ("07ccb406b54b20cc490e842d92d905e49a109525",
     "P1084 Exact equivalent slot-neighborhood classes"),
    ("59d0f9ac54b5e88ca5b6d6b8bc462fdff82ed536",
     "P1085 Equivalent witness dependency profiles"),
    ("ea737ade2e8d62225dbfab09c25f71f109e272f3",
     "P1086 Pairwise slot co-dependency distribution"),
    ("19b0752585992044b731e3960c2a9964c9f90e03",
     "P1087 Cross-kind exact edge overlap"),
    ("6f98b45a25a294e79e5ed935aa2a5c716109efe9",
     "P1088 Rebuild and reconcile exact private graph with P1079"),
    ("71e88f4dd322b8b59e1c45be7bc4dc9c5186e65b",
     "P1089 Integrate reconciled redacted dependency graph into read-only evidence"),
)


# Exact immutable already-merged historical reconciliation chains.  The
# functional commits are not rewritten; correction and merge commits earn
# zero credit.  All live squash, exact CI, status and receipt gates still run.
_RECONCILED_GROUPS = {
    ("bf79b70c842b03799740a5857a5efea1b9abd80f",
     "b3bbc922767420ed8a508dfca75a4b0970ca6f27", 1146,
     "0945e8cb78bf96adddb0ca1e4f55ee542273b944"): (
        ("bcd70956f1ee0143fab890caaaf91a14639380e7",
         ("417eae05478e6ae5a1b3a13a1fc6077b42a79df9",),
         "4f46c4adc502226a6af5f93cc1f5648a14bbbf53"),
        ("bf79b70c842b03799740a5857a5efea1b9abd80f",
         ("bcd70956f1ee0143fab890caaaf91a14639380e7",),
         "bdb9bdf18c94b35c11eb2bf1d0297367fcf24a81"),
        ("0945e8cb78bf96adddb0ca1e4f55ee542273b944",
         ("bcd70956f1ee0143fab890caaaf91a14639380e7",),
         "e6ff3ebab4dee28363067f082a697c6f4282c304"),
        ("b3bbc922767420ed8a508dfca75a4b0970ca6f27",
         ("0945e8cb78bf96adddb0ca1e4f55ee542273b944",
          "bf79b70c842b03799740a5857a5efea1b9abd80f"),
         "d9e3441c1f80085b11872ce3d51f7898dbbd83da"),
    ),
    ("6e01b57d321b85f8b048c6c033f5b55b86555cbe",
     "90ce1cf1304ad2eb225986bd6336fdebad7596a4", 1147,
     "912aa9fb89fa98c8154c61effb47c4ea3aeda769"): (
        ("bcd70956f1ee0143fab890caaaf91a14639380e7",
         ("417eae05478e6ae5a1b3a13a1fc6077b42a79df9",),
         "4f46c4adc502226a6af5f93cc1f5648a14bbbf53"),
        ("bf79b70c842b03799740a5857a5efea1b9abd80f",
         ("bcd70956f1ee0143fab890caaaf91a14639380e7",),
         "bdb9bdf18c94b35c11eb2bf1d0297367fcf24a81"),
        ("6e01b57d321b85f8b048c6c033f5b55b86555cbe",
         ("bf79b70c842b03799740a5857a5efea1b9abd80f",),
         "d9e3441c1f80085b11872ce3d51f7898dbbd83da"),
        ("912aa9fb89fa98c8154c61effb47c4ea3aeda769",
         ("bcd70956f1ee0143fab890caaaf91a14639380e7",),
         "07f963324af2ed8ff688a0fd84ffa3b1fa19ff6b"),
        ("6168d92b9404b45f32182ccd1f4fdc637b668059",
         ("912aa9fb89fa98c8154c61effb47c4ea3aeda769",),
         "ff8ccf760462d0f578060ec68cd7df1e9c5476a2"),
        ("6eab4c2629e211f9182885cc0d510fae0bd7a8af",
         ("6168d92b9404b45f32182ccd1f4fdc637b668059",
          "bf79b70c842b03799740a5857a5efea1b9abd80f"),
         "dc972522e23c3239e6374040b860a354b6a16fd8"),
        ("90ce1cf1304ad2eb225986bd6336fdebad7596a4",
         ("6eab4c2629e211f9182885cc0d510fae0bd7a8af",
          "6e01b57d321b85f8b048c6c033f5b55b86555cbe"),
         "319f4f879e814e4982d07bee9aa2c8c76aeb5bb0"),
    ),
}


def _verify_reconciled_group(get, items, base, head):
    if len(items) != 1:
        return False
    item = items[0]
    chain = _RECONCILED_GROUPS.get((base, head, item["checkpoint"], item["commit"]))
    if chain is None:
        return False
    for ident, parents, tree in chain:
        commit = get("/commits/" + ident)
        require(commit.get("sha") == ident
                and tuple(p["sha"] for p in commit["parents"]) == parents
                and commit["commit"]["tree"]["sha"] == tree,
                "CEP002_GROUP_COMMIT_CHAIN")
        if ident == item["commit"]:
            require(commit["commit"]["message"].splitlines()[0].startswith(
                f"P{item['checkpoint']}:"), "CEP002_GROUP_COMMIT_CHAIN")
    return True


def verify_group_chain(get, items, base, head):
    if _verify_reconciled_group(get, items, base, head):
        return
    historical = ((base, head) == (
        "f5f3af82df2aa1790fbe1beaae3b9449f903a49d",
        "71e88f4dd322b8b59e1c45be7bc4dc9c5186e65b",
    ) and [(item["checkpoint"], item["commit"]) for item in items] == [
        (1080 + index, entry[0])
        for index, entry in enumerate(PR484_HISTORICAL_TITLES)
    ])
    historical_titles = dict(PR484_HISTORICAL_TITLES) if historical else {}
    previous = base
    parent_tree = get("/commits/" + base)["commit"]["tree"]["sha"]
    for item in items:
        commit = get("/commits/" + item["commit"])
        tree = commit["commit"]["tree"]["sha"]
        require(commit.get("sha") == item["commit"]
                and [p["sha"] for p in commit["parents"]] == [previous]
                and (commit["commit"]["message"].splitlines()[0].startswith(
                    f"P{item['checkpoint']}:")
                     or commit["commit"]["message"] == historical_titles.get(item["commit"]))
                and sha(tree) and tree != parent_tree, "CEP002_GROUP_COMMIT_CHAIN")
        previous, parent_tree = item["commit"], tree
    if previous != head:
        # PR #476 had one independently CI-tested, zero-credit Ruff E741
        # correction after P1029. Bind only this immutable historical suffix;
        # never admit an arbitrary extra commit or count it as a checkpoint.
        require((base, previous, head) == (
            "ceba9f38cf40ce15ee94f966f1889ee466caca17",
            "a5b513a41366b65f5dac7d1c2def3ef6a228b82f",
            "96f8ab0ef287387870c74c069e5412f96b627dec",
        ) and [item["checkpoint"] for item in items] == list(range(1020, 1030)),
                "CEP002_GROUP_HEAD")
        correction = get("/commits/" + head)
        require(correction.get("sha") == head
                and [p["sha"] for p in correction["parents"]] == [previous]
                and correction["commit"]["tree"]["sha"]
                == "c2d38524f099ba45ba86558a80970a959a97cacf"
                and correction["commit"]["tree"]["sha"] != parent_tree,
                "CEP002_GROUP_HEAD")


# No owner-approved parked MFX draft IDs are currently registered.
# Do not import the unrelated MST draft numbers.
PARKED_DRAFTS = frozenset()


def native_pending_prs(get):
    """Read-only inventory; not a group acceptance or chat closure gate."""
    active, parked, seen = [], [], set()
    for page in range(1, 101):
        rows = get(f"/pulls?state=open&per_page=100&page={page}")
        require(isinstance(rows, list) and len(rows) <= 100,
                "CEP002_OPEN_PR_PAGE")
        for pr in rows:
            require(isinstance(pr, dict), "CEP002_OPEN_PR_IDENTITY")
            number = pr.get("number")
            head, base = pr.get("head"), pr.get("base")
            require(positive(number) and number not in seen
                    and type(pr.get("draft")) is bool
                    and isinstance(head, dict) and isinstance(base, dict)
                    and sha(head.get("sha")) and sha(base.get("sha")),
                    "CEP002_OPEN_PR_IDENTITY")
            seen.add(number)
            row = {"pr": number, "head": head["sha"], "base": base["sha"],
                   "draft": pr["draft"]}
            (parked if number in PARKED_DRAFTS and pr["draft"] else active).append(row)
        if len(rows) < 100:
            return sorted(active, key=lambda p: p["pr"]), sorted(parked, key=lambda p: p["pr"])
    raise ValueError("CEP002_OPEN_PR_INVENTORY_INCOMPLETE")


def native_review(batch):
    """Verified ledger snapshot for consistency review, never permission to stop."""
    require(batch.get("pre_end") == "REVIEW_REQUIRED"
            and "active_open_prs" in batch and "parked_drafts" in batch
            and "main_matches_ledger" in batch
            and sha(batch.get("last_verified_ledger_main")),
            "CEP002_NATIVE_REVIEW_SNAPSHOT")
    result = dict(batch)
    result.update(execution_mode="BATCH_NATIVE", turn_gate="MEASUREMENT_ONLY",
                  turn_target=None, may_close_automatically=False,
                  directive="RECONCILE_AND_CONTINUE_OR_REPORT_REAL_BLOCKER",
                  pre_end_scope="CONSISTENCY_ONLY_OPERATOR_ATTESTED")
    return result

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
    require("native_activation" not in state, "CEP002_NATIVE_IN_ISSUE_BODY")
    records = list(state["records"])
    legacy_turn_prefix(state, records)
    turns = {}
    page = 1
    while True:
        comments = get(f"/issues/{issue_number}/comments?per_page=100&page={page}")
        for comment in comments:
            body = comment["body"]
            if body.startswith(NATIVE_START):
                native_activation(fenced_json(body), state, records, turns)
                continue
            if body.startswith(GROUP_RECEIPT):
                require("native_activation" in state, "CEP002_GROUP_BEFORE_ACTIVATION")
                payload = fenced_json(body)
                require(isinstance(payload, dict) and set(payload) == {"batch_id", "record"}
                        and payload["batch_id"] == state["batch_id"]
                        and isinstance(payload["record"], dict)
                        and set(payload["record"]) == GROUP_FIELDS, "CEP002_GROUP_RECEIPT")
                records.append(payload["record"])
                continue
            if body.startswith(TURN_START):
                require("native_activation" not in state, "CEP002_LEGACY_TURN_AFTER_ACTIVATION")
                turn_start(fenced_json(body), state, records, turns)
                continue
            if body.startswith(TURN_END):
                require("native_activation" not in state, "CEP002_LEGACY_TURN_AFTER_ACTIVATION")
                turn_end(fenced_json(body), state, records, turns)
                continue
            if not body.startswith("MFX-CEP-002 RECEIPT\n"):
                continue
            require("native_activation" not in state, "CEP002_LEGACY_RECEIPT_AFTER_ACTIVATION")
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
    if not turns and "native_activation" not in state:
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


def expected_main_jobs(get, commit, jobs):
    names = {j.get("name") for j in jobs}
    if names == MAIN_JOBS:
        return MAIN_JOBS
    require(names in (SHARDED_MAIN_JOBS, PARALLEL_MAIN_JOBS, WHEEL_PARALLEL_MAIN_JOBS), "CEP002_MAIN_JOB_SET")
    require(sha(commit), "CEP002_SHARDED_COMMIT_SHA")
    blob = get("/contents/" + WORKFLOW + "?ref=" + commit).get("sha")
    if names == WHEEL_PARALLEL_MAIN_JOBS:
        require(blob == WHEEL_PARALLEL_WORKFLOW_BLOB, "CEP002_WHEEL_PARALLEL_WORKFLOW_IDENTITY")
        return WHEEL_PARALLEL_MAIN_JOBS
    if names == PARALLEL_MAIN_JOBS:
        require(blob == PARALLEL_WORKFLOW_BLOB, "CEP002_PARALLEL_WORKFLOW_IDENTITY")
        return PARALLEL_MAIN_JOBS
    require(blob in SHARDED_WORKFLOW_BLOBS, "CEP002_SHARDED_WORKFLOW_IDENTITY")
    return SHARDED_MAIN_JOBS


def workflow_schema(get, commit):
    require(sha(commit), "CEP002_WORKFLOW_COMMIT")
    blob = get("/contents/" + WORKFLOW + "?ref=" + commit).get("sha")
    if blob in SERIAL_WORKFLOW_BLOBS:
        return "SERIAL"
    if blob == WHEEL_PARALLEL_WORKFLOW_BLOB:
        return "WHEEL_PARALLEL"
    if blob == PARALLEL_WORKFLOW_BLOB:
        return "PARALLEL"
    require(blob in SHARDED_WORKFLOW_BLOBS, "CEP002_WORKFLOW_IDENTITY")
    return "SHARDED"


def native_job_status(get, commit, run_id, schema, event):
    """Bind exact native checks to the selected run, never to another attempt."""
    require(schema in ("SERIAL", "SHARDED", "PARALLEL", "WHEEL_PARALLEL") and event in ("push", "pull_request"),
            "CEP002_NATIVE_SCHEMA_EVENT")
    payload = get(f"/actions/runs/{run_id}/jobs?filter=latest&per_page=100")
    jobs = payload["jobs"]
    expected_jobs = {"SERIAL": MAIN_JOBS, "SHARDED": SHARDED_MAIN_JOBS,
                     "PARALLEL": PARALLEL_MAIN_JOBS,
                     "WHEEL_PARALLEL": WHEEL_PARALLEL_MAIN_JOBS}[schema]
    if schema != "SERIAL":
        attempt = get(f"/actions/runs/{run_id}")["run_attempt"]
        require(positive(attempt) and all(type(j.get("run_attempt")) is int
                and j["run_attempt"] == attempt for j in jobs),
                "CEP002_MIXED_RUN_ATTEMPT")
    require(payload["total_count"] == len(jobs) == len(expected_jobs)
            and {j["name"] for j in jobs} == expected_jobs, "CEP002_MAIN_JOB_SET")
    ids = set()
    for job in jobs:
        expected = "skipped" if job["name"] == (DIAGNOSTIC_JOB if event == "push" else PUBLISH_JOB) else "success"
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
    if event == "push":
        statuses = get("/commits/" + commit + "/status")["statuses"]
        matches = [s for s in statuses if s.get("context") == CONTEXT]
        target = f"https://github.com/{REPO}/actions/runs/{run_id}"
        require(len(matches) == 1 and matches[0].get("state") == "success"
                and matches[0].get("target_url") == target,
                "CEP002_EXACT_MAIN_PUBLISHER_STATUS")


def main_status(get, commit, run_id):
    schema = workflow_schema(get, commit)
    native_job_status(get, commit, run_id, schema, "push")
    return schema


def verify(get, state, records):
    seen_pr, seen_runs, seen_merge = set(), set(), set()
    previous = state["anchor"]
    count = 0
    activation = state.get("native_activation")
    activated = False
    last_main_run = None
    short_groups = 0
    def activate(previous_sha):
        merge = activation["governance_merge"]
        run = activation["governance_main_run"]
        require(run not in seen_runs and merge not in seen_merge,
                "CEP002_NATIVE_DUPLICATE_GOVERNANCE")
        comparison = get("/compare/" + previous_sha + "..." + merge)
        require(comparison.get("status") == "ahead"
                and comparison["merge_base_commit"]["sha"] == previous_sha,
                "CEP002_NATIVE_GOVERNANCE_ANCESTRY")
        successful_run(get, run, "push", merge)
        main_status(get, merge, run)
        seen_runs.add(run)
        seen_merge.add(merge)
        return merge, run

    for record in records:
        if activation is not None and not activated and count == activation["start_completed"]:
            previous, last_main_run = activate(previous)
            activated = True
        require(isinstance(record, dict), "CEP002_RECORD_FIELDS")
        number = state["start"] + count
        grouped = set(record) == GROUP_FIELDS
        require(grouped == activated, "CEP002_WRONG_RECEIPT_MODE")
        if grouped:
            items = group_items(record, number)
            if len(items) < TURN_MINIMUM:
                short_groups += 1
        else:
            require(set(record) == RECORD_FIELDS, "CEP002_RECORD_FIELDS")
            require(type(record["checkpoint"]) is int and record["checkpoint"] == number,
                    "CEP002_NON_SEQUENTIAL_CHECKPOINT")
            items = None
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
        if grouped:
            verify_group_chain(get, items, base, head)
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
        schema = main_status(get, merge, main_run)
        if schema != "SERIAL":
            require(workflow_schema(get, head) == schema, "CEP002_PR_WORKFLOW_SCHEMA")
            native_job_status(get, head, pr_run, schema, "pull_request")
        previous = merge
        seen_pr.add(pr_id)
        seen_runs.update((pr_run, main_run))
        seen_merge.add(merge)
        last_main_run = main_run
        count += len(items) if grouped else 1
    if activation is not None and not activated:
        require(count == activation["start_completed"], "CEP002_NATIVE_START_COUNT")
        previous, last_main_run = activate(previous)
    head = get("/branches/main")["commit"]["sha"]
    require(sha(head), "CEP002_MAIN_SHA")
    if head != previous:
        comparison = get("/compare/" + previous + "..." + head)
        require(comparison.get("status") == "ahead"
                and comparison["merge_base_commit"]["sha"] == previous,
                "CEP002_MAIN_ANCESTRY")
    numeric = count >= state["target"]
    if activation is not None:
        # All accepted-receipt evidence above remains mandatory. The native
        # PRE-END snapshot only inventories pending work and main ancestry.
        active, parked = native_pending_prs(get)
        pending = {"active_open_prs": active, "parked_drafts": parked,
                   "last_verified_ledger_main": previous,
                   "main_matches_ledger": head == previous}
        ready = True
    else:
        # Historical pre-native behavior is retained, including closure review.
        open_prs = get("/pulls?state=open&per_page=1")
        ready = numeric and not open_prs and head == previous
        if ready:
            main_status(get, head, last_main_run)
        pending = {}
    return {**pending, "batch_id": state["batch_id"], "completed": count,
            "target": state["target"], "remaining": max(0, state["target"] - count),
            "next_checkpoint": state["start"] + count, "main_sha": head,
            "bcg": "PASS" if numeric else "NOT_MET",
            "pre_end": "REVIEW_REQUIRED" if ready else "NOT_MET",
            "directive": "REVIEW_PRE_END" if ready else "CONTINUE_OR_REPORT_REAL_BLOCKER",
            "handoff": "OPERATOR_ATTESTED_NOT_INDEPENDENT_DRIVE_VERIFICATION",
            "group_count": sum(set(r) == GROUP_FIELDS for r in records),
            "short_groups_review_required": short_groups,
            "may_close_automatically": False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--issue", required=True, type=int)
    parser.add_argument("--turn-id", help="Latest registered foreground functional turn")
    parser.add_argument("--hosted-full", action="store_true", help="Full live audit with immutable commit batching")
    args = parser.parse_args()
    try:
        if args.hosted_full:
            from tools.mfx_cep002_hosted import full_audit
            require(args.turn_id is None, "HOSTED_NO_LEGACY_TURN")
            result = full_audit(api, args.issue, ledger_snapshot, verify, native_review)
        else:
            state, records, turns = ledger_snapshot(api, args.issue)
            evidence = verify(api, state, records)
            result = (native_review(evidence) if "native_activation" in state
                      else turn_review(evidence, turns, args.turn_id))
    except (ValueError, KeyError, TypeError, OSError, HTTPException) as exc:
        print(json.dumps({"bcg": "UNVERIFIED", "turn_gate": "UNVERIFIED", "pre_end": "NOT_MET", "error": str(exc)}))
        return 2
    print(json.dumps(result, sort_keys=True))
    return 0 if result["pre_end"] == "REVIEW_REQUIRED" else 1


if __name__ == "__main__":
    raise SystemExit(main())
