# MFX-CEP-002 — foreground Batch Execution Controller

Owner approved 2026-11-29 ICT. Supplements, not replaces, MFX-CEP-001, PR-001,
exact PR CI, guarded squash, independent main CI and revision-guarded
Handoff readback. No automatic execution, schedule, vendor contact or release authority.

Active ledger: https://github.com/ngluonghoa/MFX/issues/304 (P299 onward, target 10).
Historical ledger #292 remains preserved; do not reset or count its receipts again.
Initial body is immutable by policy; append exactly one structured receipt comment after
all checkpoint gates and Handoff readback. Never reset on chat handover. Checkpoint
numbers are independent of GitHub issue/PR numbers. Governance PRs do not count.
At batch start reserve at least ten consecutive eligible checkpoint IDs where justified;
do not invent functionality to fill slots. If fewer eligible, document actual exhausted
scope or hard blocker; do not lower the numeric target or claim BCG PASS.

After each eligible checkpoint, comment beginning exactly with MFX-CEP-002 RECEIPT
followed by a fenced JSON block with batch_id and record. Record fields: checkpoint
(integer), pr, pr_run, main_run (integer GitHub IDs), merge (40-character SHA),
handoff_receipt (nonempty operator attestation identifying verified Docs revisions).
Never append a receipt for pending CI, partial merge, or missing readback.

Read-only foreground verifier: python -m tools.mfx_cep002_batch --issue 304
(GitHub-hosted authorized foreground environment; GH_TOKEN or GITHUB_TOKEN read-only
if required). Exit 1 means continue or report real blocker, 2 means evidence unverifiable,
0 means numeric and preliminary PRE-END review eligible, NOT permission to close.
Existing full CI discovers synthetic tests; no new workflow or scheduled task.
Verifier re-fetches exact PR/head CI, squash parent/tree, independent push run,
native main status, ancestry, current main and open PR state. The count is derived,
not manually supplied. Ancestry across governance changes does not prove their
authorization: inspect intervening commits against owner-approved governance scope. Drive receipts
are operator attestations, not live independent Docs API verification. Issue bodies
and comments are editable by GitHub users with permission; ledger is append-only
by policy, not tamper-proof. No automatic closure. Re-read ledger and main at PRE-END,
verify CAS Handoff receipts against Docs, no unfinished work, and independently assess
remaining eligible work. Under 10, continue foreground whenever possible; if forced
to stop, leave OPEN and report count/target, actual blocker and next checkpoint.
Never treat the minimum as a maximum. No program can override ChatGPT turn limits or
force the assistant to continue; this verifier prevents a false software PASS, not
a forced chat termination. In connector-only chat, read the same issue/PR/run/commit
and Docs evidence directly if CLI execution is unavailable; label that a connector audit.

Transport: fixed api.github.com HTTPS connection, GET-only, no redirects; non-200 fails closed. Bandit B310 resolved without suppression. Nine synthetic regression methods.

## Unified CI evidence upgrade (owner approved 2026-11-29 ICT)
Main-push proof requires exactly five jobs: Python 3.11, Python 3.12, cross-Python
wheel parity, native publisher (all success), and the deliberately skipped PR-only
P0.37 diagnostic. Match each job ID, run ID, head SHA, conclusion, GitHub Actions
check run ID/app/details URL, and exact publisher target URL. Unrelated workflows
on the same SHA are not part of the selected CI run. Native check pages are bounded
and missing evidence fails closed. Existing MFX receipts use the same five-job
workflow; no legacy exemption or reset. Handoff verification remains operator-attested.

## Per-turn alignment (owner approved 2026-11-29 ICT)
Read-only reference MST PR #218/#219, main 077e2d363eab8ccff3bf7dff2091c5c7a9c5f851.
MFX only. No change to provider, workflow, strategy, cache, schedule, release or MST.
Preserve completed ledger #292 MFX-P289-001 P289–P298 (10/10); ten exact historical
checkpoint/PR/merge identities pinned, no retroactive turn fabrication or reset.
New batches require registered turn evidence before any functional receipt.
Governance-only work earns zero checkpoint credit.

Before each functional execution turn, reconcile inherited ledger and previous
turn end. Append MFX-CEP-002 TURN START followed by one fenced JSON object:
batch_id, unique turn_id, start_completed, remaining_scope, scope_ref.
Normally remaining_scope and scope_ref are null; a finite scope of 0–9 requires
nonempty actual Handoff evidence, never the residual Batch target.
Execute at least ten NEW eligible functional checkpoints in this turn (or all
genuinely remaining approved scope if less); no maximum. The cumulative BCG
does not substitute for the separate turn gate.
Run python -m tools.mfx_cep002_batch --issue <active-issue> --turn-id <current-id>
or equivalent foreground connector audit. Without a current turn the PRE-END
gate is NOT_MET. Short scope is REVIEW_REQUIRED, not automatic PASS or reduced BCG.
Before ending, independently review remaining scope, both gates, exact CI and
revision-guarded Drive readback. Append MFX-CEP-002 TURN END with fenced JSON:
batch_id, turn_id, completed_in_turn, batch_completed, turn_target, reason,
next_checkpoint, scope_exhausted. Report actual interruption and continuation.
No new turn until previous end is reconciled. No invented receipts or stop causes.
The read-only verifier checks chronology/counts, not actual chat boundaries,
independent Drive readback or truth of operator-attested scope/stop cause.
No automation or automatic ledger closure. Completed historical batch retains
its accepted BCG/PRE-END receipt; the new current-turn gate is not retroactive.

## Owner-directed retirement (2026-12-01 ICT)
The cooperative chat Single Writer and Controller Handover from PR #320 are retired. Owner confirmed MFX40 fully stopped; epoch 16 had no pending operation. The state-only branch and CAS probe remain historical, never consulted or mutated by new execution. No lease, fencing, admission, intent reservation or writer-state CAS is required. Reconcile the inherited turn, current main, PR and ledger before continuing; do not run competing implementation chats. Retain exact PR and independent main CI, revision-guarded Docs edits/readback, non-forced branch updates, existing cache concurrency and archive integrity gates. Preserve Batch #304, all receipts, BCG and per-turn/PRE-END requirements. Governance earns zero functional credit. MFX only; no MST, cache, source, schedule or release changes.

## Batch-native pilot — owner approved 2026-12-01 ICT
After governance PR exact CI, squash, independent main CI and four canonical
revision-guarded readbacks, append one MFX-CEP-002 BATCH NATIVE START comment
with fenced JSON {batch_id,start_completed,governance_merge,governance_main_run,approval}.
The historical per-turn rules above apply only before this marker. No reset:
P299–P337 are 39 legacy receipts in #304. P338 is next. The governance merge
earns zero functional credit. No Single Writer or chat lease is reinstated.

Implement at least ten genuinely eligible consecutive checkpoints per group
(or document actual smaller eligible scope/blocked dependency); no maximum
and no invented padding. Each checkpoint has its own nonempty linear commit
named P<number>: ..., regression tests and reviewable scope. Preserve exact
commit SHAs and test references in the PR description and group receipt.
Stage and resume the same group across chat boundaries without partial credit.
Run one full PR CI, guarded squash of the exact head onto its exact base, one
independent main push CI, exact native status verification and one revision-
guarded four-document update/readback for the group. A group is accepted
atomically; no individual credit before all evidence is complete.
For rollback, identify original PR commits and dependencies; prepare a reviewed
inverse patch on current main, test and use the same CI protections. A squash
does not guarantee independent reversibility of dependent checkpoints.

Append one MFX-CEP-002 GROUP RECEIPT comment (one fenced JSON block):
{batch_id,record:{pr,pr_run,main_run,merge,handoff_receipt,short_scope_reason,
checkpoints:[{checkpoint,commit,tests:[test reference,...]},...]}}.
short_scope_reason must be null for >=10; below ten requires actual smaller
scope/blocker and independent review. The verifier counts unique checkpoint
numbers, shares CI identities only within a single verified group, checks linear
nonempty commit ancestry and exact final PR head, and rejects reused PR/run/merge
identities across groups. Test references and Handoff remain operator-attested;
full CI must actually discover and pass each checkpoint's regression tests.
Existing exact CI and protected main rules unchanged. Historical receipts and
historical TURN START/END are retained; no new mandatory per-chat registration.
BCG retains cumulative target and additionally requires accepted group evidence;
PRE-END checks integrity, pending/resumable group, remaining approved scope and
actual blockers. A pending group is not accepted; record branch/head, checkpoint
range, CI state and continuation, not false PASS. No hard per-chat gate; foreground
continues whenever feasible. No automated closure, scheduling or background task.
Three functional-turn pilot: record accepted checkpoint count, staged count,
elapsed time, accepted checkpoints per elapsed minute and blockers; compare
against legacy baseline, report actual rather than promised throughput.
No source, provider, cache, broker, release, schedule or MST changes authorized.

## PRE-END consistency-only — owner approved 2026-12-01 ICT

Effective in Batch-native mode only after this governance PR's exact acceptance.
The historical all-open-PR/BCG preliminary closure predicate and mandatory
per-turn closure rules do not apply to native PRE-END. BCG and atomic group
acceptance remain unchanged: exact PR CI, independent main CI, squash
parent/tree, linear checkpoint commits, unique identities and guarded
Handoff readback remain mandatory. Do not duplicate these as an independent
PRE-END eligibility predicate.

Native PRE-END REVIEW_REQUIRED means a verified ledger snapshot is available
for operator consistency review, independently of BCG and never permission
to stop. Inventory open PR identities (PR/head/base/draft) for reconciliation;
all MFX drafts remain visible and informational. No MFX parked draft IDs are
currently owner-approved; do not import MST's parked list. An open or failed
group is not accepted but does not by itself make a truthful continuation
snapshot inconsistent. Expose current main and last verified ledger main;
main ahead requires reconciliation of authorized intervening changes or
pending merges, never automatic functional credit. Ancestry mismatch or
unverifiable evidence fails closed. Native CLI exit 0 means snapshot review
available, not acceptance, closure or permission to stop.

Use existing Handoff and Ledger, without new mandatory form or turn receipt:
reconcile accepted count and next sequential checkpoint, staged/unaccepted
range and exact branch/PR/head/CI (or actual absence), main delta and guarded
Handoff evidence. If compelled to stop, record actual blocker and exact
continuation; otherwise continue eligible work. Report CONSISTENT only after
this operator review, or INCONSISTENT/UNVERIFIED with actual missing/mismatched
evidence. Software cannot independently attest Docs, remaining scope, or stop
reason. No automatic closure, hard per-chat minimum, Single Writer/Handover
or background execution. Governance earns zero functional credit. No workflow,
source/cache, provider, ruleset, trading, release or MST changes.

## Hosted-first operational policy — owner approved 2026-12-06 ICT

DEC-MFX-HOSTED-FIRST-002 is ACTIVE in the canonical MFX Master Handoff and
supersedes every earlier mandatory or conditional local Controller invocation.
On "Làm tiếp", reconcile actual main, Ledger #304, current mutable evidence,
and any eligible in-flight audit. Reuse verified matching evidence only after
exact snapshot reconciliation; otherwise request one fresh native audit with
the existing exact owner-only issue comment `MFX-CEP-002 AUDIT REQUEST`.
Authorized native manual dispatch remains an alternative; equivalent live
Connector Audit is the fallback when hosted execution is unavailable, fails
or is insufficient. Continue other eligible work rather than wait idly.
Never attempt, install, troubleshoot or require local CLI as an operational
prerequisite, fallback or gate. Missing local tooling is not a blocker.
Preserve Controller modules, CLI entrypoint, hosted workflow, tests and full
verifier for hosted execution. Optional developer-local unit tests are not
operational audit evidence. Accepted hosted Full Audit remains the default
until #452 receives exact protected integration acceptance; then approved
Incremental Verification becomes the default owner-trigger runtime. Explicit
manual Full Audit and automatic live Full Audit fallback remain intact.
Verify exact event, SHA/tree, run/attempt/jobs/checks/logs/artifact provenance,
current mutable receipt/PR/CI evidence and independently read back guarded Docs.
Avoid duplicate requests and ledger mutations during live snapshot verification.
Preserve Batch-native, atomic Group Receipts, exact QA, coverage, protected main,
rollback, BCG, consistency-only PRE-END and measurement-only Per-Turn Gate.
No gate is permission to stop; no extra turn receipt or governance gate.
Historical evidence and approved draft dispositions remain intact. No Single
Writer, Controller Handover, background task, functional credit, provider/cache/
source admission, release/trading or MST change. This documentation-only
synchronization still requires normal protected CI and independent Main CI.
