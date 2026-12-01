"""E01 B1/S1 major reversal offline SIM research.

D1 is synthetic only; no source admission, numerical approval or actionable signal.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from hashlib import sha256
import json
from datetime import datetime, timedelta
from decimal import Decimal

from forex_trading.market_data import MarketBar, Timeframe
from forex_trading.quotes import PriceSide, Quote, QuoteQuality, ensure_utc
from forex_trading.model import ActionIntent
from mfx_research.bidask_cost_aware_sim_risk import (
    CostAwareSimRiskReceipt, SimExitLevels, SimPerUnitCosts, evaluate_cost_aware_sim_risk,
)
from mfx_research.causal_multitf_context import _validate_closed_synthetic
from mfx_research.confirmed_swings import SyntheticPivotParameters
from mfx_research.p044_sim_range_rejection import _id, _multiple

from mfx_research.shared_pivot_selection import strict_pivot_indices
from mfx_research.shared_pivot_trend import trend_from_pivot_prices

from mfx_research.shared_h1_features import mean_true_range

from mfx_research.p043_remaining_entry_source_gaps import P029_BLOB, read_remaining_entry_gap_report

from mfx_research.p035_owner_proposal_intake import _same_typed_receipt

VERSION = "MFX_P471_SIM_E01_MAJOR_REVERSAL_V1"


@dataclass(frozen=True, slots=True)
class MajorReversalPolicy:
    version: str
    pivot: SyntheticPivotParameters
    context_count: int
    h1_tr_period: int
    max_trigger_bars: int
    max_confirm_days: int

    def __post_init__(self) -> None:
        _id(self.version, "major_reversal")
        if type(self.pivot) is not SyntheticPivotParameters:
            raise TypeError("P471_EXACT_PIVOT_POLICY")
        minimum = self.pivot.left_bars+self.pivot.right_bars+4
        for field, lo, hi in (("context_count",minimum,64), ("h1_tr_period",2,24),
                              ("max_trigger_bars",2,96), ("max_confirm_days",3,16)):
            v = getattr(self, field)
            if type(v) is not int or not lo <= v <= hi:
                raise ValueError("P471_EXPLICIT_BOUNDS:"+field)


@dataclass(frozen=True, slots=True)
class MajorReversalBars:
    d1: tuple[MarketBar, ...]
    h4: tuple[MarketBar, ...]
    h1: tuple[MarketBar, ...]
    m15: tuple[MarketBar, ...]
    confirm_h4: tuple[MarketBar, ...]
    confirm_d1: tuple[MarketBar, ...]


def _major_exact_rows(rows: tuple[MarketBar, ...], minimum: int, maximum: int) -> None:
    if type(rows) is not tuple or not minimum <= len(rows) <= maximum:
        raise ValueError("P471_BOUNDED_EXACT_WINDOW")
    if any(type(b) is not MarketBar for b in rows):
        raise TypeError("P471_EXACT_MARKET_BAR")


def _major_cutoff(data: MajorReversalBars, policy: MajorReversalPolicy) -> datetime:
    for rows in (data.d1,data.h4):
        _major_exact_rows(rows,policy.context_count,policy.context_count)
    _major_exact_rows(data.h1,policy.h1_tr_period+1,policy.h1_tr_period+1)
    _major_exact_rows(data.m15,1,policy.max_trigger_bars)
    _major_exact_rows(data.confirm_h4,0,policy.max_confirm_days*6)
    _major_exact_rows(data.confirm_d1,0,policy.max_confirm_days)
    cutoff = data.m15[0].key.bar_start_utc
    if any((cutoff.hour,cutoff.minute,cutoff.second,cutoff.microsecond)):
        raise ValueError("P471_SIM_DAY_START")
    if any(rows[-1].key.bar_end_utc != cutoff for rows in (data.d1,data.h4,data.h1)):
        raise ValueError("P471_EXACT_PRIOR_D1_H4_H1_CUTOFF")
    return cutoff


def _major_continuing_stream(prior: tuple[MarketBar, ...], later: tuple[MarketBar, ...]) -> None:
    if not later:
        return
    a,b = prior[-1],later[0]
    if (a.key.bar_end_utc != b.key.bar_start_utc
            or a.observation.stream_id != b.observation.stream_id
            or a.key.aggregation_version != b.key.aggregation_version
            or a.first_known_utc > b.first_known_utc):
        raise ValueError("P471_CONTINUING_HTF_LINEAGE")


def validate_major_reversal_inputs(data: MajorReversalBars, policy: MajorReversalPolicy,
                                   decision: datetime) -> datetime:
    if type(data) is not MajorReversalBars or type(policy) is not MajorReversalPolicy:
        raise TypeError("P471_TYPED_MAJOR_INPUTS")
    ensure_utc(decision,"decision")
    cutoff = _major_cutoff(data,policy)
    first = data.m15[0]
    pair,provider,calendar = (first.key.instrument_version,first.observation.provider_id,
                              first.key.calendar_version)
    if calendar != "SIM:UTC-CLOSED":
        raise ValueError("P471_EXPLICIT_SIM_CALENDAR")
    for rows,tf,asof in ((data.d1,Timeframe.D1,cutoff),(data.h4,Timeframe.H4,cutoff),
                        (data.h1,Timeframe.H1,cutoff),(data.m15,Timeframe.M15,decision),
                        (data.confirm_h4,Timeframe.H4,decision),(data.confirm_d1,Timeframe.D1,decision)):
        if rows:
            _validate_closed_synthetic(rows,tf,asof,pair,provider,calendar)
    _major_continuing_stream(data.h4,data.confirm_h4)
    _major_continuing_stream(data.d1,data.confirm_d1)
    return cutoff


@dataclass(frozen=True, slots=True)
class MajorPivot:
    kind: str
    index: int
    price: Decimal
    end: datetime
    known_at: datetime


@dataclass(frozen=True, slots=True)
class MajorTrend:
    timeframe: Timeframe
    direction: str
    pivots: tuple[MajorPivot, ...]


def _major_known_at(bar: MarketBar) -> datetime:
    return max(bar.first_known_utc,bar.observation.retrieved_at_utc)


def _major_pivots(rows: tuple[MarketBar, ...], policy: SyntheticPivotParameters,
                  asof: datetime) -> tuple[MajorPivot, ...]:
    prices = tuple((b.high,b.low) for b in rows)
    found = []
    for i, kind in strict_pivot_indices(prices,policy.left_bars,policy.right_bars):
        window = rows[i-policy.left_bars:i+policy.right_bars+1]
        known = max(_major_known_at(b) for b in window)
        if known <= asof:
            candidate = rows[i]
            price = candidate.high if kind == "HIGH" else candidate.low
            found.append(MajorPivot(kind,i,price,candidate.key.bar_end_utc,known))
    return tuple(found)


def _major_trend(rows: tuple[MarketBar, ...], policy: SyntheticPivotParameters,
                  asof: datetime) -> MajorTrend:
    pivots = _major_pivots(rows,policy,asof)
    highs = tuple(p.price for p in pivots if p.kind == "HIGH")
    lows = tuple(p.price for p in pivots if p.kind == "LOW")
    return MajorTrend(rows[0].key.timeframe,trend_from_pivot_prices(highs,lows),pivots)


def observe_major_trends(data: MajorReversalBars, policy: MajorReversalPolicy,
                         decision: datetime) -> tuple[MajorTrend, MajorTrend]:
    cutoff = validate_major_reversal_inputs(data,policy,decision)
    return _major_trend(data.d1,policy.pivot,cutoff), _major_trend(data.h4,policy.pivot,cutoff)


@dataclass(frozen=True, slots=True)
class MajorLevelPolicy:
    version: str
    prior_day_tr_multiple: Decimal

    def __post_init__(self) -> None:
        _id(self.version,"major_level")
        _multiple(self.prior_day_tr_multiple,"prior_day_tr_multiple")


@dataclass(frozen=True, slots=True)
class MajorStructure:
    d1: MajorTrend
    h4: MajorTrend
    level: Decimal
    prior_day_extreme: Decimal
    h1_mean_tr: Decimal
    d1_bos: Decimal
    h4_bos: Decimal
    cutoff: datetime


def _major_rule(rule: str) -> str:
    if type(rule) is not str or rule not in ("B1","S1"):
        raise ValueError("P473_ONLY_E01_B1_S1")
    return "DOWN" if rule == "B1" else "UP"


def _last_major_price(trend: MajorTrend, kind: str) -> Decimal:
    return next(p.price for p in reversed(trend.pivots) if p.kind == kind)


def _major_levels(rule: str, daily: MajorTrend, four: MajorTrend) -> tuple[Decimal, Decimal, Decimal]:
    same, opposite = ("LOW","HIGH") if rule == "B1" else ("HIGH","LOW")
    a,b = _last_major_price(daily,same),_last_major_price(four,same)
    level = min(a,b) if rule == "B1" else max(a,b)
    return level,_last_major_price(daily,opposite),_last_major_price(four,opposite)


def observe_major_structure(rule: str, data: MajorReversalBars, policy: MajorReversalPolicy,
                            decision: datetime, levels: MajorLevelPolicy) -> MajorStructure | None:
    required = _major_rule(rule)
    if type(levels) is not MajorLevelPolicy:
        raise TypeError("P473_TYPED_LEVEL_POLICY")
    cutoff = validate_major_reversal_inputs(data,policy,decision)
    daily,four = observe_major_trends(data,policy,decision)
    if daily.direction != required or four.direction != required:
        return None
    tr = mean_true_range(data.h1,policy.h1_tr_period)
    if tr <= 0:
        raise ValueError("P473_POSITIVE_PRIOR_H1_TR")
    level,d1_bos,h4_bos = _major_levels(rule,daily,four)
    prior = data.d1[-1].low if rule == "B1" else data.d1[-1].high
    if abs(prior-level) > tr*levels.prior_day_tr_multiple:
        return None
    return MajorStructure(daily,four,level,prior,tr,d1_bos,h4_bos,cutoff)


@dataclass(frozen=True, slots=True)
class MajorWatchPolicy:
    version: str
    near_tr_multiple: Decimal
    max_sweep_tr_multiple: Decimal
    min_top_wick_fraction: Decimal

    def __post_init__(self) -> None:
        _id(self.version,"major_watch")
        _multiple(self.near_tr_multiple,"near_tr_multiple")
        _multiple(self.max_sweep_tr_multiple,"max_sweep_tr_multiple")
        if (type(self.min_top_wick_fraction) is not Decimal
                or not self.min_top_wick_fraction.is_finite()
                or not 0 < self.min_top_wick_fraction <= 1):
            raise ValueError("P474_EXPLICIT_TOP_REJECTION_FRACTION")


@dataclass(frozen=True, slots=True)
class MajorWatch:
    structure: MajorStructure
    index: int
    kind: str
    extreme: Decimal
    micro_level: Decimal
    invalidation: Decimal
    known_at: datetime


def _major_intact(rule: str, b: MarketBar, limit: Decimal) -> bool:
    return b.low >= limit if rule == "B1" else b.high <= limit


def _major_watch_kind(rule: str, b: MarketBar, level: Decimal, tolerance: Decimal,
                      watch: MajorWatchPolicy) -> str | None:
    if abs(b.close-level) > tolerance:
        return None
    if rule == "B1":
        if b.low <= level+tolerance:
            return "BOTTOM_SWEEP" if b.low < level else "BOTTOM_REACTION"
        return None
    width = b.high-b.low
    if b.high > level and width > 0 and b.high-b.close >= width*watch.min_top_wick_fraction:
        return "TOP_FAILED_EXTENSION"
    return None


def observe_major_watch(rule: str, data: MajorReversalBars, policy: MajorReversalPolicy,
                        decision: datetime, levels: MajorLevelPolicy, watch: MajorWatchPolicy) -> MajorWatch | None:
    if type(watch) is not MajorWatchPolicy:
        raise TypeError("P474_TYPED_WATCH_POLICY")
    c = observe_major_structure(rule,data,policy,decision,levels)
    if c is None:
        return None
    tolerance = c.h1_mean_tr*watch.near_tr_multiple
    sweep = c.h1_mean_tr*watch.max_sweep_tr_multiple
    limit = c.level-sweep if rule == "B1" else c.level+sweep
    for i,b in enumerate(data.m15):
        if not _major_intact(rule,b,limit):
            return None
        kind = _major_watch_kind(rule,b,c.level,tolerance,watch)
        if kind is not None:
            extreme,micro = (b.low,b.high) if rule == "B1" else (b.high,b.low)
            return MajorWatch(c,i,kind,extreme,micro,limit,_major_known_at(b))
    return None


@dataclass(frozen=True, slots=True)
class MajorEarly:
    watch: MajorWatch
    index: int
    kind: str
    close: Decimal
    known_at: datetime


def _major_early_kind(rule: str, observed: MajorWatch, prior: MarketBar, b: MarketBar) -> str | None:
    level,micro = observed.structure.level,observed.micro_level
    if rule == "B1":
        if prior.close <= level < b.close:
            return "CLOSED_RECLAIM_UP"
        if prior.close <= micro < b.close:
            return "CHOCH_UP"
    elif prior.close >= micro > b.close:
        return "CHOCH_DOWN"
    return None


def observe_major_early(rule: str, data: MajorReversalBars, policy: MajorReversalPolicy,
                         decision: datetime, levels: MajorLevelPolicy, watch: MajorWatchPolicy) -> MajorEarly | None:
    w = observe_major_watch(rule,data,policy,decision,levels,watch)
    if w is None:
        return None
    for i in range(w.index+1,len(data.m15)):
        prior,b = data.m15[i-1],data.m15[i]
        if not _major_intact(rule,b,w.invalidation):
            return None
        kind = _major_early_kind(rule,w,prior,b)
        if kind is not None:
            if max(w.known_at,_major_known_at(prior)) > b.key.bar_start_utc:
                return None
            return MajorEarly(w,i,kind,b.close,_major_known_at(b))
    return None


@dataclass(frozen=True, slots=True)
class MajorBos:
    timeframe: Timeframe
    index: int
    level: Decimal
    end: datetime
    known_at: datetime
    event_id: str


def _major_bos_cross(rule: str, prior: MarketBar, current: MarketBar, level: Decimal) -> bool:
    if rule == "B1":
        return prior.close <= level < current.close
    return prior.close >= level > current.close


def _major_bos_id(rule: str, before: tuple[MarketBar, ...], rows: tuple[MarketBar, ...],
                   level: Decimal, early: MajorEarly) -> str:
    payload = {"version":VERSION,"rule":rule,"prior":[asdict(b) for b in before],
               "prefix":[asdict(b) for b in rows],"level":str(level),"early":asdict(early)}
    return "SIM:E01:"+sha256(json.dumps(payload,sort_keys=True,separators=(",",":"),
                                          default=str).encode("utf-8")).hexdigest()


def _first_major_bos(rule: str, before: tuple[MarketBar, ...], rows: tuple[MarketBar, ...],
                      level: Decimal, early: MajorEarly) -> MajorBos | None:
    result = None
    for i,b in enumerate(rows):
        if not _major_intact(rule,b,early.watch.invalidation):
            return None
        prior = rows[i-1] if i else before[-1]
        if max(early.known_at,_major_known_at(prior)) > b.key.bar_start_utc:
            continue
        if result is None and _major_bos_cross(rule,prior,b,level):
            result = MajorBos(b.key.timeframe,i,level,b.key.bar_end_utc,_major_known_at(b),
                              _major_bos_id(rule,before,rows[:i+1],level,early))
    return result


@dataclass(frozen=True, slots=True)
class MajorBosPair:
    early: MajorEarly
    daily: MajorBos
    four_hour: MajorBos


def observe_major_bos(rule: str, data: MajorReversalBars, policy: MajorReversalPolicy,
                      decision: datetime, levels: MajorLevelPolicy, watch: MajorWatchPolicy) -> MajorBosPair | None:
    early = observe_major_early(rule,data,policy,decision,levels,watch)
    if early is None:
        return None
    if not all(_major_intact(rule,b,early.watch.invalidation) for b in data.m15[early.index+1:]):
        return None
    c = early.watch.structure
    d = _first_major_bos(rule,data.d1,data.confirm_d1,c.d1_bos,early)
    h = _first_major_bos(rule,data.h4,data.confirm_h4,c.h4_bos,early)
    if d is None or h is None:
        return None
    return MajorBosPair(early,d,h)


@dataclass(frozen=True, slots=True)
class MajorConfirmedPivot:
    bos: MajorBos
    pivot: MajorPivot


def _major_post_bos_pivot(rule: str, rows: tuple[MarketBar, ...], bos: MajorBos,
                           early: MajorEarly, policy: SyntheticPivotParameters,
                           decision: datetime) -> MajorConfirmedPivot | None:
    wanted = "LOW" if rule == "B1" else "HIGH"
    for p in _major_pivots(rows,policy,decision):
        if p.kind != wanted or p.index <= bos.index:
            continue
        if rows[p.index].key.bar_start_utc < bos.known_at:
            continue
        improved = p.price > early.watch.extreme if rule == "B1" else p.price < early.watch.extreme
        if not improved:
            return None
        if not all(_major_intact(rule,b,p.price) for b in rows[p.index+1:]):
            return None
        return MajorConfirmedPivot(bos,p)
    return None


@dataclass(frozen=True, slots=True)
class MajorConfirmation:
    pair: MajorBosPair
    daily: MajorConfirmedPivot
    four_hour: MajorConfirmedPivot
    known_at: datetime


def observe_major_confirmation(rule: str, data: MajorReversalBars, policy: MajorReversalPolicy,
                                decision: datetime, levels: MajorLevelPolicy,
                                watch: MajorWatchPolicy) -> MajorConfirmation | None:
    pair = observe_major_bos(rule,data,policy,decision,levels,watch)
    if pair is None:
        return None
    d = _major_post_bos_pivot(rule,data.confirm_d1,pair.daily,pair.early,policy.pivot,decision)
    h = _major_post_bos_pivot(rule,data.confirm_h4,pair.four_hour,pair.early,policy.pivot,decision)
    if d is None or h is None:
        return None
    return MajorConfirmation(pair,d,h,max(d.pivot.known_at,h.pivot.known_at))


@dataclass(frozen=True, slots=True)
class MajorExecutionPolicy:
    version: str
    max_quote_age: timedelta
    max_chase_tr_multiple: Decimal
    max_spread_tr_multiple: Decimal
    min_net_r: Decimal

    def __post_init__(self) -> None:
        _id(self.version,"major_execution")
        if type(self.max_quote_age) is not timedelta or self.max_quote_age <= timedelta(0):
            raise ValueError("P478_EXPLICIT_QUOTE_AGE")
        for field in ("max_chase_tr_multiple","max_spread_tr_multiple","min_net_r"):
            _multiple(getattr(self,field),field)


@dataclass(frozen=True, slots=True)
class MajorEntry:
    confirmation: MajorConfirmation
    entry: Decimal
    chase: Decimal
    spread: Decimal
    structural_stop: Decimal


def _require_major_sim_quote(data: MajorReversalBars, quote: Quote) -> None:
    if type(quote) is not Quote:
        raise TypeError("P478_TYPED_SIM_QUOTE")
    _id(quote.provider,"major_quote_provider")
    _id(quote.source_revision,"major_quote_revision")
    first=data.m15[0]
    if quote.provider != first.observation.provider_id or first.key.instrument_version != "SIM:EURUSD":
        raise ValueError("P478_EXACT_SIM_EURUSD")


def _major_quote_causal(quote: Quote, conf: MajorConfirmation, decision: datetime,
                         execution: MajorExecutionPolicy) -> bool:
    return (quote.quality is QuoteQuality.VERIFIED
            and conf.known_at <= quote.event_time_utc <= quote.first_known_utc <= decision
            and decision-quote.event_time_utc <= execution.max_quote_age)


def _major_entry_geometry(rule: str, conf: MajorConfirmation, quote: Quote,
                            execution: MajorExecutionPolicy) -> MajorEntry | None:
    c=conf.pair.early.watch.structure
    entry=quote.ask if rule=="B1" else quote.bid
    level=max(c.d1_bos,c.h4_bos) if rule=="B1" else min(c.d1_bos,c.h4_bos)
    chase=entry-level if rule=="B1" else level-entry
    spread=quote.ask-quote.bid
    if not 0 <= chase <= c.h1_mean_tr*execution.max_chase_tr_multiple:
        return None
    if spread > c.h1_mean_tr*execution.max_spread_tr_multiple:
        return None
    pivots=(conf.daily.pivot.price,conf.four_hour.pivot.price)
    stop=min(pivots) if rule=="B1" else max(pivots)
    return MajorEntry(conf,entry,chase,spread,stop)


def observe_major_entry(rule: str, data: MajorReversalBars, policy: MajorReversalPolicy,
                        decision: datetime, levels: MajorLevelPolicy, watch: MajorWatchPolicy,
                        execution: MajorExecutionPolicy, quote: Quote) -> MajorEntry | None:
    if type(execution) is not MajorExecutionPolicy:
        raise TypeError("P478_TYPED_EXECUTION_POLICY")
    conf=observe_major_confirmation(rule,data,policy,decision,levels,watch)
    _require_major_sim_quote(data,quote)
    if conf is None or not _major_quote_causal(quote,conf,decision,execution):
        return None
    return _major_entry_geometry(rule,conf,quote,execution)


@dataclass(frozen=True, slots=True)
class MajorCostInputs:
    quote: Quote
    exits: SimExitLevels
    costs: SimPerUnitCosts


@dataclass(frozen=True, slots=True)
class MajorRisk:
    entry: MajorEntry
    economics: CostAwareSimRiskReceipt


def _require_major_cost_inputs(rule: str, data: MajorReversalBars, decision: datetime,
                              supplied: MajorCostInputs) -> None:
    _major_rule(rule)
    if (type(supplied) is not MajorCostInputs or type(supplied.exits) is not SimExitLevels
            or type(supplied.costs) is not SimPerUnitCosts):
        raise TypeError("P479_EXACT_SIM_COST_INPUTS")
    _require_major_sim_quote(data,supplied.quote)
    if supplied.quote.first_known_utc > decision:
        raise ValueError("P479_FUTURE_QUOTE")
    expected=PriceSide.BID if rule=="B1" else PriceSide.ASK
    if supplied.exits.exit_side is not expected:
        raise ValueError("P479_EXIT_SIDE")


def _major_stop_valid(rule: str, entry: MajorEntry, exits: SimExitLevels) -> bool:
    if rule=="B1":
        return exits.stop_price <= entry.structural_stop
    return exits.stop_price >= entry.structural_stop


def evaluate_major_risk(rule: str, data: MajorReversalBars, policy: MajorReversalPolicy,
                        decision: datetime, levels: MajorLevelPolicy, watch: MajorWatchPolicy,
                        execution: MajorExecutionPolicy, supplied: MajorCostInputs) -> MajorRisk | None:
    validate_major_reversal_inputs(data,policy,decision)
    _require_major_cost_inputs(rule,data,decision,supplied)
    entry=observe_major_entry(rule,data,policy,decision,levels,watch,execution,supplied.quote)
    if entry is None or not _major_stop_valid(rule,entry,supplied.exits):
        return None
    intent=ActionIntent.ENTRY_LONG if rule=="B1" else ActionIntent.ENTRY_SHORT
    economics=evaluate_cost_aware_sim_risk(
        quote=supplied.quote,intent=intent,decision_utc=decision,
        max_quote_age=execution.max_quote_age,exits=supplied.exits,costs=supplied.costs,
        instrument="EUR/USD",
    )
    if economics.experimental_net_risk_reward < execution.min_net_r:
        return None
    return MajorRisk(entry,economics)


@dataclass(frozen=True, slots=True)
class MajorReceipt:
    rule: str
    version: str
    source_blob: str
    phase_anchors: tuple[int | None, ...]
    input_sha256: str
    decision: datetime
    structure: MajorStructure | None
    watch: MajorWatch | None
    early: MajorEarly | None
    bos: MajorBosPair | None
    confirmation: MajorConfirmation | None
    risk: MajorRisk | None
    phase_flags: tuple[bool, bool, bool, bool]
    source_numeric_approved: bool = False
    numeric_mirror_authorized: bool = False
    release_ready: bool = False
    action: str = "NO_SIGNAL"


def _major_source_anchors(rule: str) -> tuple[int | None, ...]:
    _major_rule(rule)
    row=next(r for r in read_remaining_entry_gap_report().rules if r.label==rule)
    anchors=tuple(p.original_source_paragraph_index for p in row.phases)
    expected=(18,19,20,21) if rule=="B1" else (106,107,108,109)
    if (row.pair_id!="E01" or row.source_scope!="ORIGINAL_FOREX_FROZEN_03"
            or row.source_numeric_approval or row.eligible_for_confirmed_signal
            or anchors!=expected or tuple(p.phase for p in row.phases)!=("R0","R_C","R_E","R_F")):
        raise ValueError("P480_EXACT_E01_SOURCE")
    return anchors


def _major_receipt_digest(rule: str, data: MajorReversalBars, policy: MajorReversalPolicy,
                             decision: datetime, levels: MajorLevelPolicy, watch: MajorWatchPolicy,
                             execution: MajorExecutionPolicy, supplied: MajorCostInputs) -> str:
    record={"version":VERSION,"source":P029_BLOB,"rule":rule,"data":asdict(data),
            "policy":asdict(policy),"decision":decision.isoformat(),"levels":asdict(levels),
            "watch":asdict(watch),"execution":asdict(execution),"supplied":asdict(supplied)}
    return sha256(json.dumps(record,sort_keys=True,separators=(",",":"),default=str).encode("utf-8")).hexdigest()


def compute_major_receipt(rule: str, data: MajorReversalBars, policy: MajorReversalPolicy,
                             decision: datetime, levels: MajorLevelPolicy, watch: MajorWatchPolicy,
                             execution: MajorExecutionPolicy, supplied: MajorCostInputs) -> MajorReceipt:
    anchors=_major_source_anchors(rule)
    structure=observe_major_structure(rule,data,policy,decision,levels)
    w=observe_major_watch(rule,data,policy,decision,levels,watch)
    e=observe_major_early(rule,data,policy,decision,levels,watch)
    b=observe_major_bos(rule,data,policy,decision,levels,watch)
    c=observe_major_confirmation(rule,data,policy,decision,levels,watch)
    risk=evaluate_major_risk(rule,data,policy,decision,levels,watch,execution,supplied)
    flags=(structure is not None,w is not None,e is not None,risk is not None)
    return MajorReceipt(rule,VERSION,P029_BLOB,anchors,
                        _major_receipt_digest(rule,data,policy,decision,levels,watch,execution,supplied),
                        decision,structure,w,e,b,c,risk,flags)


def verify_major_receipt(receipt: object, rule: str, data: MajorReversalBars, policy: MajorReversalPolicy,
                             decision: datetime, levels: MajorLevelPolicy, watch: MajorWatchPolicy,
                             execution: MajorExecutionPolicy, supplied: MajorCostInputs) -> MajorReceipt:
    if type(receipt) is not MajorReceipt:
        raise TypeError("P481_TYPED_E01_RECEIPT")
    rebuilt=compute_major_receipt(rule,data,policy,decision,levels,watch,execution,supplied)
    if not _same_typed_receipt(receipt,rebuilt):
        raise ValueError("P481_E01_RECEIPT_MISMATCH")
    return rebuilt


def summarize_major_receipt(receipt: object, rule: str, data: MajorReversalBars, policy: MajorReversalPolicy,
                               decision: datetime, levels: MajorLevelPolicy, watch: MajorWatchPolicy,
                               execution: MajorExecutionPolicy, supplied: MajorCostInputs) -> dict[str, object]:
    checked=verify_major_receipt(receipt,rule,data,policy,decision,levels,watch,execution,supplied)
    return {"rule":checked.rule,"observed_phase_count":sum(checked.phase_flags),
            "source_numeric_approved":False,"numeric_mirror_authorized":False,
            "release_ready":False,"research_only":True,"action":"NO_SIGNAL"}


@dataclass(frozen=True, slots=True)
class PairedMajorResearch:
    long: MajorReceipt
    short: MajorReceipt
    dual_confirm_conflict: bool
    numeric_mirror_authorized: bool = False
    release_ready: bool = False
    action: str = "NO_SIGNAL"


def compute_paired_major_research(data: MajorReversalBars, policy: MajorReversalPolicy,
                                  decision: datetime, levels: MajorLevelPolicy, watch: MajorWatchPolicy,
                                  execution: MajorExecutionPolicy, long: MajorCostInputs,
                                  short: MajorCostInputs) -> PairedMajorResearch:
    validate_major_reversal_inputs(data,policy,decision)
    _require_major_cost_inputs("B1",data,decision,long)
    _require_major_cost_inputs("S1",data,decision,short)
    if not _same_typed_receipt(long.quote,short.quote):
        raise ValueError("P482_SHARED_QUOTE")
    a=compute_major_receipt("B1",data,policy,decision,levels,watch,execution,long)
    b=compute_major_receipt("S1",data,policy,decision,levels,watch,execution,short)
    return PairedMajorResearch(a,b,a.risk is not None and b.risk is not None)


def verify_paired_major_research(receipt: object, data: MajorReversalBars, policy: MajorReversalPolicy,
                                  decision: datetime, levels: MajorLevelPolicy, watch: MajorWatchPolicy,
                                  execution: MajorExecutionPolicy, long: MajorCostInputs,
                                  short: MajorCostInputs) -> PairedMajorResearch:
    if type(receipt) is not PairedMajorResearch:
        raise TypeError("P483_TYPED_E01_PAIR")
    checked=compute_paired_major_research(data,policy,decision,levels,watch,execution,long,short)
    if not _same_typed_receipt(receipt,checked):
        raise ValueError("P483_E01_PAIR_MISMATCH")
    return checked


@dataclass(frozen=True, slots=True)
class MajorReplayWindow:
    data: MajorReversalBars
    decision: datetime
    long: MajorCostInputs
    short: MajorCostInputs


def _major_replay_prefix(old: tuple[MarketBar, ...], new: tuple[MarketBar, ...],
                          asof: datetime) -> bool:
    if len(new)<len(old) or not _same_typed_receipt(old,new[:len(old)]):
        raise ValueError("P484_HISTORY_REWRITE")
    if any(b.key.bar_end_utc<=asof or _major_known_at(b)<=asof for b in new[len(old):]):
        raise ValueError("P484_RETROACTIVE_ADMISSION")
    return len(new)>len(old)


def _major_replay_transition(old: MajorReplayWindow, new: MajorReplayWindow) -> None:
    if new.decision<=old.decision:
        raise ValueError("P484_DECISION_ORDER")
    a,b=old.data,new.data
    if not _same_typed_receipt((a.d1,a.h4,a.h1),(b.d1,b.h4,b.h1)):
        raise ValueError("P484_PRIOR_CONTEXT_REWRITE")
    streams=((a.m15,b.m15),(a.confirm_h4,b.confirm_h4),(a.confirm_d1,b.confirm_d1))
    expanded=tuple(_major_replay_prefix(x,y,old.decision) for x,y in streams)
    if not any(expanded):
        raise ValueError("P484_REPLAY_MUST_EXPAND")


def replay_major_research(windows: tuple[MajorReplayWindow, ...], policy: MajorReversalPolicy,
                           levels: MajorLevelPolicy, watch: MajorWatchPolicy,
                           execution: MajorExecutionPolicy) -> tuple[PairedMajorResearch, ...]:
    if type(windows) is not tuple or not 1<=len(windows)<=128:
        raise ValueError("P484_BOUNDED_REPLAY")
    result=[]
    for i,w in enumerate(windows):
        if type(w) is not MajorReplayWindow:
            raise TypeError("P484_TYPED_WINDOW")
        validate_major_reversal_inputs(w.data,policy,w.decision)
        if i:
            _major_replay_transition(windows[i-1],w)
        result.append(compute_paired_major_research(w.data,policy,w.decision,levels,watch,execution,w.long,w.short))
    return tuple(result)
