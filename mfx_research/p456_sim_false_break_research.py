"""E08 FX-B9/S6 offline SIM false-break research; never source numerical approval.

FX-B9 is MFX-only and S6's return-to-range wording is not a numeric mirror.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from hashlib import sha256
import json
from datetime import datetime, timedelta
from decimal import Decimal

from forex_trading.market_data import MarketBar, Timeframe
from forex_trading.quotes import PriceSide, Quote, QuoteQuality
from forex_trading.model import ActionIntent
from mfx_research.bidask_cost_aware_sim_risk import (
    CostAwareSimRiskReceipt, SimExitLevels, SimPerUnitCosts, evaluate_cost_aware_sim_risk,
)
from mfx_research.causal_multitf_context import _validate_closed_synthetic
from mfx_research.p416_sim_break_retest_research import (
    BreakRetestBars, BreakRetestPolicy, BreakRetestContext,
    compute_break_retest_context, validate_break_retest_windows,
)

from mfx_research.p044_sim_range_rejection import _id, _multiple

from mfx_research.p043_remaining_entry_source_gaps import P029_BLOB, read_remaining_entry_gap_report

from mfx_research.p035_owner_proposal_intake import _same_typed_receipt

VERSION = "MFX_P456_SIM_E08_FALSE_BREAK_V1"


@dataclass(frozen=True, slots=True)
class FalseBreakBars:
    breakout: BreakRetestBars
    confirm_h1: tuple[MarketBar, ...]
    confirm_h4: tuple[MarketBar, ...]
    range_seed: tuple[MarketBar, ...] = ()


def _validate_false_break_confirmation(prior: tuple[MarketBar, ...],
                                      rows: tuple[MarketBar, ...], tf: Timeframe,
                                      decision: datetime) -> None:
    if type(rows) is not tuple or len(rows) > 64 or any(type(b) is not MarketBar for b in rows):
        raise ValueError("P456_EXACT_BOUNDED_CONFIRMATIONS")
    if not rows:
        return
    last = prior[-1]
    _validate_closed_synthetic(rows, tf, decision, last.key.instrument_version,
                               last.observation.provider_id, last.key.calendar_version)
    first = rows[0]
    if (first.key.bar_start_utc != last.key.bar_end_utc
            or first.observation.stream_id != last.observation.stream_id
            or first.key.aggregation_version != last.key.aggregation_version
            or first.first_known_utc < last.first_known_utc):
        raise ValueError("P456_CONFIRMATION_LINEAGE")


def validate_false_break_inputs(data: FalseBreakBars, policy: BreakRetestPolicy,
                                decision: datetime) -> datetime:
    if type(data) is not FalseBreakBars:
        raise TypeError("P456_TYPED_FALSE_BREAK_INPUTS")
    cutoff = validate_break_retest_windows(data.breakout, policy, decision)
    if data.breakout.h4[-1].key.bar_end_utc != cutoff:
        raise ValueError("P456_COMMON_H1_H4_BREAKOUT_CUTOFF")
    _validate_false_break_confirmation(data.breakout.h1, data.confirm_h1, Timeframe.H1, decision)
    _validate_false_break_confirmation(data.breakout.h4, data.confirm_h4, Timeframe.H4, decision)
    return cutoff


@dataclass(frozen=True, slots=True)
class FalseBreakContext:
    rule: str
    breakout: BreakRetestContext
    level: Decimal
    known_at: datetime


def _false_break_rule(rule: str) -> str:
    if type(rule) is not str or rule not in ("FX-B9", "S6"):
        raise ValueError("P457_ONLY_E08_FALSE_BREAK")
    return "S7" if rule == "FX-B9" else "B5"


def observe_false_break_context(rule: str, data: FalseBreakBars, policy: BreakRetestPolicy,
                                decision: datetime) -> FalseBreakContext | None:
    breakout_rule = _false_break_rule(rule)
    validate_false_break_inputs(data, policy, decision)
    ctx = compute_break_retest_context(breakout_rule, data.breakout, policy, decision)
    if ctx is None:
        return None
    pivots = (ctx.h1.pivot.price, ctx.h4.pivot.price)
    level = max(pivots) if rule == "FX-B9" else min(pivots)
    return FalseBreakContext(rule, ctx, level, ctx.known_at)


@dataclass(frozen=True, slots=True)
class FalseBreakScopePolicy:
    version: str
    edge_tolerance: Decimal
    max_width: Decimal
    min_touches: int

    def __post_init__(self) -> None:
        _id(self.version, "false_break_scope")
        _multiple(self.edge_tolerance, "edge_tolerance")
        _multiple(self.max_width, "max_width")
        if self.edge_tolerance*2 >= self.max_width:
            raise ValueError("P458_DISTINCT_RANGE_EDGES")
        if type(self.min_touches) is not int or not 2 <= self.min_touches <= 16:
            raise ValueError("P458_EXPLICIT_EDGE_TOUCHES")


@dataclass(frozen=True, slots=True)
class FalseBreakScope:
    kind: str
    lower: Decimal
    upper: Decimal
    known_at: datetime


def _known_false_break(bar: MarketBar) -> datetime:
    return max(bar.first_known_utc, bar.observation.retrieved_at_utc)


def _old_range_bounds(data: FalseBreakBars, scope: FalseBreakScopePolicy) -> tuple[Decimal, Decimal] | None:
    rows = data.range_seed
    if type(rows) is not tuple or len(rows) > 64 or any(type(b) is not MarketBar for b in rows):
        raise ValueError("P458_BOUNDED_PRIOR_RANGE")
    if not rows:
        return None
    first = data.breakout.h1[0]
    cutoff = first.key.bar_start_utc
    _validate_closed_synthetic(rows, Timeframe.H1, cutoff, first.key.instrument_version,
                               first.observation.provider_id, first.key.calendar_version)
    last = rows[-1]
    if (last.key.bar_end_utc != cutoff or last.observation.stream_id != first.observation.stream_id
            or last.key.aggregation_version != first.key.aggregation_version
            or last.first_known_utc > first.first_known_utc):
        raise ValueError("P458_PRIOR_RANGE_LINEAGE")
    if len(rows) < scope.min_touches*2:
        return None
    lower, upper = min(b.low for b in rows), max(b.high for b in rows)
    if not scope.edge_tolerance*2 < upper-lower <= scope.max_width:
        return None
    if sum(b.low <= lower+scope.edge_tolerance for b in rows) < scope.min_touches:
        return None
    if sum(b.high >= upper-scope.edge_tolerance for b in rows) < scope.min_touches:
        return None
    return lower, upper


def observe_false_break_scope(rule: str, data: FalseBreakBars, policy: BreakRetestPolicy,
                              decision: datetime, scope: FalseBreakScopePolicy) -> FalseBreakScope | None:
    if type(scope) is not FalseBreakScopePolicy:
        raise TypeError("P458_TYPED_SCOPE_POLICY")
    validate_false_break_inputs(data, policy, decision)
    older = _old_range_bounds(data, scope)
    ctx = observe_false_break_context(rule, data, policy, decision)
    if ctx is None:
        return None
    if rule == "FX-B9":
        if older is None or older[0]-scope.edge_tolerance <= ctx.level <= older[1]+scope.edge_tolerance:
            return None
        return FalseBreakScope("FXB9_OUTSIDE_VALIDATED_PRIOR_RANGE", *older,
                               max(_known_false_break(b) for b in data.range_seed))
    prior = data.breakout.h1[:-1]
    return FalseBreakScope("S6_PREBREAK_RANGE_HYPOTHESIS", min(b.low for b in prior),
                           max(b.high for b in prior), max(_known_false_break(b) for b in prior))


@dataclass(frozen=True, slots=True)
class FalseBreakWatch:
    scope: FalseBreakScope
    index: int
    level: Decimal
    invalidation: Decimal
    tolerance: Decimal
    known_at: datetime


def _reclaimed_false_break(rule: str, close: Decimal, level: Decimal) -> bool:
    return close > level if rule == "FX-B9" else close < level


def _trap_intact(rule: str, bar: MarketBar, invalidation: Decimal) -> bool:
    return bar.low >= invalidation if rule == "FX-B9" else bar.high <= invalidation


def _trap_limit(rule: str, data: FalseBreakBars, tolerance: Decimal) -> Decimal:
    a, b = data.breakout.h1[-1], data.breakout.h4[-1]
    return min(a.low, b.low)-tolerance if rule == "FX-B9" else max(a.high, b.high)+tolerance


def _near_failed_pivot(rule: str, bar: MarketBar, level: Decimal, tolerance: Decimal) -> bool:
    return bar.high >= level-tolerance if rule == "FX-B9" else bar.low <= level+tolerance


def observe_false_break_watch(rule: str, data: FalseBreakBars, policy: BreakRetestPolicy,
                              decision: datetime, scope: FalseBreakScopePolicy) -> FalseBreakWatch | None:
    ctx = observe_false_break_context(rule, data, policy, decision)
    window = observe_false_break_scope(rule, data, policy, decision, scope)
    if ctx is None or window is None:
        return None
    tolerance = ctx.breakout.prebreak_mean_tr*policy.retest_tr_multiple
    limit = _trap_limit(rule, data, tolerance)
    for i, b in enumerate(data.breakout.retest):
        if not _trap_intact(rule, b, limit):
            return None
        if _reclaimed_false_break(rule, b.close, ctx.level):
            return None
        if ctx.known_at <= b.key.bar_start_utc and _near_failed_pivot(rule, b, ctx.level, tolerance):
            return FalseBreakWatch(window, i, ctx.level, limit, tolerance, _known_false_break(b))
    return None


@dataclass(frozen=True, slots=True)
class FalseBreakEarly:
    watch: FalseBreakWatch
    index: int
    close: Decimal
    micro_level: Decimal
    known_at: datetime


def _valid_false_reclaim(rule: str, watch: FalseBreakWatch, b: MarketBar) -> bool:
    if rule == "S6":
        return watch.scope.lower <= b.close <= watch.scope.upper
    return True


def observe_false_break_early(rule: str, data: FalseBreakBars, policy: BreakRetestPolicy,
                              decision: datetime, scope: FalseBreakScopePolicy) -> FalseBreakEarly | None:
    watch = observe_false_break_watch(rule, data, policy, decision, scope)
    if watch is None:
        return None
    rows = data.breakout.retest
    for i in range(watch.index+1, len(rows)):
        b = rows[i]
        if not _trap_intact(rule, b, watch.invalidation):
            return None
        if _reclaimed_false_break(rule, b.close, watch.level):
            if not _valid_false_reclaim(rule, watch, b) or watch.known_at > b.key.bar_start_utc:
                return None
            if _known_false_break(rows[i-1]) > b.key.bar_start_utc:
                return None
            micro = b.high if rule == "FX-B9" else b.low
            return FalseBreakEarly(watch, i, b.close, micro, _known_false_break(b))
    return None


@dataclass(frozen=True, slots=True)
class FalseBreakMicro:
    early: FalseBreakEarly
    index: int
    close: Decimal
    distance: Decimal
    known_at: datetime


def _reclaim_retained(rule: str, watch: FalseBreakWatch, b: MarketBar) -> bool:
    return (_trap_intact(rule, b, watch.invalidation)
            and _reclaimed_false_break(rule, b.close, watch.level))


def observe_false_break_micro(rule: str, data: FalseBreakBars, policy: BreakRetestPolicy,
                              decision: datetime, scope: FalseBreakScopePolicy) -> FalseBreakMicro | None:
    early = observe_false_break_early(rule, data, policy, decision, scope)
    ctx = observe_false_break_context(rule, data, policy, decision)
    if early is None or ctx is None:
        return None
    rows = data.breakout.retest
    for i in range(early.index+1, len(rows)):
        b = rows[i]
        if not _reclaim_retained(rule, early.watch, b):
            return None
        if _reclaimed_false_break(rule, b.close, early.micro_level):
            if early.known_at > b.key.bar_start_utc or _known_false_break(rows[i-1]) > b.key.bar_start_utc:
                return None
            distance = abs(b.close-early.watch.level)
            if distance > ctx.breakout.prebreak_mean_tr*policy.chase_tr_multiple:
                return None
            if not all(_reclaim_retained(rule, early.watch, x) for x in rows[i+1:]):
                return None
            return FalseBreakMicro(early, i, b.close, distance, _known_false_break(b))
    return None


@dataclass(frozen=True, slots=True)
class FalseBreakConfirmation:
    micro: FalseBreakMicro
    h1_index: int
    h4_index: int | None
    known_at: datetime


def _later_trap_confirmation(rule: str, rows: tuple[MarketBar, ...],
                              micro: FalseBreakMicro) -> tuple[int, datetime] | None:
    found = None
    for i, bar in enumerate(rows):
        if bar.key.bar_start_utc < micro.known_at:
            continue
        if not _reclaim_retained(rule, micro.early.watch, bar):
            return None
        if found is None and _reclaimed_false_break(rule, bar.close, micro.early.micro_level):
            found = (i, _known_false_break(bar))
    return found


def observe_false_break_confirmation(rule: str, data: FalseBreakBars, policy: BreakRetestPolicy,
                                     decision: datetime, scope: FalseBreakScopePolicy) -> FalseBreakConfirmation | None:
    micro = observe_false_break_micro(rule, data, policy, decision, scope)
    if micro is None:
        return None
    h1 = _later_trap_confirmation(rule, data.confirm_h1, micro)
    if h1 is None:
        return None
    if rule == "S6":
        return FalseBreakConfirmation(micro, h1[0], None, h1[1])
    h4 = _later_trap_confirmation(rule, data.confirm_h4, micro)
    if h4 is None:
        return None
    return FalseBreakConfirmation(micro, h1[0], h4[0], max(h1[1],h4[1]))


@dataclass(frozen=True, slots=True)
class FalseBreakExecutionPolicy:
    version: str
    max_quote_age: timedelta
    max_spread_tr_multiple: Decimal
    min_net_r: Decimal

    def __post_init__(self) -> None:
        _id(self.version, "false_break_execution")
        if type(self.max_quote_age) is not timedelta or self.max_quote_age <= timedelta(0):
            raise ValueError("P463_EXPLICIT_QUOTE_AGE")
        _multiple(self.max_spread_tr_multiple, "max_spread_tr_multiple")
        _multiple(self.min_net_r, "min_net_r")


@dataclass(frozen=True, slots=True)
class FalseBreakEntry:
    confirmation: FalseBreakConfirmation
    entry: Decimal
    spread: Decimal
    chase: Decimal


def _require_false_break_quote(data: FalseBreakBars, quote: Quote) -> None:
    if type(quote) is not Quote:
        raise TypeError("P463_TYPED_SIM_QUOTE")
    _id(quote.provider, "false_break_provider")
    _id(quote.source_revision, "false_break_revision")
    first = data.breakout.retest[0]
    if quote.provider != first.observation.provider_id or first.key.instrument_version != "SIM:EURUSD":
        raise ValueError("P463_EXACT_SIM_EURUSD_QUOTE")


def _false_break_quote_causal(quote: Quote, confirmed: datetime, decision: datetime,
                              execution: FalseBreakExecutionPolicy) -> bool:
    return (quote.quality is QuoteQuality.VERIFIED
            and confirmed <= quote.event_time_utc <= quote.first_known_utc <= decision
            and decision-quote.event_time_utc <= execution.max_quote_age)


def _false_break_entry_geometry(rule: str, conf: FalseBreakConfirmation, quote: Quote,
                                mean: Decimal, policy: BreakRetestPolicy,
                                execution: FalseBreakExecutionPolicy) -> FalseBreakEntry | None:
    entry = quote.ask if rule == "FX-B9" else quote.bid
    level = conf.micro.early.watch.level
    chase = entry-level if rule == "FX-B9" else level-entry
    spread = quote.ask-quote.bid
    if not 0 < chase <= mean*policy.chase_tr_multiple:
        return None
    if spread > mean*execution.max_spread_tr_multiple:
        return None
    return FalseBreakEntry(conf, entry, spread, chase)


def observe_false_break_entry(rule: str, data: FalseBreakBars, policy: BreakRetestPolicy,
                              decision: datetime, scope: FalseBreakScopePolicy,
                              execution: FalseBreakExecutionPolicy, quote: Quote) -> FalseBreakEntry | None:
    if type(execution) is not FalseBreakExecutionPolicy:
        raise TypeError("P463_TYPED_EXECUTION_POLICY")
    conf = observe_false_break_confirmation(rule, data, policy, decision, scope)
    ctx = observe_false_break_context(rule, data, policy, decision)
    _require_false_break_quote(data, quote)
    if conf is None or ctx is None:
        return None
    if not _false_break_quote_causal(quote, conf.known_at, decision, execution):
        return None
    return _false_break_entry_geometry(rule, conf, quote, ctx.breakout.prebreak_mean_tr, policy, execution)


@dataclass(frozen=True, slots=True)
class FalseBreakCostInputs:
    quote: Quote
    exits: SimExitLevels
    costs: SimPerUnitCosts


@dataclass(frozen=True, slots=True)
class FalseBreakRisk:
    entry: FalseBreakEntry
    economics: CostAwareSimRiskReceipt


def _require_false_break_cost_inputs(rule: str, data: FalseBreakBars, decision: datetime,
                                     supplied: FalseBreakCostInputs) -> None:
    _false_break_rule(rule)
    if (type(supplied) is not FalseBreakCostInputs or type(supplied.exits) is not SimExitLevels
            or type(supplied.costs) is not SimPerUnitCosts):
        raise TypeError("P464_EXACT_SIM_COST_INPUTS")
    _require_false_break_quote(data, supplied.quote)
    if supplied.quote.first_known_utc > decision:
        raise ValueError("P464_FUTURE_QUOTE")
    expected = PriceSide.BID if rule == "FX-B9" else PriceSide.ASK
    if supplied.exits.exit_side is not expected:
        raise ValueError("P464_EXIT_SIDE")


def _structural_stop(rule: str, entry: FalseBreakEntry, exits: SimExitLevels) -> bool:
    limit = entry.confirmation.micro.early.watch.invalidation
    return exits.stop_price <= limit if rule == "FX-B9" else exits.stop_price >= limit


def evaluate_false_break_risk(rule: str, data: FalseBreakBars, policy: BreakRetestPolicy,
                               decision: datetime, scope: FalseBreakScopePolicy,
                               execution: FalseBreakExecutionPolicy, supplied: FalseBreakCostInputs) -> FalseBreakRisk | None:
    validate_false_break_inputs(data, policy, decision)
    _require_false_break_cost_inputs(rule, data, decision, supplied)
    entry = observe_false_break_entry(rule, data, policy, decision, scope, execution, supplied.quote)
    if entry is None or not _structural_stop(rule, entry, supplied.exits):
        return None
    intent = ActionIntent.ENTRY_LONG if rule == "FX-B9" else ActionIntent.ENTRY_SHORT
    economics = evaluate_cost_aware_sim_risk(
        quote=supplied.quote, intent=intent, decision_utc=decision,
        max_quote_age=execution.max_quote_age, exits=supplied.exits, costs=supplied.costs,
        instrument="EUR/USD",
    )
    if economics.experimental_net_risk_reward < execution.min_net_r:
        return None
    return FalseBreakRisk(entry, economics)


@dataclass(frozen=True, slots=True)
class FalseBreakReceipt:
    rule: str
    version: str
    source_blob: str
    source_scope: str
    phase_anchors: tuple[int | None, ...]
    input_sha256: str
    decision_utc: datetime
    context: FalseBreakContext | None
    scope: FalseBreakScope | None
    watch: FalseBreakWatch | None
    early: FalseBreakEarly | None
    micro: FalseBreakMicro | None
    confirmation: FalseBreakConfirmation | None
    risk: FalseBreakRisk | None
    phase_flags: tuple[bool, bool, bool, bool]
    source_numeric_approved: bool = False
    numeric_mirror_authorized: bool = False
    release_ready: bool = False
    action: str = "NO_SIGNAL"


def _false_break_source(rule: str) -> tuple[str, tuple[int | None, ...]]:
    _false_break_rule(rule)
    row = next(r for r in read_remaining_entry_gap_report().rules if r.label == rule)
    anchors = tuple(p.original_source_paragraph_index for p in row.phases)
    expected = (None,None,None,None) if rule == "FX-B9" else (161,162,163,164)
    scope = "MFX_APPROVED_DESIGN_ONLY" if rule == "FX-B9" else "ORIGINAL_FOREX_FROZEN_03"
    if (row.pair_id != "E08" or row.source_scope != scope or row.source_numeric_approval
            or row.eligible_for_confirmed_signal or anchors != expected
            or tuple(p.phase for p in row.phases) != ("R0","R_C","R_E","R_F")):
        raise ValueError("P465_E08_EXACT_SOURCE_DISTINCTION")
    return scope, anchors


def _false_break_digest(rule: str, data: FalseBreakBars, policy: BreakRetestPolicy,
                         decision: datetime, scope: FalseBreakScopePolicy,
                         execution: FalseBreakExecutionPolicy, supplied: FalseBreakCostInputs) -> str:
    record = {"version": VERSION, "source": P029_BLOB, "rule": rule,
              "data": asdict(data), "policy": asdict(policy), "decision": decision.isoformat(),
              "scope": asdict(scope), "execution": asdict(execution), "supplied": asdict(supplied)}
    return sha256(json.dumps(record,sort_keys=True,separators=(",",":"),default=str).encode("utf-8")).hexdigest()


def compute_false_break_receipt(rule: str, data: FalseBreakBars, policy: BreakRetestPolicy,
                                decision: datetime, scope: FalseBreakScopePolicy,
                                execution: FalseBreakExecutionPolicy, supplied: FalseBreakCostInputs) -> FalseBreakReceipt:
    source, anchors = _false_break_source(rule)
    context = observe_false_break_context(rule, data, policy, decision)
    scope_witness = observe_false_break_scope(rule, data, policy, decision, scope)
    watch = observe_false_break_watch(rule, data, policy, decision, scope)
    early = observe_false_break_early(rule, data, policy, decision, scope)
    micro = observe_false_break_micro(rule, data, policy, decision, scope)
    confirmation = observe_false_break_confirmation(rule, data, policy, decision, scope)
    risk = evaluate_false_break_risk(rule, data, policy, decision, scope, execution, supplied)
    flags = (scope_witness is not None,watch is not None,early is not None,risk is not None)
    return FalseBreakReceipt(rule, VERSION, P029_BLOB, source, anchors,
                             _false_break_digest(rule,data,policy,decision,scope,execution,supplied),
                             decision,context,scope_witness,watch,early,micro,confirmation,risk,flags)


def verify_false_break_receipt(receipt: object, rule: str, data: FalseBreakBars, policy: BreakRetestPolicy,
                                decision: datetime, scope: FalseBreakScopePolicy, execution: FalseBreakExecutionPolicy,
                                supplied: FalseBreakCostInputs) -> FalseBreakReceipt:
    if type(receipt) is not FalseBreakReceipt:
        raise TypeError("P466_TYPED_E08_RECEIPT")
    rebuilt = compute_false_break_receipt(rule,data,policy,decision,scope,execution,supplied)
    if not _same_typed_receipt(receipt, rebuilt):
        raise ValueError("P466_E08_RECEIPT_MISMATCH")
    return rebuilt


def summarize_false_break_receipt(receipt: object, rule: str, data: FalseBreakBars, policy: BreakRetestPolicy,
                                  decision: datetime, scope: FalseBreakScopePolicy, execution: FalseBreakExecutionPolicy,
                                  supplied: FalseBreakCostInputs) -> dict[str, object]:
    checked = verify_false_break_receipt(receipt,rule,data,policy,decision,scope,execution,supplied)
    return {"rule": checked.rule, "source_scope": checked.source_scope,
            "observed_phase_count": sum(checked.phase_flags),
            "numeric_mirror_authorized": False, "source_numeric_approved": False,
            "release_ready": False, "research_only": True, "action": "NO_SIGNAL"}


@dataclass(frozen=True, slots=True)
class PairedFalseBreakResearch:
    long: FalseBreakReceipt
    short: FalseBreakReceipt
    dual_confirm_conflict: bool
    numeric_mirror_authorized: bool = False
    action: str = "NO_SIGNAL"
    release_ready: bool = False


def compute_paired_false_break_research(data: FalseBreakBars, policy: BreakRetestPolicy,
                                        decision: datetime, scope: FalseBreakScopePolicy,
                                        execution: FalseBreakExecutionPolicy, long: FalseBreakCostInputs,
                                        short: FalseBreakCostInputs) -> PairedFalseBreakResearch:
    validate_false_break_inputs(data, policy, decision)
    _require_false_break_cost_inputs("FX-B9",data,decision,long)
    _require_false_break_cost_inputs("S6",data,decision,short)
    if not _same_typed_receipt(long.quote,short.quote):
        raise ValueError("P467_SHARED_QUOTE")
    a = compute_false_break_receipt("FX-B9",data,policy,decision,scope,execution,long)
    b = compute_false_break_receipt("S6",data,policy,decision,scope,execution,short)
    return PairedFalseBreakResearch(a,b,a.risk is not None and b.risk is not None)


def verify_paired_false_break_research(receipt: object, data: FalseBreakBars, policy: BreakRetestPolicy,
                                       decision: datetime, scope: FalseBreakScopePolicy,
                                       execution: FalseBreakExecutionPolicy, long: FalseBreakCostInputs,
                                       short: FalseBreakCostInputs) -> PairedFalseBreakResearch:
    if type(receipt) is not PairedFalseBreakResearch:
        raise TypeError("P468_TYPED_E08_PAIR")
    rebuilt = compute_paired_false_break_research(data,policy,decision,scope,execution,long,short)
    if not _same_typed_receipt(receipt,rebuilt):
        raise ValueError("P468_E08_PAIR_MISMATCH")
    return rebuilt


@dataclass(frozen=True, slots=True)
class FalseBreakReplayWindow:
    data: FalseBreakBars
    decision: datetime
    long: FalseBreakCostInputs
    short: FalseBreakCostInputs


def _verify_false_break_prefix(before: tuple[MarketBar, ...], after: tuple[MarketBar, ...],
                                asof: datetime) -> bool:
    if len(after) < len(before) or not _same_typed_receipt(before,after[:len(before)]):
        raise ValueError("P469_HISTORY_REWRITE")
    if any(b.key.bar_end_utc <= asof or _known_false_break(b) <= asof for b in after[len(before):]):
        raise ValueError("P469_RETROACTIVE_ADMISSION")
    return len(after) > len(before)


def _verify_false_break_replay(old: FalseBreakReplayWindow, new: FalseBreakReplayWindow) -> None:
    if old.decision >= new.decision:
        raise ValueError("P469_DECISION_ORDER")
    a, b = old.data, new.data
    fixed = ((a.breakout.h1,b.breakout.h1),(a.breakout.h4,b.breakout.h4),(a.range_seed,b.range_seed))
    if any(not _same_typed_receipt(x,y) for x,y in fixed):
        raise ValueError("P469_FIXED_CONTEXT_REWRITE")
    prefixes = ((a.breakout.retest,b.breakout.retest),(a.confirm_h1,b.confirm_h1),(a.confirm_h4,b.confirm_h4))
    changes = tuple(_verify_false_break_prefix(x,y,old.decision) for x,y in prefixes)
    if not any(changes):
        raise ValueError("P469_REPLAY_MUST_EXPAND")


def replay_false_break_research(windows: tuple[FalseBreakReplayWindow, ...], policy: BreakRetestPolicy,
                                scope: FalseBreakScopePolicy,
                                execution: FalseBreakExecutionPolicy) -> tuple[PairedFalseBreakResearch, ...]:
    if type(windows) is not tuple or not 1 <= len(windows) <= 128:
        raise ValueError("P469_BOUNDED_REPLAY")
    result = []
    for i, w in enumerate(windows):
        if type(w) is not FalseBreakReplayWindow:
            raise TypeError("P469_TYPED_WINDOW")
        validate_false_break_inputs(w.data,policy,w.decision)
        if i:
            _verify_false_break_replay(windows[i-1],w)
        result.append(compute_paired_false_break_research(w.data,policy,w.decision,scope,execution,w.long,w.short))
    return tuple(result)
