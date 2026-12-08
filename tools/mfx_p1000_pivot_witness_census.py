"""Private causal civil-day witness census; no source promotion or trade signal."""
from collections import Counter

from tools.mfx_p970_civil_day_evidence import visible_day_suffix
from tools.mfx_p990_daily_pivot_deficit import candidate_reasons


def candidate_windows(rows, width, *, cutoff):
    """Map each causal interior day to its immutable full window and reason."""
    suffix = visible_day_suffix(rows, cutoff=cutoff)
    return {suffix[i].day: (reason, suffix[i-width:i+width+1])
            for i, reason in candidate_reasons(suffix, width).items()}


def unique_candidates(rows, width, cutoffs):
    """Private unique-day inventory with exposure multiplicity, never future fill."""
    seen = {}
    counts = Counter()
    for cutoff in cutoffs:
        for day, witness in candidate_windows(rows, width, cutoff=cutoff).items():
            if day in seen and seen[day] != witness:
                raise ValueError("P1001_WITNESS_DRIFT")
            seen[day] = witness
            counts[day] += 1
    return seen, counts


def candidate_multiplicity(rows, width, cutoffs):
    seen, counts = unique_candidates(rows, width, cutoffs)
    unique, exposures = Counter(), Counter()
    for day, (reason, _) in seen.items():
        unique[reason] += 1
        exposures[reason] += counts[day]
    return {"unique_days": len(seen), "exposures": sum(counts.values()),
            "unique_reasons": dict(sorted(unique.items())),
            "exposure_reasons": dict(sorted(exposures.items())),
            "max_repetitions": max(counts.values(), default=0)}
