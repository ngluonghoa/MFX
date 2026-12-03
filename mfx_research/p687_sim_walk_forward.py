"""P687: predeclared multi-fold synthetic study design, without fitting or real OOS authority."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta

from mfx_research.p527_sim_catalog_suite import _fingerprint
from mfx_research.p667_sim_multi_horizon_study import SimFixedHorizonProfile


def _m5_clock(value: datetime) -> None:
    if (type(value) is not datetime or value.utcoffset() != timedelta(0)
            or value.minute % 5 or value.second or value.microsecond):
        raise ValueError("P687_EXACT_UTC_M5_CLOCK")


@dataclass(frozen=True, slots=True)
class SimWalkForwardWindow:
    train_start: datetime
    train_end: datetime
    validation_start: datetime
    validation_end: datetime

    def __post_init__(self) -> None:
        for clock in (self.train_start, self.train_end,
                      self.validation_start, self.validation_end):
            _m5_clock(clock)
        if not self.train_start < self.train_end <= self.validation_start < self.validation_end:
            raise ValueError("P687_ORDERED_HALF_OPEN_WINDOWS")


@dataclass(frozen=True, slots=True)
class SimWalkForwardPlan:
    profile: SimFixedHorizonProfile
    windows: tuple[SimWalkForwardWindow, ...]
    embargo_m5: int

    def __post_init__(self) -> None:
        if type(self.profile) is not SimFixedHorizonProfile:
            raise TypeError("P687_EXACT_FIXED_PROFILE")
        if type(self.embargo_m5) is not int or not 0 <= self.embargo_m5 <= 2016:
            raise ValueError("P687_BOUNDED_EMBARGO")
        if type(self.windows) is not tuple or not 2 <= len(self.windows) <= 16:
            raise ValueError("P687_BOUNDED_FOLD_COUNT")
        if any(type(w) is not SimWalkForwardWindow for w in self.windows):
            raise TypeError("P687_EXACT_FOLD_WINDOW")
        horizon = timedelta(minutes=5 * self.profile.horizons[-1].m5_count)
        embargo = timedelta(minutes=5 * self.embargo_m5)
        for i, window in enumerate(self.windows):
            if (window.validation_start - window.train_end < embargo
                    or window.train_end - window.train_start <= horizon
                    or window.validation_end - window.validation_start <= horizon):
                raise ValueError("P687_FOLD_CAPACITY_OR_EMBARGO")
            if i:
                previous = self.windows[i-1]
                if (window.train_start < previous.train_start
                        or window.train_end <= previous.train_end
                        or window.validation_start < previous.validation_end):
                    raise ValueError("P687_FORWARD_NONOVERLAPPING_VALIDATION")

    @property
    def plan_sha256(self) -> str:
        return _fingerprint(("MFX:SIM:WALK:FORWARD:PLAN:V1",
                             self.profile.profile_sha256, self.windows, self.embargo_m5))


def _clock_partition(window: SimWalkForwardWindow, decision: datetime,
                     horizon_end: datetime) -> str:
    _m5_clock(decision)
    _m5_clock(horizon_end)
    if horizon_end <= decision:
        raise ValueError("P688_POSITIVE_HORIZON_REQUIRED")
    if window.train_start <= decision < window.train_end:
        return "TRAIN" if horizon_end <= window.train_end else "PURGED_TRAIN_BOUNDARY"
    if window.validation_start <= decision < window.validation_end:
        return ("VALIDATION" if horizon_end <= window.validation_end
                else "PURGED_VALIDATION_BOUNDARY")
    if window.train_end <= decision < window.validation_start:
        return "EMBARGO_OR_GAP"
    return "OUTSIDE"


def _causal_partition(window: SimWalkForwardWindow, decision: datetime,
                      horizon_end: datetime, status: str,
                      available_at: datetime | None) -> str:
    partition = _clock_partition(window, decision, horizon_end)
    if partition not in ("TRAIN", "VALIDATION"):
        return partition
    if status not in ("COMPLETE", "PENDING_HORIZON", "INCOMPLETE_REFERENCE",
                      "NOT_KNOWN_AT_EVALUATION"):
        raise ValueError("P689_UNKNOWN_PATH_STATUS")
    if status != "COMPLETE":
        if available_at is not None:
            raise ValueError("P689_UNRESOLVED_AVAILABILITY")
        return partition + "_UNRESOLVED"
    if (type(available_at) is not datetime or available_at.utcoffset() != timedelta(0)
            or available_at < horizon_end):
        raise ValueError("P689_EXACT_OUTCOME_AVAILABILITY")
    cutoff = window.train_end if partition == "TRAIN" else window.validation_end
    return partition if available_at <= cutoff else "PURGED_" + partition + "_LATE_KNOWLEDGE"
