"""Pinned baseline runtime candidate; read-only, never acceptance authority."""
import argparse
from contextlib import nullcontext
from hashlib import sha256
from http.client import HTTPException
import json
from pathlib import Path
import re
import subprocess
import zipfile

REVIEW_FILE = Path('docs/MFX_CEP002_BASELINE_REVIEW_CANDIDATE.json')
# Independently reviewed CI-capability candidate baseline; exact native provenance is revalidated
# each invocation. Protected integration gates precede official activation.
REVIEW_PIN = 'fcf51437ef430cf0015529c4050593e7d1a5b038d7585303f59cf9fc64c3fbd7'
MAX_ARCHIVE = 32 * 1024 * 1024
PERSISTENT_PATH = Path('tools/mfx_cep002_persistent.py')
PERSISTENT_BLOB = '518cadcb1ddca76748738019e06e02d286f128b7'
VERIFIER_PATHS = ('tools/mfx_cep002_batch.py', 'tools/mfx_cep002_hosted.py',
                  'tools/mfx_cep002_transport.py', 'tools/mfx_cep002_incremental.py')


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def unique(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, 'RUNTIME_DUPLICATE_KEY')
        result[key] = value
    return result


def hex_pin(value, size):
    return isinstance(value, str) and re.fullmatch(r'[0-9a-f]{%d}' % size, value) is not None


def read_review(path=REVIEW_FILE):
    require(path.is_file() and not path.is_symlink(), 'RUNTIME_REVIEW_FILE')
    return path.read_bytes()


def verifier_identity():
    identities = subprocess.check_output(['git', 'hash-object', *VERIFIER_PATHS])
    return subprocess.check_output(['git', 'hash-object', '--stdin'], input=identities).decode().strip()


def download_archive(artifact_id):
    require(type(artifact_id) is int and artifact_id > 0, 'RUNTIME_ARTIFACT_ID')
    return subprocess.check_output(['gh', 'api',
        '/repos/ngluonghoa/MFX/actions/artifacts/%d/zip' % artifact_id], timeout=60)


def runtime_audit(get, download, issue, review_bytes, protected_pin, verifier_id,
                  *, review_archive, incremental, full):
    """Recheck pinned provenance live, then run incremental or uncached full audit.

    Callbacks preserve the existing exact verifier. Preflight requests and ZIP
    download attempts are reported separately from the verifier's API count.
    A failed fallback is never converted to success or a cached result.
    """
    preflight = 0
    downloads = 0

    def counted_get(path):
        nonlocal preflight
        preflight += 1
        return get(path)

    def evidence(result, revalidated):
        return {**result, 'runtime_review_revalidated': revalidated,
                'runtime_preflight_api_requests': preflight,
                'runtime_artifact_download_attempts': downloads,
                'runtime_acceptance_authority': False}

    try:
        reviewed = review_bytes()
        require(hex_pin(protected_pin, 64) and sha256(reviewed).hexdigest() == protected_pin,
                'RUNTIME_PROTECTED_REVIEW_PIN')
        r = json.loads(reviewed, object_pairs_hook=unique)
        verifier_sha = verifier_id()
        require(r['schema'] == 'mfx.cep002.baseline.review.candidate.v1'
                and type(issue) is int and issue > 0 and type(r['issue']) is int and r['issue'] == issue
                and hex_pin(verifier_sha, 40) and r['verifier_sha'] == verifier_sha
                and r['acceptance_authority'] is False and r['incremental_baseline_authorized'] is False
                and all(type(r[k]) is int and r[k] > 0 for k in ('artifact_id', 'run', 'attempt'))
                and all(hex_pin(r[k], 40) for k in ('checkout', 'tree', 'main_sha'))
                and all(hex_pin(r[k], 64) for k in ('archive_sha256', 'baseline_sha256', 'ledger_fingerprint')),
                'RUNTIME_REVIEW_IDENTITY')
        # Fetch only the exact reviewed artifact, never a caller-provided URL.
        downloads += 1
        archive = download(r['artifact_id'])
        require(isinstance(archive, bytes) and len(archive) <= MAX_ARCHIVE
                and sha256(archive).hexdigest() == r['archive_sha256'], 'RUNTIME_ARCHIVE_PIN')
        raw, reconstructed = review_archive(counted_get, archive, r['artifact_id'], r['run'],
            r['attempt'], r['checkout'], r['tree'], issue, verifier_sha,
            r['docs_operator_readback'], r['operator_reconciliation'])
        require(reconstructed == reviewed and sha256(raw).hexdigest() == r['baseline_sha256'],
                'RUNTIME_REVIEW_RECONSTRUCTION')
    except (ValueError, KeyError, TypeError, OSError, AttributeError, HTTPException,
            subprocess.SubprocessError, zipfile.BadZipFile) as exc:
        result = full()
        return evidence({**result, 'audit_mode': 'FULL_LIVE_GITHUB_FALLBACK',
                         'fallback_reason': str(exc), 'all_mutable_receipt_checks_live': True}, False)
    return evidence(incremental(raw, reviewed, protected_pin, verifier_sha), True)


def runtime_reader(path=PERSISTENT_PATH, pin=PERSISTENT_BLOB):
    """Transport-only route; protected verifier identity and baseline remain unchanged.

    A missing or mismatched optional adapter uses the original live transport.
    Neither route caches mutable responses or weakens full-audit fallback.
    """
    from tools.mfx_cep002_batch import api
    try:
        if (not path.is_file() or path.is_symlink() or
                subprocess.check_output(['git', 'hash-object', '--no-filters',
                                         str(path)]).decode().strip() != pin):
            return nullcontext(api), 'FRESH_TRANSPORT_FALLBACK'
        from tools import mfx_cep002_persistent
        if Path(mfx_cep002_persistent.__file__).resolve() != path.resolve():
            return nullcontext(api), 'FRESH_TRANSPORT_FALLBACK'
        return mfx_cep002_persistent.PersistentGitHubRead(), 'PINNED_PERSISTENT_GET'
    except (OSError, ImportError, AttributeError, subprocess.SubprocessError):
        return nullcontext(api), 'FRESH_TRANSPORT_FALLBACK'


def audit_with_reader(get, issue):
    from tools.mfx_cep002_batch import ledger_snapshot, verify, native_review
    from tools.mfx_cep002_hosted import full_audit
    from tools.mfx_cep002_baseline_review import review_archive, reviewed_incremental_candidate
    return runtime_audit(get, download_archive, issue, read_review, REVIEW_PIN,
        verifier_identity, review_archive=review_archive,
        incremental=lambda raw, reviewed, pin, verifier: reviewed_incremental_candidate(
            get, issue, raw, reviewed, pin, verifier),
        full=lambda: full_audit(get, issue, ledger_snapshot, verify, native_review))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--issue', required=True, type=int)
    args = parser.parse_args()
    try:
        reader, route = runtime_reader()
        with reader as get:
            result = audit_with_reader(get, args.issue)
        result = {**result, 'runtime_transport': route,
                  'runtime_transport_http_requests': getattr(get, 'http_requests', None),
                  'runtime_attempt_job_recoveries': getattr(get, 'job_recoveries', 0)}
    except (ValueError, KeyError, TypeError, OSError, HTTPException) as exc:
        print(json.dumps({'bcg': 'UNVERIFIED', 'turn_gate': 'UNVERIFIED',
                          'pre_end': 'NOT_MET', 'error': str(exc),
                          'runtime_transport_http_requests': getattr(locals().get('get'), 'http_requests', None),
                          'runtime_attempt_job_recoveries': getattr(locals().get('get'), 'job_recoveries', 0)}))
        return 2
    print(json.dumps(result, sort_keys=True))
    return 0 if result['pre_end'] == 'REVIEW_REQUIRED' else 1


if __name__ == '__main__':
    raise SystemExit(main())
