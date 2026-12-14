"""P1149 exact M5 archive-hour dependency overlap across retrospective clock blocks.

Only the fixed P233 precursor and P238 decision-clock dependencies are counted.
This is not a fitted purge/embargo policy, full model dependency graph or OOS proof.
"""
from datetime import timedelta

from mfx_research.p232_delayed_middle_pairs import (
    MAX_FULL_HOURS, middle_pair_clock_census, decision_clock_coverage,
)
from mfx_research.unified_modes import MfxMode, require_candidate_mode

_HOUR = timedelta(hours=1)


def clock_window_custody(commits, *, mode=MfxMode.RESEARCH):
    require_candidate_mode(mode)
    precursor = middle_pair_clock_census(commits, max_hours=MAX_FULL_HOURS)
    decisions = decision_clock_coverage(commits, max_hours=MAX_FULL_HOURS)
    joint = {i for i in precursor.private_eligible_indices if decisions[i].complete}
    clocks = tuple(dict.fromkeys(known for known, _ in commits))
    split = max(1, 2 * len(clocks) // 3) if clocks else 0
    calibration_clocks = set(clocks[:split])
    calibration, evaluation = [], []
    for i in sorted(joint):
        known, end = commits[i]
        before = {end - j * _HOUR for j in range(1, 5)}
        after = {e for k, e in commits[i:] if k == known}
        cohort = calibration if known in calibration_clocks else evaluation
        cohort.append((before, after))

    def union(rows, column):
        return set().union(*(row[column] for row in rows))

    a_pre, a_dec = union(calibration, 0), union(calibration, 1)
    b_pre, b_dec = union(evaluation, 0), union(evaluation, 1)
    a_all, b_all = a_pre | a_dec, b_pre | b_dec
    a_overlap = sum(bool((p | d) & b_all) for p, d in calibration)
    b_overlap = sum(bool((p | d) & a_all) for p, d in evaluation)
    return {
        "schema": "MFX_P1149_ARCHIVE_WINDOW_CUSTODY_V1",
        "decision_clock_blocks": len(clocks),
        "calibration_clock_blocks": split,
        "evaluation_clock_blocks": len(clocks) - split,
        "joint_setups": len(joint),
        "calibration_joint_setups": len(calibration),
        "evaluation_joint_setups": len(evaluation),
        "calibration_distinct_hours": len(a_all),
        "evaluation_distinct_hours": len(b_all),
        "shared_hours": len(a_all & b_all),
        "shared_precursor_hours": len(a_pre & b_pre),
        "calibration_decision_evaluation_precursor_hours": len(a_dec & b_pre),
        "calibration_precursor_evaluation_decision_hours": len(a_pre & b_dec),
        "shared_decision_hours": len(a_dec & b_dec),
        "calibration_setups_with_shared_hours": a_overlap,
        "evaluation_setups_with_shared_hours": b_overlap,
        "calibration_setups_without_shared_hours": len(calibration) - a_overlap,
        "evaluation_setups_without_shared_hours": len(evaluation) - b_overlap,
        "full_model_dependencies_assessed": False,
        "purge_policy_selected": False, "embargo_policy_selected": False,
        "independent_samples_inferred": False, "historical_oos_qualified": False,
        "parameter_selected": False, "source_admission": False,
        "may_publish_buy_sell": False, "may_trade": False, "action": "NO_SIGNAL",
    }
