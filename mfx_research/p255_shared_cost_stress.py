"""P255: fixed structural target, adverse fee sensitivity, SIM only.

No parameter tuning, realized return, historical OOS, or data acquisition.
"""
from dataclasses import dataclass, field, replace
from decimal import Decimal
from forex_trading.model import ActionIntent
from mfx_research.bidask_cost_aware_sim_risk import evaluate_cost_aware_sim_risk
from mfx_research.p249_b2s2_sim_profile import read_shared_sim_profile
from mfx_research.option_b_v2_chronological_replay import verify_frozen_replay_source
from mfx_research.p252_shared_sim_lifecycle import (
    SharedSimLifecycle, verify_shared_sim_lifecycle, MonitoringScenarioStats,
    DisjointScenarioCohort, summarize_shared_lifecycle, select_disjoint_shared_cohorts,
)

VERSION = "MFX_P255_FIXED_TARGET_SIM_COST_STRESS_V1"
SPLITS = ("train", "test", "excluded")


@dataclass(frozen=True, slots=True, repr=False)
class FixedTargetStress:
    lifecycle: SharedSimLifecycle = field(repr=False)
    fee_increments: tuple[Decimal, ...] = field(repr=False)
    eligible_count: int
    pass_counts: tuple[int, ...]
    split_eligible_counts: tuple[int, ...]
    split_pass_counts: tuple[tuple[int, ...], ...]

    def public_summary(self):
        return {
            "version": VERSION, "simulated_only": True,
            "structural_plans_checked": self.eligible_count,
            "scenario_count": len(self.fee_increments),
            "net_r_pass_counts": self.pass_counts,
            "cost_stress_by_fold": {
                name: {"structural_plans_checked": self.split_eligible_counts[i],
                       "net_r_pass_counts": self.split_pass_counts[i]}
                for i, name in enumerate(SPLITS)},
            "fixed_target_no_reselection": True,
            "calibrated": False, "historical_oos_qualified": False,
            "performance_computed": False, "action": "NO_SIGNAL",
            "may_publish_buy_sell": False, "may_trade": False,
            "broker_orders": 0, "provider_requests": 0, "drive_writes": 0,
        }


def stress_fixed_targets(lifecycle: SharedSimLifecycle,
                         fee_increments: tuple[Decimal, ...]) -> FixedTargetStress:
    verify_shared_sim_lifecycle(lifecycle)
    if (type(fee_increments) is not tuple or not 2 <= len(fee_increments) <= 32
            or any(type(x) is not Decimal or not x.is_finite() or x < 0
                   for x in fee_increments)
            or fee_increments[0] != 0
            or any(a >= b for a, b in zip(fee_increments, fee_increments[1:]))):
        raise ValueError("P255_STRICT_ADVERSE_FEE_GRID_REQUIRED")
    profile = read_shared_sim_profile()
    receipt = lifecycle.structural.receipt
    counts = [0] * len(fee_increments)
    eligible = 0
    membership = (dict.fromkeys(receipt.fold.training_indices, "train")
                  | dict.fromkeys(receipt.fold.test_indices, "test"))
    split_eligible = dict.fromkeys(SPLITS, 0)
    split_counts = {name: [0] * len(fee_increments) for name in SPLITS}
    for index, (step, supplied, plan) in enumerate(zip(
            receipt.audit.prior.replay.steps, receipt.inputs, receipt.structural)):
        if plan is None or plan.planned_exits is None:
            continue
        if supplied is None or plan.economics is None:
            raise ValueError("P255_ACCEPTED_PLAN_WITHOUT_INPUT")
        eligible += 1
        bucket = membership.get(index, "excluded")
        split_eligible[bucket] += 1
        intent = (ActionIntent.ENTRY_LONG if step.snapshot.rule_id == "B2"
                  else ActionIntent.ENTRY_SHORT)
        prior = plan.economics.experimental_net_risk_reward
        for i, increase in enumerate(fee_increments):
            costs = replace(supplied.costs,
                            entry_fee=supplied.costs.entry_fee + increase)
            result = evaluate_cost_aware_sim_risk(
                quote=supplied.quote, intent=intent,
                decision_utc=step.snapshot.decision_utc,
                max_quote_age=profile.max_quote_age,
                exits=plan.planned_exits, costs=costs, instrument="EUR/USD",
            )
            if ((i == 0 and result != plan.economics)
                    or result.experimental_net_risk_reward > prior):
                raise ValueError("P255_FIXED_TARGET_ECONOMICS_DRIFT")
            prior = result.experimental_net_risk_reward
            passed = int(prior >= profile.structural.min_net_r)
            counts[i] += passed
            split_counts[bucket][i] += passed
    return FixedTargetStress(lifecycle, fee_increments, eligible, tuple(counts),
                             tuple(split_eligible[name] for name in SPLITS),
                             tuple(tuple(split_counts[name]) for name in SPLITS))


def verify_fixed_target_stress(receipt: FixedTargetStress) -> bool:
    if type(receipt) is not FixedTargetStress:
        raise TypeError("P255_TYPED_STRESS_REQUIRED")
    if stress_fixed_targets(receipt.lifecycle, receipt.fee_increments) != receipt:
        raise ValueError("P255_STRESS_RECEIPT_DRIFT")
    return True


@dataclass(frozen=True, slots=True, repr=False)
class SharedValidationReceipt:
    cost: FixedTargetStress = field(repr=False)
    frozen_source_slots: int
    train: MonitoringScenarioStats = field(repr=False)
    test: MonitoringScenarioStats = field(repr=False)
    disjoint_train: DisjointScenarioCohort = field(repr=False)
    disjoint_test: DisjointScenarioCohort = field(repr=False)

    def public_summary(self):
        return {
            "version": "MFX_P347_SHARED_SIM_VALIDATION_V1",
            "frozen_sim_source_slots": self.frozen_source_slots,
            "train": self.train.public_counts(), "test": self.test.public_counts(),
            "disjoint_train": self.disjoint_train.public_counts(),
            "disjoint_test": self.disjoint_test.public_counts(),
            "cost_stress_by_fold": self.cost.public_summary()["cost_stress_by_fold"],
            "simulated_only": True, "calibrated": False,
            "historical_oos_qualified": False, "actual_fill_verified": False,
            "realized_performance_verified": False, "numeric_source_approved": False,
            "action": "NO_SIGNAL", "stage": "UNVERIFIED",
            "may_publish_buy_sell": False, "may_trade": False,
            "broker_orders": 0, "provider_requests": 0, "drive_writes": 0,
        }


def validate_shared_sim_lifecycle(lifecycle: SharedSimLifecycle,
                                  fee_increments: tuple[Decimal, ...]) -> SharedValidationReceipt:
    """One deterministic Validation report for the pinned research profile."""
    cost = stress_fixed_targets(lifecycle, fee_increments)
    slots = verify_frozen_replay_source(lifecycle.structural.receipt.audit.prior.replay)
    train, test = summarize_shared_lifecycle(lifecycle)
    disjoint_train, disjoint_test = select_disjoint_shared_cohorts(lifecycle)
    return SharedValidationReceipt(cost, slots, train, test, disjoint_train, disjoint_test)


def verify_shared_validation_receipt(receipt: SharedValidationReceipt) -> bool:
    if type(receipt) is not SharedValidationReceipt or type(receipt.cost) is not FixedTargetStress:
        raise TypeError("P347_EXACT_VALIDATION_RECEIPT_REQUIRED")
    rebuilt = validate_shared_sim_lifecycle(receipt.cost.lifecycle, receipt.cost.fee_increments)
    if receipt != rebuilt:
        raise ValueError("P347_VALIDATION_RECEIPT_DRIFT")
    return True
