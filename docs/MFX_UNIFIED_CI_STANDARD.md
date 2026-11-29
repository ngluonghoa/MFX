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

P0.37 diagnostic correction: live PR #299 diagnostic reported false for valid P296 main
CI because its former four-job assumption ignored the deliberate fifth skipped job.
Use the exact CI workflow path, exact five names and expected conclusions, run and SHA
identity and latest exact publisher pointer. It remains read-only and does not replace
CEP-002's independent native Check Run verification. Two regression methods.

Initial PR CI 46181526307 ran all 48 A03 control tests successfully in both matrices,
but the old exact 47-test inventory gate rejected the new regression. Raise the pinned
inventory to 48, retain all 17 mutation sentinels and the fail-closed control test count.
No test or gate removed; require fresh full CI on the corrected SHA.

## H2/H3 cross-alignment (owner approved 2026-11-29 ICT)
Read-only MST H2/H3 reference main 077e2d363eab8ccff3bf7dff2091c5c7a9c5f851.
MFX-only static audit of exact 147 domain modules (30 Forex frozen package, 87 Research,
30 Cache). H2 checks qualified imports, unresolved module imports, cycles, reverse core
dependencies and exact committed scope; maps static test imports, not dynamic coverage.
H3 reports size, branch-score heuristic, long functions, fan-in, bare/silent exceptions and
duplicate AST bodies. KEEP/IMPROVE are provisional; no code replacement/removal authority.
Require observed regenerated Markdown matrix to match committed baseline exactly; update
scope/matrix and pinned parity manifest only under reviewed functional/governance PR.
H2/H3 reports uploaded from Python 3.12 job, full tests remain on both versions.
No added job names, permissions, triggers, provider calls or release authority.
Tools and tests are not domain modules in H2/H3; tests are inspected for static references.
The original strict typing, mutation, coverage, parity and security gates remain mandatory.

First observed H2 run 46206152323: 147 modules, 243 test files, 12 new tests passed
(4497 tests total), two static cycles via the single explicitly type-only
six_tf_sealed_archive_consumer -> p220_private_observed_six_tf import, and
one missing direct static test reference (p237_private_setup_context_identity).
Source unchanged. Keep all imports in full graph, separate only direct module-level
unshadowed typing.TYPE_CHECKING body imports for runtime cycle gate; preserve all
static type-only cycles as advisory and all core boundary/unresolved checks.
Four new regressions verify type-only advisory, runtime cycle rejection, shadowed
guard rejection and core boundary enforcement. Missing direct import is a review
finding, not proof that runtime behavior is untested. No authority or code refactor.

Second observed CI 46206397848, exact head a737c98b5338d52eb8005d58ea11906162ece886:
H2 PASS, no runtime-cycle/unresolved/core boundary violations; two type-only cycle
advisories retained, one direct-test import gap. H3 measured 147 modules:
91 IMPROVE, 56 KEEP, zero exact duplicate-body groups by static heuristic.
The first generated matrix is pinned verbatim from actual CI job 141169975852
after matching all 147 module identities against the committed scope. Initial
comparison failed as designed with an unaccepted placeholder; exact matrix
comparison is mandatory on the corrected head. 4501 tests passed in Python
3.12 including 16 new H2/H3 regression methods; full final CI still required.
