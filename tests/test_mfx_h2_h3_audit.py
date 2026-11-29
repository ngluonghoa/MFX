"""Hermetic H2/H3 tests: synthetic files only, never import market code."""
import ast
import json
from pathlib import Path
import tempfile
import unittest

from tools.mfx_h2_architecture_audit import analyze, import_targets, cycles, PACKAGES, SCOPE, type_checking_import_nodes
from tools.mfx_h3_deep_module_review import analyze_deep, render_matrix, _functions, _duplicates


class TestH2H3(unittest.TestCase):
    def fixture(self, root, extras=None):
        files = {directory + "/__init__.py": "" for directory in PACKAGES.values()}
        files["src/forex_trading/core.py"] = "def value():\n    return 1\n"
        files["mfx_research/review.py"] = "from forex_trading.core import value\n"
        files["mfx_cache/cache.py"] = "from forex_trading import core\n"
        files.update(extras or {})
        for name, source in files.items():
            p = root / name
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(source, encoding="utf-8")
        (root / "tests").mkdir()
        (root / "tests/test_synthetic.py").write_text(
            "from mfx_research.review import value\n", encoding="utf-8")
        (root / "docs").mkdir()
        (root / SCOPE).write_text(json.dumps({"schema": "mfx.h2.scope.v1",
            "paths": sorted(files)}), encoding="utf-8")

    def test_inventory_all_packages_and_static_test_refs(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self.fixture(root)
            r = analyze(root)
            self.assertTrue(r["passes_static_gate"])
            self.assertEqual(r["source_module_count"], 6)
            row = next(m for m in r["modules"] if m["module"] == "mfx_research.review")
            self.assertEqual(row["direct_test_files"], ["tests/test_synthetic.py"])
            self.assertFalse(r["source_authorized"])

    def test_scope_drift_is_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self.fixture(root)
            (root / "mfx_cache/new.py").write_text("", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "H2_EXACT_MODULE_SCOPE_DRIFT"):
                analyze(root)

    def test_missing_module_is_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self.fixture(root)
            (root / "mfx_cache/cache.py").unlink()
            with self.assertRaisesRegex(ValueError, "H2_EXACT_MODULE_SCOPE_DRIFT"):
                analyze(root)

    def test_reverse_dependency_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self.fixture(root, {"src/forex_trading/core.py": "import mfx_cache.cache\n"})
            r = analyze(root)
            self.assertFalse(r["passes_static_gate"])
            self.assertTrue(any(x.startswith("CORE_IMPORTS_INFRASTRUCTURE") for x in r["violations"]))

    def test_nested_function_import_detected(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self.fixture(root, {"src/forex_trading/core.py": "def f():\n    import requests\n"})
            self.assertFalse(analyze(root)["passes_static_gate"])

    def test_unresolved_relative_and_absolute(self):
        known = {"forex_trading.core", "forex_trading.__init__"}
        tree = ast.parse("from .missing import x\nimport forex_trading.other\n")
        self.assertEqual(import_targets(tree, "forex_trading.core", known)[2],
                         {"forex_trading.missing", "forex_trading.other"})

    def test_cycle_detection(self):
        self.assertEqual(cycles({"a": {"b"}, "b": {"a"}}), (("a", "b", "a"),))
        self.assertEqual(cycles({"a": {"b"}, "b": set()}), ())

    def test_package_qualified_names_not_collapsed(self):
        known = {"forex_trading.core", "mfx_cache.core", "mfx_cache.__init__"}
        a, _, bad = import_targets(ast.parse("from mfx_cache import core"),
                                   "forex_trading.core", known)
        self.assertEqual(a, {"mfx_cache.core"})
        self.assertFalse(bad)

    def test_h3_is_provisional_and_deterministic(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self.fixture(root, {"mfx_cache/cache.py": "def f():\n    try:\n        return 1\n    except:\n        pass\n"})
            r = analyze_deep(root)
            item = next(m for m in r["modules"] if m["module"] == "mfx_cache.cache")
            self.assertEqual(item["provisional_action"], "IMPROVE")
            self.assertIn("BARE_EXCEPT", item["risk_flags"])
            self.assertIn("SILENT_EXCEPT", item["risk_flags"])
            self.assertFalse(item["replacement_authorized"])
            self.assertEqual(render_matrix(r), render_matrix(analyze_deep(root)))

    def test_nested_functions_not_double_counted(self):
        f = _functions(ast.parse("def outer():\n    def inner():\n        if True:\n            return 1\n    return inner\n"))
        self.assertEqual({x["name"]: x["branch_score"] for x in f},
                         {"outer.inner": 2, "outer": 1})

    def test_duplicate_ast_detected(self):
        source = "def f():\n" + "".join("    x = 1\n" for _ in range(9))
        self.assertEqual(len(_duplicates({"a": ast.parse(source), "b": ast.parse(source)})), 1)

    def test_h3_preserves_h2_violation(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self.fixture(root, {"src/forex_trading/core.py": "import requests\n"})
            self.assertFalse(analyze_deep(root)["passes_architecture_gate"])

    def test_type_checking_cycle_kept_as_static_advisory(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self.fixture(root, {
                "mfx_research/review.py": "from typing import TYPE_CHECKING\nif TYPE_CHECKING:\n    from mfx_cache import cache\n",
                "mfx_cache/cache.py": "from mfx_research import review\n"})
            report = analyze(root)
            self.assertTrue(report["passes_static_gate"])
            self.assertEqual(len(report["type_only_cycle_warnings"]), 1)
            self.assertEqual(len(report["static_cycle_paths"]), 1)
            module = next(m for m in report["modules"] if m["module"] == "mfx_research.review")
            self.assertEqual(module["type_only_imports"], ["mfx_cache.cache"])
            self.assertEqual(module["runtime_imports"], [])

    def test_runtime_cycle_remains_blocked(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self.fixture(root, {
                "mfx_research/review.py": "from mfx_cache import cache\n",
                "mfx_cache/cache.py": "from mfx_research import review\n"})
            report = analyze(root)
            self.assertFalse(report["passes_static_gate"])
            self.assertTrue(any(v.startswith("IMPORT_CYCLE:") for v in report["violations"]))
            self.assertEqual(report["type_only_cycle_warnings"], [])

    def test_shadowed_or_unknown_type_checking_not_exempt(self):
        for prefix in ("", "from typing import TYPE_CHECKING\nTYPE_CHECKING = True\n",
                       "from typing import TYPE_CHECKING\nimport other as TYPE_CHECKING\n"):
            tree = ast.parse(prefix + "if TYPE_CHECKING:\n    import mfx_cache.cache\n")
            self.assertFalse(type_checking_import_nodes(tree))

    def test_type_only_edges_still_block_core_boundary(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self.fixture(root, {"src/forex_trading/core.py":
                "from typing import TYPE_CHECKING\nif TYPE_CHECKING:\n    import mfx_cache.cache\n"})
            self.assertFalse(analyze(root)["passes_static_gate"])
