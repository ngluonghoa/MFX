# MFX / MST CI engineering capability synchronization — candidate
Owner approved 2026-12-06 ICT; MFX only. No functional checkpoint credit.
  
- Preserve MFX main-only push plus PR trigger, independent QA, eight regression shards, adaptive per-interpreter plan and exact independent inventory/coverage verification.
- Split existing build-specific pinned tool audit, pip check, twice-build, source/metadata parity, isolated import ownership and artifact upload into two independent wheel-build jobs. Preserve QA dependency and regression dependency on final cross-Python wheel parity; main publisher remains downstream of parity. QA retains all source/golden/security checks and its own pip check.
- Keep the exact existing 15-job schema for historical receipts. New 17-job schema is pinned to the precise workflow blob; all jobs/checks must succeed except the original event-specific expected skip. PR-only diagnosis recognizes both. No wildcard, no change to release authority.
- Do not add MST's global preflight dependency blindly: MFX independently reconstructs the plan for each Python version (timing profile columns differ), each worker and verifier already recompute it with exact identity and fail closed on mismatches. A separate global preflight would add queue latency without measured benefit and cannot substitute independent discovery. Preserve this equivalent capability.
- Candidate only: compare actual critical path and queue wait against same-scope baseline, verify all test outcomes, raw coverage unions, source and wheel parity, complete native hosted proof and exact protected main CI before activation. The two extra jobs may worsen queue contention, so do not claim a speedup before proof.
- Admission candidate from prior approval remains read-only; no auto cancellation, global cap, new schedule or Local CLI.

## Exact verifier transition (2026-12-07 ICT)

First candidate CI 47675707750 failed historical runtime integration
fingerprint equality checks. Historical protected review bytes and pin stay
unchanged. New verifier fingerprint a3dde50c6d0efcbd43c681aa3e9785125366ab79
is independently computed from the four exact verifier Git blobs. During
this explicit transition, tests require the exact old/new pair and demonstrate
that the real runtime rejects the old baseline before download and uses full
live audit, never incremental. Unknown verifier drift fails CI. The separate
branch-bound read-only proof restores the existing native full/export/
incremental parity method; exact workflow/branch allowlist pins retain
historical archive compatibility. The candidate does not authorize itself.
Independently review native proof archive, four official Docs revisions, full
versus incremental parity and protected source pin before activation. Keep
incremental verification on main unchanged until those gates are satisfied.
