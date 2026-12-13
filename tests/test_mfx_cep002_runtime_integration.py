"""Exact protected runtime review pin and foreground routing contract."""
from hashlib import sha256
import json
from pathlib import Path
import unittest

from tools.mfx_cep002_runtime import REVIEW_FILE, REVIEW_PIN, verifier_identity, runtime_audit

# Exact historical and transition fingerprints, never a replacement baseline pin.
HISTORICAL_VERIFIER = '44b0c89a17d47019b1ad14a08d7f5222d11cf9ff'
WHEEL_CANDIDATE_VERIFIER = 'a3dde50c6d0efcbd43c681aa3e9785125366ab79'
PR476_CORRECTION_VERIFIER = '5611f24862c039183547ee38099056f31422c43c'
PR484_TITLE_CORRECTION_VERIFIER = '47f2a31a69ec9826e2d1694d317d05cbba535766'


class RuntimeIntegrationTests(unittest.TestCase):
    def test_review_pin_and_verifier_bytes(self):
        raw = REVIEW_FILE.read_bytes()
        self.assertEqual(sha256(raw).hexdigest(), REVIEW_PIN)
        review = json.loads(raw)
        self.assert_exact_review_or_transition(review)
        self.assertEqual(review["repo"] if "repo" in review else review["issue"], 304)
        self.assertFalse(review["acceptance_authority"])
        self.assertFalse(review["incremental_baseline_authorized"])

    def test_owner_runtime_manual_full_and_pr_native_proof(self):
        workflow = Path(".github/workflows/mfx-cep002-hosted.yml").read_text()
        for required in (
            'github.event.comment.author_association == \'OWNER\'',
            'github.event.comment.body == \'MFX-CEP-002 AUDIT REQUEST\'',
            'if [ "$AUDIT_EVENT" = issue_comment ] || { [ "$AUDIT_HEAD" = mfx-cep002-incremental-integrated-p888 ]',
            'github.head_ref == \'mfx-ci-admission-queue-policy-p939\'',
            '[ "$AUDIT_HEAD" = mfx-ci-admission-queue-policy-p939 ]',
            'python -m tools.mfx_cep002_runtime --issue 304',
            'python -m tools.mfx_cep002_batch --issue 304 --hosted-full',
            'r["runtime_review_revalidated"] is True',
            'r["all_mutable_receipt_checks_live"] is True',
        ):
            self.assertIn(required, workflow)
        self.assertNotIn(": write", workflow)
        self.assertNotIn("schedule:", workflow)

    def test_refresh_native_proof_route_is_exact_and_remains_read_only(self):
        workflow = Path(".github/workflows/mfx-cep002-hosted.yml").read_text()
        self.assertEqual(workflow.count("github.head_ref == 'mfx-cep002-runtime-refresh-exact-main'"), 1)
        self.assertEqual(workflow.count('[ "$AUDIT_HEAD" = mfx-cep002-runtime-refresh-exact-main ]'), 2)
        self.assertIn("github.event.pull_request.head.repo.full_name == github.repository", workflow)
        self.assertIn('r["audit_mode"]=="INCREMENTAL_IMMUTABLE_CANDIDATE"', workflow)
        self.assertIn('r["runtime_review_revalidated"] is True', workflow)
        self.assertIn('r["all_mutable_receipt_checks_live"] is True', workflow)
        self.assertIn('r["acceptance_authority"] is False', workflow)
        self.assertIn("python -m tools.mfx_cep002_batch --issue 304 --hosted-full", workflow)
        self.assertNotIn(": write", workflow)
        self.assertNotIn("schedule:", workflow)


    def test_gateway_diagnostic_native_proof_is_exact_read_only(self):
        workflow = Path(".github/workflows/mfx-cep002-hosted.yml").read_text()
        self.assertEqual(workflow.count("github.head_ref == 'mfx-cep002-gateway-diagnostic-native-proof'"), 1)
        self.assertEqual(workflow.count('[ "$AUDIT_HEAD" = mfx-cep002-gateway-diagnostic-native-proof ]'), 2)
        self.assertIn("github.event.pull_request.head.repo.full_name == github.repository", workflow)
        self.assertIn('r["all_mutable_receipt_checks_live"] is True', workflow)
        self.assertIn('r["acceptance_authority"] is False', workflow)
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
        self.assert_exact_review_or_transition(json.loads(REVIEW_FILE.read_bytes()))

    def assert_exact_review_or_transition(self, review):
        current = verifier_identity()
        if current == review["verifier_sha"]:
            self.assertIn(current, (HISTORICAL_VERIFIER, WHEEL_CANDIDATE_VERIFIER,
                                    PR484_TITLE_CORRECTION_VERIFIER))
        else:
            # Known engineering transition only. The historical baseline cannot
            # be reused against changed verifier bytes. Unknown drift fails CI.
            self.assertIn((review["verifier_sha"], current), (
                (HISTORICAL_VERIFIER, WHEEL_CANDIDATE_VERIFIER),
                (WHEEL_CANDIDATE_VERIFIER, PR476_CORRECTION_VERIFIER),
                (WHEEL_CANDIDATE_VERIFIER, PR484_TITLE_CORRECTION_VERIFIER),
            ))
            self.assert_fallback_for_actual_verifier(current)

    def assert_fallback_for_actual_verifier(self, current):
        from unittest.mock import Mock
        full = Mock(return_value={"acceptance_authority": False, "api_requests": 1})
        download, incremental, review = Mock(), Mock(), Mock()
        result = runtime_audit(Mock(), download, 304, REVIEW_FILE.read_bytes,
                               REVIEW_PIN, lambda: current, review_archive=review,
                               incremental=incremental, full=full)
        self.assertEqual(result["audit_mode"], "FULL_LIVE_GITHUB_FALLBACK")
        self.assertEqual(result["fallback_reason"], "RUNTIME_REVIEW_IDENTITY")
        self.assertFalse(result["runtime_review_revalidated"])
        self.assertTrue(result["all_mutable_receipt_checks_live"])
        self.assertFalse(result["runtime_acceptance_authority"])
        self.assertEqual(result["runtime_artifact_download_attempts"], 0)
        full.assert_called_once_with()
        download.assert_not_called()
        incremental.assert_not_called()
        review.assert_not_called()

    def test_unreviewed_fingerprint_never_reuses_baseline(self):
        self.assert_fallback_for_actual_verifier("0" * 40)
