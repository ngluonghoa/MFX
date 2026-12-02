"""Remaining detector adapters: derive offline SIM windows, never market authority."""
from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import datetime, timedelta

from forex_trading.market_data import MarketBar, Timeframe
from mfx_research.causal_multitf_context import SyntheticMultiTfBars
from mfx_research.confirmed_swings import SyntheticPivotParameters
from mfx_research.mfx_b2s2_confirmed_policy_v2 import read_mfx_confirmed_b2s2_v2
from mfx_research.mfx_b2s2_independent_policy_draft import read_independent_mfx_policy_draft
from forex_trading.quotes import Quote
from mfx_research.bidask_cost_aware_sim_risk import SimExitLevels, SimPerUnitCosts
from mfx_research.p429_sim_compression_research import CompressionPolicy, CompressionCostInputs
from mfx_research.p443_sim_momentum_research import MomentumPolicy, MomentumCostInputs
from mfx_research.p416_sim_break_retest_research import BreakRetestPolicy
from mfx_research.p456_sim_false_break_research import FalseBreakBars, FalseBreakCostInputs, validate_false_break_inputs
from mfx_research.p495_sim_position_protection import SimProtectionBars, validate_sim_protection_context
from mfx_research.p471_sim_major_reversal_research import MajorReversalPolicy, MajorCostInputs
from mfx_research.p506_sim_exhaustion_protection import SimExhaustionBars, validate_sim_exhaustion_context
from mfx_research.p547_sim_common_event import (
    SimEventPacket, SimEventModeReceipt, bind_sim_event_family, compute_sim_event_in_mode,
)
from mfx_research.unified_modes import MfxMode, require_candidate_mode
from mfx_research.p485_sim_countertrend_watch import CountertrendWatchPolicy
from mfx_research.p527_sim_catalog_suite import SimFamilyScenario, _market_bars
from mfx_research.p392_sim_range_stage_research import RangeStagePolicy
from mfx_research.p403_sim_first_pivot_research import FirstPivotPolicy
from mfx_research.p557_sim_event_windows import (
    EventPivotPlan, EventTriggerPlan, derive_break_retest_event_bars,
    derive_range_event_bars, derive_first_pivot_event_bars,
    derive_compression_event_bars, derive_momentum_event_bars, derive_watch_event_bars,
    prior_event_window, select_event_window, _pivot_windows, derive_major_event_bars, _grid, _SPAN, _EPOCH,
)


def derive_false_break_event_bars(packet: SimEventPacket, pivot: EventPivotPlan,
                                  trigger: EventTriggerPlan, policy: BreakRetestPolicy,
                                  range_seed_count: int) -> FalseBreakBars:
    if type(pivot) is not EventPivotPlan or type(trigger) is not EventTriggerPlan:
        raise TypeError("P567_EXACT_FALSE_BREAK_PLANS")
    if (pivot.cutoff, pivot.trigger_end) != (trigger.cutoff, trigger.trigger_end):
        raise ValueError("P567_TRIGGER_PLAN_MISMATCH")
    if trigger.confirm_d1_end != trigger.cutoff:
        raise ValueError("P567_UNUSED_D1_CONFIRM")
    if type(range_seed_count) is not int or not 0 <= range_seed_count <= 64:
        raise ValueError("P567_BOUNDED_RANGE_SEED")
    breakout = derive_break_retest_event_bars(packet, pivot, policy)
    seed = prior_event_window(packet, Timeframe.H1, breakout.h1[0].key.bar_start_utc,
                              range_seed_count) if range_seed_count else ()
    result = FalseBreakBars(
        breakout,
        select_event_window(packet, Timeframe.H1, pivot.cutoff, trigger.confirm_h1_end, packet.decision),
        select_event_window(packet, Timeframe.H4, pivot.cutoff, trigger.confirm_h4_end, packet.decision),
        seed,
    )
    validate_false_break_inputs(result, policy, packet.decision)
    return result


def derive_protection_event_bars(packet: SimEventPacket, plan: EventPivotPlan) -> SimProtectionBars:
    result = SimProtectionBars(*_pivot_windows(packet, plan))
    validate_sim_protection_context(result, packet.decision)
    return result


def derive_exhaustion_event_bars(packet: SimEventPacket, plan: EventTriggerPlan,
                                  policy: MajorReversalPolicy) -> SimExhaustionBars:
    if type(plan) is not EventTriggerPlan:
        raise TypeError("P569_EXACT_EXHAUSTION_PLAN")
    if plan.confirm_d1_end != plan.cutoff:
        raise ValueError("P569_D1_CONFIRM_FORBIDDEN")
    major = derive_major_event_bars(packet, replace(plan, confirm_h1_end=plan.cutoff), policy)
    h1 = select_event_window(packet, Timeframe.H1, plan.cutoff, plan.confirm_h1_end, packet.decision)
    result = SimExhaustionBars(major, h1)
    validate_sim_exhaustion_context(result, policy, packet.decision)
    return result


@dataclass(frozen=True, slots=True)
class EventPullbackPlan:
    cutoff: datetime
    d1_count: int
    h4_count: int
    micro_count: int

    def __post_init__(self) -> None:
        _grid(self.cutoff, _SPAN[Timeframe.M15])
        if any(type(n) is not int or not 3 <= n <= 512
               for n in (self.d1_count, self.h4_count, self.micro_count)):
            raise ValueError("P570_EXACT_BOUNDED_PIVOT_COUNTS")


def _latest_prior(packet: SimEventPacket, tf: Timeframe, cutoff: datetime,
                  count: int) -> tuple[MarketBar, ...]:
    span = _SPAN[tf]
    end = cutoff-(cutoff-_EPOCH)%span
    return select_event_window(packet, tf, end-count*span, end, cutoff)


def derive_pullback_event_bars(packet: SimEventPacket, plan: EventPullbackPlan
                                ) -> tuple[SyntheticMultiTfBars, tuple[MarketBar, ...]]:
    """E02 uses pinned draft counts and exact pretrigger M15 history."""
    if type(plan) is not EventPullbackPlan:
        raise TypeError("P570_EXACT_PULLBACK_PLAN")
    policy = read_mfx_confirmed_b2s2_v2()
    if (min(plan.d1_count, plan.h4_count) < policy.htf_left+policy.htf_right+1
            or plan.micro_count < policy.micro_left+policy.micro_right+1):
        raise ValueError("P570_INSUFFICIENT_PIVOT_HISTORY")
    numeric = read_independent_mfx_policy_draft()
    cutoff = plan.cutoff
    daily = _latest_prior(packet, Timeframe.D1, cutoff, plan.d1_count)
    h4 = _latest_prior(packet, Timeframe.H4, cutoff, plan.h4_count)
    h1 = _latest_prior(packet, Timeframe.H1, cutoff,
                       max(numeric.h1_tr_mean_period+1, numeric.h1_zone_lookback))
    history = prior_event_window(packet, Timeframe.M15, cutoff, plan.micro_count)
    trigger = select_event_window(packet, Timeframe.M15, cutoff, cutoff+timedelta(minutes=30), packet.decision)
    return SyntheticMultiTfBars(daily, h4, h1, history[-1:], (trigger[0], trigger[1])), history


@dataclass(frozen=True, slots=True)
class SimEventRecipe:
    """Explicit research profile; never includes caller-authored price bars."""
    pair_id: str
    case_id: str
    plan: object
    policy: object
    terms: tuple[object, ...] = ()


def _recipe_header(recipe: SimEventRecipe) -> None:
    if type(recipe) is not SimEventRecipe or type(recipe.pair_id) is not str:
        raise TypeError("P571_EXACT_RECIPE")
    if type(recipe.terms) is not tuple or _market_bars((recipe.plan, recipe.policy, recipe.terms)):
        raise ValueError("P571_NO_CALLER_PRICE_BARS")


def _term_count(recipe: SimEventRecipe, count: int) -> None:
    if len(recipe.terms) != count:
        raise ValueError("P571_EXACT_RECIPE_TERMS")


def _plain_entry_args(packet: SimEventPacket, recipe: SimEventRecipe) -> tuple[object, ...]:
    pair, plan, policy = recipe.pair_id, recipe.plan, recipe.policy
    if pair == "E03" and type(plan) is datetime and type(policy) is RangeStagePolicy:
        _term_count(recipe, 0)
        data = derive_range_event_bars(packet, plan, policy)
    elif pair == "E04" and type(plan) is EventPivotPlan and type(policy) is FirstPivotPolicy:
        _term_count(recipe, 0)
        data = derive_first_pivot_event_bars(packet, plan, policy)
    elif pair == "E05" and type(plan) is EventPivotPlan and type(policy) is BreakRetestPolicy:
        _term_count(recipe, 1)
        data = derive_break_retest_event_bars(packet, plan, policy)
    else:
        raise ValueError("P571_UNSUPPORTED_PLAIN_ENTRY_RECIPE")
    return (data, policy, packet.decision, *recipe.terms)


def derive_event_scenario(packet: SimEventPacket, recipe: SimEventRecipe) -> SimFamilyScenario:
    _recipe_header(recipe)
    if recipe.pair_id == "E02":
        args = _pullback_args(packet, recipe)
    elif recipe.pair_id in ("P02", "P03"):
        args = _protection_args(packet, recipe)
    elif recipe.pair_id == "P01":
        args = _watch_args(packet, recipe)
    elif recipe.pair_id in _COST_ENTRY:
        args = _cost_entry_args(packet, recipe)
    else:
        args = _plain_entry_args(packet, recipe)
    scenario = SimFamilyScenario(recipe.pair_id, recipe.case_id, args)
    bind_sim_event_family(packet, scenario)
    return scenario


@dataclass(frozen=True, slots=True)
class EventCostTerms:
    exits: SimExitLevels
    costs: SimPerUnitCosts


@dataclass(frozen=True, slots=True)
class EventFalseBreakPlan:
    pivot: EventPivotPlan
    trigger: EventTriggerPlan
    range_seed_count: int


_COST_ENTRY = {"E01": (5, MajorCostInputs), "E06": (3, CompressionCostInputs),
               "E07": (4, MomentumCostInputs), "E08": (4, FalseBreakCostInputs)}


def _event_quote(packet: SimEventPacket) -> Quote:
    if type(packet.quote) is not Quote:
        raise ValueError("P572_EXACT_EVENT_QUOTE_REQUIRED")
    return packet.quote


def _make_cost_inputs(packet: SimEventPacket, terms: object, constructor: type) -> object:
    if type(terms) is not EventCostTerms:
        raise TypeError("P572_BAR_FREE_COST_TERMS")
    if type(terms.exits) is not SimExitLevels or type(terms.costs) is not SimPerUnitCosts:
        raise TypeError("P572_EXACT_COST_TYPES")
    return constructor(_event_quote(packet), terms.exits, terms.costs)


def _cost_entry_args(packet: SimEventPacket, recipe: SimEventRecipe) -> tuple[object, ...]:
    pair, plan, policy = recipe.pair_id, recipe.plan, recipe.policy
    count, constructor = _COST_ENTRY[pair]
    _term_count(recipe, count)
    if pair == "E01" and type(plan) is EventTriggerPlan and type(policy) is MajorReversalPolicy:
        data = derive_major_event_bars(packet, plan, policy)
    elif pair == "E06" and type(plan) is EventTriggerPlan and type(policy) is CompressionPolicy:
        data = derive_compression_event_bars(packet, plan, policy)
    elif pair == "E07" and type(plan) is EventTriggerPlan and type(policy) is MomentumPolicy:
        data = derive_momentum_event_bars(packet, plan, policy)
    elif pair == "E08" and type(plan) is EventFalseBreakPlan and type(policy) is BreakRetestPolicy:
        data = derive_false_break_event_bars(packet, plan.pivot, plan.trigger, policy, plan.range_seed_count)
    else:
        raise ValueError("P572_EXACT_COST_ENTRY_PROFILE")
    leading = recipe.terms[:-2]
    long, short = (_make_cost_inputs(packet, terms, constructor) for terms in recipe.terms[-2:])
    return (data, policy, packet.decision, *leading, long, short)


def _watch_args(packet: SimEventPacket, recipe: SimEventRecipe) -> tuple[object, ...]:
    if type(recipe.plan) is not EventTriggerPlan or type(recipe.policy) is not CountertrendWatchPolicy:
        raise TypeError("P573_EXACT_WATCH_RECIPE")
    _term_count(recipe, 2)
    data = derive_watch_event_bars(packet, recipe.plan, recipe.policy)
    return (data, recipe.policy, packet.decision, *recipe.terms, _event_quote(packet))


def _protection_args(packet: SimEventPacket, recipe: SimEventRecipe) -> tuple[object, ...]:
    _term_count(recipe, 4)
    if (recipe.pair_id == "P02" and type(recipe.plan) is EventPivotPlan
            and type(recipe.policy) is SyntheticPivotParameters):
        data = derive_protection_event_bars(packet, recipe.plan)
    elif (recipe.pair_id == "P03" and type(recipe.plan) is EventTriggerPlan
          and type(recipe.policy) is MajorReversalPolicy):
        data = derive_exhaustion_event_bars(packet, recipe.plan, recipe.policy)
    else:
        raise ValueError("P574_EXACT_PROTECTION_RECIPE")
    return (data, recipe.policy, packet.decision, *recipe.terms, _event_quote(packet))


def _pullback_args(packet: SimEventPacket, recipe: SimEventRecipe) -> tuple[object, ...]:
    _term_count(recipe, 0)
    if type(recipe.plan) is not EventPullbackPlan or recipe.policy is not None:
        raise ValueError("P575_PULLBACK_USES_PINNED_DRAFT_ONLY")
    data, history = derive_pullback_event_bars(packet, recipe.plan)
    return data, history, read_mfx_confirmed_b2s2_v2(), packet.decision


def compute_derived_event_receipt(mode: MfxMode, packet: SimEventPacket,
                                  recipes: tuple[SimEventRecipe, ...]) -> SimEventModeReceipt:
    """One event, derived detector packets, and one private candidate across modes."""
    require_candidate_mode(mode)
    if type(recipes) is not tuple or not 2 <= len(recipes) <= 11:
        raise ValueError("P576_BOUNDED_EVENT_RECIPES")
    for recipe in recipes:
        _recipe_header(recipe)
    if len({r.pair_id for r in recipes}) != len(recipes):
        raise ValueError("P576_DUPLICATE_FAMILY_RECIPE")
    scenarios = tuple(derive_event_scenario(packet, recipe) for recipe in recipes)
    return compute_sim_event_in_mode(mode, packet, scenarios)
