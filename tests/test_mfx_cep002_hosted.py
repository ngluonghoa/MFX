"""Hosted CLI uses the same full verifier; immutable-only request savings."""
import unittest
from tools.mfx_cep002_hosted import BulkCommitRead, full_audit


def commit(sha, parent):
    return {"sha": sha, "parents": [{"sha": parent}],
            "commit": {"tree": {"sha": "f"*40}, "message": "test"}}


class HostedControllerTests(unittest.TestCase):
    def test_bulk_commit_inventory_is_reused_but_mutable_status_is_always_fresh(self):
        a, b, c = "a"*40, "b"*40, "c"*40
        calls = []
        def get(path):
            calls.append(path)
            if path == "/pulls/1":
                return {"merged": True, "commits": 2, "head": {"sha": c}}
            if path == "/pulls/1/commits?per_page=100":
                return [commit(b, a), commit(c, b)]
            return {"state": len(calls)}
        reader = BulkCommitRead(get)
        reader("/pulls/1")
        self.assertEqual(reader("/commits/"+b), commit(b, a))
        self.assertEqual(reader("/commits/"+c), commit(c, b))
        self.assertNotEqual(reader("/commits/"+c+"/status"), reader("/commits/"+c+"/status"))
        self.assertEqual(reader.hits, 2)
        self.assertEqual(reader.calls, 4)

    def test_bulk_rejects_missing_duplicate_and_wrong_head(self):
        a, b, c = "a"*40, "b"*40, "c"*40
        for rows in ([commit(b, a)], [commit(b, a), commit(b, a)],
                     [commit(c, a), commit(b, c)]):
            def get(path):
                return rows if "/commits?" in path else {
                    "merged": True, "commits": 2, "head": {"sha": c}}
            with self.assertRaisesRegex(ValueError, "HOSTED_COMMIT"):
                BulkCommitRead(get)("/pulls/1")

    def test_full_audit_calls_existing_verifier_and_rejects_snapshot_drift(self):
        state = {"native_activation": {}}
        records = [{"checkpoint": 1}]
        def snapshot(get, issue):
            self.assertEqual(issue, 304)
            return state, list(records), {}
        def verify(get, st, rec):
            self.assertEqual(st, state)
            self.assertEqual(rec, records)
            return {"main_sha": "a"*40, "bcg": "PASS"}
        def api(path):
            self.assertEqual(path, "/branches/main")
            return {"commit": {"sha": "a"*40}}
        report = full_audit(api, 304, snapshot, verify, lambda x: x)
        self.assertFalse(report["acceptance_authority"])
        self.assertFalse(report["incremental_baseline_authorized"])
        self.assertEqual(len(report["ledger_fingerprint"]), 64)
        def changed(get, st, rec):
            records.append({"checkpoint": 2})
            return {"main_sha": "a"*40, "bcg": "PASS"}
        with self.assertRaisesRegex(ValueError, "HOSTED_LEDGER_CHANGED"):
            full_audit(api, 304, snapshot, changed, lambda x: x)

    def test_full_audit_rejects_main_drift(self):
        with self.assertRaisesRegex(ValueError, "HOSTED_MAIN_CHANGED"):
            full_audit(lambda _: {"commit": {"sha": "b"*40}}, 304,
                       lambda *_: ({"native_activation": {}}, [], {}),
                       lambda *_: {"main_sha": "a"*40}, lambda x: x)

    def test_full_audit_rejects_main_changed_before_verifier_snapshot(self):
        heads = iter(("b"*40, "a"*40))
        with self.assertRaisesRegex(ValueError, "HOSTED_MAIN_CHANGED"):
            full_audit(lambda _: {"commit": {"sha": next(heads)}}, 304,
                       lambda *_: ({"native_activation": {}}, [], {}),
                       lambda *_: {"main_sha": "a"*40}, lambda x: x)

    def test_owner_comment_trigger_is_exact_readonly_and_not_scheduled(self):
        from pathlib import Path
        workflow = Path(".github/workflows/mfx-cep002-hosted.yml").read_text()
        for guard in (
            "issue_comment:", "types: [created]", "github.event.issue.number == 304",
            "github.repository == 'ngluonghoa/MFX'", "!github.event.issue.pull_request",
            "github.event.issue.state == 'open'", "github.event.action == 'created'",
            "github.actor == 'ngluonghoa'", "github.event.comment.user.login == 'ngluonghoa'",
            "github.event.comment.author_association == 'OWNER'",
            "github.event.comment.body == 'MFX-CEP-002 AUDIT REQUEST'",
            "github.ref == 'refs/heads/main'", "persist-credentials: false",
            "python -m tools.mfx_cep002_batch --issue 304 --hosted-full",
        ):
            self.assertIn(guard, workflow)
        self.assertNotIn("schedule:", workflow)
        self.assertNotIn(": write", workflow)
