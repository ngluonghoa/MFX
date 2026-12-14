"""P1148 retrospective chronological split feasibility on original setup clocks.

No outcome inspection, fit, split optimization or claim of untouched OOS.
Shared D1 context is dependency exposure, not by itself evidence of leakage.
Only counts leave the private GET-only archive boundary.
"""
from mfx_research.p232_delayed_middle_pairs import (
    MAX_FULL_HOURS, middle_pair_clock_census, decision_clock_coverage,
)
from mfx_research.unified_modes import MfxMode, require_candidate_mode
from tools.mfx_p940_full_d1_joint import M15, d1_state, vintage_pairs
from tools.mfx_p1144_option_b_ordinal_research import _ordinal_profile


def chronological_vintage_custody(commits, history, *, mode=MfxMode.RESEARCH):
    require_candidate_mode(mode)
    census = middle_pair_clock_census(commits, max_hours=MAX_FULL_HOURS)
    decisions = decision_clock_coverage(commits, max_hours=MAX_FULL_HOURS)
    pairs = vintage_pairs(commits, history)
    joint = {i for i in census.private_eligible_indices if decisions[i].complete}
    clocks = tuple(dict.fromkeys(known for known, _ in commits))
    # Fixed descriptive 2/3 clock-block comparison, never split a catch-up
    # decision timestamp across cohorts or optimize the split on outcomes.
    n_train = max(1, 2 * len(clocks) // 3) if clocks else 0
    train_clocks = set(clocks[:n_train])
    train, test = [], []
    for i, ((known, end), (snapshot, _)) in enumerate(zip(commits, pairs)):
        cohort = train if known in train_clocks else test
        fresh = d1_state(snapshot, cutoff=end-3*M15) == "VINTAGE_PRESENT_CALENDAR_UNQUALIFIED"
        cohort.append((i in joint, snapshot, fresh))

    def support(rows):
        return ({s.identity for _, s, _ in rows if s is not None},
                {r.native_open_label for _, s, _ in rows if s is not None for r in s.rows},
                {(r.native_open_label, r.sha256()) for _, s, _ in rows if s is not None for r in s.rows})

    train_ids, train_labels, train_variants = support(train)
    test_ids, test_labels, test_variants = support(test)

    def summary(rows):
        ids, labels, variants = support(rows)
        return {
            "setups": len(rows), "joint_clock_setups": sum(j for j, _, _ in rows),
            "visible_vintage_setups": sum(s is not None for _, s, _ in rows),
            "distinct_vintages": len(ids), "distinct_labels": len(labels),
            "distinct_label_variants": len(variants),
            "fresh_ordinal_capacity_joint": {
                str(w): sum(j and fresh and _ordinal_profile(s, w)[0]
                            for j, s, fresh in rows) for w in (1, 2)},
        }

    reused_vintage = reused_label = reused_variant = 0
    for _, snap, _ in test:
        if snap is None:
            continue
        reused_vintage += int(snap.identity in train_ids)
        reused_label += int(any(r.native_open_label in train_labels for r in snap.rows))
        reused_variant += int(any((r.native_open_label, r.sha256()) in train_variants
                                  for r in snap.rows))
    a, b = summary(train), summary(test)
    if (a["setups"] + b["setups"] != len(commits)
            or a["joint_clock_setups"] + b["joint_clock_setups"] != len(joint)
            or not 0 <= reused_vintage <= reused_variant <= reused_label <= b["visible_vintage_setups"]
            or (n_train < len(clocks) and not train_clocks
                or len(train_clocks) != n_train)):
        raise ValueError("P1148_CHRONOLOGICAL_DENOMINATOR")
    return {
        "schema": "MFX_P1148_RETROSPECTIVE_CUSTODY_V1",
        "decision_clock_blocks": len(clocks), "calibration_clock_blocks": n_train,
        "evaluation_clock_blocks": len(clocks)-n_train,
        "calibration": a, "evaluation": b,
        "shared_vintages": len(train_ids & test_ids),
        "shared_labels": len(train_labels & test_labels),
        "shared_label_variants": len(train_variants & test_variants),
        "evaluation_setups_reusing_calibration_vintage": reused_vintage,
        "evaluation_setups_reusing_calibration_label": reused_label,
        "evaluation_setups_reusing_calibration_variant": reused_variant,
        "split_uses_outcomes": False, "split_policy_selected": False,
        "context_reuse_proves_leakage": False, "untouched_oos_claimed": False,
        "independent_samples_inferred": False, "outcomes_evaluated": False,
        "historical_oos_qualified": False, "parameter_selected": False,
        "source_admission": False, "may_publish_buy_sell": False,
        "may_trade": False, "action": "NO_SIGNAL",
    }


def reconcile_ordinal_capacity(report, ordinal):
    for w in ("1", "2"):
        states = ordinal["widths"][w]["m5_joint"]
        expected = sum(states[k] for k in ("D1_MIXED_OR_EQUAL", "H4_UNKNOWN", "ALIGNED", "OPPOSED"))
        actual = sum(report[k]["fresh_ordinal_capacity_joint"][w]
                     for k in ("calibration", "evaluation"))
        if actual != expected:
            raise ValueError("P1148_ORDINAL_CAPACITY_DRIFT")
    if sum(report[k]["joint_clock_setups"] for k in ("calibration", "evaluation")) != ordinal["m5_joint_setups"]:
        raise ValueError("P1148_ORDINAL_CAPACITY_DRIFT")
