"""Exact graph diagnostic taxonomy without exposing private source values."""
import ast
from pathlib import Path
from unittest import TestCase

from tools import mfx_p1100_graph_resilience as resilience
from tools import mfx_p1110_graph_quotient as quotient
from tools import mfx_p1120_cross_width_coupling as coupling
from tools import mfx_p1130_bridge_blocks as blocks
from tools.mfx_p970_civil_day_evidence import _DIAGNOSTIC_CODES, _safe_failure


class P1140Tests(TestCase):
    def test_graph_failure_codes_are_complete_and_private_payloads_stay_redacted(self):
        modules = (resilience, quotient, coupling, blocks)
        expected = {
            "P1105_NEGATIVE_CYCLE_RANK",
            "P1107_KIND_GRID",
            "P1108_TOPOLOGY_DRIFT",
            "P1111_INCOMPLETE_BLOCK",
            "P1115_CYCLE_RANK",
            "P1116_KIND_GRID",
            "P1117_TYPED_BLOCK_DRIFT",
            "P1118_TOPOLOGY_DRIFT",
            "P1118_COMPONENT_DRIFT",
            "P1125_COMPONENT_DRIFT",
            "P1127_COHORT_DRIFT",
            "P1128_COHORT_TOPOLOGY_DRIFT",
            "P1132_BLOCK_RANK", "P1133_BRIDGE_FOREST_DRIFT", "P1134_CUT_DRIFT",
            "P1137_KIND_GRID", "P1138_COHORT_DRIFT", "P1138_RESILIENCE_DRIFT",
        }
        actual = set()
        for module in modules:
            syntax = ast.parse(Path(module.__file__).read_text(encoding="utf-8"))
            for node in ast.walk(syntax):
                if (isinstance(node, ast.Raise) and isinstance(node.exc, ast.Call)
                        and isinstance(node.exc.func, ast.Name)
                        and node.exc.func.id in ("ValueError", "RuntimeError")
                        and len(node.exc.args) == 1
                        and isinstance(node.exc.args[0], ast.Constant)
                        and isinstance(node.exc.args[0].value, str)):
                    actual.add(node.exc.args[0].value)
        self.assertEqual(actual, expected)
        self.assertLessEqual(actual, _DIAGNOSTIC_CODES)

        cases = (
            (lambda: resilience.node_kind_membership({}), "GRAPH_RESILIENCE", "P1107_KIND_GRID"),
            (lambda: quotient.typed_neighborhoods({}), "GRAPH_QUOTIENT", "P1116_KIND_GRID"),
            (lambda: coupling.union_cohort_retention(set(), set(), {(1, "private")}, set()),
             "CROSS_WIDTH_COUPLING", "P1127_COHORT_DRIFT"),
            (lambda: blocks.bridge_kind_profile({}), "BRIDGE_BLOCKS", "P1137_KIND_GRID"),
        )
        for call, stage, code in cases:
            with self.subTest(code=code):
                try:
                    call()
                except ValueError as exc:
                    self.assertEqual(_safe_failure(exc, "ARCHIVE"),
                                     f"P979_CIVIL_DAY_AUDIT_FAILED_CLOSED:{stage}:{code}")
                else:
                    self.fail("expected fail-closed error")
        for value in ("P1107_KIND_GRID:private-source-value", "private-source-value"):
            self.assertEqual(_safe_failure(ValueError(value), "ARCHIVE"),
                             "P979_CIVIL_DAY_AUDIT_FAILED_CLOSED:ARCHIVE:UNCLASSIFIED")
        self.assertEqual(_safe_failure(ValueError("P1107_KIND_GRID", "private"), "ARCHIVE"),
                         "P979_CIVIL_DAY_AUDIT_FAILED_CLOSED:ARCHIVE:UNCLASSIFIED")
