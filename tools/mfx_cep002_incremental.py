"""Candidate incremental immutable evidence reuse; all mutable checks stay live.

A baseline is not a receipt, nor does a digest establish its provenance. The
operator must independently verify full native audit, Docs and protected
approval before pinning the exact baseline bytes. No automatic trust or writes.
"""
from copy import deepcopy
from hashlib import sha256
from http.client import HTTPException
import json
import re

from tools.mfx_cep002_batch import ledger_snapshot, verify, native_review
from tools.mfx_cep002_hosted import BulkCommitRead, digest, full_audit

SCHEMA = "mfx.cep002.incremental.immutable.v1"
REPO = "ngluonghoa/MFX"
SHA = re.compile(r"[0-9a-f]{40}")
COMMIT = re.compile(r"/commits/([0-9a-f]{40})")
WORKFLOW = re.compile(r"/contents/\.github/workflows/ci\.yml\?ref=([0-9a-f]{40})")
FIELDS = {"schema", "repo", "issue", "state", "records", "turns", "report",
          "commits", "workflows", "docs_attestation", "verifier_sha"}


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def unique(pairs):
    out = {}
    for k, v in pairs:
        require(k not in out, "BASELINE_DUPLICATE_KEY")
        out[k] = v
    return out


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=True, allow_nan=False).encode("ascii")


def commit_fields(value, key):
    require(isinstance(value, dict) and value.get("sha") == key
            and SHA.fullmatch(key) is not None, "BASELINE_COMMIT_IDENTITY")
    out = BulkCommitRead.commit_fields(value)
    require(SHA.fullmatch(out["commit"]["tree"]["sha"]) is not None
            and isinstance(out["commit"]["message"], str)
            and all(SHA.fullmatch(p["sha"]) is not None for p in out["parents"]),
            "BASELINE_COMMIT_FIELDS")
    return out


class ImmutableReader(BulkCommitRead):
    """Use only exact immutable commit/contents identities, never cached CI or PR."""
    def __init__(self, get, commits=None, workflows=None):
        super().__init__(get)
        self.commits = deepcopy(commits or {})
        self.workflows = deepcopy(workflows or {})
        self.workflow_hits = 0

    def __call__(self, path):
        match = WORKFLOW.fullmatch(path)
        if match:
            key = match[1]
            if key in self.workflows:
                self.workflow_hits += 1
                return {"sha": self.workflows[key]}
            result = self.request(path)
            blob = result.get("sha")
            require(isinstance(blob, str) and SHA.fullmatch(blob) is not None,
                    "BASELINE_WORKFLOW_BLOB")
            self.workflows[key] = blob
            return {"sha": blob}
        # Every merged PR is re-fetched live. Skip its bulk commit list only
        # when the complete exact linear chain is already in immutable evidence.
        if re.fullmatch(r"/pulls/[1-9][0-9]*", path):
            result = self.request(path)
            n = result.get("commits")
            if result.get("merged") is True and type(n) is int and 1 < n <= 100:
                head, base = result["head"]["sha"], result["base"]["sha"]
                current, seen = head, set()
                while current != base and current in self.commits and len(seen) < n:
                    if current in seen:
                        break
                    seen.add(current)
                    parents = self.commits[current]["parents"]
                    if len(parents) != 1:
                        break
                    current = parents[0]["sha"]
                if current != base or len(seen) != n:
                    rows = self.request(path + "/commits?per_page=100")
                    require(isinstance(rows, list) and len(rows) == n,
                            "BASELINE_BULK_INVENTORY")
                    staged = {}
                    for row in rows:
                        key = row["sha"]
                        value = commit_fields(row, key)
                        require(key not in staged and
                                (key not in self.commits or self.commits[key] == value),
                                "BASELINE_BULK_CONFLICT")
                        staged[key] = value
                    require(rows[-1]["sha"] == head, "BASELINE_BULK_HEAD")
                    self.commits.update(staged)
            return result
        return super().__call__(path)


def audit(reader, issue, snapshot=ledger_snapshot, verifier=verify, review=native_review,
          prefix=None):
    before = reader("/branches/main")["commit"]["sha"]
    initial = snapshot(reader, issue)
    state, records, turns = initial
    require("native_activation" in state, "BASELINE_NATIVE_REQUIRED")
    if prefix is not None:
        old_state, old_records, old_turns = prefix
        require(state == old_state and list(turns.items()) == list(old_turns.items())
                and len(records) >= len(old_records)
                and records[:len(old_records)] == old_records, "BASELINE_PREFIX_DRIFT")
    fingerprint = digest(initial)
    result = review(verifier(reader, state, records))
    require(digest(snapshot(reader, issue)) == fingerprint, "BASELINE_LEDGER_CHANGED")
    require(reader("/branches/main")["commit"]["sha"] == before == result["main_sha"],
            "BASELINE_MAIN_CHANGED")
    return initial, {**result, "ledger_fingerprint": fingerprint, "record_count": len(records),
                     "api_requests": reader.calls, "immutable_commit_cache_hits": reader.hits,
                     "immutable_workflow_cache_hits": reader.workflow_hits,
                     "acceptance_authority": False, "incremental_baseline_authorized": False}


def export_candidate(get, issue, verifier_sha, docs_attestation, snapshot=ledger_snapshot,
                     verifier=verify, review=native_review):
    """Run full live checks; export candidate only, never authorize own baseline."""
    require(type(issue) is int and issue > 0 and SHA.fullmatch(verifier_sha) is not None,
            "BASELINE_EXPORT_IDENTITY")
    require(isinstance(docs_attestation, str) and bool(docs_attestation.strip()),
            "BASELINE_DOCS_ATTESTATION")
    reader = ImmutableReader(get)
    (state, records, turns), report = audit(reader, issue, snapshot, verifier, review)
    require(report["bcg"] == "PASS" and report["pre_end"] == "REVIEW_REQUIRED",
            "BASELINE_FULL_AUDIT_REQUIRED")
    return canonical({"schema": SCHEMA, "repo": REPO, "issue": issue, "state": state,
                      "records": records, "turns": list(turns.items()), "report": report,
                      "commits": reader.commits, "workflows": reader.workflows,
                      "docs_attestation": docs_attestation, "verifier_sha": verifier_sha})


def load_baseline(raw, pin, issue, verifier_sha):
    require(isinstance(pin, str) and re.fullmatch(r"[0-9a-f]{64}", pin) is not None
            and sha256(raw).hexdigest() == pin, "BASELINE_PIN")
    require(isinstance(raw, bytes) and len(raw) <= 32 * 1024 * 1024,
            "BASELINE_SIZE")
    b = json.loads(raw, object_pairs_hook=unique)
    require(isinstance(b, dict) and canonical(b) == raw, "BASELINE_CANONICAL_BYTES")
    require(set(b) == FIELDS and b["schema"] == SCHEMA and b["repo"] == REPO
            and type(b["issue"]) is int and b["issue"] == issue
            and b["verifier_sha"] == verifier_sha and SHA.fullmatch(verifier_sha) is not None,
            "BASELINE_IDENTITY")
    require(isinstance(b["docs_attestation"], str) and bool(b["docs_attestation"].strip()),
            "BASELINE_DOCS_ATTESTATION")
    turns = dict(b["turns"])
    require(len(turns) == len(b["turns"]), "BASELINE_TURN_DUPLICATE")
    report = b["report"]
    require(report["bcg"] == "PASS" and report["pre_end"] == "REVIEW_REQUIRED"
            and report["record_count"] == len(b["records"])
            and report["ledger_fingerprint"] == digest((b["state"], b["records"], turns))
            and report["acceptance_authority"] is False
            and report["incremental_baseline_authorized"] is False,
            "BASELINE_REPORT")
    require(isinstance(b["commits"], dict) and isinstance(b["workflows"], dict),
            "BASELINE_CACHE_SHAPE")
    for key, value in b["commits"].items():
        require(commit_fields(value, key) == value, "BASELINE_COMMIT_SHAPE")
    require(all(SHA.fullmatch(k) is not None and isinstance(v, str)
                and SHA.fullmatch(v) is not None for k, v in b["workflows"].items()),
            "BASELINE_WORKFLOW_SHAPE")
    return b, (b["state"], b["records"], turns)


def incremental_candidate(get, issue, raw, pin, verifier_sha, snapshot=ledger_snapshot,
                          verifier=verify, review=native_review):
    """Re-use immutable evidence only, with fresh mutable QA for ALL receipts.

    The caller supplies an independently trusted pin; this candidate never
    asserts that the baseline has been authorized. On drift or evidence failure
    discard it and use the original full audit. Full failure propagates.
    """
    try:
        b, prefix = load_baseline(raw, pin, issue, verifier_sha)
        reader = ImmutableReader(get, b["commits"], b["workflows"])
        (_, records, _), result = audit(reader, issue, snapshot, verifier, review, prefix)
        return {**result, "audit_mode": "INCREMENTAL_IMMUTABLE_CANDIDATE",
                "baseline_records": len(b["records"]),
                "new_records": len(records) - len(b["records"]),
                "all_mutable_receipt_checks_live": True}
    except (ValueError, KeyError, TypeError, OSError, AttributeError, HTTPException) as exc:
        result = full_audit(get, issue, snapshot, verifier, review)
        return {**result, "audit_mode": "FULL_LIVE_GITHUB_FALLBACK",
                "fallback_reason": str(exc), "all_mutable_receipt_checks_live": True}
