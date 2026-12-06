"""Exact protected runtime review pin and foreground routing contract."""
from hashlib import sha256
import json
from pathlib import Path
import unittest

from tools.mfx_cep002_runtime import REVIEW_FILE, REVIEW_PIN, verifier_identity


class RuntimeIntegrationTests(unittest.TestCase):
    def test_review_pin_and_verifier_bytes(self):
        raw = REVIEW_FILE.read_bytes()
        self.assertEqual(sha256(raw).hexdigest(), REVIEW_PIN)
        review = json.loads(raw)
        self.assertEqual(review["verifier_sha"], verifier_identity())
        self.assertEqual(review["repo"] if "repo" in review else review["issue"], 304)
        self.assertFalse(review["acceptance_authority"])
        self.assertFalse(review["incremental_baseline_authorized"])

    def test_owner_runtime_manual_full_and_pr_native_proof(self):
        workflow = Path(".github/workflows/mfx-cep002-hosted.yml").read_text()
        for required in (
            'github.event.comment.author_association == \'OWNER\'',
            'github.event.comment.body == \'MFX-CEP-002 AUDIT REQUEST\'',
            'if [ "$AUDIT_EVENT" = issue_comment ] || [ "$AUDIT_HEAD" = mfx-cep002-incremental-integrated-p888 ]',
            'python -m tools.mfx_cep002_runtime --issue 304',
            'python -m tools.mfx_cep002_batch --issue 304 --hosted-full',
            'r["runtime_review_revalidated"] is True',
            'r["all_mutable_receipt_checks_live"] is True',
        ):
            self.assertIn(required, workflow)
        self.assertNotIn(": write", workflow)
        self.assertNotIn("schedule:", workflow)


    def test_pinned_transport_and_identity_are_separate(self):
        from tools.mfx_cep002_runtime import runtime_reader, PERSISTENT_PATH, PERSISTENT_BLOB
        from tools.mfx_cep002_batch import api
        from tools.mfx_cep002_persistent import PersistentGitHubRead
        from tempfile import TemporaryDirectory

        reader, route = runtime_reader()
        with reader as get:
            self.assertIsInstance(get, PersistentGitHubRead)
            self.assertEqual(route, 'PINNED_PERSISTENT_GET')
        with TemporaryDirectory() as folder:
            path = Path(folder) / "missing.py"
            for actual, pin in ((path, PERSISTENT_BLOB), (PERSISTENT_PATH, '0'*40)):
                reader, route = runtime_reader(actual, pin)
                with reader as get:
                    self.assertIs(get, api)
                    self.assertEqual(route, 'FRESH_TRANSPORT_FALLBACK')
        self.assertEqual(json.loads(REVIEW_FILE.read_bytes())["verifier_sha"],
                         verifier_identity())
