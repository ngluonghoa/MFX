"""Computed offline SIM family evidence, never source approval or actionable output."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from mfx_research.p035_owner_proposal_intake import _same_typed_receipt
from mfx_research.p392_sim_range_stage_research import (
    RangeStageBars, RangeStagePolicy, compute_paired_range_stage_research,
)


@dataclass(frozen=True, slots=True)
class SimEntryPhaseEvidence:
    label: str
    input_sha256: str
    phases: tuple[bool, bool, bool, bool]
    decision: datetime
    action: str = "NO_SIGNAL"
    source_numeric_approved: bool = False


@dataclass(frozen=True, slots=True)
class SimEntryFamilyEvidence:
    pair_id: str
    long: SimEntryPhaseEvidence
    short: SimEntryPhaseEvidence
    conflict: bool
    action: str = "NO_SIGNAL"
    may_publish: bool = False
    release_ready: bool = False


def _entry_pair(pair_id: str, long: SimEntryPhaseEvidence,
                short: SimEntryPhaseEvidence) -> SimEntryFamilyEvidence:
    if long.decision!=short.decision:
        raise ValueError("P517_PAIR_DECISION_MISMATCH")
    return SimEntryFamilyEvidence(pair_id,long,short,long.phases[3] and short.phases[3])


def compute_range_family(data: RangeStageBars, policy: RangeStagePolicy,
                          decision: datetime) -> SimEntryFamilyEvidence:
    pair=compute_paired_range_stage_research(data,policy,decision)
    a,b=pair.buy,pair.sell
    return _entry_pair("E03",SimEntryPhaseEvidence(a.rule,a.input_sha256,a.phase_flags,a.decision_utc),
                       SimEntryPhaseEvidence(b.rule,b.input_sha256,b.phase_flags,b.decision_utc))


def verify_range_family(receipt: SimEntryFamilyEvidence, data: RangeStageBars,
                         policy: RangeStagePolicy, decision: datetime) -> SimEntryFamilyEvidence:
    expected=compute_range_family(data,policy,decision)
    if not _same_typed_receipt(receipt,expected):
        raise ValueError("P517_COMPUTED_RANGE_FAMILY_DRIFT")
    return expected
