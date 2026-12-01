"""E07 B8/FX-S10 momentum continuation, explicit unapproved SIM research.

No real D1 rights, source numeric approval, signal, or release authority.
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
from mfx_research.shared_pivot_selection import strict_pivot_indices
from mfx_research.p044_sim_range_rejection import _id, _multiple

from mfx_research.p043_remaining_entry_source_gaps import P029_BLOB, read_remaining_entry_gap_report

from mfx_research.p035_owner_proposal_intake import _same_typed_receipt

VERSION = "MFX_P443_SIM_E07_MOMENTUM_V1"


@dataclass(frozen=True, slots=True)
class MomentumPolicy:
    version: str
    pivot: SyntheticPivotParameters
    context_count: int
    daily_count: int
    base_count: int
    max_m15_bars: int
    base_adr_fraction: Decimal
    near_adr_fraction: Decimal
    min_space_adr_fraction: Decimal

    def __post_init__(self) -> None:
        _id(self.version, "momentum")
        if type(self.pivot) is not SyntheticPivotParameters:
            raise TypeError("P443_EXACT_SIM_PIVOT_POLICY")
        minimum = self.pivot.left_bars + self.pivot.right_bars + 4
        if type(self.context_count) is not int or not minimum <= self.context_count <= 128:
            raise ValueError("P443_EXPLICIT_CONTEXT_COUNT")
        if type(self.daily_count) is not int or not 2 <= self.daily_count <= 64:
            raise ValueError("P443_EXPLICIT_PRIOR_D1_COUNT")
        if type(self.base_count) is not int or not 3 <= self.base_count < self.context_count:
            raise ValueError("P443_EXPLICIT_BASE_COUNT")
        if type(self.max_m15_bars) is not int or not 2 <= self.max_m15_bars <= 96:
            raise ValueError("P443_BOUNDED_SAME_DAY_M15_COUNT")
        for field in ("base_adr_fraction", "near_adr_fraction", "min_space_adr_fraction"):
            _multiple(getattr(self, field), field)


@dataclass(frozen=True, slots=True)
class MomentumBars:
    d1: tuple[MarketBar, ...]
    h4: tuple[MarketBar, ...]
    h1: tuple[MarketBar, ...]
    m15: tuple[MarketBar, ...]
    confirm_h1: tuple[MarketBar, ...]
    confirm_h4: tuple[MarketBar, ...]


def _known_at(bar: MarketBar) -> datetime:
    return max(bar.first_known_utc, bar.observation.retrieved_at_utc)


def _exact_rows(rows: tuple[MarketBar, ...], minimum: int, maximum: int) -> None:
    if (type(rows) is not tuple or not minimum <= len(rows) <= maximum
            or any(type(b) is not MarketBar for b in rows)):
        raise ValueError("P443_EXACT_BOUNDED_SERIES")


def _momentum_cutoff(data: MomentumBars, policy: MomentumPolicy) -> datetime:
    _exact_rows(data.d1, policy.daily_count, policy.daily_count)
    for rows in (data.h4, data.h1):
        _exact_rows(rows, policy.context_count, policy.context_count)
    _exact_rows(data.m15, 1, policy.max_m15_bars)
    _exact_rows(data.confirm_h1, 0, 24)
    _exact_rows(data.confirm_h4, 0, 6)
    cutoff = data.m15[0].key.bar_start_utc
    if any((cutoff.hour, cutoff.minute, cutoff.second, cutoff.microsecond)):
        raise ValueError("P443_EXPLICIT_UTC_DAY_START")
    if any(rows[-1].key.bar_end_utc != cutoff for rows in (data.d1, data.h4, data.h1)):
        raise ValueError("P443_COMMON_PREKNOWN_D1_H4_H1_CUTOFF")
    return cutoff


def _momentum_lineage(prior: tuple[MarketBar, ...], later: tuple[MarketBar, ...],
                      cutoff: datetime) -> None:
    if not later:
        return
    a, b = prior[-1], later[0]
    if (b.key.bar_start_utc != cutoff or a.observation.stream_id != b.observation.stream_id
            or a.key.aggregation_version != b.key.aggregation_version
            or a.first_known_utc > b.first_known_utc):
        raise ValueError("P443_CONFIRM_LINEAGE_MISMATCH")


def validate_momentum_windows(data: MomentumBars, policy: MomentumPolicy,
                              decision_utc: datetime) -> datetime:
    if type(data) is not MomentumBars or type(policy) is not MomentumPolicy:
        raise TypeError("P443_TYPED_MOMENTUM_INPUTS")
    ensure_utc(decision_utc, "decision_utc")
    cutoff = _momentum_cutoff(data, policy)
    first = data.m15[0]
    pair, provider, calendar = (first.key.instrument_version, first.observation.provider_id,
                                first.key.calendar_version)
    if calendar != "SIM:UTC-CLOSED":
        raise ValueError("P443_SIM_UTC_GRID_REQUIRED")
    for rows, tf, asof in ((data.d1, Timeframe.D1, cutoff), (data.h4, Timeframe.H4, cutoff),
                           (data.h1, Timeframe.H1, cutoff), (data.m15, Timeframe.M15, decision_utc),
                           (data.confirm_h1, Timeframe.H1, decision_utc),
                           (data.confirm_h4, Timeframe.H4, decision_utc)):
        if rows:
            _validate_closed_synthetic(rows, tf, asof, pair, provider, calendar)
    _momentum_lineage(data.h1, data.confirm_h1, cutoff)
    _momentum_lineage(data.h4, data.confirm_h4, cutoff)
    return cutoff

@dataclass(frozen=True, slots=True)
class PriorDailyRange:
    count: int
    mean_range: Decimal
    cutoff: datetime


def prior_daily_range(data: MomentumBars, policy: MomentumPolicy, decision_utc: datetime) -> PriorDailyRange:
    cutoff = validate_momentum_windows(data, policy, decision_utc)
    mean = sum((b.high-b.low for b in data.d1), Decimal(0))/Decimal(policy.daily_count)
    if mean <= 0:
        raise ValueError("P444_POSITIVE_PRIOR_SIM_ADR")
    return PriorDailyRange(policy.daily_count, mean, cutoff)


@dataclass(frozen=True, slots=True)
class MomentumBase:
    timeframe: Timeframe
    upper: Decimal
    lower: Decimal
    width: Decimal


def _momentum_base(rows: tuple[MarketBar, ...], policy: MomentumPolicy,
                   adr: PriorDailyRange) -> MomentumBase | None:
    base = rows[-policy.base_count:]
    upper, lower = max(b.high for b in base), min(b.low for b in base)
    width = upper-lower
    if not 0 < width <= adr.mean_range*policy.base_adr_fraction:
        return None
    return MomentumBase(rows[0].key.timeframe, upper, lower, width)


def observe_momentum_bases(data: MomentumBars, policy: MomentumPolicy,
                            decision_utc: datetime) -> tuple[MomentumBase | None, MomentumBase | None]:
    adr = prior_daily_range(data, policy, decision_utc)
    return _momentum_base(data.h4, policy, adr), _momentum_base(data.h1, policy, adr)

@dataclass(frozen=True, slots=True)
class MomentumPivot:
    index: int
    price: Decimal
    known_at: datetime


@dataclass(frozen=True, slots=True)
class MomentumSpace:
    base: MomentumBase
    pivot: MomentumPivot
    obstruction: MomentumPivot
    distance: Decimal


def _momentum_side(rule: str) -> None:
    if type(rule) is not str or rule not in ("B8", "FX-S10"):
        raise ValueError("P445_ONLY_E07_B8_FXS10")


def _directional_momentum_pivots(rule: str, rows: tuple[MarketBar, ...],
                                 policy: MomentumPolicy, cutoff: datetime) -> tuple[MomentumPivot, ...]:
    output = []
    wanted = "HIGH" if rule == "B8" else "LOW"
    prices = tuple((b.high, b.low) for b in rows)
    for i, kind in strict_pivot_indices(prices, policy.pivot.left_bars, policy.pivot.right_bars):
        local = rows[i-policy.pivot.left_bars:i+policy.pivot.right_bars+1]
        known = max(_known_at(b) for b in local)
        if kind == wanted and known <= cutoff:
            output.append(MomentumPivot(i, rows[i].high if rule == "B8" else rows[i].low, known))
    return tuple(output)


def _directional_space(rule: str, rows: tuple[MarketBar, ...], policy: MomentumPolicy,
                        adr: PriorDailyRange, base: MomentumBase) -> MomentumSpace | None:
    pivots = _directional_momentum_pivots(rule, rows, policy, adr.cutoff)
    if len(pivots) < 2:
        return None
    pivot = pivots[-1]
    edge = base.upper if rule == "B8" else base.lower
    if pivot.price != edge or pivot.index < len(rows)-policy.base_count:
        return None
    beyond = [v for v in pivots[:-1] if (v.price > edge if rule == "B8" else v.price < edge)]
    if not beyond:
        return None
    obstruction = min(beyond, key=lambda v: abs(v.price-edge))
    distance = abs(obstruction.price-edge)
    if distance < adr.mean_range*policy.min_space_adr_fraction:
        return None
    return MomentumSpace(base, pivot, obstruction, distance)


@dataclass(frozen=True, slots=True)
class MomentumContext:
    adr: PriorDailyRange
    h4: MomentumSpace
    h1: MomentumSpace


def observe_momentum_context(rule: str, data: MomentumBars, policy: MomentumPolicy,
                              decision_utc: datetime) -> MomentumContext | None:
    _momentum_side(rule)
    adr = prior_daily_range(data, policy, decision_utc)
    h4, h1 = observe_momentum_bases(data, policy, decision_utc)
    if h4 is None or h1 is None:
        return None
    four = _directional_space(rule, data.h4, policy, adr, h4)
    hour = _directional_space(rule, data.h1, policy, adr, h1)
    if four is None or hour is None:
        return None
    return MomentumContext(adr, four, hour)

@dataclass(frozen=True, slots=True)
class MomentumWatch:
    index: int
    level: Decimal
    opposite: Decimal
    tolerance: Decimal
    known_at: datetime


def _momentum_levels(rule: str, ctx: MomentumContext) -> tuple[Decimal, Decimal]:
    upper = max(ctx.h4.base.upper, ctx.h1.base.upper)
    lower = min(ctx.h4.base.lower, ctx.h1.base.lower)
    return (upper, lower) if rule == "B8" else (lower, upper)


def _momentum_base_intact(rule: str, bar: MarketBar, opposite: Decimal) -> bool:
    return bar.low >= opposite if rule == "B8" else bar.high <= opposite


def _approaches_momentum_pivot(rule: str, bar: MarketBar, level: Decimal, tolerance: Decimal) -> bool:
    if rule == "B8":
        return level-tolerance <= bar.close <= level
    return level <= bar.close <= level+tolerance


def observe_momentum_watch(rule: str, data: MomentumBars, policy: MomentumPolicy,
                            decision_utc: datetime) -> MomentumWatch | None:
    ctx = observe_momentum_context(rule, data, policy, decision_utc)
    if ctx is None:
        return None
    level, opposite = _momentum_levels(rule, ctx)
    tolerance = ctx.adr.mean_range*policy.near_adr_fraction
    for index, bar in enumerate(data.m15):
        if not _momentum_base_intact(rule, bar, opposite):
            return None
        if (rule == "B8" and bar.close > level) or (rule == "FX-S10" and bar.close < level):
            return None
        if _approaches_momentum_pivot(rule, bar, level, tolerance):
            return MomentumWatch(index, level, opposite, tolerance, _known_at(bar))
    return None


@dataclass(frozen=True, slots=True)
class MomentumQualityPolicy:
    version: str
    min_body_fraction: Decimal

    def __post_init__(self) -> None:
        _id(self.version, "momentum_quality")
        if (type(self.min_body_fraction) is not Decimal
                or not self.min_body_fraction.is_finite()
                or not 0 < self.min_body_fraction <= 1):
            raise ValueError("P447_EXPLICIT_BODY_FRACTION")


@dataclass(frozen=True, slots=True)
class MomentumEarly:
    watch: MomentumWatch
    index: int
    close: Decimal
    body_fraction: Decimal
    known_at: datetime


def _momentum_beyond(rule: str, value: Decimal, level: Decimal) -> bool:
    return value > level if rule == "B8" else value < level


def _momentum_body(rule: str, bar: MarketBar) -> Decimal:
    span = bar.high-bar.low
    if span <= 0:
        return Decimal(0)
    body = bar.close-bar.open if rule == "B8" else bar.open-bar.close
    return body/span


def observe_momentum_early(rule: str, data: MomentumBars, policy: MomentumPolicy,
                            decision_utc: datetime, quality: MomentumQualityPolicy) -> MomentumEarly | None:
    if type(quality) is not MomentumQualityPolicy:
        raise TypeError("P447_TYPED_QUALITY_POLICY")
    watch = observe_momentum_watch(rule, data, policy, decision_utc)
    if watch is None:
        return None
    for index in range(watch.index+1, len(data.m15)):
        bar = data.m15[index]
        if not _momentum_base_intact(rule, bar, watch.opposite):
            return None
        if _momentum_beyond(rule, bar.close, watch.level):
            fraction = _momentum_body(rule, bar)
            if watch.known_at > bar.key.bar_start_utc or fraction < quality.min_body_fraction:
                return None
            if _momentum_beyond(rule, data.m15[index-1].close, watch.level):
                return None
            return MomentumEarly(watch, index, bar.close, fraction, _known_at(bar))
    return None


@dataclass(frozen=True, slots=True)
class MomentumConfirmation:
    early: MomentumEarly
    h1_index: int
    h4_index: int
    known_at: datetime


def _first_later_momentum_confirmation(rule: str, rows: tuple[MarketBar, ...],
                                       early: MomentumEarly) -> tuple[int, datetime] | None:
    for index, bar in enumerate(rows):
        if bar.key.bar_start_utc < early.known_at:
            continue
        if not _momentum_base_intact(rule, bar, early.watch.opposite):
            return None
        if _momentum_beyond(rule, bar.close, early.watch.level):
            return index, _known_at(bar)
    return None


def _momentum_retained(rule: str, data: MomentumBars, early: MomentumEarly) -> bool:
    return all(_momentum_base_intact(rule, bar, early.watch.opposite)
               and _momentum_beyond(rule, bar.close, early.watch.level)
               for bar in data.m15[early.index+1:])


def observe_momentum_confirmation(rule: str, data: MomentumBars, policy: MomentumPolicy,
                                   decision_utc: datetime, quality: MomentumQualityPolicy) -> MomentumConfirmation | None:
    early = observe_momentum_early(rule, data, policy, decision_utc, quality)
    if early is None or not _momentum_retained(rule, data, early):
        return None
    hour = _first_later_momentum_confirmation(rule, data.confirm_h1, early)
    four = _first_later_momentum_confirmation(rule, data.confirm_h4, early)
    if hour is None or four is None:
        return None
    return MomentumConfirmation(early, hour[0], four[0], max(hour[1], four[1]))


@dataclass(frozen=True, slots=True)
class MomentumExtension:
    prior_adr: Decimal
    day_true_range: Decimal
    used_adr_fraction: Decimal
    pivot_extension: Decimal


def observe_momentum_extension(rule: str, data: MomentumBars, policy: MomentumPolicy,
                                decision_utc: datetime, quality: MomentumQualityPolicy,
                                max_day_fraction: Decimal, max_extension_fraction: Decimal) -> MomentumExtension | None:
    _multiple(max_day_fraction, "max_day_fraction")
    _multiple(max_extension_fraction, "max_extension_fraction")
    conf = observe_momentum_confirmation(rule, data, policy, decision_utc, quality)
    if conf is None:
        return None
    adr = prior_daily_range(data, policy, decision_utc).mean_range
    last_prior = data.d1[-1].close
    high = max(last_prior, *(b.high for b in data.m15))
    low = min(last_prior, *(b.low for b in data.m15))
    tr = high-low
    extension = abs(data.m15[-1].close-conf.early.watch.level)
    if tr > adr*max_day_fraction or extension > adr*max_extension_fraction:
        return None
    return MomentumExtension(adr, tr, tr/adr, extension)


@dataclass(frozen=True, slots=True)
class MomentumExecutionPolicy:
    version: str
    max_quote_age: timedelta
    max_day_fraction: Decimal
    max_extension_fraction: Decimal
    max_spread_fraction: Decimal
    min_net_r: Decimal

    def __post_init__(self) -> None:
        _id(self.version, "momentum_execution")
        if type(self.max_quote_age) is not timedelta or self.max_quote_age <= timedelta(0):
            raise ValueError("P450_EXPLICIT_QUOTE_AGE")
        for field in ("max_day_fraction", "max_extension_fraction", "max_spread_fraction", "min_net_r"):
            _multiple(getattr(self, field), field)


@dataclass(frozen=True, slots=True)
class MomentumEntryGeometry:
    extension: MomentumExtension
    entry: Decimal
    chase: Decimal
    spread: Decimal


def _require_momentum_sim_quote(data: MomentumBars, quote: Quote) -> None:
    if type(quote) is not Quote:
        raise TypeError("P450_EXACT_SIM_QUOTE")
    _id(quote.provider, "quote_provider")
    _id(quote.source_revision, "quote_revision")
    first = data.m15[0]
    if quote.provider != first.observation.provider_id or first.key.instrument_version != "SIM:EURUSD":
        raise ValueError("P450_EXACT_SIM_EURUSD_CONTEXT")


def _momentum_quote_causal(quote: Quote, known: datetime, decision: datetime, age: timedelta) -> bool:
    return (quote.quality is QuoteQuality.VERIFIED
            and known <= quote.event_time_utc <= quote.first_known_utc <= decision
            and decision-quote.event_time_utc <= age)


def _momentum_geometry(rule: str, quote: Quote, level: Decimal, ext: MomentumExtension,
                        execution: MomentumExecutionPolicy) -> MomentumEntryGeometry | None:
    entry = quote.ask if rule == "B8" else quote.bid
    chase = entry-level if rule == "B8" else level-entry
    spread = quote.ask-quote.bid
    if not 0 <= chase <= ext.prior_adr*execution.max_extension_fraction:
        return None
    if spread > ext.prior_adr*execution.max_spread_fraction:
        return None
    return MomentumEntryGeometry(ext, entry, chase, spread)


def observe_momentum_entry(rule: str, data: MomentumBars, policy: MomentumPolicy, decision_utc: datetime,
                           quality: MomentumQualityPolicy, execution: MomentumExecutionPolicy,
                           quote: Quote) -> MomentumEntryGeometry | None:
    if type(execution) is not MomentumExecutionPolicy:
        raise TypeError("P450_TYPED_EXECUTION_POLICY")
    conf = observe_momentum_confirmation(rule, data, policy, decision_utc, quality)
    _require_momentum_sim_quote(data, quote)
    if conf is None or not _momentum_quote_causal(quote, conf.known_at, decision_utc, execution.max_quote_age):
        return None
    ext = observe_momentum_extension(rule, data, policy, decision_utc, quality,
                                     execution.max_day_fraction, execution.max_extension_fraction)
    if ext is None:
        return None
    return _momentum_geometry(rule, quote, conf.early.watch.level, ext, execution)


@dataclass(frozen=True, slots=True)
class MomentumCostInputs:
    quote: Quote
    exits: SimExitLevels
    costs: SimPerUnitCosts


@dataclass(frozen=True, slots=True)
class MomentumRisk:
    geometry: MomentumEntryGeometry
    economics: CostAwareSimRiskReceipt


def _require_momentum_cost_inputs(rule: str, data: MomentumBars, decision: datetime,
                                  supplied: MomentumCostInputs) -> None:
    _momentum_side(rule)
    if (type(supplied) is not MomentumCostInputs or type(supplied.exits) is not SimExitLevels
            or type(supplied.costs) is not SimPerUnitCosts):
        raise TypeError("P451_EXACT_SIM_COST_INPUTS")
    _require_momentum_sim_quote(data, supplied.quote)
    if supplied.quote.first_known_utc > decision:
        raise ValueError("P451_FUTURE_QUOTE")
    if supplied.exits.exit_side is not (PriceSide.BID if rule == "B8" else PriceSide.ASK):
        raise ValueError("P451_EXIT_SIDE")


def evaluate_momentum_risk(rule: str, data: MomentumBars, policy: MomentumPolicy, decision_utc: datetime,
                            quality: MomentumQualityPolicy, execution: MomentumExecutionPolicy,
                            supplied: MomentumCostInputs) -> MomentumRisk | None:
    validate_momentum_windows(data, policy, decision_utc)
    _require_momentum_cost_inputs(rule, data, decision_utc, supplied)
    geometry = observe_momentum_entry(rule, data, policy, decision_utc, quality, execution, supplied.quote)
    if geometry is None:
        return None
    intent = ActionIntent.ENTRY_LONG if rule == "B8" else ActionIntent.ENTRY_SHORT
    economics = evaluate_cost_aware_sim_risk(
        quote=supplied.quote, intent=intent, decision_utc=decision_utc,
        max_quote_age=execution.max_quote_age, exits=supplied.exits, costs=supplied.costs,
        instrument="EUR/USD",
    )
    if economics.experimental_net_risk_reward < execution.min_net_r:
        return None
    return MomentumRisk(geometry, economics)


@dataclass(frozen=True, slots=True)
class MomentumReceipt:
    rule: str
    version: str
    source_blob: str
    phase_anchors: tuple[int, ...]
    input_sha256: str
    decision_utc: datetime
    context: MomentumContext | None
    watch: MomentumWatch | None
    early: MomentumEarly | None
    confirmation: MomentumConfirmation | None
    risk: MomentumRisk | None
    phase_flags: tuple[bool, bool, bool, bool]
    source_numeric_approved: bool = False
    release_ready: bool = False
    action: str = "NO_SIGNAL"


def _momentum_anchors(rule: str) -> tuple[int, ...]:
    _momentum_side(rule)
    row = next(r for r in read_remaining_entry_gap_report().rules if r.label == rule)
    anchors = tuple(p.original_source_paragraph_index for p in row.phases)
    if (row.pair_id != "E07" or row.source_numeric_approval or row.eligible_for_confirmed_signal
            or tuple(p.phase for p in row.phases) != ("R0", "R_C", "R_E", "R_F")
            or any(type(a) is not int for a in anchors)):
        raise ValueError("P452_UNAPPROVED_E07_SOURCE")
    return tuple(int(a) for a in anchors if a is not None)


def _momentum_digest(rule: str, data: MomentumBars, policy: MomentumPolicy, decision: datetime,
                     quality: MomentumQualityPolicy, execution: MomentumExecutionPolicy,
                     supplied: MomentumCostInputs) -> str:
    payload = {"version": VERSION, "source": P029_BLOB, "rule": rule,
               "data": asdict(data), "policy": asdict(policy), "decision": decision.isoformat(),
               "quality": asdict(quality), "execution": asdict(execution), "supplied": asdict(supplied)}
    return sha256(json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str).encode("utf-8")).hexdigest()


def compute_momentum_receipt(rule: str, data: MomentumBars, policy: MomentumPolicy, decision_utc: datetime,
                             quality: MomentumQualityPolicy, execution: MomentumExecutionPolicy,
                             supplied: MomentumCostInputs) -> MomentumReceipt:
    anchors = _momentum_anchors(rule)
    context = observe_momentum_context(rule, data, policy, decision_utc)
    watch = observe_momentum_watch(rule, data, policy, decision_utc)
    early = observe_momentum_early(rule, data, policy, decision_utc, quality)
    confirmation = observe_momentum_confirmation(rule, data, policy, decision_utc, quality)
    risk = evaluate_momentum_risk(rule, data, policy, decision_utc, quality, execution, supplied)
    flags = (context is not None, watch is not None, early is not None, risk is not None)
    return MomentumReceipt(rule, VERSION, P029_BLOB, anchors,
                           _momentum_digest(rule, data, policy, decision_utc, quality, execution, supplied),
                           decision_utc, context, watch, early, confirmation, risk, flags)


def verify_momentum_receipt(receipt: object, rule: str, data: MomentumBars, policy: MomentumPolicy,
                            decision_utc: datetime, quality: MomentumQualityPolicy,
                            execution: MomentumExecutionPolicy, supplied: MomentumCostInputs) -> MomentumReceipt:
    if type(receipt) is not MomentumReceipt:
        raise TypeError("P453_TYPED_E07_RECEIPT")
    fresh = compute_momentum_receipt(rule, data, policy, decision_utc, quality, execution, supplied)
    if not _same_typed_receipt(receipt, fresh):
        raise ValueError("P453_E07_RECEIPT_MISMATCH")
    return fresh


@dataclass(frozen=True, slots=True)
class PairedMomentumResearch:
    long: MomentumReceipt
    short: MomentumReceipt
    dual_confirm_conflict: bool
    action: str = "NO_SIGNAL"
    release_ready: bool = False


def compute_paired_momentum_research(data: MomentumBars, policy: MomentumPolicy, decision_utc: datetime,
                                    quality: MomentumQualityPolicy, execution: MomentumExecutionPolicy,
                                    long: MomentumCostInputs, short: MomentumCostInputs) -> PairedMomentumResearch:
    validate_momentum_windows(data, policy, decision_utc)
    _require_momentum_cost_inputs("B8", data, decision_utc, long)
    _require_momentum_cost_inputs("FX-S10", data, decision_utc, short)
    if not _same_typed_receipt(long.quote, short.quote):
        raise ValueError("P454_SHARED_QUOTE")
    a = compute_momentum_receipt("B8", data, policy, decision_utc, quality, execution, long)
    b = compute_momentum_receipt("FX-S10", data, policy, decision_utc, quality, execution, short)
    return PairedMomentumResearch(a, b, a.risk is not None and b.risk is not None)


@dataclass(frozen=True, slots=True)
class MomentumReplayWindow:
    data: MomentumBars
    decision_utc: datetime
    long: MomentumCostInputs
    short: MomentumCostInputs


def _validate_momentum_prefix(prior: tuple[MarketBar, ...], current: tuple[MarketBar, ...],
                              prior_decision: datetime) -> None:
    if len(current) < len(prior) or not _same_typed_receipt(prior, current[:len(prior)]):
        raise ValueError("P455_HISTORY_REWRITE")
    if any(_known_at(bar) <= prior_decision for bar in current[len(prior):]):
        raise ValueError("P455_RETROACTIVE_ADMISSION")


def _validate_momentum_replay_transition(prior: MomentumReplayWindow, current: MomentumReplayWindow) -> None:
    if current.decision_utc <= prior.decision_utc:
        raise ValueError("P455_DECISION_ORDER")
    for field in ("d1", "h4", "h1"):
        if not _same_typed_receipt(getattr(prior.data, field), getattr(current.data, field)):
            raise ValueError("P455_HISTORY_REWRITE")
    for a, b in ((prior.data.m15, current.data.m15),
                 (prior.data.confirm_h1, current.data.confirm_h1),
                 (prior.data.confirm_h4, current.data.confirm_h4)):
        _validate_momentum_prefix(a, b, prior.decision_utc)


def replay_momentum_research(windows: tuple[MomentumReplayWindow, ...], policy: MomentumPolicy,
                             quality: MomentumQualityPolicy,
                             execution: MomentumExecutionPolicy) -> tuple[PairedMomentumResearch, ...]:
    if type(windows) is not tuple or not 1 <= len(windows) <= 96:
        raise ValueError("P455_BOUNDED_REPLAY")
    output = []
    for i, window in enumerate(windows):
        if type(window) is not MomentumReplayWindow:
            raise TypeError("P455_TYPED_WINDOW")
        validate_momentum_windows(window.data, policy, window.decision_utc)
        if i:
            _validate_momentum_replay_transition(windows[i-1], window)
        output.append(compute_paired_momentum_research(window.data, policy, window.decision_utc,
                                                      quality, execution, window.long, window.short))
    return tuple(output)
