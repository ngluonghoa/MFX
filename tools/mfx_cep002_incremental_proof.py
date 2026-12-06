"""Isolated, native live comparison; never authorizes a baseline."""
from hashlib import sha256
import json
from pathlib import Path
import subprocess

from tools.mfx_cep002_batch import api, ledger_snapshot, verify, native_review
from tools.mfx_cep002_hosted import full_audit
from tools.mfx_cep002_incremental import export_candidate, incremental_candidate
from tools.mfx_cep002_compare import compare_reports


def main():
    paths = ('tools/mfx_cep002_batch.py', 'tools/mfx_cep002_hosted.py',
             'tools/mfx_cep002_transport.py', 'tools/mfx_cep002_incremental.py')
    identities = subprocess.check_output(['git', 'hash-object', *paths])
    verifier_sha = subprocess.check_output(
        ['git', 'hash-object', '--stdin'], input=identities).decode().strip()
    full = full_audit(api, 304, ledger_snapshot, verify, native_review)
    print('MFX_INCREMENTAL_FULL_AUDIT_COMPLETE', flush=True)
    raw = export_candidate(api, 304, verifier_sha,
        'CANDIDATE ONLY: independent official Docs revision and operator provenance review pending')
    print('MFX_INCREMENTAL_BASELINE_EXPORTED', flush=True)
    pin = sha256(raw).hexdigest()
    incremental = incremental_candidate(api, 304, raw, pin, verifier_sha)
    comparison = compare_reports(full, incremental)
    baseline = json.loads(raw)
    if (baseline['report']['main_sha'] != full['main_sha']
            or baseline['report']['ledger_fingerprint'] != full['ledger_fingerprint']):
        raise ValueError('BASELINE_FULL_SNAPSHOT_MISMATCH')
    out = Path('mfx-incremental-proof')
    out.mkdir(exist_ok=False)
    (out / 'baseline-candidate.json').write_bytes(raw)
    for name, report in [('full', full), ('incremental', incremental),
                         ('comparison', comparison)]:
        (out / (name + '.json')).write_text(
            json.dumps(report, sort_keys=True), encoding='utf-8')
    print(json.dumps({'verifier_sha': verifier_sha, 'baseline_sha256': pin,
                      **comparison}, sort_keys=True))


if __name__ == '__main__':
    main()
