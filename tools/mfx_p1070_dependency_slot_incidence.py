"""Private physical-slot incidence and multiplicity evidence; no source authority."""
from collections import Counter, defaultdict
from tools.mfx_p980_civil_day_deficit import DAY, HOUR, H4
from tools.mfx_p1060_dependency_seal_burden import dependency_slot_burden


def slot_partition(deps, clocks, cutoff, step):
    """Exact private slot identities, reconciled to the accepted day-level custody."""
    expected = dependency_slot_burden(deps, clocks, cutoff, step)
    slots = {}
    for day, _, _ in deps:
        for i in range(DAY // step):
            stamp = day + i * step
            if stamp in slots:
                raise ValueError("P1070_DUPLICATE_SLOT")
            slots[stamp] = ("absent" if stamp not in clocks else
                            "visible" if clocks[stamp] <= cutoff else "later_sealed")
    counts = Counter(slots.values())
    if len(slots) != expected["expected"] or any(
            counts[k] != expected[k] for k in ("absent", "visible", "later_sealed")):
        raise ValueError("P1070_PARTITION_DRIFT")
    return slots


def fixed_slot_transition(before, after):
    """A fixed physical slot may clear late custody, never change archive existence."""
    if before.keys() != after.keys():
        raise ValueError("P1071_SLOT_IDENTITY_DRIFT")
    allowed = {("visible", "visible"): "visible",
               ("later_sealed", "later_sealed"): "still_late",
               ("later_sealed", "visible"): "cleared",
               ("absent", "absent"): "absent"}
    result = {}
    for stamp, state in before.items():
        pair = state, after[stamp]
        if pair not in allowed:
            raise ValueError("P1071_SLOT_TRANSITION_DRIFT")
        result[stamp] = allowed[pair]
    return result
