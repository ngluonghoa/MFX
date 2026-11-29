# MFX Cooperative Single Writer / Controller Handover — Option A
Owner-approved 2026-11-29. Governance only; no functional checkpoint credit.
Reference: MST main b99466f1eb7b73d23a32a837bde48b53013d3a42, PR #234, read-only. MFX only.
Preserve ledger #304 MFX-P299-001 and historical #292. No provider/cache,
strategy, release, schedule, workflow, credentials or MST changes.

## Contract
The dedicated state-only branch mfx-writer-control-v1 stores
mfx-writer-state.json (MFX_WRITER_V1). Every transition is a direct child
and non-forced ref CAS with exact immutable readback. Never force, delete,
or merge this branch. Epoch + batch + unique turn identity fence each
operation. Leases are bounded (1..3600 seconds); expiry never grants takeover.
No automatic heartbeat, renewal, takeover, or background task.
Reserve distinct operation ID and SHA-256 canonical mutation intent before
exactly one destination call, read back exact outcome, then finish by CAS.
Pending or ambiguous outcomes block release, handover and all other
operations; reconcile before retry. Retain used IDs across ownership changes.
All direct connector mutation callers must cooperate with this contract.
A connector preflight alone is not permission isolation; old chats or raw
credentials can bypass it. Hard-enforced gateway remains NO_GO, not claimed.

## Entry and migration
Before any functional or governance mutation, read the control ref SHA,
decode at that immutable SHA, reread ref, verify ledger/main/Handoff.
Absent/moving/malformed state, wrong batch, occupied owner or unreconciled
legacy turn fails closed. Read-only status remains allowed.
The only initial exception is isolated migration preparation: draft code,
state-only MIGRATION_HOLD bootstrap, and CI evidence. The sentinel is not a
writer and cannot begin, renew, release, recover or ordinary-handover.
The legacy chat predates this control and absence of CI does not prove stop.
Explicit owner confirmation of MFX36 quiescence or its terminal handover
evidence is required before atomic transfer to a reconciliation-only writer.
Re-read exact main, PR #319, PR run 46235609510 and main run 46235820802,
ledger #304 and all four canonical Drive documents. If still unchanged,
complete missing P313 Handoff CAS/readbacks and append one receipt to T03
(14 -> 15, T03 4 -> 5), then accurate T03 TURN END (5/10, NOT_MET, actual
interruption and P314 next). No retroactive or governance checkpoint credit.
Do not close legacy turn or change docs/ledger before valid ownership.
If old state changed, reconcile the actual state instead. Only after this
reconciliation, exact governance PR CI, guarded squash, independent main CI,
and governance Handoff verification, register a unique functional turn and
continue P314 onward (minimum 10 new eligible checkpoints, no maximum).
Never reset the Batch.

## MFX-specific adaptation
MFX CI runs on pull_request and push to main, not topic-branch push. Merge
intent binds exact PR number, head SHA, expected main SHA and PR run ID.
Main-push CI remains an independent postmerge CEP-002 gate; no fictitious
branch CI. Bound routes are reference primitives only: merge, canonical
Master Handoff (tab t.0), receipt and turn markers on ledger #304. Other
destinations (including three additional canonical Docs, branch/commit/PR
and governance) require separately trusted operator-bound exact intents
and the same reservation/readback protocol in connector-only execution.
No deployed authenticated gateway or changed permissions. The legacy
turn_end differs from the reconciliation owner: only explicit migration
reconciliation may close that exact inherited turn via the cooperative
reservation protocol; ordinary bound routes retain same-owner checks.
The current batch/ledger binding is deliberately fixed; future batch
transition requires verified explicit migration, not a reset.
The REST adapter is scoped to MFX control-state endpoints only; synthetic
tests do not establish live integration. Connector CAS contention must
be independently tested before activation; never use force.

## Live isolated connector CAS evidence and Drive identity verification
2026-11-29: control sentinel 583225ac4c2a3dcdc38a8ed142f96b8a320b2921,
immutable state and stable ref readback verified. Isolated branch
mfx-writer-cas-probe-320, parent e0fcabba119c167740a606738bf31214abcd8bb9,
siblings 187e4fb4a2d5615abd532b33abc007803b486f4a and
dca6acbcba1c1f023b838eee1bd70fdc62a11272, competed using non-forced
expected-parent ref updates. First succeeded, second returned opaque
connector error; stale loser retry returned opaque error, readback remained
first child with probe-a state. Main and canonical control unchanged.
This is observed connector contention evidence, not hard enforcement or
live REST adapter acceptance. Retain probe branch; never merge it.
Canonical MFX Docs identity verified from MFX governance folder and actual
text/revisions (not the historical Forex Handoff reference). Four-doc
readback: Master P313 IN FLIGHT, QA/Roadmap/Worksheet P312 COMPLETE.
No document mutation. Master binding corrected to actual MFX Master;
regression rejects original Forex Handoff ID. No legacy quiescence proof.
