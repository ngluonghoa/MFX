"""Exact fixed-horizon burden regression witnesses."""
from unittest import TestCase
from test_mfx_p970_civil_day_evidence import START, H, source
from test_mfx_p990_daily_pivot_deficit import rows_for
from test_mfx_p1050_suffix_dependencies import clocks_for


class P1060Tests(TestCase):
    def test_partial_and_late_slots_count_independently(self):
        from tools.mfx_p1050_suffix_dependencies import dependency_days
        from tools.mfx_p1060_dependency_seal_burden import dependency_slot_burden
        rows = rows_for((13,14),(7,7))
        clocks = clocks_for(rows)
        del clocks[rows[0].day]
        cutoff = rows[1].day+24*H
        deps = dependency_days(tuple(r.day for r in rows),rows[1:],clocks,cutoff,H)
        self.assertEqual(dependency_slot_burden(deps,clocks,cutoff,H),
                         {"expected":48,"visible":23,"later_sealed":24,"absent":1})


