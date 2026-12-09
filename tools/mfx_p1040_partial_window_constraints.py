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

def directional_constraint(center, neighbor, reason):
    """A complete side supplies an exact extremum; partial sides only one-sided bounds."""
    if reason not in ("HIGH", "LOW"):
        raise ValueError("P1041_REASON")
    i = 1 if reason == "HIGH" else 2
    a, b = center[i], neighbor[i]
    if a is None or b is None:
        return "UNOBSERVED"
    strict = a > b if reason == "HIGH" else a < b
    if neighbor[0] and strict:
        return "PROVEN_STRICT"
    if center[0] and not strict:
        return "REFUTED_STRICT"
    return "UNRESOLVED"

def flank_constraint(center, neighbors, reason):
    if not neighbors:
        raise ValueError("P1042_EMPTY_FLANK")
    states = tuple(directional_constraint(center, row, reason) for row in neighbors)
    return ("REFUTED" if "REFUTED_STRICT" in states else
            "PROVEN" if all(s == "PROVEN_STRICT" for s in states) else "UNRESOLVED")

def directional_window(bounds, width, reason):
    if type(width) is not int or width not in (1,2) or len(bounds) != 2*width+1:
        raise ValueError("P1043_WINDOW")
    center = bounds[width]
    left = flank_constraint(center, bounds[:width], reason)
    right = flank_constraint(center, bounds[width+1:], reason)
    combined = ("REFUTED" if "REFUTED" in (left,right) else
                "PROVEN" if left == right == "PROVEN" else "UNRESOLVED")
    return (left,right,combined)

def window_constraints(bounds, width):
    """Directional geometry is not a qualified pivot, even if both bounds prove it."""
    high = directional_window(bounds,width,"HIGH")
    low = directional_window(bounds,width,"LOW")
    state = ("DUAL_PROVEN" if high[2] == low[2] == "PROVEN" else
             "HIGH_ONLY_PROVEN" if high[2] == "PROVEN" and low[2] == "REFUTED" else
             "LOW_ONLY_PROVEN" if low[2] == "PROVEN" and high[2] == "REFUTED" else
             "NEITHER_PROVEN" if high[2] == low[2] == "REFUTED" else "UNRESOLVED")
    return {"high":high,"low":low,"geometry":state}

def local_constraint_profile(index, window, width, cutoff, step):
    """Use only counterpart observations in the exact required closed-day window."""
    if type(width) is not int or width not in (1,2) or len(window) != 2*width+1:
        raise ValueError("P1045_WINDOW")
    if any(b.day-a.day != DAY for a,b in zip(window,window[1:])):
        raise ValueError("P1045_WINDOW")
    bounds = tuple(visible_day_bounds(index,r.day,cutoff,step) for r in window)
    out = window_constraints(bounds,width)
    out["complete_days"] = sum(b[0] for b in bounds)
    out["center_state"] = ("COMPLETE" if bounds[width][0] else
                           "UNOBSERVED" if bounds[width][1] is None else "PARTIAL")
    return out
