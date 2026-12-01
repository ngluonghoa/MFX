"""P252: freeze the P249 profile through P251/P218 SIM lifecycle."""
from dataclasses import dataclass, field
from fractions import Fraction

from mfx_research.p218_sim_monitoring_lifecycle import (
    SimHTFPath, SimMonitoringOutcome, SimMonitoringReport, evaluate_sim_monitoring_lifecycle,
)
from mfx_research.p249_b2s2_sim_profile import read_shared_sim_profile
from mfx_research.p251_shared_structural_fold import (
    SharedStructuralFold, verify_shared_structural_fold,
)

VERSION = "MFX_P252_SHARED_SIM_LIFECYCLE_V1"


@dataclass(frozen=True, slots=True, repr=False)
class SharedSimLifecycle:
    profile_sha256: str
    structural: SharedStructuralFold = field(repr=False)
    monitoring: SimMonitoringReport = field(repr=False)

    def public_summary(self):
        return {
            **self.monitoring.public_summary(),
            "version": VERSION,
            "shared_profile_pinned": True,
            "expiry_m15_slots": 4,
            "persistent_idempotence_verified": False,
        }


def run_shared_sim_lifecycle(
    structural: SharedStructuralFold, paths: tuple[SimHTFPath, ...],
) -> SharedSimLifecycle:
    verify_shared_structural_fold(structural)
    profile = read_shared_sim_profile()
    result = evaluate_sim_monitoring_lifecycle(
        structural.receipt, paths, policy=profile.monitoring,
    )
    return SharedSimLifecycle(profile.fingerprint, structural, result)


def verify_shared_sim_lifecycle(value: SharedSimLifecycle) -> bool:
    if type(value) is not SharedSimLifecycle or type(value.monitoring) is not SimMonitoringReport:
        raise TypeError("P252_EXACT_SHARED_LIFECYCLE_REQUIRED")
    rebuilt = run_shared_sim_lifecycle(value.structural, value.monitoring.paths)
    if value != rebuilt:
        raise ValueError("P252_LIFECYCLE_OR_PROFILE_DRIFT")
    return True


@dataclass(frozen=True, slots=True, repr=False)
class MonitoringScenarioStats:
    planned: int
    retained: int
    unresolved: int
    certain_positive: int
    certain_negative: int
    sign_uncertain: int
    conditional_subset_lower_mean_r: Fraction | None = field(repr=False)
    conditional_subset_upper_mean_r: Fraction | None = field(repr=False)

    def public_counts(self):
        return {"planned": self.planned, "retained": self.retained,
                "unresolved": self.unresolved, "certain_positive": self.certain_positive,
                "certain_negative": self.certain_negative, "sign_uncertain": self.sign_uncertain,
                "realized_performance_verified": False}


def _scenario_stats(rows: tuple[SimMonitoringOutcome, ...]) -> MonitoringScenarioStats:
    """Summarize only already verified conditional lifecycle observations."""
    planned = tuple(r for r in rows if r.state != "NO_ACCEPTED_PLAN")
    retained = tuple(r for r in planned if r.lower_r is not None)
    low = tuple(Fraction(r.lower_r) for r in retained)
    high = tuple(Fraction(r.upper_r) for r in retained)
    n = len(retained)
    positive = sum(x > 0 for x in low)
    negative = sum(x < 0 for x in high)
    return MonitoringScenarioStats(
        len(planned), n, len(planned)-n, positive, negative, n-positive-negative,
        sum(low, Fraction()) / n if n else None,
        sum(high, Fraction()) / n if n else None)


def summarize_shared_lifecycle(lifecycle: SharedSimLifecycle):
    """Private conditional means, separate train/test; no actual fills or OOS."""
    verify_shared_sim_lifecycle(lifecycle)
    return (_scenario_stats(lifecycle.monitoring.train),
            _scenario_stats(lifecycle.monitoring.test))
