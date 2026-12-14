"""P1162 compare sampled and excluded original-clock joint setup custody."""
from collections import Counter

from mfx_research.p232_delayed_middle_pairs import (
    MAX_FULL_HOURS, MAX_SAMPLE, middle_pair_clock_census, decision_clock_coverage,
)
from mfx_research.unified_modes import MfxMode, require_candidate_mode
from tools.mfx_p940_full_d1_joint import M15, d1_state, vintage_pairs
from tools.mfx_p1144_option_b_ordinal_research import _ordinal_profile


def buffer_sample_custody(commits, history, selected, *, mode=MfxMode.RESEARCH):
    require_candidate_mode(mode)
    census = middle_pair_clock_census(commits, max_hours=MAX_FULL_HOURS)
    decisions = decision_clock_coverage(commits, max_hours=MAX_FULL_HOURS)
    joint = tuple(i for i in census.private_eligible_indices if decisions[i].complete)
    if type(selected) is not tuple or selected != joint[-MAX_SAMPLE:]:
        raise ValueError("P1146_BUFFER_DENOMINATOR")
    pairs = vintage_pairs(commits, history)

    def summarize(indices):
        states = Counter()
        capacities = Counter()
        clocks = set()
        vintages = set()
        for i in indices:
            decision, end = commits[i]
            snapshot = pairs[i][0]
            state = d1_state(snapshot, cutoff=end - 3 * M15)
            states[state] += 1
            clocks.add(decision)
            if snapshot is not None:
                vintages.add(snapshot.identity)
            for w in (1, 2):
                if state == "VINTAGE_PRESENT_CALENDAR_UNQUALIFIED" and _ordinal_profile(snapshot, w)[0]:
                    capacities[str(w)] += 1
        return {"setups": len(indices), "decision_clock_blocks": len(clocks),
                "distinct_vintages": len(vintages), "d1_states": dict(sorted(states.items())),
                "fresh_capacity": {str(w): capacities[str(w)] for w in (1, 2)}}

    sampled = set(selected)
    excluded = tuple(i for i in joint if i not in sampled)
    return {"schema": "MFX_P1162_BUFFER_SAMPLE_CUSTODY_V1",
            "full_joint": summarize(joint), "sampled": summarize(selected),
            "excluded": summarize(excluded),
            "selection_uses_prices_or_outcomes": False,
            "independent_samples_inferred": False,
            "historical_oos_qualified": False, "source_admission": False,
            "may_trade": False, "may_publish_buy_sell": False, "action": "NO_SIGNAL"}
