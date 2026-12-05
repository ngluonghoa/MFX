import json
import unittest
from hashlib import sha256
from unittest.mock import Mock
import zipfile

from tools.mfx_cep002_runtime import runtime_audit


class RuntimeAuditTests(unittest.TestCase):
    def setUp(self):
        self.baseline = b'baseline bytes'
        self.archive = b'original zip'
        self.verifier = 'a'*40
        self.r = {'schema': 'mfx.cep002.baseline.review.candidate.v1',
                  'issue': 304, 'verifier_sha': self.verifier, 'acceptance_authority': False,
                  'incremental_baseline_authorized': False, 'artifact_id': 12, 'run': 13,
                  'attempt': 1, 'checkout': 'b'*40, 'tree': 'c'*40, 'main_sha': 'd'*40,
                  'archive_sha256': sha256(self.archive).hexdigest(),
                  'baseline_sha256': sha256(self.baseline).hexdigest(),
                  'ledger_fingerprint': 'e'*64, 'docs_operator_readback': {},
                  'operator_reconciliation': 'operator review'}
        self.raw = json.dumps(self.r, sort_keys=True, separators=(',', ':')).encode()
        self.pin = sha256(self.raw).hexdigest()
        self.read = Mock(return_value=self.raw)
        self.download = Mock(return_value=self.archive)
        self.identity = Mock(return_value=self.verifier)
        self.get = Mock(return_value={'success': True})
        self.review = Mock(side_effect=self.review_archive)
        self.incremental = Mock(return_value={'audit_mode': 'INCREMENTAL_IMMUTABLE_CANDIDATE',
                                             'acceptance_authority': False, 'api_requests': 714})
        self.full = Mock(return_value={'audit_mode': 'FULL_LIVE_GITHUB',
                                      'acceptance_authority': False, 'api_requests': 1059})

    def review_archive(self, get, *args):
        get('/actions/runs/13')
        get('/actions/artifacts/12')
        return self.baseline, self.raw

    def run_audit(self, **kwargs):
        args = dict(get=self.get, download=self.download, issue=304, review_bytes=self.read,
                    protected_pin=self.pin, verifier_id=self.identity, review_archive=self.review,
                    incremental=self.incremental, full=self.full)
        args.update(kwargs)
        return runtime_audit(**args)

    def assert_fallback(self, result, reason):
        self.assertEqual(result['audit_mode'], 'FULL_LIVE_GITHUB_FALLBACK')
        self.assertIn(reason, result['fallback_reason'])
        self.assertFalse(result['runtime_review_revalidated'])
        self.assertFalse(result['runtime_acceptance_authority'])
        self.assertTrue(result['all_mutable_receipt_checks_live'])
        self.full.assert_called_once_with()
        self.incremental.assert_not_called()

    def test_live_review_then_incremental(self):
        result = self.run_audit()
        self.assertEqual(result['audit_mode'], 'INCREMENTAL_IMMUTABLE_CANDIDATE')
        self.assertTrue(result['runtime_review_revalidated'])
        self.assertEqual(result['runtime_preflight_api_requests'], 2)
        self.assertEqual(result['runtime_artifact_download_attempts'], 1)
        self.assertEqual(result['api_requests'], 714)
        self.assertFalse(result['runtime_acceptance_authority'])
        self.download.assert_called_once_with(12)
        self.incremental.assert_called_once_with(self.baseline, self.raw, self.pin, self.verifier)
        self.full.assert_not_called()

    def test_bad_protected_pin_no_download(self):
        self.assert_fallback(self.run_audit(protected_pin='0'*64), 'RUNTIME_PROTECTED_REVIEW_PIN')
        self.download.assert_not_called()
        self.review.assert_not_called()

    def test_missing_review(self):
        self.read.side_effect = FileNotFoundError('review missing')
        self.assert_fallback(self.run_audit(), 'review missing')
        self.download.assert_not_called()

    def test_verifier_drift(self):
        self.identity.return_value = 'f'*40
        self.assert_fallback(self.run_audit(), 'RUNTIME_REVIEW_IDENTITY')
        self.download.assert_not_called()

    def test_duplicate_json_key(self):
        raw = self.raw[:-1] + b',"issue":304}'
        self.read.return_value = raw
        self.assert_fallback(self.run_audit(protected_pin=sha256(raw).hexdigest()), 'RUNTIME_DUPLICATE_KEY')
        self.download.assert_not_called()

    def test_artifact_hash_mismatch(self):
        self.download.return_value = b'tampered'
        result = self.run_audit()
        self.assert_fallback(result, 'RUNTIME_ARCHIVE_PIN')
        self.assertEqual(result['runtime_artifact_download_attempts'], 1)
        self.review.assert_not_called()

    def test_expired_or_unavailable_archive(self):
        self.download.side_effect = OSError('artifact expired')
        self.assert_fallback(self.run_audit(), 'artifact expired')
        self.review.assert_not_called()

    def test_native_review_failure(self):
        self.review.side_effect = ValueError('BASELINE_NATIVE_RUN')
        self.assert_fallback(self.run_audit(), 'BASELINE_NATIVE_RUN')

    def test_invalid_zip_fallback(self):
        self.review.side_effect = zipfile.BadZipFile('invalid archive')
        self.assert_fallback(self.run_audit(), 'invalid archive')

    def test_review_reconstruction_mismatch(self):
        self.review.side_effect = None
        self.review.return_value = (self.baseline, b'changed review')
        self.assert_fallback(self.run_audit(), 'RUNTIME_REVIEW_RECONSTRUCTION')

    def test_full_failure_propagates(self):
        self.full.side_effect = ValueError('full live audit failed')
        with self.assertRaisesRegex(ValueError, 'full live audit failed'):
            self.run_audit(protected_pin='0'*64)
        self.incremental.assert_not_called()

    def test_incremental_fallback_is_not_mislabelled(self):
        self.incremental.return_value = {'audit_mode': 'FULL_LIVE_GITHUB_FALLBACK',
                                         'fallback_reason': 'PREFIX_DRIFT', 'api_requests': 1059}
        result = self.run_audit()
        self.assertEqual(result['audit_mode'], 'FULL_LIVE_GITHUB_FALLBACK')
        self.assertEqual(result['fallback_reason'], 'PREFIX_DRIFT')
        self.assertTrue(result['runtime_review_revalidated'])
        self.full.assert_not_called()


if __name__ == '__main__':
    unittest.main()
