"""Read-only cutover assessment; no credentials, writes or autonomous takeover.

Inputs must be collected by the trusted operator from independent live probes.
Passing a synthetic assessment is not permission to enable production.
"""
from dataclasses import dataclass
from tools.mfx_writer_controller import require

REPO = "ngluonghoa/MFX"
HANDOFF = "1_F8yvAw5uBj25J5g7OUhhKyBgO2aO65qPtme4yHHgAE"
LEDGER = 304
SURFACES = frozenset({"git_refs", "git_prs", "git_issues", "drive_handoff", "control_ref"})


@dataclass(frozen=True)
class Surface:
    name: str
    direct: str
    gateway: str
    evidence: str

    def __post_init__(self):
        require(self.name in SURFACES, "WRITER_SURFACE")
        require(self.direct in ("DENIED", "ALLOWED", "UNKNOWN")
                and self.gateway in ("VERIFIED", "UNKNOWN", "DENIED"), "WRITER_PROBE")
        require(isinstance(self.evidence, str) and bool(self.evidence.strip()),
                "WRITER_PROBE_EVIDENCE")


def assess(surfaces, *, distinct_gateway_identity, ref_protected,
           old_writer_quiescence, ledger_reconciled, integration_passed):
    """Return blockers, not a grant of credentials or proof of chat liveness."""
    require(all(isinstance(x, Surface) for x in surfaces), "WRITER_SURFACE")
    rows = {x.name: x for x in surfaces}
    require(len(rows) == len(surfaces), "WRITER_DUPLICATE_SURFACE")
    blockers = []
    for name in sorted(SURFACES):
        row = rows.get(name)
        if row is None or row.direct != "DENIED":
            blockers.append(name + ":DIRECT_DENIAL_NOT_VERIFIED")
        if row is None or row.gateway != "VERIFIED":
            blockers.append(name + ":GATEWAY_NOT_VERIFIED")
    for ok, name in ((distinct_gateway_identity, "GATEWAY_IDENTITY"),
                     (ref_protected, "CONTROL_REF_PROTECTION"),
                     (old_writer_quiescence, "LEGACY_QUIESCENCE"),
                     (ledger_reconciled, "LEDGER_RECONCILIATION"),
                     (integration_passed, "LIVE_INTEGRATION")):
        if ok is not True:
            blockers.append(name + ":NOT_VERIFIED")
    return {"status": "NO_GO" if blockers else "REVIEW_REQUIRED",
            "blockers": blockers, "may_activate_automatically": False}
