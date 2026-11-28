# MFX Unified CI Standard — owner-approved MST-aligned governance upgrade

Reference: MST PRs #216 and #217, commit 437c473de0e6b1da39d4c6a12ee7b0456b1bc374 (read-only).
MFX retains all existing required check names, immutable actions, 30 frozen-source module
coverage, guarded module minima, strict typing diagnostics, mutation/fuzz/golden parity,
source SHA ledger, all research/cache contracts, Bandit, dependency and Git-history secret
checks, isolated wheel smoke, repeat and cross-Python byte parity, publisher and PR diagnostic.
No source, trading, permission, cache, schedule or ruleset changes; no MST writes.

Enhancement: exact coverage-ratio floor uses existing measured minima 2546/2683 lines
(94.89%) and 973/1112 branches (87.50%), not an arbitrary threshold or a coverage claim
for all research modules. The previously recorded percentage display fields in the baseline
JSON are historical; integer counts are authoritative. Preserve original absolute and
per-module minima. Upload actual coverage JSON from each matrix job for one day.

Audit declared PEP 517 requirements as before and the exact pinned CI build-tool set
(setuptools 84.1.0, wheel 0.46.2, build 1.2.2); install and verify the versions used,
then build twice with no isolation and fixed source timestamp. No vulnerability suppression;
transitive dependencies are not a fully pinned lock or signed supply-chain attestation.

CEP-002 requires five exact main-push job records and corresponding native check runs;
PR-only diagnostic is skipped on push, not mistaken for a failure or a fourth test job.
Native publisher target must identify the same exact run. Existing MFX receipts already
have this job architecture; no arbitrary grandfathering. Preserve active issue #292 and
all receipts. Governance PR is not a functional checkpoint. PR CI, squash, independent
main CI and Handoff readback remain mandatory before activation. Production NO_SIGNAL.
