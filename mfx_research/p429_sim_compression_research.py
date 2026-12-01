"""E06 B6/FX-S9 compression research, explicit unapproved SIM hypotheses.

Original early-phase asymmetry is retained; no numeric approval or signal authority.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from hashlib import sha256
import json

from forex_trading.market_data import MarketBar, Timeframe
from forex_trading.model import ActionIntent
from mfx_research.bidask_cost_aware_sim_risk import (
    CostAwareSimRiskReceipt, SimExitLevels, SimPerUnitCosts, evaluate_cost_aware_sim_risk,
)
from forex_trading.quotes import PriceSide, Quote, QuoteQuality, ensure_utc
from mfx_research.causal_multitf_context import _validate_closed_synthetic
from mfx_research.confirmed_swings import SyntheticPivotParameters
from mfx_research.shared_pivot_selection import strict_pivot_indices
from mfx_research.shared_pivot_trend import trend_from_pivot_prices
from mfx_research.p044_sim_range_rejection import _id
from mfx_research.p043_remaining_entry_source_gaps import P029_BLOB, read_remaining_entry_gap_report
from mfx_research.p035_owner_proposal_intake import _same_typed_receipt

VERSION = "MFX_P429_SIM_E06_COMPRESSION_V1"


def _fraction(value: Decimal, field: str) -> None:
    if type(value) is not Decimal or not value.is_finite() or not 0 < value < 1:
        raise ValueError("P429_EXPLICIT_SIM_FRACTION:" + field)


@dataclass(frozen=True, slots=True)
class CompressionPolicy:
    version: str
    pivot: SyntheticPivotParameters
    trend_count: int
    compression_count: int
    max_trigger_bars: int
    max_width_fraction: Decimal
    near_fraction: Decimal

    def __post_init__(self) -> None:
        _id(self.version, "compression")
        if type(self.pivot) is not SyntheticPivotParameters:
            raise TypeError("P429_EXACT_PIVOT_POLICY")
        minimum = self.pivot.left_bars + self.pivot.right_bars + 4
        for count in (self.trend_count, self.compression_count):
            if type(count) is not int or not minimum <= count <= 64:
                raise ValueError("P429_EXPLICIT_CONTEXT_COUNTS")
        if type(self.max_trigger_bars) is not int or not 2 <= self.max_trigger_bars <= 128:
            raise ValueError("P429_EXPLICIT_TRIGGER_COUNT")
        _fraction(self.max_width_fraction, "width")
        _fraction(self.near_fraction, "near")


@dataclass(frozen=True, slots=True)
class CompressionBars:
    h4: tuple[MarketBar, ...]
    h1: tuple[MarketBar, ...]
    m15: tuple[MarketBar, ...]
    confirm_h1: tuple[MarketBar, ...]
    confirm_h4: tuple[MarketBar, ...]


def _known_at(bar: MarketBar) -> datetime:
    return max(bar.first_known_utc, bar.observation.retrieved_at_utc)


def _bounded_rows(rows: tuple[MarketBar, ...], minimum: int, maximum: int) -> None:
    if (type(rows) is not tuple or not minimum <= len(rows) <= maximum
            or any(type(b) is not MarketBar for b in rows)):
        raise ValueError("P429_EXACT_BOUNDED_SERIES")


def _compression_cutoff(data: CompressionBars, policy: CompressionPolicy) -> datetime:
    length = policy.trend_count + policy.compression_count
    for rows in (data.h4, data.h1):
        _bounded_rows(rows, length, length)
    _bounded_rows(data.m15, 1, policy.max_trigger_bars)
    for rows in (data.confirm_h1, data.confirm_h4):
        _bounded_rows(rows, 0, policy.max_trigger_bars)
    cutoff = data.m15[0].key.bar_start_utc
    if any(rows[-1].key.bar_end_utc != cutoff for rows in (data.h4, data.h1)):
        raise ValueError("P429_COMMON_PREKNOWN_CONTEXT_CUTOFF")
    return cutoff


def validate_compression_windows(data: CompressionBars, policy: CompressionPolicy,
                                 decision_utc: datetime) -> datetime:
    if type(data) is not CompressionBars or type(policy) is not CompressionPolicy:
        raise TypeError("P429_TYPED_COMPRESSION_INPUTS")
    ensure_utc(decision_utc, "decision_utc")
    cutoff = _compression_cutoff(data, policy)
    first = data.m15[0]
    pair, provider, calendar = (first.key.instrument_version, first.observation.provider_id,
                                first.key.calendar_version)
    if calendar != "SIM:UTC-CLOSED":
        raise ValueError("P429_SIM_UTC_GRID_REQUIRED")
    for rows, tf, asof in ((data.h4, Timeframe.H4, cutoff), (data.h1, Timeframe.H1, cutoff),
                           (data.m15, Timeframe.M15, decision_utc),
                           (data.confirm_h1, Timeframe.H1, decision_utc),
                           (data.confirm_h4, Timeframe.H4, decision_utc)):
        if rows:
            _validate_closed_synthetic(rows, tf, asof, pair, provider, calendar)
    for rows in (data.confirm_h1, data.confirm_h4):
        if rows and rows[0].key.bar_start_utc != cutoff:
            raise ValueError("P429_CONFIRM_CONTIGUOUS_FROM_CUTOFF")
    return cutoff

def _require_continuing_lineage(prior: tuple[MarketBar, ...],
                                later: tuple[MarketBar, ...]) -> None:
    if not later:
        return
    a, b = prior[-1], later[0]
    if (a.observation.stream_id != b.observation.stream_id
            or a.key.aggregation_version != b.key.aggregation_version
            or a.first_known_utc > b.first_known_utc):
        raise ValueError("P430_CONFIRMATION_LINEAGE_MISMATCH")


def validate_compression_lineage(data: CompressionBars, policy: CompressionPolicy,
                                 decision_utc: datetime) -> datetime:
    cutoff = validate_compression_windows(data, policy, decision_utc)
    _require_continuing_lineage(data.h1, data.confirm_h1)
    _require_continuing_lineage(data.h4, data.confirm_h4)
    return cutoff

@dataclass(frozen=True, slots=True)
class CompressionPivot:
    kind: str
    price: Decimal
    end_utc: datetime
    known_at: datetime


def _known_pivots(rows: tuple[MarketBar, ...], policy: SyntheticPivotParameters,
                   cutoff: datetime) -> tuple[CompressionPivot, ...]:
    prices = tuple((b.high, b.low) for b in rows)
    output = []
    for i, kind in strict_pivot_indices(prices, policy.left_bars, policy.right_bars):
        local = rows[i-policy.left_bars:i+policy.right_bars+1]
        known = max(_known_at(b) for b in local)
        if known <= cutoff:
            bar = rows[i]
            price = bar.high if kind == "HIGH" else bar.low
            output.append(CompressionPivot(kind, price, bar.key.bar_end_utc, known))
    return tuple(output)


@dataclass(frozen=True, slots=True)
class CompressionTrend:
    timeframe: Timeframe
    direction: str
    pivots: tuple[CompressionPivot, ...]


def _trend_before_compression(rows: tuple[MarketBar, ...],
                               policy: CompressionPolicy) -> CompressionTrend:
    boundary = rows[policy.trend_count].key.bar_start_utc
    pivots = _known_pivots(rows[:policy.trend_count], policy.pivot, boundary)
    highs = tuple(p.price for p in pivots if p.kind == "HIGH")
    lows = tuple(p.price for p in pivots if p.kind == "LOW")
    return CompressionTrend(rows[0].key.timeframe, trend_from_pivot_prices(highs, lows), pivots)


def observe_compression_trends(data: CompressionBars, policy: CompressionPolicy,
                                decision_utc: datetime) -> tuple[CompressionTrend, CompressionTrend]:
    validate_compression_lineage(data, policy, decision_utc)
    return (_trend_before_compression(data.h4, policy), _trend_before_compression(data.h1, policy))

@dataclass(frozen=True, slots=True)
class CompressionBand:
    timeframe: Timeframe
    upper: CompressionPivot
    lower: CompressionPivot
    previous_width: Decimal
    width: Decimal


def _confirmed_compression_band(rows: tuple[MarketBar, ...], policy: CompressionPolicy,
                                cutoff: datetime) -> CompressionBand | None:
    pivots = _known_pivots(rows[policy.trend_count:], policy.pivot, cutoff)
    highs = tuple(p for p in pivots if p.kind == "HIGH")
    lows = tuple(p for p in pivots if p.kind == "LOW")
    if len(highs) < 2 or len(lows) < 2:
        return None
    upper, lower = highs[-1], lows[-1]
    old_width = highs[-2].price-lows[-2].price
    width = upper.price-lower.price
    if not (upper.price < highs[-2].price and lower.price > lows[-2].price):
        return None
    if not 0 < width <= old_width*policy.max_width_fraction:
        return None
    return CompressionBand(rows[0].key.timeframe, upper, lower, old_width, width)


@dataclass(frozen=True, slots=True)
class CompressionContext:
    h4_trend: CompressionTrend
    h1_trend: CompressionTrend
    h4_band: CompressionBand
    h1_band: CompressionBand
    known_at: datetime


def _compression_direction(rule: str) -> str:
    if type(rule) is not str or rule not in ("B6", "FX-S9"):
        raise ValueError("P432_ONLY_E06_B6_FXS9")
    return "UP" if rule == "B6" else "DOWN"


def observe_compression_context(rule: str, data: CompressionBars, policy: CompressionPolicy,
                                 decision_utc: datetime) -> CompressionContext | None:
    direction = _compression_direction(rule)
    cutoff = validate_compression_lineage(data, policy, decision_utc)
    h4_trend, h1_trend = observe_compression_trends(data, policy, decision_utc)
    if h4_trend.direction != direction or h1_trend.direction != direction:
        return None
    h4 = _confirmed_compression_band(data.h4, policy, cutoff)
    h1 = _confirmed_compression_band(data.h1, policy, cutoff)
    if h4 is None or h1 is None:
        return None
    return CompressionContext(h4_trend, h1_trend, h4, h1, cutoff)

@dataclass(frozen=True, slots=True)
class CompressionWatch:
    index: int
    boundary: Decimal
    opposite: Decimal
    tolerance: Decimal
    known_at: datetime


def _compression_levels(rule: str, ctx: CompressionContext,
                         policy: CompressionPolicy) -> tuple[Decimal, Decimal, Decimal]:
    upper = max(ctx.h4_band.upper.price, ctx.h1_band.upper.price)
    lower = min(ctx.h4_band.lower.price, ctx.h1_band.lower.price)
    tolerance = min(ctx.h4_band.width, ctx.h1_band.width)*policy.near_fraction
    return (upper, lower, tolerance) if rule == "B6" else (lower, upper, tolerance)


def _opposite_intact(rule: str, bar: MarketBar, opposite: Decimal) -> bool:
    return bar.low >= opposite if rule == "B6" else bar.high <= opposite


def _watch_near_boundary(rule: str, bar: MarketBar, level: Decimal, tolerance: Decimal) -> bool:
    if rule == "B6":
        return bar.close <= level and bar.high >= level-tolerance
    return bar.close >= level and bar.low <= level+tolerance


def observe_compression_watch(rule: str, data: CompressionBars, policy: CompressionPolicy,
                               decision_utc: datetime) -> CompressionWatch | None:
    ctx = observe_compression_context(rule, data, policy, decision_utc)
    if ctx is None:
        return None
    level, opposite, tolerance = _compression_levels(rule, ctx, policy)
    for index, bar in enumerate(data.m15):
        if not _opposite_intact(rule, bar, opposite):
            return None
        if (rule == "B6" and bar.close > level) or (rule == "FX-S9" and bar.close < level):
            return None
        if _watch_near_boundary(rule, bar, level, tolerance):
            return CompressionWatch(index, level, opposite, tolerance, _known_at(bar))
    return None

@dataclass(frozen=True, slots=True)
class CompressionEarly:
    watch: CompressionWatch
    index: int
    kind: str
    known_at: datetime
    event_id: str


def _early_kind(rule: str, prior: MarketBar, bar: MarketBar,
                watch: CompressionWatch) -> str | None:
    if rule == "B6" and watch.boundary-watch.tolerance <= bar.close <= watch.boundary:
        return "NEAR_UPPER"
    if _known_at(prior) > bar.key.bar_start_utc:
        return None
    if rule == "B6" and prior.close <= watch.boundary < bar.close:
        return "MICRO_BREAK_UP"
    if rule == "FX-S9" and prior.close >= watch.boundary > bar.close:
        return "CLOSED_BREAK_DOWN"
    return None


def _early_identity(rule: str, bar: MarketBar, watch: CompressionWatch, kind: str) -> str:
    payload = {"version": VERSION, "rule": rule, "bar": asdict(bar),
               "watch": asdict(watch), "kind": kind}
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)
    return "SIM:E06:" + sha256(raw.encode("utf-8")).hexdigest()


def observe_compression_early(rule: str, data: CompressionBars, policy: CompressionPolicy,
                               decision_utc: datetime) -> CompressionEarly | None:
    watch = observe_compression_watch(rule, data, policy, decision_utc)
    if watch is None:
        return None
    for index in range(watch.index, len(data.m15)):
        prior = data.h1[-1] if index == 0 else data.m15[index-1]
        bar = data.m15[index]
        if not _opposite_intact(rule, bar, watch.opposite):
            return None
        if index > watch.index and watch.known_at > bar.key.bar_start_utc:
            return None
        kind = _early_kind(rule, prior, bar, watch)
        if kind is not None:
            return CompressionEarly(watch, index, kind, _known_at(bar),
                                    _early_identity(rule, bar, watch, kind))
    return None

@dataclass(frozen=True, slots=True)
class HigherCompressionBreak:
    timeframe: Timeframe
    index: int
    level: Decimal
    close: Decimal
    known_at: datetime


def _higher_compression_break(rule: str, prior: MarketBar, later: tuple[MarketBar, ...],
                              band: CompressionBand, early: CompressionEarly) -> HigherCompressionBreak | None:
    level = band.upper.price if rule == "B6" else band.lower.price
    for index, bar in enumerate(later):
        if max(early.known_at, _known_at(prior)) <= bar.key.bar_start_utc:
            crossed = prior.close <= level < bar.close if rule == "B6" else prior.close >= level > bar.close
            if crossed:
                return HigherCompressionBreak(band.timeframe, index, level, bar.close, _known_at(bar))
        prior = bar
    return None


@dataclass(frozen=True, slots=True)
class CompressionGeometryConfirm:
    hourly: HigherCompressionBreak
    four_hour: HigherCompressionBreak
    known_at: datetime


def observe_compression_confirm(rule: str, data: CompressionBars, policy: CompressionPolicy,
                                 decision_utc: datetime) -> CompressionGeometryConfirm | None:
    ctx = observe_compression_context(rule, data, policy, decision_utc)
    early = observe_compression_early(rule, data, policy, decision_utc)
    if ctx is None or early is None:
        return None
    h1 = _higher_compression_break(rule, data.h1[-1], data.confirm_h1, ctx.h1_band, early)
    h4 = _higher_compression_break(rule, data.h4[-1], data.confirm_h4, ctx.h4_band, early)
    if h1 is None or h4 is None:
        return None
    return CompressionGeometryConfirm(h1, h4, max(h1.known_at, h4.known_at))

@dataclass(frozen=True, slots=True)
class CompressionCostPolicy:
    version: str
    max_quote_age: timedelta
    max_chase_fraction: Decimal
    max_spread_fraction: Decimal
    min_net_r: Decimal

    def __post_init__(self) -> None:
        _id(self.version, "compression_cost")
        if type(self.max_quote_age) is not timedelta or self.max_quote_age <= timedelta(0):
            raise ValueError("P436_EXPLICIT_POSITIVE_QUOTE_AGE")
        _fraction(self.max_chase_fraction, "chase")
        _fraction(self.max_spread_fraction, "spread")
        if type(self.min_net_r) is not Decimal or not self.min_net_r.is_finite() or self.min_net_r <= 0:
            raise ValueError("P436_EXPLICIT_POSITIVE_NET_R")


@dataclass(frozen=True, slots=True)
class CompressionEntryGeometry:
    boundary: Decimal
    width: Decimal
    entry: Decimal
    chase_distance: Decimal
    spread: Decimal


def _require_compression_sim_quote(quote: Quote, data: CompressionBars) -> None:
    if type(quote) is not Quote:
        raise TypeError("P436_TYPED_SIM_QUOTE_REQUIRED")
    _id(quote.provider, "quote_provider")
    _id(quote.source_revision, "quote_revision")
    first = data.m15[0]
    if quote.provider != first.observation.provider_id or first.key.instrument_version != "SIM:EURUSD":
        raise ValueError("P436_EXACT_SIM_EURUSD_QUOTE_CONTEXT")


def _quote_causal_after_confirmation(quote: Quote, confirmed: datetime, decision_utc: datetime,
                                     max_age: timedelta) -> bool:
    return (quote.quality is QuoteQuality.VERIFIED
            and confirmed <= quote.event_time_utc <= quote.first_known_utc <= decision_utc
            and decision_utc-quote.event_time_utc <= max_age)


def observe_compression_entry_geometry(rule: str, data: CompressionBars, policy: CompressionPolicy,
                                       decision_utc: datetime, quote: Quote,
                                       costs: CompressionCostPolicy) -> CompressionEntryGeometry | None:
    if type(costs) is not CompressionCostPolicy:
        raise TypeError("P436_TYPED_SIM_COST_POLICY_REQUIRED")
    confirmed = observe_compression_confirm(rule, data, policy, decision_utc)
    ctx = observe_compression_context(rule, data, policy, decision_utc)
    _require_compression_sim_quote(quote, data)
    if confirmed is None or ctx is None:
        return None
    if not _quote_causal_after_confirmation(quote, confirmed.known_at, decision_utc, costs.max_quote_age):
        return None
    level, _, _ = _compression_levels(rule, ctx, policy)
    width = min(ctx.h1_band.width, ctx.h4_band.width)
    entry = quote.ask if rule == "B6" else quote.bid
    distance = entry-level if rule == "B6" else level-entry
    spread = quote.ask-quote.bid
    if not 0 <= distance <= width*costs.max_chase_fraction or spread > width*costs.max_spread_fraction:
        return None
    return CompressionEntryGeometry(level, width, entry, distance, spread)

@dataclass(frozen=True, slots=True)
class CompressionCostInputs:
    quote: Quote
    exits: SimExitLevels
    costs: SimPerUnitCosts


@dataclass(frozen=True, slots=True)
class CompressionRiskWitness:
    entry_geometry: CompressionEntryGeometry
    economics: CostAwareSimRiskReceipt


def evaluate_compression_sim_risk(rule: str, data: CompressionBars, policy: CompressionPolicy,
                                   decision_utc: datetime, costs: CompressionCostPolicy,
                                   supplied: CompressionCostInputs) -> CompressionRiskWitness | None:
    _require_compression_cost_inputs(rule, data, decision_utc, supplied)
    geometry = observe_compression_entry_geometry(rule, data, policy, decision_utc, supplied.quote, costs)
    if geometry is None:
        return None
    intent = ActionIntent.ENTRY_LONG if rule == "B6" else ActionIntent.ENTRY_SHORT
    economics = evaluate_cost_aware_sim_risk(
        quote=supplied.quote, intent=intent, decision_utc=decision_utc,
        max_quote_age=costs.max_quote_age, exits=supplied.exits, costs=supplied.costs,
        instrument="EUR/USD",
    )
    if economics.experimental_net_risk_reward < costs.min_net_r:
        return None
    return CompressionRiskWitness(geometry, economics)

@dataclass(frozen=True, slots=True)
class CompressionReceipt:
    rule: str
    version: str
    source_blob: str
    phase_anchors: tuple[int, ...]
    input_sha256: str
    decision_utc: datetime
    context: CompressionContext | None
    watch: CompressionWatch | None
    early: CompressionEarly | None
    geometry: CompressionGeometryConfirm | None
    risk: CompressionRiskWitness | None
    phase_flags: tuple[bool, bool, bool, bool]
    source_numeric_approved: bool = False
    release_ready: bool = False
    action: str = "NO_SIGNAL"


def _compression_anchors(rule: str) -> tuple[int, ...]:
    _compression_direction(rule)
    row = next(r for r in read_remaining_entry_gap_report().rules if r.label == rule)
    anchors = (73, 74, 75, 76) if rule == "B6" else (232, 233, 234, 235)
    if (row.pair_id != "E06" or row.source_numeric_approval or row.eligible_for_confirmed_signal
            or tuple(p.original_source_paragraph_index for p in row.phases) != anchors
            or tuple(p.phase for p in row.phases) != ("R0", "R_C", "R_E", "R_F")):
        raise ValueError("P438_UNAPPROVED_E06_ANCHORS_REQUIRED")
    return anchors


def _compression_digest(rule: str, data: CompressionBars, policy: CompressionPolicy,
                        decision_utc: datetime, costs: CompressionCostPolicy,
                        supplied: CompressionCostInputs) -> str:
    payload = {"version": VERSION, "source": P029_BLOB, "rule": rule,
               "data": asdict(data), "policy": asdict(policy), "costs": asdict(costs),
               "supplied": asdict(supplied), "decision": decision_utc.isoformat()}
    return sha256(json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str).encode("utf-8")).hexdigest()


def compute_compression_receipt(rule: str, data: CompressionBars, policy: CompressionPolicy,
                                 decision_utc: datetime, costs: CompressionCostPolicy,
                                 supplied: CompressionCostInputs) -> CompressionReceipt:
    anchors = _compression_anchors(rule)
    context = observe_compression_context(rule, data, policy, decision_utc)
    watch = observe_compression_watch(rule, data, policy, decision_utc)
    early = observe_compression_early(rule, data, policy, decision_utc)
    geometry = observe_compression_confirm(rule, data, policy, decision_utc)
    risk = evaluate_compression_sim_risk(rule, data, policy, decision_utc, costs, supplied)
    flags = (context is not None, watch is not None, early is not None, risk is not None)
    return CompressionReceipt(rule, VERSION, P029_BLOB, anchors,
                              _compression_digest(rule, data, policy, decision_utc, costs, supplied),
                              decision_utc, context, watch, early, geometry, risk, flags)

def _require_compression_cost_inputs(rule: str, data: CompressionBars, decision_utc: datetime,
                                     supplied: CompressionCostInputs) -> None:
    _compression_direction(rule)
    if (type(supplied) is not CompressionCostInputs or type(supplied.exits) is not SimExitLevels
            or type(supplied.costs) is not SimPerUnitCosts):
        raise TypeError("P439_EXACT_SIM_COST_INPUTS_REQUIRED")
    _require_compression_sim_quote(supplied.quote, data)
    if supplied.quote.first_known_utc > decision_utc:
        raise ValueError("P439_FUTURE_QUOTE_INPUT")
    expected = PriceSide.BID if rule == "B6" else PriceSide.ASK
    if supplied.exits.exit_side is not expected:
        raise ValueError("P439_EXIT_SIDE_MISMATCH")


def verify_compression_receipt(receipt: object, rule: str, data: CompressionBars,
                               policy: CompressionPolicy, decision_utc: datetime,
                               costs: CompressionCostPolicy, supplied: CompressionCostInputs) -> CompressionReceipt:
    if type(receipt) is not CompressionReceipt:
        raise TypeError("P439_TYPED_E06_RECEIPT_REQUIRED")
    fresh = compute_compression_receipt(rule, data, policy, decision_utc, costs, supplied)
    if not _same_typed_receipt(receipt, fresh):
        raise ValueError("P439_E06_RECEIPT_MISMATCH")
    return fresh


def summarize_compression_research(receipt: object, rule: str, data: CompressionBars,
                                   policy: CompressionPolicy, decision_utc: datetime,
                                   costs: CompressionCostPolicy, supplied: CompressionCostInputs) -> dict[str, object]:
    checked = verify_compression_receipt(receipt, rule, data, policy, decision_utc, costs, supplied)
    return {"rule": checked.rule, "observed_phase_count": sum(checked.phase_flags),
            "early_kind": checked.early.kind if checked.early else None, "research_only": True,
            "source_numeric_approved": False, "release_ready": False, "action": "NO_SIGNAL"}

@dataclass(frozen=True, slots=True)
class PairedCompressionResearch:
    long: CompressionReceipt
    short: CompressionReceipt
    dual_confirm_conflict: bool
    original_early_asymmetry_retained: bool = True
    release_ready: bool = False
    action: str = "NO_SIGNAL"


def compute_paired_compression_research(data: CompressionBars, policy: CompressionPolicy,
                                        decision_utc: datetime, costs: CompressionCostPolicy,
                                        long_inputs: CompressionCostInputs,
                                        short_inputs: CompressionCostInputs) -> PairedCompressionResearch:
    _require_compression_cost_inputs("B6", data, decision_utc, long_inputs)
    _require_compression_cost_inputs("FX-S9", data, decision_utc, short_inputs)
    if not _same_typed_receipt(long_inputs.quote, short_inputs.quote):
        raise ValueError("P440_EXACT_SHARED_QUOTE_REQUIRED")
    long = compute_compression_receipt("B6", data, policy, decision_utc, costs, long_inputs)
    short = compute_compression_receipt("FX-S9", data, policy, decision_utc, costs, short_inputs)
    return PairedCompressionResearch(long, short, long.risk is not None and short.risk is not None)

def verify_paired_compression_research(receipt: object, data: CompressionBars,
                                       policy: CompressionPolicy, decision_utc: datetime,
                                       costs: CompressionCostPolicy, long_inputs: CompressionCostInputs,
                                       short_inputs: CompressionCostInputs) -> PairedCompressionResearch:
    if type(receipt) is not PairedCompressionResearch:
        raise TypeError("P441_TYPED_PAIRED_E06_REQUIRED")
    fresh = compute_paired_compression_research(data, policy, decision_utc, costs, long_inputs, short_inputs)
    if not _same_typed_receipt(receipt, fresh):
        raise ValueError("P441_PAIRED_E06_MISMATCH")
    return fresh

@dataclass(frozen=True, slots=True)
class CompressionReplayWindow:
    data: CompressionBars
    decision_utc: datetime
    long_inputs: CompressionCostInputs
    short_inputs: CompressionCostInputs


def _verify_compression_prefix(prior: tuple[MarketBar, ...], current: tuple[MarketBar, ...],
                               previous_decision: datetime) -> bool:
    if len(current) < len(prior) or not _same_typed_receipt(prior, current[:len(prior)]):
        raise ValueError("P442_REPLAY_HISTORY_REWRITE")
    if any(b.key.bar_end_utc <= previous_decision for b in current[len(prior):]):
        raise ValueError("P442_REPLAY_RETROACTIVE_CLOSED_BAR")
    return len(current) > len(prior)


def _verify_compression_expansion(old: CompressionReplayWindow, new: CompressionReplayWindow) -> None:
    if new.decision_utc <= old.decision_utc:
        raise ValueError("P442_STRICT_REPLAY_CLOCK")
    if (not _same_typed_receipt(old.data.h1, new.data.h1)
            or not _same_typed_receipt(old.data.h4, new.data.h4)):
        raise ValueError("P442_REPLAY_CONTEXT_REWRITE")
    changed = tuple(_verify_compression_prefix(a, b, old.decision_utc) for a, b in (
        (old.data.m15, new.data.m15), (old.data.confirm_h1, new.data.confirm_h1),
        (old.data.confirm_h4, new.data.confirm_h4),
    ))
    if not any(changed):
        raise ValueError("P442_REPLAY_MUST_EXPAND")


def replay_compression_research(windows: tuple[CompressionReplayWindow, ...],
                                 policy: CompressionPolicy,
                                 costs: CompressionCostPolicy) -> tuple[PairedCompressionResearch, ...]:
    if type(windows) is not tuple or not 1 <= len(windows) <= 128:
        raise ValueError("P442_BOUNDED_REPLAY_WINDOWS")
    results = []
    previous = None
    for window in windows:
        if type(window) is not CompressionReplayWindow:
            raise TypeError("P442_TYPED_REPLAY_WINDOW")
        validate_compression_lineage(window.data, policy, window.decision_utc)
        if previous is not None:
            _verify_compression_expansion(previous, window)
        results.append(compute_paired_compression_research(
            window.data, policy, window.decision_utc, costs, window.long_inputs, window.short_inputs))
        previous = window
    return tuple(results)
