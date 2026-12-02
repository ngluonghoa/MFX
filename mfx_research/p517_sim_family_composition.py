"""Computed offline SIM family evidence, never source approval or actionable output."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from mfx_research.p035_owner_proposal_intake import _same_typed_receipt
from mfx_research.p392_sim_range_stage_research import (
    RangeStageBars, RangeStagePolicy, compute_paired_range_stage_research,
)

from mfx_research.p403_sim_first_pivot_research import FirstPivotBars, FirstPivotPolicy, compute_paired_first_pivot_research

from mfx_research.p416_sim_break_retest_research import BreakRetestBars, BreakRetestPolicy, RetestRiskPolicy, compute_paired_break_retest_research

from mfx_research.p429_sim_compression_research import CompressionBars, CompressionPolicy, CompressionCostPolicy, CompressionCostInputs, compute_paired_compression_research

from mfx_research.p443_sim_momentum_research import MomentumBars, MomentumPolicy, MomentumQualityPolicy, MomentumExecutionPolicy, MomentumCostInputs, compute_paired_momentum_research

from mfx_research.p456_sim_false_break_research import FalseBreakBars, FalseBreakScopePolicy, FalseBreakExecutionPolicy, FalseBreakCostInputs, compute_paired_false_break_research

from mfx_research.p471_sim_major_reversal_research import MajorReversalBars, MajorReversalPolicy, MajorLevelPolicy, MajorWatchPolicy, MajorExecutionPolicy, MajorCostInputs, compute_paired_major_research

from forex_trading.quotes import Quote
from mfx_research.p485_sim_countertrend_watch import CountertrendWatchPolicy, CountertrendLevelPolicy, CountertrendQuotePolicy, compute_paired_countertrend_watch

from mfx_research.confirmed_swings import SyntheticPivotParameters
from mfx_research.p495_sim_position_protection import SimProtectionBars, SimProtectionLevelPolicy, SimOpenProtectionPosition, SimProtectionQuotePolicy, compute_paired_sim_protection

from mfx_research.p506_sim_exhaustion_protection import SimExhaustionBars, SimExhaustionPolicy, compute_paired_sim_exhaustion


@dataclass(frozen=True, slots=True)
class SimEntryPhaseEvidence:
    label: str
    input_sha256: str
    phases: tuple[bool, bool, bool, bool]
    decision: datetime
    source_blob: str
    phase_anchors: tuple[int | None,...]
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
    return _entry_pair("E03",SimEntryPhaseEvidence(a.rule,a.input_sha256,a.phase_flags,a.decision_utc,a.source_blob,a.phase_anchors),
                       SimEntryPhaseEvidence(b.rule,b.input_sha256,b.phase_flags,b.decision_utc,b.source_blob,b.phase_anchors))


def verify_range_family(receipt: SimEntryFamilyEvidence, data: RangeStageBars,
                         policy: RangeStagePolicy, decision: datetime) -> SimEntryFamilyEvidence:
    expected=compute_range_family(data,policy,decision)
    if not _same_typed_receipt(receipt,expected):
        raise ValueError("P517_COMPUTED_RANGE_FAMILY_DRIFT")
    return expected


def compute_first_pivot_family(data: FirstPivotBars, policy: FirstPivotPolicy, decision: datetime) -> SimEntryFamilyEvidence:
    pair=compute_paired_first_pivot_research(data,policy,decision)
    a,b=pair.long,pair.short
    return _entry_pair("E04",SimEntryPhaseEvidence(a.rule,a.input_sha256,a.phase_flags,a.decision_utc,a.source_blob,a.phase_anchors),
                       SimEntryPhaseEvidence(b.rule,b.input_sha256,b.phase_flags,b.decision_utc,b.source_blob,b.phase_anchors))


def verify_first_pivot_family(receipt: SimEntryFamilyEvidence, data: FirstPivotBars, policy: FirstPivotPolicy, decision: datetime) -> SimEntryFamilyEvidence:
    expected=compute_first_pivot_family(data,policy,decision)
    if not _same_typed_receipt(receipt,expected):
        raise ValueError("P518_COMPUTED_FAMILY_DRIFT")
    return expected


def compute_break_retest_family(data: BreakRetestBars, policy: BreakRetestPolicy, decision: datetime, risk: RetestRiskPolicy) -> SimEntryFamilyEvidence:
    pair=compute_paired_break_retest_research(data,policy,decision,risk)
    a,b=pair.long,pair.short
    return _entry_pair("E05",SimEntryPhaseEvidence(a.rule,a.input_sha256,a.phase_flags,a.decision_utc,a.source_blob,a.phase_anchors),
                       SimEntryPhaseEvidence(b.rule,b.input_sha256,b.phase_flags,b.decision_utc,b.source_blob,b.phase_anchors))


def verify_break_retest_family(receipt: SimEntryFamilyEvidence, data: BreakRetestBars, policy: BreakRetestPolicy, decision: datetime, risk: RetestRiskPolicy) -> SimEntryFamilyEvidence:
    expected=compute_break_retest_family(data,policy,decision,risk)
    if not _same_typed_receipt(receipt,expected):
        raise ValueError("P519_COMPUTED_FAMILY_DRIFT")
    return expected


def compute_compression_family(data: CompressionBars, policy: CompressionPolicy, decision: datetime, costs: CompressionCostPolicy, long_inputs: CompressionCostInputs, short_inputs: CompressionCostInputs) -> SimEntryFamilyEvidence:
    pair=compute_paired_compression_research(data,policy,decision,costs,long_inputs,short_inputs)
    a,b=pair.long,pair.short
    return _entry_pair("E06",SimEntryPhaseEvidence(a.rule,a.input_sha256,a.phase_flags,a.decision_utc,a.source_blob,a.phase_anchors),
                       SimEntryPhaseEvidence(b.rule,b.input_sha256,b.phase_flags,b.decision_utc,b.source_blob,b.phase_anchors))


def verify_compression_family(receipt: SimEntryFamilyEvidence, data: CompressionBars, policy: CompressionPolicy, decision: datetime, costs: CompressionCostPolicy, long_inputs: CompressionCostInputs, short_inputs: CompressionCostInputs) -> SimEntryFamilyEvidence:
    expected=compute_compression_family(data,policy,decision,costs,long_inputs,short_inputs)
    if not _same_typed_receipt(receipt,expected):
        raise ValueError("P520_COMPUTED_FAMILY_DRIFT")
    return expected


def compute_momentum_family(data: MomentumBars, policy: MomentumPolicy, decision: datetime, quality: MomentumQualityPolicy, execution: MomentumExecutionPolicy, long_inputs: MomentumCostInputs, short_inputs: MomentumCostInputs) -> SimEntryFamilyEvidence:
    pair=compute_paired_momentum_research(data,policy,decision,quality,execution,long_inputs,short_inputs)
    a,b=pair.long,pair.short
    return _entry_pair("E07",SimEntryPhaseEvidence(a.rule,a.input_sha256,a.phase_flags,a.decision_utc,a.source_blob,a.phase_anchors),
                       SimEntryPhaseEvidence(b.rule,b.input_sha256,b.phase_flags,b.decision_utc,b.source_blob,b.phase_anchors))


def verify_momentum_family(receipt: SimEntryFamilyEvidence, data: MomentumBars, policy: MomentumPolicy, decision: datetime, quality: MomentumQualityPolicy, execution: MomentumExecutionPolicy, long_inputs: MomentumCostInputs, short_inputs: MomentumCostInputs) -> SimEntryFamilyEvidence:
    expected=compute_momentum_family(data,policy,decision,quality,execution,long_inputs,short_inputs)
    if not _same_typed_receipt(receipt,expected):
        raise ValueError("P521_COMPUTED_FAMILY_DRIFT")
    return expected


def compute_false_break_family(data: FalseBreakBars, policy: BreakRetestPolicy, decision: datetime, scope: FalseBreakScopePolicy, execution: FalseBreakExecutionPolicy, long_inputs: FalseBreakCostInputs, short_inputs: FalseBreakCostInputs) -> SimEntryFamilyEvidence:
    pair=compute_paired_false_break_research(data,policy,decision,scope,execution,long_inputs,short_inputs)
    a,b=pair.long,pair.short
    return _entry_pair("E08",SimEntryPhaseEvidence(a.rule,a.input_sha256,a.phase_flags,a.decision_utc,a.source_blob,a.phase_anchors),
                       SimEntryPhaseEvidence(b.rule,b.input_sha256,b.phase_flags,b.decision_utc,b.source_blob,b.phase_anchors))


def verify_false_break_family(receipt: SimEntryFamilyEvidence, data: FalseBreakBars, policy: BreakRetestPolicy, decision: datetime, scope: FalseBreakScopePolicy, execution: FalseBreakExecutionPolicy, long_inputs: FalseBreakCostInputs, short_inputs: FalseBreakCostInputs) -> SimEntryFamilyEvidence:
    expected=compute_false_break_family(data,policy,decision,scope,execution,long_inputs,short_inputs)
    if not _same_typed_receipt(receipt,expected):
        raise ValueError("P522_COMPUTED_FAMILY_DRIFT")
    return expected


def compute_major_family(data: MajorReversalBars, policy: MajorReversalPolicy, decision: datetime, levels: MajorLevelPolicy, watch: MajorWatchPolicy, execution: MajorExecutionPolicy, long_inputs: MajorCostInputs, short_inputs: MajorCostInputs) -> SimEntryFamilyEvidence:
    pair=compute_paired_major_research(data,policy,decision,levels,watch,execution,long_inputs,short_inputs)
    a,b=pair.long,pair.short
    return _entry_pair("E01",SimEntryPhaseEvidence(a.rule,a.input_sha256,a.phase_flags,a.decision,a.source_blob,a.phase_anchors),
                       SimEntryPhaseEvidence(b.rule,b.input_sha256,b.phase_flags,b.decision,b.source_blob,b.phase_anchors))


def verify_major_family(receipt: SimEntryFamilyEvidence, data: MajorReversalBars, policy: MajorReversalPolicy, decision: datetime, levels: MajorLevelPolicy, watch: MajorWatchPolicy, execution: MajorExecutionPolicy, long_inputs: MajorCostInputs, short_inputs: MajorCostInputs) -> SimEntryFamilyEvidence:
    expected=compute_major_family(data,policy,decision,levels,watch,execution,long_inputs,short_inputs)
    if not _same_typed_receipt(receipt,expected):
        raise ValueError("P523_COMPUTED_FAMILY_DRIFT")
    return expected


@dataclass(frozen=True, slots=True)
class SimNonEntryEvidence:
    label: str
    input_sha256: str
    role: str
    observed: bool
    decision: datetime
    original_anchors: tuple[int, int] | None
    design_blob: str
    mirror_blob: str
    may_open_position: bool = False
    may_auto_exit: bool = False
    source_numeric_approved: bool = False
    action: str = "NO_SIGNAL"


@dataclass(frozen=True, slots=True)
class SimNonEntryFamilyEvidence:
    long: SimNonEntryEvidence
    short: SimNonEntryEvidence
    may_publish: bool = False
    release_ready: bool = False
    action: str = "NO_SIGNAL"


def compute_countertrend_family(data: MajorReversalBars, policy: CountertrendWatchPolicy, decision: datetime, levels: CountertrendLevelPolicy, quote_policy: CountertrendQuotePolicy, quote: Quote) -> SimNonEntryFamilyEvidence:
    pair=compute_paired_countertrend_watch(data,policy,decision,levels,quote_policy,quote)
    a,b=pair.long_watch,pair.short_watch
    return SimNonEntryFamilyEvidence(
        SimNonEntryEvidence(a.label,a.input_sha256,"WATCH_ONLY",a.quality is not None,a.decision,a.original_anchors,a.design_contract_blob,a.mirror_audit_blob),
        SimNonEntryEvidence(b.label,b.input_sha256,"WATCH_ONLY",b.quality is not None,b.decision,b.original_anchors,b.design_contract_blob,b.mirror_audit_blob))


def verify_countertrend_family(receipt: SimNonEntryFamilyEvidence, data: MajorReversalBars, policy: CountertrendWatchPolicy, decision: datetime, levels: CountertrendLevelPolicy, quote_policy: CountertrendQuotePolicy, quote: Quote) -> SimNonEntryFamilyEvidence:
    expected=compute_countertrend_family(data,policy,decision,levels,quote_policy,quote)
    if not _same_typed_receipt(receipt,expected):
        raise ValueError("P524_COMPUTED_FAMILY_DRIFT")
    return expected


def compute_protection_family(data: SimProtectionBars, pivot: SyntheticPivotParameters, decision: datetime, levels: SimProtectionLevelPolicy, long: SimOpenProtectionPosition | None, short: SimOpenProtectionPosition | None, qp: SimProtectionQuotePolicy, quote: Quote) -> SimNonEntryFamilyEvidence:
    pair=compute_paired_sim_protection(data,pivot,decision,levels,long,short,qp,quote)
    a,b=pair.long,pair.short
    return SimNonEntryFamilyEvidence(
        SimNonEntryEvidence(a.label,a.input_sha256,"EXIT_WARNING_ONLY",a.warning.research_protective_warning,a.decision,a.original_anchors,a.design_blob,a.mirror_blob),
        SimNonEntryEvidence(b.label,b.input_sha256,"EXIT_WARNING_ONLY",b.warning.research_protective_warning,b.decision,b.original_anchors,b.design_blob,b.mirror_blob))


def verify_protection_family(receipt: SimNonEntryFamilyEvidence, data: SimProtectionBars, pivot: SyntheticPivotParameters, decision: datetime, levels: SimProtectionLevelPolicy, long: SimOpenProtectionPosition | None, short: SimOpenProtectionPosition | None, qp: SimProtectionQuotePolicy, quote: Quote) -> SimNonEntryFamilyEvidence:
    expected=compute_protection_family(data,pivot,decision,levels,long,short,qp,quote)
    if not _same_typed_receipt(receipt,expected):
        raise ValueError("P525_COMPUTED_FAMILY_DRIFT")
    return expected


def compute_exhaustion_family(data: SimExhaustionBars, policy: MajorReversalPolicy, decision: datetime, limits: SimExhaustionPolicy, long: SimOpenProtectionPosition | None, short: SimOpenProtectionPosition | None, qp: SimProtectionQuotePolicy, quote: Quote) -> SimNonEntryFamilyEvidence:
    pair=compute_paired_sim_exhaustion(data,policy,decision,limits,long,short,qp,quote)
    a,b=pair.long,pair.short
    return SimNonEntryFamilyEvidence(
        SimNonEntryEvidence(a.label,a.input_sha256,"EXIT_WARNING_ONLY",a.warning.research_protective_warning,a.decision,a.original_anchors,a.design_blob,a.mirror_blob),
        SimNonEntryEvidence(b.label,b.input_sha256,"EXIT_WARNING_ONLY",b.warning.research_protective_warning,b.decision,b.original_anchors,b.design_blob,b.mirror_blob))


def verify_exhaustion_family(receipt: SimNonEntryFamilyEvidence, data: SimExhaustionBars, policy: MajorReversalPolicy, decision: datetime, limits: SimExhaustionPolicy, long: SimOpenProtectionPosition | None, short: SimOpenProtectionPosition | None, qp: SimProtectionQuotePolicy, quote: Quote) -> SimNonEntryFamilyEvidence:
    expected=compute_exhaustion_family(data,policy,decision,limits,long,short,qp,quote)
    if not _same_typed_receipt(receipt,expected):
        raise ValueError("P526_COMPUTED_FAMILY_DRIFT")
    return expected
