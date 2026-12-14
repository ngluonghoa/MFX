"""Synthetic CEP-002 checks; no network, no live issue modification."""
import copy
import json
import unittest
from unittest.mock import patch, MagicMock

from tools.mfx_cep002_batch import (
    api, ledger, ledger_snapshot, verify, MAIN_JOBS, DIAGNOSTIC_JOB,
    SERIAL_WORKFLOW_BLOBS,
    turn_review, TURN_START, TURN_END, TURN_LEGACY_RECEIPTS,
    native_review, NATIVE_START, GROUP_RECEIPT,
)


def fixture(count):
    state = {"schema": "MFX_CEP_002_V1", "batch_id": "test", "start": 289,
             "target": 10, "anchor": "a" * 40, "records": []}
    data = {}
    previous = state["anchor"]
    for i in range(count):
        pr, pr_run, main_run = i + 100, i + 1000, i + 2000
        head, merge, tree = (f"{i+100:040x}", f"{i+200:040x}", f"{i+300:040x}")
        state["records"].append({"checkpoint": 289 + i, "pr": pr, "pr_run": pr_run,
                                 "main_run": main_run, "merge": merge,
                                 "handoff_receipt": "CAS readback attested"})
        data[f"/pulls/{pr}"] = {"number": pr, "merged": True, "merge_commit_sha": merge,
                              "head": {"sha": head}, "base": {"sha": previous, "ref": "main"}}
        for rid, event, h in ((pr_run, "pull_request", head), (main_run, "push", merge)):
            data[f"/actions/runs/{rid}"] = {"id": rid, "event": event, "head_sha": h,
                                            "path": ".github/workflows/ci.yml",
                                            "status": "completed", "conclusion": "success",
                                            "head_branch": "main"}
        data[f"/contents/.github/workflows/ci.yml?ref={merge}"] = {"sha": sorted(SERIAL_WORKFLOW_BLOBS)[0]}
        data[f"/commits/{merge}"] = {"sha": merge, "parents": [{"sha": previous}],
                                    "commit": {"tree": {"sha": tree}}}
        data[f"/commits/{head}"] = {"sha": head, "commit": {"tree": {"sha": tree}}}
        jobs = [{"id": 100000 + i*10 + n, "name": name,
                 "run_id": main_run, "head_sha": merge, "status": "completed",
                 "conclusion": "skipped" if name == DIAGNOSTIC_JOB else "success"}
                for n, name in enumerate(sorted(MAIN_JOBS))]
        data[f"/actions/runs/{main_run}/jobs?filter=latest&per_page=100"] = {
            "total_count": len(jobs), "jobs": jobs}
        checks = [{"id": j["id"], "name": j["name"], "head_sha": merge,
                   "status": "completed", "conclusion": j["conclusion"],
                   "app": {"slug": "github-actions"},
                   "details_url": f"https://github.com/ngluonghoa/MFX/actions/runs/{main_run}/job/{j['id']}"}
                  for j in jobs]
        data[f"/commits/{merge}/check-runs?filter=all&per_page=100&page=1"] = {
            "check_runs": checks}
        data[f"/commits/{merge}/status"] = {"statuses": [
            {"context": "mfx/main-push-full-ci", "state": "success",
             "target_url": f"https://github.com/ngluonghoa/MFX/actions/runs/{main_run}"}]}
        previous = merge
    data["/branches/main"] = {"commit": {"sha": previous}}
    data["/pulls?state=open&per_page=1"] = []
    return state, data


class TestCEP002(unittest.TestCase):
    def test_below_target_cannot_close(self):
        state, data = fixture(3)
        r = verify(data.__getitem__, state, state["records"])
        self.assertEqual((r["completed"], r["remaining"], r["next_checkpoint"]), (3, 7, 292))
        self.assertEqual(r["bcg"], "NOT_MET")
        self.assertFalse(r["may_close_automatically"])

    def test_ten_and_eleven_are_valid_but_review_required(self):
        for count in (10, 11):
            state, data = fixture(count)
            r = verify(data.__getitem__, state, state["records"])
            self.assertEqual(r["bcg"], "PASS")
            self.assertEqual(r["pre_end"], "REVIEW_REQUIRED")
            self.assertFalse(r["may_close_automatically"])

    def test_no_skip_duplicate_or_fake_receipt(self):
        state, data = fixture(3)
        for field, value in (("checkpoint", 293), ("pr", 100),
                             ("pr_run", 1000), ("handoff_receipt", "")):
            records = copy.deepcopy(state["records"])
            records[1][field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                verify(data.__getitem__, state, records)

    def test_no_count_pending_or_wrong_exact_ci(self):
        for field, value in (("status", "in_progress"), ("head_sha", "f"*40),
                             ("event", "push"), ("conclusion", "failure")):
            state, data = fixture(1)
            data["/actions/runs/1000"][field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                verify(data.__getitem__, state, state["records"])

    def test_no_count_wrong_squash_or_native_status(self):
        state, data = fixture(1)
        merge = state["records"][0]["merge"]
        data["/commits/"+merge]["parents"] = []
        with self.assertRaises(ValueError):
            verify(data.__getitem__, state, state["records"])
        state, data = fixture(1)
        data["/commits/"+merge+"/status"]["statuses"] = []
        with self.assertRaises(ValueError):
            verify(data.__getitem__, state, state["records"])

    def test_main_job_set_and_exact_evidence_fail_closed(self):
        for field, value in (("name", "wrong"), ("run_id", 99), ("head_sha", "f"*40),
                             ("status", "in_progress"), ("conclusion", "failure")):
            state, data = fixture(1)
            jobs = data["/actions/runs/2000/jobs?filter=latest&per_page=100"]["jobs"]
            jobs[0][field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                verify(data.__getitem__, state, state["records"])

    def test_native_check_identity_mismatch_denied(self):
        for field, value in (("id", 99), ("head_sha", "f"*40),
                             ("app", {"slug": "other"}), ("details_url", "wrong"),
                             ("conclusion", "failure")):
            state, data = fixture(1)
            merge = state["records"][0]["merge"]
            checks = data[f"/commits/{merge}/check-runs?filter=all&per_page=100&page=1"]["check_runs"]
            checks[0][field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                verify(data.__getitem__, state, state["records"])

    def test_exact_publisher_pointer_required(self):
        state, data = fixture(1)
        merge = state["records"][0]["merge"]
        data[f"/commits/{merge}/status"]["statuses"][0]["target_url"] = (
            "https://github.com/ngluonghoa/MFX/actions/runs/999")
        with self.assertRaisesRegex(ValueError, "CEP002_EXACT_MAIN_PUBLISHER_STATUS"):
            verify(data.__getitem__, state, state["records"])

    def test_unrelated_workflow_and_check_pagination(self):
        state, data = fixture(1)
        merge = state["records"][0]["merge"]
        path = f"/commits/{merge}/check-runs?filter=all&per_page=100&page="
        selected = data[path+"1"]["check_runs"]
        data[path+"1"] = {"check_runs": [
            {"id": n+1, "name": "unrelated", "conclusion": "failure"}
            for n in range(100)]}
        data[path+"2"] = {"check_runs": selected}
        self.assertEqual(verify(data.__getitem__, state, state["records"])["completed"], 1)

    def test_open_pr_blocks_pre_end(self):
        state, data = fixture(10)
        data["/pulls?state=open&per_page=1"] = [{"number": 999}]
        r = verify(data.__getitem__, state, state["records"])
        self.assertEqual(r["bcg"], "PASS")
        self.assertEqual(r["pre_end"], "NOT_MET")

    def test_ledger_resume_and_target_floor(self):
        state, _ = fixture(2)
        record = state["records"].pop()
        issue = {"state": "open", "comments": 1, "updated_at": "fixed",
                 "body": "```json\n"+json.dumps(state)+"\n```"}
        payload = {"batch_id": state["batch_id"], "record": record}
        comments = [{"body": "MFX-CEP-002 RECEIPT\n```json\n"+json.dumps(payload)+"\n```"}]
        data = {"/issues/292": issue, "/issues/292/comments?per_page=100&page=1": comments}
        legacy = tuple((r["checkpoint"], r["pr"], r["merge"])
                       for r in state["records"] + [record])
        with patch("tools.mfx_cep002_batch.TURN_LEGACY_RECEIPTS", {"test": legacy}):
            actual, records = ledger(data.__getitem__, 292)
        self.assertEqual(actual["target"], 10)
        self.assertEqual(len(records), 2)
        state["target"] = 9
        issue["body"] = "```json\n"+json.dumps(state)+"\n```"
        with self.assertRaises(ValueError):
            ledger(data.__getitem__, 292)

    def test_no_closed_ledger_or_wrong_batch(self):
        state, _ = fixture(1)
        issue = {"state": "closed", "comments": 0, "updated_at": "fixed",
                 "body": "```json\n"+json.dumps(state)+"\n```"}
        with self.assertRaises(ValueError):
            ledger(lambda _: issue, 292)
        issue["state"] = "open"
        issue["comments"] = 1
        data = {"/issues/292": issue, "/issues/292/comments?per_page=100&page=1": [
            {"body": "MFX-CEP-002 RECEIPT\n```json\n"+
             json.dumps({"batch_id": "other", "record": state["records"][0]})+"\n```"}]}
        with self.assertRaises(ValueError):
            ledger(data.__getitem__, 292)

    def test_https_transport_fixed_host_no_redirect(self):
        with patch("tools.mfx_cep002_batch.HTTPSConnection") as factory:
            conn = factory.return_value
            response = MagicMock()
            response.status = 200
            response.read.return_value = b'{"ok": true}'
            conn.getresponse.return_value = response
            with patch.dict("os.environ", {"GH_TOKEN": "synthetic"}, clear=True):
                self.assertEqual(api("/issues/292"), {"ok": True})
            factory.assert_called_once_with("api.github.com", timeout=30)
            self.assertEqual(conn.request.call_args.args, ("GET", "/repos/ngluonghoa/MFX/issues/292"))
            self.assertEqual(conn.request.call_args.kwargs["headers"]["Authorization"], "Bearer synthetic")
            conn.close.assert_called_once()
            response.status = 302
            with self.assertRaisesRegex(ValueError, "CEP002_GITHUB_HTTP_302"):
                api("/issues/292")
            with self.assertRaisesRegex(ValueError, "CEP002_API_PATH"):
                api("//other.example")


class TestTurnGate(unittest.TestCase):
    def setup_ledger(self, inherited=0, new=0, scope=None, finish=False):
        state, data = fixture(inherited + new)
        records = state["records"]
        state["records"] = records[:inherited]
        start = {"batch_id": "test", "turn_id": "turn-1", "start_completed": inherited,
                 "remaining_scope": scope, "scope_ref": "Handoff finite scope" if scope is not None else None}
        def comment(prefix, payload):
            return {"body": prefix + "```json\n" + json.dumps(payload) + "\n```"}
        comments = [comment(TURN_START, start)]
        comments.extend(comment("MFX-CEP-002 RECEIPT\n", {"batch_id": "test", "record": r})
                        for r in records[inherited:])
        if finish:
            comments.append(comment(TURN_END, {"batch_id": "test", "turn_id": "turn-1",
                "completed_in_turn": new, "batch_completed": inherited + new,
                "turn_target": 10 if scope is None else scope, "reason": "operator report",
                "next_checkpoint": 289 + inherited + new, "scope_exhausted": False}))
        issue = {"state": "open", "comments": len(comments), "updated_at": "fixed",
                 "body": "```json\n" + json.dumps(state) + "\n```"}
        data["/issues/292"] = issue
        data["/issues/292/comments?per_page=100&page=1"] = comments
        legacy = tuple((r["checkpoint"], r["pr"], r["merge"]) for r in records[:inherited])
        return data, comments, legacy

    def review(self, inherited=0, new=0, scope=None, finish=False, identity="turn-1"):
        data, _, legacy = self.setup_ledger(inherited, new, scope, finish)
        with patch("tools.mfx_cep002_batch.TURN_LEGACY_RECEIPTS", {"test": legacy}):
            state, records, turns = ledger_snapshot(data.__getitem__, 292)
        return turn_review(verify(data.__getitem__, state, records), turns, identity)

    def test_inherited_batch_pass_does_not_pass_current_turn(self):
        r = self.review(4, 6)
        self.assertEqual((r["completed"], r["completed_in_turn"], r["bcg"], r["turn_gate"],
                          r["pre_end"]), (10, 6, "PASS", "NOT_MET", "NOT_MET"))

    def test_ten_new_or_more_can_review(self):
        for new in (10, 11):
            r = self.review(4, new)
            self.assertEqual((r["completed_in_turn"], r["turn_gate"], r["pre_end"]),
                             (new, "PASS", "REVIEW_REQUIRED"))

    def test_short_scope_requires_independent_review(self):
        r = self.review(7, 3, 3)
        self.assertEqual(r["turn_gate"], "SHORT_SCOPE_REVIEW_REQUIRED")
        self.assertEqual(r["directive"], "REVIEW_SHORT_SCOPE_AND_PRE_END")

    def test_short_scope_cannot_lower_batch_target(self):
        r = self.review(2, 3, 3)
        self.assertEqual((r["bcg"], r["pre_end"]), ("NOT_MET", "NOT_MET"))

    def test_no_current_turn_is_unverified(self):
        r = self.review(0, 10, identity=None)
        self.assertEqual((r["bcg"], r["turn_gate"], r["pre_end"]),
                         ("PASS", "UNVERIFIED", "NOT_MET"))

    def test_closed_turn_is_historical_only(self):
        r = self.review(0, 10, finish=True)
        self.assertEqual((r["turn_closed"], r["pre_end"], r["directive"]),
                         (True, "NOT_MET", "HISTORICAL_TURN_ONLY"))

    def test_bad_start_count_rejected(self):
        data, comments, legacy = self.setup_ledger(0, 1)
        comments[0]["body"] = comments[0]["body"].replace('"start_completed": 0', '"start_completed": 1')
        with patch("tools.mfx_cep002_batch.TURN_LEGACY_RECEIPTS", {"test": legacy}):
            with self.assertRaisesRegex(ValueError, "CEP002_TURN_START_COUNT"):
                ledger_snapshot(data.__getitem__, 292)

    def test_missing_start_rejected(self):
        data, comments, _ = self.setup_ledger(0, 1)
        del comments[0]
        with self.assertRaisesRegex(ValueError, "CEP002_UNREGISTERED_RECEIPT"):
            ledger_snapshot(data.__getitem__, 292)

    def test_duplicate_start_rejected(self):
        data, comments, _ = self.setup_ledger(0, 1)
        comments.insert(1, copy.deepcopy(comments[0]))
        with self.assertRaisesRegex(ValueError, "CEP002_TURN_ID"):
            ledger_snapshot(data.__getitem__, 292)

    def test_prior_turn_must_be_reconciled(self):
        data, comments, _ = self.setup_ledger(0, 1)
        comments.insert(1, {"body": comments[0]["body"].replace("turn-1", "turn-2")})
        with self.assertRaisesRegex(ValueError, "CEP002_PREVIOUS_TURN_NOT_RECONCILED"):
            ledger_snapshot(data.__getitem__, 292)

    def test_bad_end_counts_rejected(self):
        data, comments, _ = self.setup_ledger(0, 1, finish=True)
        comments[-1]["body"] = comments[-1]["body"].replace('"completed_in_turn": 1', '"completed_in_turn": 2')
        with self.assertRaisesRegex(ValueError, "CEP002_TURN_END_COUNTS"):
            ledger_snapshot(data.__getitem__, 292)

    def test_receipt_after_end_rejected(self):
        data, comments, _ = self.setup_ledger(0, 1, finish=True)
        comments.append(copy.deepcopy(comments[1]))
        with self.assertRaisesRegex(ValueError, "CEP002_RECEIPT_WITHOUT_ACTIVE_TURN"):
            ledger_snapshot(data.__getitem__, 292)

    def test_legacy_identity_pinned_and_no_new_batch_credit(self):
        legacy = TURN_LEGACY_RECEIPTS["MFX-P289-001"]
        self.assertEqual(tuple(r[0] for r in legacy), tuple(range(289, 299)))
        self.assertEqual(legacy[-1], (298, 301, "669cebc0d737f902dd2365291584e122042dded8"))
        data, _, _ = self.setup_ledger(1, 0)
        with self.assertRaisesRegex(ValueError, "CEP002_UNREGISTERED_RECEIPT"):
            ledger_snapshot(data.__getitem__, 292)

    def test_unknown_turn_id_rejected(self):
        with self.assertRaisesRegex(ValueError, "CEP002_CURRENT_TURN_REQUIRED"):
            self.review(0, 10, identity="other")

    def test_short_scope_requires_reference(self):
        data, comments, _ = self.setup_ledger(0, 1, scope=1)
        comments[0]["body"] = comments[0]["body"].replace('"scope_ref": "Handoff finite scope"', '"scope_ref": null')
        with self.assertRaisesRegex(ValueError, "CEP002_TURN_SCOPE"):
            ledger_snapshot(data.__getitem__, 292)


class TestBatchNative(unittest.TestCase):
    def native_fixture(self, count=10):
        state, data = fixture(2)
        legacy, receipt = state["records"]
        base = data[f"/pulls/{receipt['pr']}"]["base"]["sha"]
        head = data[f"/pulls/{receipt['pr']}"]["head"]["sha"]
        governance = "a" * 39 + "b"
        # Reuse the synthetic prior successful CI evidence for a governance commit,
        # but keep its IDs distinct from the legacy and grouped receipts.
        gstate, gdata = fixture(3)
        g = gstate["records"][2]
        governance = g["merge"]
        data.update({k: v for k, v in gdata.items() if (
            k.startswith(f"/actions/runs/{g['main_run']}")
            or k.startswith(f"/commits/{governance}")
            or k == f"/contents/.github/workflows/ci.yml?ref={governance}")})
        data[f"/compare/{base}...{governance}"] = {
            "status": "ahead", "merge_base_commit": {"sha": base}}
        state["native_activation"] = {"batch_id": "test", "start_completed": 1,
            "governance_merge": governance, "governance_main_run": g["main_run"],
            "approval": "owner approved"}
        data[f"/pulls/{receipt['pr']}"]["base"]["sha"] = governance
        merge = receipt["merge"]
        data[f"/commits/{merge}"]["parents"] = [{"sha": governance}]
        items = []
        previous = governance
        for n in range(count):
            commit = head if n == count - 1 else f"{n+5000:040x}"
            tree = data[f"/commits/{merge}"]["commit"]["tree"]["sha"] if n == count - 1 else f"{n+6000:040x}"
            data[f"/commits/{commit}"] = {"sha": commit, "parents": [{"sha": previous}],
                "commit": {"tree": {"sha": tree}, "message": f"P{290+n}: change"}}
            items.append({"checkpoint": 290+n, "commit": commit, "tests": ["test_example"]})
            previous = commit
        group = {k: v for k, v in receipt.items() if k != "checkpoint"}
        group.update(checkpoints=items, short_scope_reason=None if count >= 10 else "finite eligible scope")
        data["/pulls?state=open&per_page=100&page=1"] = []
        return state, data, [legacy, group]

    def test_group_accepts_shared_ci_once(self):
        state, data, records = self.native_fixture()
        r = native_review(verify(data.__getitem__, state, records))
        self.assertEqual((r["completed"], r["next_checkpoint"], r["group_count"],
                          r["bcg"], r["pre_end"], r["turn_gate"]),
                         (11, 300, 1, "PASS", "REVIEW_REQUIRED", "MEASUREMENT_ONLY"))

    def test_group_commit_or_ci_mismatch_rejected(self):
        state, data, records = self.native_fixture()
        item = records[1]["checkpoints"][3]
        data["/commits/" + item["commit"]]["parents"] = []
        with self.assertRaisesRegex(ValueError, "CEP002_GROUP_COMMIT_CHAIN"):
            verify(data.__getitem__, state, records)
        state, data, records = self.native_fixture()
        data["/actions/runs/1001"]["conclusion"] = "failure"
        with self.assertRaisesRegex(ValueError, "CEP002_EXACT_CI_REQUIRED"):
            verify(data.__getitem__, state, records)

    def test_pr484_exact_historical_titles_only(self):
        from tools.mfx_cep002_batch import verify_group_chain
        base = "f5f3af82df2aa1790fbe1beaae3b9449f903a49d"
        head = "71e88f4dd322b8b59e1c45be7bc4dc9c5186e65b"
        titles = (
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
        data = {"/commits/" + base: {"commit": {"tree": {"sha": "a" * 40}}}}
        items, previous = [], base
        for number, (commit, message) in enumerate(titles, 1080):
            items.append({"checkpoint": number, "commit": commit})
            data["/commits/" + commit] = {
                "sha": commit, "parents": [{"sha": previous}],
                "commit": {"tree": {"sha": f"{number + 2000:040x}"},
                           "message": message},
            }
            previous = commit
        verify_group_chain(data.__getitem__, items, base, head)
        for bad_head in ("b" * 40,):
            with self.assertRaisesRegex(ValueError, "CEP002_GROUP_COMMIT_CHAIN"):
                verify_group_chain(data.__getitem__, items, base, bad_head)
        for key, value in (("parents", []), ("sha", "b" * 40),
                           ("commit", {"tree": {"sha": "a" * 40}, "message": titles[0][1]}),
                           ("commit", {"tree": {"sha": "b" * 40}, "message": "P1080 other"})):
            bad = copy.deepcopy(data)
            bad["/commits/" + titles[0][0]][key] = value
            with self.assertRaisesRegex(ValueError, "CEP002_GROUP_COMMIT_CHAIN"):
                verify_group_chain(bad.__getitem__, items, base, head)

    def test_exact_reconciled_historical_groups_and_tamper_rejection(self):
        from tools.mfx_cep002_batch import _RECONCILED_GROUPS, verify_group_chain
        self.assertEqual({key[2] for key in _RECONCILED_GROUPS}, {1146, 1147})
        for (base, head, checkpoint, functional), chain in _RECONCILED_GROUPS.items():
            items = [{"checkpoint": checkpoint, "commit": functional}]
            data = {"/commits/" + ident: {
                "sha": ident, "parents": [{"sha": p} for p in parents],
                "commit": {"tree": {"sha": tree}, "message": f"P{checkpoint}: fixture"},
            } for ident, parents, tree in chain}
            verify_group_chain(data.__getitem__, items, base, head)
            for ident, _, _ in chain:
                for field in ("parents", "tree", "sha"):
                    changed = copy.deepcopy(data)
                    row = changed["/commits/" + ident]
                    if field == "tree":
                        row["commit"]["tree"]["sha"] = "f" * 40
                    else:
                        row[field] = [] if field == "parents" else "f" * 40
                    with self.assertRaisesRegex(ValueError, "CEP002_GROUP_COMMIT_CHAIN"):
                        verify_group_chain(changed.__getitem__, items, base, head)
            with self.assertRaisesRegex(ValueError, "CEP002_GROUP_COMMIT_CHAIN"):
                verify_group_chain(data.__getitem__, items, base, "f" * 40)
            with self.assertRaisesRegex(ValueError, "CEP002_GROUP_COMMIT_CHAIN"):
                verify_group_chain(data.__getitem__, items + items, base, head)

    def test_future_group_requires_colon_before_acceptance(self):
        state, data, records = self.native_fixture()
        item = records[1]["checkpoints"][0]
        data["/commits/" + item["commit"]]["commit"]["message"] = (
            f"P{item['checkpoint']} missing colon")
        with self.assertRaisesRegex(ValueError, "CEP002_GROUP_COMMIT_CHAIN"):
            verify(data.__getitem__, state, records)

    def test_pr476_exact_zero_credit_correction_chain(self):
        from tools.mfx_cep002_batch import verify_group_chain
        base = "ceba9f38cf40ce15ee94f966f1889ee466caca17"
        final = "a5b513a41366b65f5dac7d1c2def3ef6a228b82f"
        head = "96f8ab0ef287387870c74c069e5412f96b627dec"
        tree = "c2d38524f099ba45ba86558a80970a959a97cacf"
        data = {"/commits/" + base: {"commit": {"tree": {"sha": "a" * 40}}}}
        previous = base
        items = []
        for number in range(1020, 1030):
            commit = final if number == 1029 else f"{number:040x}"
            items.append({"checkpoint": number, "commit": commit})
            data["/commits/" + commit] = {
                "sha": commit, "parents": [{"sha": previous}],
                "commit": {"tree": {"sha": f"{number + 2000:040x}"},
                           "message": f"P{number}: regression fixture"},
            }
            previous = commit
        data["/commits/" + head] = {
            "sha": head, "parents": [{"sha": final}],
            "commit": {"tree": {"sha": tree}, "message": "lint correction"},
        }
        verify_group_chain(data.__getitem__, items, base, head)
        self.assertEqual(len(items), 10)
        with self.assertRaisesRegex(ValueError, "CEP002_GROUP_HEAD"):
            verify_group_chain(data.__getitem__, items, base, "b" * 40)
        for key, value in (
            ("parents", [{"sha": base}]),
            ("sha", "b" * 40),
            ("commit", {"tree": {"sha": "c" * 40}}),
        ):
            bad = copy.deepcopy(data)
            bad["/commits/" + head][key] = value
            with self.assertRaisesRegex(ValueError, "CEP002_GROUP_HEAD"):
                verify_group_chain(bad.__getitem__, items, base, head)

    def test_duplicate_or_skipped_checkpoint_rejected(self):
        for field, value in (("checkpoint", 999), ("commit", f"{5000:040x}"), ("tests", [])):
            state, data, records = self.native_fixture()
            records[1]["checkpoints"][1][field] = value
            with self.assertRaisesRegex(ValueError, "CEP002_GROUP_CHECKPOINT"):
                verify(data.__getitem__, state, records)

    def test_short_group_requires_reason_and_does_not_lower_bcg(self):
        state, data, records = self.native_fixture(2)
        result = verify(data.__getitem__, state, records)
        self.assertEqual((result["completed"], result["bcg"], result["short_groups_review_required"]),
                         (3, "NOT_MET", 1))
        records[1]["short_scope_reason"] = None
        with self.assertRaisesRegex(ValueError, "CEP002_GROUP_SCOPE"):
            verify(data.__getitem__, state, records)

    def test_group_without_activation_rejected(self):
        state, data, records = self.native_fixture()
        del state["native_activation"]
        with self.assertRaisesRegex(ValueError, "CEP002_WRONG_RECEIPT_MODE"):
            verify(data.__getitem__, state, records)

    def test_ledger_activation_and_group_are_append_only(self):
        state, _, records = self.native_fixture()
        activation = state.pop("native_activation")
        state["records"] = records[:1]
        legacy = tuple((r["checkpoint"], r["pr"], r["merge"]) for r in state["records"])
        def comment(prefix, payload):
            return {"body": prefix + "```json\n" + json.dumps(payload) + "\n```"}
        comments = [comment(NATIVE_START, activation), comment(GROUP_RECEIPT,
                    {"batch_id": "test", "record": records[1]})]
        issue = {"state": "open", "comments": len(comments), "updated_at": "fixed",
                 "body": "```json\n" + json.dumps(state) + "\n```"}
        data = {"/issues/292": issue, "/issues/292/comments?per_page=100&page=1": comments}
        with patch("tools.mfx_cep002_batch.TURN_LEGACY_RECEIPTS", {"test": legacy}):
            actual, parsed, _ = ledger_snapshot(data.__getitem__, 292)
            self.assertEqual(actual["native_activation"], activation)
            self.assertEqual(parsed, records)
            comments.append(comments[0])
            with self.assertRaises(ValueError):
                ledger_snapshot(data.__getitem__, 292)

    @staticmethod
    def open_pr(number, draft=True):
        return {"number": number, "draft": draft, "head": {"sha": "e"*40},
                "base": {"sha": "f"*40}}

    def test_native_pre_end_separate_from_bcg_and_open_pr(self):
        state, data, records = self.native_fixture(2)
        data["/pulls?state=open&per_page=100&page=1"] = [
            self.open_pr(400), self.open_pr(401, False)]
        r = native_review(verify(data.__getitem__, state, records))
        self.assertEqual((r["completed"], r["next_checkpoint"], r["bcg"], r["pre_end"]),
                         (3, 292, "NOT_MET", "REVIEW_REQUIRED"))
        self.assertEqual([p["pr"] for p in r["active_open_prs"]], [400, 401])
        self.assertEqual(r["parked_drafts"], [])
        self.assertEqual(r["directive"], "RECONCILE_AND_CONTINUE_OR_REPORT_REAL_BLOCKER")
        self.assertFalse(r["may_close_automatically"])

    def test_native_drafts_informational_and_no_foreign_parked_ids(self):
        state, data, records = self.native_fixture()
        data["/pulls?state=open&per_page=100&page=1"] = [
            self.open_pr(8), self.open_pr(17), self.open_pr(400, False)]
        r = native_review(verify(data.__getitem__, state, records))
        self.assertEqual(r["bcg"], "PASS")
        self.assertEqual(r["pre_end"], "REVIEW_REQUIRED")
        self.assertEqual([p["pr"] for p in r["active_open_prs"]], [8, 17, 400])
        self.assertEqual(r["parked_drafts"], [])

    def test_native_main_ahead_reported_not_credited(self):
        state, data, records = self.native_fixture()
        old, new = records[-1]["merge"], "b"*40
        data["/branches/main"]["commit"]["sha"] = new
        data[f"/compare/{old}...{new}"] = {
            "status": "ahead", "merge_base_commit": {"sha": old}}
        r = native_review(verify(data.__getitem__, state, records))
        self.assertFalse(r["main_matches_ledger"])
        self.assertEqual(r["last_verified_ledger_main"], old)
        self.assertEqual(r["main_sha"], new)
        self.assertEqual(r["completed"], 11)
        self.assertEqual(r["pre_end"], "REVIEW_REQUIRED")
        data[f"/compare/{old}...{new}"]["status"] = "diverged"
        with self.assertRaisesRegex(ValueError, "CEP002_MAIN_ANCESTRY"):
            verify(data.__getitem__, state, records)

    def test_native_pending_inventory_paginated_and_fail_closed(self):
        state, data, records = self.native_fixture()
        root = "/pulls?state=open&per_page=100&page="
        data[root+"1"] = [self.open_pr(n) for n in range(300, 400)]
        data[root+"2"] = [self.open_pr(400)]
        r = native_review(verify(data.__getitem__, state, records))
        self.assertEqual(len(r["active_open_prs"]), 101)
        for bad in ([self.open_pr(300)], [{"number": 8, "draft": True}], None, [None]):
            data[root+"2"] = bad
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                verify(data.__getitem__, state, records)

    def test_native_review_cannot_promote_incomplete_snapshot(self):
        for batch in ({"pre_end": "NOT_MET"}, {"pre_end": "REVIEW_REQUIRED"}):
            with self.assertRaisesRegex(ValueError, "CEP002_NATIVE_REVIEW_SNAPSHOT"):
                native_review(batch)
