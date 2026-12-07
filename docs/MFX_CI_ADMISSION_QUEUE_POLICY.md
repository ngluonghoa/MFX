# MFX CI admission and queue optimization — candidate

Owner approved review and implementation in MFX only on 2026-12-06 ICT.
Engineering scope, zero functional checkpoint credit; not active until exact PR
CI, protected squash, independent main CI, source integrity and guarded
acceptance. Existing functional groups and historical draft PRs are preserved.

## Operational policy

- Stage genuine consecutive checkpoints in a dedicated batch branch, each with
  its own commit and named regression. Do not open a PR per intermediate commit.
  Publish one group once ready (at least 10 or documented shorter actual scope).
  Corrective pushes are allowed when necessary for real defects.
- Existing main parity workflow triggers on pull_request and push to main, not
  arbitrary branch pushes. No workflow trigger change is needed for staging.
  Draft PRs still trigger CI; do not use them as no-CI staging.
- Independent ready groups may publish and run in parallel. Stacked preflight
  is advisory until replay onto the exact accepted main. No global cap,
  Single Writer, or extra gate. Preserve exact PR CI, all QA/coverage/security,
  independent main CI, Hosted audit, source evidence and protected merge.
- Classify queue snapshots using independently obtained exact repository,
  PR number, workflow ID, head/base/tested SHA, run ID, attempt and status.
  Unknown identities, independent PRs, other workflows, main, scheduled writers,
  source proofs, audits and completed evidence are protected. Current required
  checks stay protected. A stale same-PR head with an exact active replacement
  or an exact duplicate is only a review candidate, never cancellation authority.
- No automatic cancellation: GitHub concurrency groups alone cannot establish
  exact supersession, and old reruns may race current runs. No new token scope,
  workflow, schedule, Local CLI requirement, or background task. Do not cancel
  any existing run merely because of its age or queue position.
- Measure actual run counts per group, queue wait and end-to-end acceptance
  before claiming savings. A 10-commit group with one publication avoids nine
  intermediate PR synchronizations relative to opening a PR before all ten
  pushes, but MFX already stages; this is not a new measured 90% improvement.

The advisory Python helper is not a gate and does not query or mutate GitHub.
Regression tests cover incomplete/short groups, separate runs, stale and exact
duplicate identities, base changes, incomplete snapshots, other repositories
and preservation of completed evidence. No trading, provider or source approval.
