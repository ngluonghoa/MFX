"""Synthetic CEP-002 checks; no network, no live issue modification."""
import copy
import json
import unittest
from unittest.mock import patch, MagicMock

from tools.mfx_cep002_batch import api, ledger, verify, MAIN_JOBS, DIAGNOSTIC_JOB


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
