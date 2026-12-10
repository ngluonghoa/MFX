"""Regression witnesses for exact private dependency-slot incidence."""
from unittest import TestCase
from test_mfx_p970_civil_day_evidence import START, H


class P1070Tests(TestCase):
    def test_private_grid_preserves_absent_and_late_slot_identities(self):
        from tools.mfx_p1070_dependency_slot_incidence import slot_partition
        cutoff = START + 24 * H
        clocks = {START + i * 4 * H: START + (i + 1) * 4 * H for i in range(5)}
        clocks[START + 16 * H] = cutoff + H
        deps = ((START, "PARTIAL_ARCHIVE", None),)
        slots = slot_partition(deps, clocks, cutoff, 4 * H)
        self.assertEqual(len(slots), 6)
        self.assertEqual(slots[START + 16 * H], "later_sealed")
        self.assertEqual(slots[START + 20 * H], "absent")
        self.assertEqual(slots[START], "visible")
        with self.assertRaisesRegex(ValueError, "P1070_DUPLICATE_SLOT"):
            slot_partition(deps + deps, clocks, cutoff, 4 * H)
