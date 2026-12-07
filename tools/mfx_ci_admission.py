"""Read-only CI admission/queue advice; never grants cancellation or merge authority."""
from dataclasses import dataclass
import re

REPO = "ngluonghoa/MFX"
SHA = re.compile(r"[0-9a-f]{40}")
ACTIVE = frozenset({"queued", "in_progress", "waiting", "pending", "requested"})


def _sha(value):
    return isinstance(value, str) and SHA.fullmatch(value) is not None


def _positive(value):
    return type(value) is int and value > 0


@dataclass(frozen=True)
class PRIdentity:
    repository: str
    number: int
    workflow_id: int
    head: str
    base: str
    tested_sha: str

    def valid(self):
        return (self.repository == REPO and _positive(self.number)
                and _positive(self.workflow_id)
                and all(_sha(v) for v in (self.head, self.base, self.tested_sha)))


@dataclass(frozen=True)
class Run:
    repository: str
    number: int
    workflow_id: int
    run_id: int
    attempt: int
    event: str
    head: str
    base: str
    tested_sha: str
    status: str

    def valid(self):
        return (self.repository == REPO
                and all(_positive(v) for v in
                        (self.number, self.workflow_id, self.run_id, self.attempt))
                and all(_sha(v) for v in (self.head, self.base, self.tested_sha)))


def staging_advice(checkpoints, *, eligible_scope_complete, short_scope_reason=None):
    """Advise one publication per complete group, not a global concurrency cap."""
    if (type(checkpoints) is not int or checkpoints < 0
            or type(eligible_scope_complete) is not bool):
        raise ValueError("INVALID_GROUP")
    if short_scope_reason is not None and (
            not isinstance(short_scope_reason, str) or not short_scope_reason.strip()):
        raise ValueError("INVALID_SHORT_SCOPE_REASON")
    if not eligible_scope_complete or checkpoints == 0:
        return "STAGE_WITHOUT_PR"
    if checkpoints >= 10 or short_scope_reason is not None:
        return "PUBLISH_GROUP_ONCE"
    return "STAGE_WITHOUT_PR"


def queue_advice(current, runs):
    """Classify only same-PR parity runs from independently verified snapshots.

    Missing or conflicting identity is protected. Even stale runs are only
    review candidates: no mutation, cancellation, required-check substitution,
    or reliance on run ordering or a queued newer run as acceptance evidence.
    """
    if not isinstance(current, PRIdentity) or not current.valid():
        raise ValueError("UNVERIFIED_CURRENT_PR")
    runs = tuple(runs)
    if any(not isinstance(r, Run) for r in runs):
        raise ValueError("INVALID_RUN")
    ids = [(r.run_id, r.attempt) for r in runs]
    if len(ids) != len(set(ids)):
        raise ValueError("DUPLICATE_RUN_IDENTITY")

    def same_pr(r):
        return (r.valid() and r.event == "pull_request"
                and r.repository == current.repository
                and r.number == current.number
                and r.workflow_id == current.workflow_id)

    def exact(r):
        return (same_pr(r) and
                (r.head, r.base, r.tested_sha) ==
                (current.head, current.base, current.tested_sha))

    # Never claim that an older run is redundant merely because a new head exists.
    exact_active = [r for r in runs if exact(r) and r.status in ACTIVE]
    rows = []
    for r in runs:
        if not same_pr(r):
            reason = "PROTECT_OTHER_OR_UNVERIFIED"
        elif r.status not in ACTIVE:
            reason = "PRESERVE_HISTORICAL_EVIDENCE"
        elif exact(r):
            reason = ("REVIEW_EXACT_DUPLICATES_KEEP_REQUIRED_CHECKS"
                      if len(exact_active) > 1 else "PROTECT_CURRENT_EXACT")
        elif r.head != current.head and exact_active:
            reason = "REVIEW_SUPERSEDED_HEAD"
        else:
            reason = "PROTECT_UNVERIFIED_OR_BASE_CHANGED"
        rows.append({"run_id": r.run_id, "attempt": r.attempt,
                     "advice": reason, "cancel_authorized": False})
    return rows
