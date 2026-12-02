"""Chronological replay from one sealed offline SIM M5 archive; not a market backtest."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta

from forex_trading.quotes import Quote
from mfx_research.p547_sim_common_event import _validate_event_quote
from mfx_research.p567_sim_event_adapters import SimEventRecipe
from mfx_research.p577_derived_event_history import (
    DerivedRecipeEvent, DerivedCoverageProfile, require_derived_coverage, derived_event_policy_identity,
    DerivedLabelState, DerivedLabelObservationTotal, _label_states,
)
from mfx_research.p607_sim_m5_source import (
    project_m5_to_m15, SimSixFrameRecipeEvent, replay_six_frame_events,
)
from mfx_research.p527_sim_catalog_suite import _fingerprint
from mfx_research.p035_owner_proposal_intake import _same_typed_receipt
from mfx_research.p617_sim_auto_parent_plan import (
    SimAutomaticSixFrameReceipt, compute_automatic_six_frame_event, SimParentPlanAudit,
    compile_automatic_source_event, _six_frame_reference_plan,
)
from mfx_research.unified_modes import MfxMode, require_candidate_mode
from mfx_research.p607_sim_m5_source import (
    SimM5Source, SimM5Features, SimM5ProjectionPlan, seal_sim_m5_source, _reference_window,
)
from re import fullmatch


@dataclass(frozen=True, slots=True)
class SimArchiveWindow:
    event_id: str
    projection: SimM5ProjectionPlan
    decision: datetime
    quote: Quote | None = field(default=None,repr=False)

    def __post_init__(self) -> None:
        if type(self.event_id) is not str or fullmatch(r"SIM:[A-Za-z0-9_.:-]{1,124}",self.event_id) is None:
            raise ValueError("P627_EXACT_SIM_EVENT_ID")
        if type(self.projection) is not SimM5ProjectionPlan:
            raise TypeError("P627_EXACT_ARCHIVE_WINDOW")
        if type(self.decision) is not datetime or self.decision.utcoffset() != timedelta(0):
            raise ValueError("P627_UTC_DECISION")
        if self.projection.end > self.decision:
            raise ValueError("P627_UNCLOSED_ARCHIVE_WINDOW")


def _seal_archive(archive: SimM5Source) -> SimM5Features:
    features = seal_sim_m5_source(archive)
    if features.quote is not None:
        raise ValueError("P627_ARCHIVE_QUOTE_NOT_EVENT_QUOTE")
    return features


def _slice_archive(features: SimM5Features, window: SimArchiveWindow) -> SimM5Source:
    if type(window) is not SimArchiveWindow:
        raise TypeError("P627_EXACT_ARCHIVE_WINDOW")
    _validate_event_quote(window.quote,features.provider,window.decision)
    rows = _reference_window(features,window.projection.start,window.projection.end,window.decision)
    return SimM5Source(window.event_id,window.decision,rows,window.quote)


def slice_sim_m5_archive(archive: SimM5Source, window: SimArchiveWindow) -> SimM5Source:
    """Do not pass final archive rows or final quote to an earlier detector event."""
    return _slice_archive(_seal_archive(archive),window)


def _validate_schedule(windows: tuple[SimArchiveWindow, ...]) -> None:
    if type(windows) is not tuple or not 1 <= len(windows) <= 64:
        raise ValueError("P628_BOUNDED_ARCHIVE_SCHEDULE")
    if any(type(w) is not SimArchiveWindow for w in windows):
        raise TypeError("P628_EXACT_ARCHIVE_WINDOWS")
    if len({w.event_id for w in windows}) != len(windows):
        raise ValueError("P628_UNIQUE_EVENT_IDS")
    for previous,current in zip(windows,windows[1:]):
        if current.decision <= previous.decision or current.projection.end < previous.projection.end:
            raise ValueError("P628_CHRONOLOGICAL_ARCHIVE_SCHEDULE")


def materialize_archive_schedule(archive: SimM5Source,
                                  windows: tuple[SimArchiveWindow, ...]) -> tuple[SimM5Source, ...]:
    _validate_schedule(windows)
    features = _seal_archive(archive)
    return tuple(_slice_archive(features,w) for w in windows)


@dataclass(frozen=True, slots=True)
class SimArchiveRecipeCase:
    window: SimArchiveWindow
    recipes: tuple[SimEventRecipe, ...] = field(repr=False)


def compute_archive_case(mode: MfxMode, archive: SimM5Source, case: SimArchiveRecipeCase,
                         profile: DerivedCoverageProfile) -> SimAutomaticSixFrameReceipt:
    require_candidate_mode(mode)
    if type(case) is not SimArchiveRecipeCase:
        raise TypeError("P629_EXACT_ARCHIVE_CASE")
    source = slice_sim_m5_archive(archive,case.window)
    m15 = project_m5_to_m15(source,case.window.projection)
    require_derived_coverage(DerivedRecipeEvent(m15,case.recipes),profile)
    return compute_automatic_six_frame_event(mode,source,case.window.projection,case.recipes)


def _case_schedule(archive: SimM5Source, cases: tuple[SimArchiveRecipeCase, ...],
                    profile: DerivedCoverageProfile) -> tuple[tuple[SimM5Source, ...], str]:
    if type(cases) is not tuple or not 1 <= len(cases) <= 64:
        raise ValueError("P630_BOUNDED_ARCHIVE_CASES")
    if any(type(c) is not SimArchiveRecipeCase for c in cases):
        raise TypeError("P630_EXACT_ARCHIVE_CASES")
    slices = materialize_archive_schedule(archive,tuple(c.window for c in cases))
    views = tuple(DerivedRecipeEvent(project_m5_to_m15(source,c.window.projection),c.recipes)
                  for source,c in zip(slices,cases))
    for view in views:
        require_derived_coverage(view,profile)
    policy = derived_event_policy_identity(views[0])
    if any(derived_event_policy_identity(v) != policy for v in views[1:]):
        raise ValueError("P630_ARCHIVE_POLICY_DRIFT")
    return slices,policy


@dataclass(frozen=True, slots=True)
class _ArchiveCompiledCase:
    audit: SimParentPlanAudit
    reference_only: tuple
    event: SimSixFrameRecipeEvent = field(repr=False)


def _compile_archive_case(source: SimM5Source, case: SimArchiveRecipeCase) -> _ArchiveCompiledCase:
    m15 = project_m5_to_m15(source,case.window.projection)
    audit, event = compile_automatic_source_event(m15,case.recipes)
    plan = _six_frame_reference_plan(audit)
    demanded = {w.target for w in audit.minimal.windows}
    extra = tuple((w.target,w.start) for w in plan.windows if w.target not in demanded)
    return _ArchiveCompiledCase(audit,extra,SimSixFrameRecipeEvent(source,case.window.projection,plan,event.recipes))


def _replay_archive_cases(slices: tuple[SimM5Source, ...], cases: tuple[SimArchiveRecipeCase, ...]
                          ) -> tuple[tuple[SimAutomaticSixFrameReceipt, ...],tuple[str, ...]]:
    compiled = tuple(_compile_archive_case(source,case) for source,case in zip(slices,cases))
    replay = replay_six_frame_events(tuple(c.event for c in compiled))
    results = tuple(SimAutomaticSixFrameReceipt(c.audit,c.reference_only,r,
                    _fingerprint(("MFX:SIM:AUTO:SIX:V1",c.audit.receipt_sha256,c.reference_only,r.receipt_sha256)))
                    for c,r in zip(compiled,replay.receipts))
    return results,replay.prefix_sha256


@dataclass(frozen=True, slots=True)
class SimArchiveReplayReceipt:
    archive_sha256: str
    profile: DerivedCoverageProfile
    policy_sha256: str
    events: tuple[SimAutomaticSixFrameReceipt, ...] = field(repr=False)
    prefix_sha256: tuple[str, ...]
    receipt_sha256: str
    action: str = "NO_SIGNAL"
    market_oos_verified: bool = False
    release_ready: bool = False


def replay_sim_m5_archive(archive: SimM5Source, cases: tuple[SimArchiveRecipeCase, ...],
                           profile: DerivedCoverageProfile) -> SimArchiveReplayReceipt:
    slices,policy = _case_schedule(archive,cases,profile)
    results,common = _replay_archive_cases(slices,cases)
    prefix: list[str] = []
    for case,result,link in zip(cases,results,common):
        prior = prefix[-1] if prefix else "GENESIS"
        prefix.append(_fingerprint(("MFX:SIM:ARCHIVE:EVENT:V1",prior,profile,policy,
                                    case.window,link,result.receipt_sha256)))
    archive_sha = _seal_archive(archive).source_sha256
    digest = _fingerprint(("MFX:SIM:ARCHIVE:REPLAY:V1",archive_sha,profile,policy,tuple(prefix)))
    return SimArchiveReplayReceipt(archive_sha,profile,policy,results,tuple(prefix),digest)


@dataclass(frozen=True, slots=True)
class ArchiveLabelSnapshot:
    event_id: str
    decision: datetime
    states: tuple[DerivedLabelState, ...]


def _archive_label_history(receipt: SimArchiveReplayReceipt,
                           cases: tuple[SimArchiveRecipeCase, ...]) -> tuple[ArchiveLabelSnapshot, ...]:
    return tuple(ArchiveLabelSnapshot(c.window.event_id,c.window.decision,
                 _label_states(r.computed.computed.derived.evidence))
                 for c,r in zip(cases,receipt.events))


def archive_label_history(archive: SimM5Source, cases: tuple[SimArchiveRecipeCase, ...],
                          profile: DerivedCoverageProfile) -> tuple[ArchiveLabelSnapshot, ...]:
    return _archive_label_history(replay_sim_m5_archive(archive,cases,profile),cases)


def summarize_archive_observations(archive: SimM5Source, cases: tuple[SimArchiveRecipeCase, ...],
                                    profile: DerivedCoverageProfile) -> tuple[DerivedLabelObservationTotal, ...]:
    snapshots = archive_label_history(archive,cases,profile)
    totals: list[DerivedLabelObservationTotal] = []
    for index, first in enumerate(snapshots[0].states):
        values = tuple(row.states[index].state for row in snapshots)
        yes, no = values.count("OBSERVED"), values.count("NOT_OBSERVED")
        totals.append(DerivedLabelObservationTotal(first.label,first.role,yes+no,yes,no,
                                                   values.count("UNEVALUATED")))
    return tuple(totals)


def verify_sim_m5_archive_replay(receipt: object, archive: SimM5Source,
                                 cases: tuple[SimArchiveRecipeCase, ...],
                                 profile: DerivedCoverageProfile) -> SimArchiveReplayReceipt:
    expected = replay_sim_m5_archive(archive,cases,profile)
    if not _same_typed_receipt(receipt,expected):
        raise ValueError("P635_EXACT_ARCHIVE_REPLAY_REBUILD")
    return expected


def _require_archive_extension(old: SimM5Features, new: SimM5Features) -> None:
    if ((old.event_id,old.instrument,old.provider) != (new.event_id,new.instrument,new.provider)
            or new.decision < old.decision or len(new.bars) < len(old.bars)
            or not _same_typed_receipt(new.bars[:len(old.bars)],old.bars)):
        raise ValueError("P636_ARCHIVE_PREFIX_CHANGED")
    if any(max(b.first_known_utc,b.observation.retrieved_at_utc) <= old.decision
           for b in new.bars[len(old.bars):]):
        raise ValueError("P636_RETROACTIVE_ARCHIVE_EXTENSION")


def append_sim_m5_archive_replay(previous: object, archive: SimM5Source,
                                 known: tuple[SimArchiveRecipeCase, ...], extended_archive: SimM5Source,
                                 extension: tuple[SimArchiveRecipeCase, ...],
                                 profile: DerivedCoverageProfile) -> SimArchiveReplayReceipt:
    verified = verify_sim_m5_archive_replay(previous,archive,known,profile)
    if type(extension) is not tuple or not extension or len(known)+len(extension) > 64:
        raise ValueError("P636_BOUNDED_NONEMPTY_EXTENSION")
    _require_archive_extension(_seal_archive(archive),_seal_archive(extended_archive))
    result = replay_sim_m5_archive(extended_archive,known+extension,profile)
    count = len(known)
    if (result.policy_sha256 != verified.policy_sha256
            or not _same_typed_receipt(result.events[:count],verified.events)
            or result.prefix_sha256[:count] != verified.prefix_sha256):
        raise ValueError("P636_VERIFIED_EVENT_PREFIX_CHANGED")
    return result
