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
