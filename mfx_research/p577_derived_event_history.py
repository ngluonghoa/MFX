"""Causal history of the common-event derived recipe engine; SIM only."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

from mfx_research.p030_approved_nonentry_design import read_22_zone_design_manifest
from mfx_research.p035_owner_proposal_intake import _same_typed_receipt
from mfx_research.p527_sim_catalog_suite import _ENTRY, _NONENTRY, _fingerprint
from mfx_research.p547_sim_common_event import SimEventPacket, SimEventReceipt, replay_sim_events
from mfx_research.p557_sim_event_windows import EventPivotPlan, EventTriggerPlan
from mfx_research.p567_sim_event_adapters import (
    SimEventRecipe, EventPullbackPlan, EventFalseBreakPlan, EventCostTerms,
    compute_derived_event_receipt, derive_event_scenario,
)
from mfx_research.mfx_b2s2_confirmed_policy_v2 import read_mfx_confirmed_b2s2_v2
from mfx_research.mfx_b2s2_independent_policy_draft import read_independent_mfx_policy_draft
from mfx_research.unified_modes import MfxMode


@dataclass(frozen=True, slots=True)
class DerivedRecipeEvent:
    packet: SimEventPacket = field(repr=False)
    recipes: tuple[SimEventRecipe, ...] = field(repr=False)


@dataclass(frozen=True, slots=True)
class DerivedEventEvidence:
    recipe_sha256: str
    candidate: SimEventReceipt = field(repr=False)
    evidence_sha256: str
    action: str = "NO_SIGNAL"
    market_oos_verified: bool = False
    release_ready: bool = False


def _canonical_recipes(event: DerivedRecipeEvent) -> tuple[SimEventRecipe, ...]:
    if type(event) is not DerivedRecipeEvent or type(event.packet) is not SimEventPacket:
        raise TypeError("P577_EXACT_DERIVED_EVENT")
    recipes = event.recipes
    if type(recipes) is not tuple or not 2 <= len(recipes) <= 11:
        raise ValueError("P577_BOUNDED_RECIPES")
    if any(type(r) is not SimEventRecipe or type(r.pair_id) is not str
           or type(r.case_id) is not str for r in recipes):
        raise TypeError("P577_EXACT_RECIPE")
    if len({r.pair_id for r in recipes}) != len(recipes) or len({r.case_id for r in recipes}) != len(recipes):
        raise ValueError("P577_UNIQUE_RECIPE_IDENTITIES")
    return tuple(sorted(recipes, key=lambda r: r.pair_id))


def _derived_evidence(event: DerivedRecipeEvent, candidate: SimEventReceipt) -> DerivedEventEvidence:
    digest = _fingerprint(("MFX:SIM:DERIVED:RECIPES:V1", _canonical_recipes(event)))
    evidence = _fingerprint(("MFX:SIM:DERIVED:EVIDENCE:V1", digest, candidate.receipt_sha256))
    return DerivedEventEvidence(digest, candidate, evidence)


def compute_derived_event_evidence(mode: MfxMode, event: DerivedRecipeEvent) -> DerivedEventEvidence:
    recipes = _canonical_recipes(event)
    candidate = compute_derived_event_receipt(mode, event.packet, recipes).candidate
    return _derived_evidence(event, candidate)


def verify_derived_event_evidence(receipt: object, event: DerivedRecipeEvent) -> DerivedEventEvidence:
    expected = compute_derived_event_evidence(MfxMode.VALIDATION, event)
    if not _same_typed_receipt(receipt, expected):
        raise ValueError("P578_EXACT_DERIVED_EVIDENCE_REBUILD")
    return expected


@dataclass(frozen=True, slots=True)
class DerivedEventReplay:
    events: tuple[DerivedEventEvidence, ...] = field(repr=False)
    prefix_sha256: tuple[str, ...]
    action: str = "NO_SIGNAL"
    market_oos_verified: bool = False
    release_ready: bool = False


def replay_derived_events(events: tuple[DerivedRecipeEvent, ...]) -> DerivedEventReplay:
    """Derive every family input then reuse common-event causal inventory replay."""
    if type(events) is not tuple or not 1 <= len(events) <= 64:
        raise ValueError("P579_BOUNDED_DERIVED_REPLAY")
    inputs = tuple((e.packet, tuple(derive_event_scenario(e.packet, r) for r in _canonical_recipes(e)))
                   for e in events)
    raw = replay_sim_events(inputs)
    receipts = tuple(_derived_evidence(e, c) for e, c in zip(events, raw.receipts))
    prefix: list[str] = []
    for evidence, common in zip(receipts, raw.prefix_sha256):
        previous = prefix[-1] if prefix else "GENESIS"
        prefix.append(_fingerprint(("MFX:SIM:DERIVED:REPLAY:V1", previous,
                                    common, evidence.evidence_sha256)))
    return DerivedEventReplay(receipts, tuple(prefix))


@dataclass(frozen=True, slots=True)
class DerivedCoverageProfile:
    required_pairs: tuple[str, ...]

    def __post_init__(self) -> None:
        pairs = self.required_pairs
        if (type(pairs) is not tuple or not 2 <= len(pairs) <= 11
                or any(type(p) is not str or p not in (_ENTRY | _NONENTRY) for p in pairs)
                or tuple(sorted(set(pairs))) != pairs):
            raise ValueError("P580_EXACT_CANONICAL_COVERAGE")


def require_derived_coverage(event: DerivedRecipeEvent, profile: DerivedCoverageProfile) -> None:
    if type(profile) is not DerivedCoverageProfile:
        raise TypeError("P580_EXACT_COVERAGE_PROFILE")
    if tuple(r.pair_id for r in _canonical_recipes(event)) != profile.required_pairs:
        raise ValueError("P580_MISSING_OR_UNEXPECTED_FAMILY")


def compute_profiled_derived_event(mode: MfxMode, event: DerivedRecipeEvent,
                                    profile: DerivedCoverageProfile) -> DerivedEventEvidence:
    require_derived_coverage(event, profile)
    return compute_derived_event_evidence(mode, event)


def _plan_shape(plan: object) -> tuple[object, ...]:
    if type(plan) is EventPivotPlan:
        return ("PIVOT", plan.h4_count, plan.h1_count)
    if type(plan) is EventPullbackPlan:
        return ("PULLBACK", plan.d1_count, plan.h4_count, plan.micro_count)
    if type(plan) is EventFalseBreakPlan:
        return ("FALSE_BREAK", _plan_shape(plan.pivot), plan.range_seed_count)
    if type(plan) is EventTriggerPlan:
        return ("TRIGGER",)
    if type(plan) is datetime:
        return ("RANGE",)
    raise TypeError("P581_UNSUPPORTED_PLAN_SHAPE")


def _policy_terms(recipe: SimEventRecipe) -> tuple[object, ...]:
    terms = recipe.terms
    if recipe.pair_id in ("E01", "E06", "E07", "E08"):
        if len(terms) < 2 or any(type(c) is not EventCostTerms for c in terms[-2:]):
            raise TypeError("P581_EXACT_ECONOMIC_TERMS")
        return (*terms[:-2], *(c.costs for c in terms[-2:]))
    if recipe.pair_id in ("P02", "P03"):
        if len(terms) != 4:
            raise ValueError("P581_EXACT_PROTECTION_TERMS")
        return terms[0], terms[3]
    if recipe.pair_id == "E02":
        return read_mfx_confirmed_b2s2_v2(), read_independent_mfx_policy_draft()
    return terms


def derived_event_policy_identity(event: DerivedRecipeEvent) -> str:
    """Freeze detector policy/structural counts and economics, not event clocks or positions."""
    policies = tuple((r.pair_id, _plan_shape(r.plan), r.policy, _policy_terms(r))
                     for r in _canonical_recipes(event))
    return _fingerprint(("MFX:SIM:DERIVED:POLICY:V1", policies))


@dataclass(frozen=True, slots=True)
class ProfiledDerivedReplay:
    coverage: DerivedCoverageProfile
    policy_sha256: str
    replay: DerivedEventReplay = field(repr=False)
    action: str = "NO_SIGNAL"
    market_oos_verified: bool = False
    release_ready: bool = False


def replay_profiled_derived_events(events: tuple[DerivedRecipeEvent, ...],
                                    profile: DerivedCoverageProfile) -> ProfiledDerivedReplay:
    if type(events) is not tuple or not 1 <= len(events) <= 64:
        raise ValueError("P582_BOUNDED_PROFILED_REPLAY")
    for event in events:
        require_derived_coverage(event, profile)
    digest = derived_event_policy_identity(events[0])
    if any(derived_event_policy_identity(e) != digest for e in events[1:]):
        raise ValueError("P582_POLICY_DRIFT_DURING_REPLAY")
    return ProfiledDerivedReplay(profile, digest, replay_derived_events(events))


@dataclass(frozen=True, slots=True)
class DerivedLabelState:
    label: str
    role: str
    state: str


def _label_states(evidence: DerivedEventEvidence) -> tuple[DerivedLabelState, ...]:
    manifest = read_22_zone_design_manifest()
    rows = {r.label: r for r in evidence.candidate.projection.labels}
    return tuple(DerivedLabelState(z.label, z.purpose,
                 "UNEVALUATED" if z.label not in rows else "OBSERVED" if rows[z.label].observed else "NOT_OBSERVED")
                 for z in sorted(manifest.zones, key=lambda z: z.label))


@dataclass(frozen=True, slots=True)
class DerivedLabelTransition:
    label: str
    role: str
    before: str
    after: str


def derived_label_transitions(events: tuple[DerivedRecipeEvent, ...]
                               ) -> tuple[tuple[DerivedLabelTransition, ...], ...]:
    replay = replay_derived_events(events)
    states = tuple(_label_states(e) for e in replay.events)
    return tuple(tuple(DerivedLabelTransition(a.label, a.role, a.state, b.state)
                       for a, b in zip(before, after))
                 for before, after in zip(states, states[1:]))


@dataclass(frozen=True, slots=True)
class DerivedLabelObservationTotal:
    label: str
    role: str
    evaluated: int
    observed: int
    not_observed: int
    unevaluated: int


def summarize_derived_observations(events: tuple[DerivedRecipeEvent, ...]
                                    ) -> tuple[DerivedLabelObservationTotal, ...]:
    """Counts are SIM observations, never OOS outcomes or profitability."""
    replay = replay_derived_events(events)
    states = tuple(_label_states(e) for e in replay.events)
    result: list[DerivedLabelObservationTotal] = []
    for index, initial in enumerate(states[0]):
        values = tuple(rows[index].state for rows in states)
        observed = values.count("OBSERVED")
        absent = values.count("NOT_OBSERVED")
        result.append(DerivedLabelObservationTotal(initial.label, initial.role,
                      observed+absent, observed, absent, values.count("UNEVALUATED")))
    return tuple(result)


def verify_profiled_derived_replay(receipt: object, events: tuple[DerivedRecipeEvent, ...],
                                    profile: DerivedCoverageProfile) -> ProfiledDerivedReplay:
    expected = replay_profiled_derived_events(events, profile)
    if not _same_typed_receipt(receipt, expected):
        raise ValueError("P585_EXACT_PROFILED_REPLAY_REBUILD")
    return expected


def append_profiled_derived_replay(previous: object, known: tuple[DerivedRecipeEvent, ...],
                                  extension: tuple[DerivedRecipeEvent, ...],
                                  profile: DerivedCoverageProfile) -> ProfiledDerivedReplay:
    verified = verify_profiled_derived_replay(previous, known, profile)
    if type(extension) is not tuple or not extension or len(known)+len(extension) > 64:
        raise ValueError("P586_BOUNDED_NONEMPTY_EXTENSION")
    result = replay_profiled_derived_events(known+extension, profile)
    count = len(known)
    if (result.policy_sha256 != verified.policy_sha256
            or not _same_typed_receipt(result.replay.events[:count], verified.replay.events)
            or result.replay.prefix_sha256[:count] != verified.replay.prefix_sha256):
        raise ValueError("P586_VERIFIED_PREFIX_CHANGED")
    return result
