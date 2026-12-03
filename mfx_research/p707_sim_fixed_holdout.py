"""Structurally isolated final synthetic holdout; no proof of human non-exposure."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta

from mfx_research.p035_owner_proposal_intake import _same_typed_receipt
from mfx_research.p527_sim_catalog_suite import _fingerprint
from mfx_research.p607_sim_m5_source import SimM5Source
from mfx_research.p627_sim_m5_archive_replay import _seal_archive, _require_archive_extension
from mfx_research.p637_sim_rolling_recipe_schedule import SimRollingRecipeTemplate
from mfx_research.p647_sim_rolling_schedule_plan import (
    SimRollingWindowPlan, SimRollingEventInputs, plan_rolling_windows, replay_planned_rolling_schedule,
)
from mfx_research.p687_sim_walk_forward import (
    SimWalkForwardPlan, SimWalkForwardWindow, SimWalkForwardStudy, _m5_clock,
    compute_walk_forward_study,
)
from mfx_research.p697_sim_walk_validation_report import (
    SimValidationReport, verify_validation_report, _report_verified,
)


@dataclass(frozen=True, slots=True)
class SimHoldoutWindow:
    frozen_at: datetime
    start: datetime
    end: datetime

    def __post_init__(self) -> None:
        for clock in (self.frozen_at, self.start, self.end):
            _m5_clock(clock)
        if not self.frozen_at < self.start < self.end:
            raise ValueError("P707_FORWARD_HOLDOUT_CLOCK")

    @property
    def window_sha256(self) -> str:
        return _fingerprint(("MFX:SIM:HOLDOUT:WINDOW:V1", self))


def _check_design(window: SimHoldoutWindow, design: SimWalkForwardPlan) -> None:
    horizon = timedelta(minutes=5 * design.profile.horizons[-1].m5_count)
    if (design.windows[-1].validation_end > window.frozen_at
            or window.start - window.frozen_at < timedelta(minutes=5*design.embargo_m5)
            or window.end - window.start <= horizon):
        raise ValueError("P707_HOLDOUT_DESIGN_OVERLAP_OR_CAPACITY")


def _development_archive(window: SimHoldoutWindow, archive: SimM5Source,
                          evaluation_asof: datetime) -> str:
    if archive.decision != window.frozen_at or evaluation_asof != window.frozen_at:
        raise ValueError("P708_EXACT_DEVELOPMENT_FREEZE_CLOCK")
    features = _seal_archive(archive)
    if any(row.key.bar_end_utc > window.frozen_at for row in features.bars):
        raise ValueError("P708_FUTURE_DEVELOPMENT_BAR")
    return features.source_sha256


def _holdout_indices(window: SimHoldoutWindow, plan: SimRollingWindowPlan) -> tuple[int, int]:
    if type(plan) is not SimRollingWindowPlan or plan.stride <= timedelta(0):
        raise ValueError("P709_EXACT_DEVELOPMENT_PLAN")
    origin = plan.cadence.anchor
    stride = plan.stride
    first = max(0, -((origin-window.start)//stride))
    stop = -((origin-window.end)//stride)
    if not 1 <= stop-first <= 64:
        raise ValueError("P709_NONEMPTY_BOUNDED_HOLDOUT")
    if first < plan.first_index + len(plan.windows):
        raise ValueError("P709_REUSED_DEVELOPMENT_INDEX")
    return first, stop-first


@dataclass(frozen=True, slots=True)
class SimHoldoutFreeze:
    window: SimHoldoutWindow
    development_archive_sha256: str
    development_report_sha256: str
    development_design_sha256: str
    development_plan_sha256: str
    template_sha256: str
    first_index: int
    event_count: int
    receipt_sha256: str
    human_nonexposure_verified: bool = False
    market_oos_verified: bool = False
    release_ready: bool = False


def seal_holdout_freeze(window: SimHoldoutWindow, report: SimValidationReport,
                        study: SimWalkForwardStudy, receipt: object, archive: SimM5Source,
                        template: SimRollingRecipeTemplate, plan: SimRollingWindowPlan,
                        inputs: tuple[SimRollingEventInputs, ...], evaluation_asof: datetime,
                        design: SimWalkForwardPlan) -> SimHoldoutFreeze:
    if type(window) is not SimHoldoutWindow or type(design) is not SimWalkForwardPlan:
        raise TypeError("P710_EXACT_WINDOW_DESIGN")
    _check_design(window, design)
    if len(design.windows) >= 16:
        raise ValueError("P710_NO_HOLDOUT_FOLD_CAPACITY")
    archive_sha = _development_archive(window, archive, evaluation_asof)
    verified = verify_validation_report(report, study, receipt, archive, template, plan,
                                         inputs, evaluation_asof, design)
    first, count = _holdout_indices(window, plan)
    payload = (window, archive_sha, verified.receipt_sha256, design.plan_sha256,
               plan.receipt_sha256, template.template_sha256, first, count)
    return SimHoldoutFreeze(*payload, _fingerprint(("MFX:SIM:HOLDOUT:FREEZE:V1", payload)))


def verify_holdout_freeze(freeze: SimHoldoutFreeze, window: SimHoldoutWindow,
                          report: SimValidationReport, study: SimWalkForwardStudy,
                          receipt: object, archive: SimM5Source, template: SimRollingRecipeTemplate,
                          plan: SimRollingWindowPlan, inputs: tuple[SimRollingEventInputs, ...],
                          evaluation_asof: datetime, design: SimWalkForwardPlan) -> SimHoldoutFreeze:
    expected = seal_holdout_freeze(window, report, study, receipt, archive, template, plan,
                                   inputs, evaluation_asof, design)
    if not _same_typed_receipt(freeze, expected):
        raise ValueError("P711_EXACT_FREEZE_MISMATCH")
    return expected


def _holdout_archive(window: SimHoldoutWindow, development: SimM5Source,
                     later: SimM5Source) -> str:
    if development.decision != window.frozen_at or later.decision != window.end:
        raise ValueError("P712_FIXED_HOLDOUT_CUTOFF")
    old, new = _seal_archive(development), _seal_archive(later)
    _require_archive_extension(old, new)
    if len(new.bars) <= len(old.bars) or new.bars[-1].key.bar_end_utc != window.end:
        raise ValueError("P712_HOLDOUT_ARCHIVE_INCOMPLETE")
    return new.source_sha256


def _holdout_plan(freeze: SimHoldoutFreeze, later: SimM5Source,
                  template: SimRollingRecipeTemplate, development_plan: SimRollingWindowPlan
                  ) -> SimRollingWindowPlan:
    expected = plan_rolling_windows(later, template, freeze.first_index, freeze.event_count,
                                    development_plan.stride)
    if (expected.cadence != development_plan.cadence
            or template.template_sha256 != freeze.template_sha256
            or development_plan.receipt_sha256 != freeze.development_plan_sha256
            or any(not freeze.window.start <= w.decision < freeze.window.end
                   for w in expected.windows)):
        raise ValueError("P713_FIXED_HOLDOUT_PLAN")
    old_ids = {w.event_id for w in development_plan.windows}
    if old_ids.intersection(w.event_id for w in expected.windows):
        raise ValueError("P713_REUSED_DEVELOPMENT_EVENT")
    return expected


def _holdout_design(freeze: SimHoldoutFreeze, design: SimWalkForwardPlan
                    ) -> SimWalkForwardPlan:
    if design.plan_sha256 != freeze.development_design_sha256:
        raise ValueError("P714_DEVELOPMENT_DESIGN_DRIFT")
    _check_design(freeze.window, design)
    final = SimWalkForwardWindow(design.windows[-1].train_start, freeze.window.frozen_at,
                                 freeze.window.start, freeze.window.end)
    return SimWalkForwardPlan(design.profile, (*design.windows, final), design.embargo_m5)


@dataclass(frozen=True, slots=True)
class SimHoldoutEvidence:
    freeze_sha256: str
    later_archive_sha256: str
    holdout_plan_sha256: str
    development_report: SimValidationReport
    holdout_report: SimValidationReport
    receipt_sha256: str
    action: str = "NO_SIGNAL"
    human_nonexposure_verified: bool = False
    market_oos_verified: bool = False
    release_ready: bool = False


def compute_holdout_evidence(freeze: SimHoldoutFreeze, window: SimHoldoutWindow,
                             report: SimValidationReport, study: SimWalkForwardStudy,
                             receipt: object, archive: SimM5Source, template: SimRollingRecipeTemplate,
                             plan: SimRollingWindowPlan, inputs: tuple[SimRollingEventInputs, ...],
                             evaluation_asof: datetime, design: SimWalkForwardPlan,
                             later: SimM5Source, holdout_inputs: tuple[SimRollingEventInputs, ...]
                             ) -> SimHoldoutEvidence:
    verified = verify_holdout_freeze(freeze, window, report, study, receipt, archive, template,
                                    plan, inputs, evaluation_asof, design)
    archive_sha = _holdout_archive(window, archive, later)
    holdout_plan = _holdout_plan(verified, later, template, plan)
    final_design = _holdout_design(verified, design)
    replay = replay_planned_rolling_schedule(later, template, holdout_plan, holdout_inputs)
    observed = compute_walk_forward_study(replay, later, template, holdout_plan, holdout_inputs,
                                          window.end, final_design)
    final_report = _report_verified(observed, final_design)
    identities = tuple((w.event_id, w.decision) for w in holdout_plan.windows)
    if (tuple((e.event_id, e.decision) for e in final_report.events) != identities
            or any(e.fold_index != len(design.windows) for e in final_report.events)
            or set(e.event_id for e in report.events).intersection(e.event_id for e in final_report.events)):
        raise ValueError("P715_EXACT_DISJOINT_HOLDOUT_CENSUS")
    payload = (verified.receipt_sha256, archive_sha, holdout_plan.receipt_sha256, report, final_report)
    return SimHoldoutEvidence(*payload, _fingerprint(("MFX:SIM:HOLDOUT:EVIDENCE:V1", payload)))


def verify_holdout_evidence(evidence: SimHoldoutEvidence, freeze: SimHoldoutFreeze,
                            window: SimHoldoutWindow, report: SimValidationReport,
                            study: SimWalkForwardStudy, receipt: object, archive: SimM5Source,
                            template: SimRollingRecipeTemplate, plan: SimRollingWindowPlan,
                            inputs: tuple[SimRollingEventInputs, ...], evaluation_asof: datetime,
                            design: SimWalkForwardPlan, later: SimM5Source,
                            holdout_inputs: tuple[SimRollingEventInputs, ...]) -> SimHoldoutEvidence:
    expected = compute_holdout_evidence(freeze, window, report, study, receipt, archive,
                                        template, plan, inputs, evaluation_asof, design,
                                        later, holdout_inputs)
    if not _same_typed_receipt(evidence, expected):
        raise ValueError("P716_EXACT_HOLDOUT_EVIDENCE_MISMATCH")
    return expected
