"""Private causal civil-day witness census; no source promotion or trade signal."""
from tools.mfx_p970_civil_day_evidence import visible_day_suffix
from tools.mfx_p990_daily_pivot_deficit import candidate_reasons


def candidate_windows(rows, width, *, cutoff):
    """Map each causal interior day to its immutable full window and reason."""
    suffix = visible_day_suffix(rows, cutoff=cutoff)
    return {suffix[i].day: (reason, suffix[i-width:i+width+1])
            for i, reason in candidate_reasons(suffix, width).items()}
