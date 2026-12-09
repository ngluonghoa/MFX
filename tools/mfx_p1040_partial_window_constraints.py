"""Private partial-window constraint research, never a pivot or source admission."""
from tools.mfx_p980_civil_day_deficit import DAY
from tools.mfx_p1030_partial_price_evidence import observed_envelope


def visible_day_bounds(index, day, cutoff, step):
    """Only sealed observed extrema, independent of eventual missing slots."""
    from tools.mfx_p980_civil_day_deficit import day_occupancy
    occupancy = day_occupancy({k: v[0] for k, v in index.items()}, day, cutoff, step)
    obs = observed_envelope(index, day, cutoff, step, DAY//step)
    if obs["count"] != occupancy["visible"]:
        raise ValueError("P1040_COUNT_DRIFT")
    return (obs["count"] == occupancy["expected"], obs["high"], obs["low"])
