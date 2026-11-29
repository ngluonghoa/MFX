"""H2: offline static inventory of all three MFX domain packages, no imports/execution."""
from __future__ import annotations

import argparse
import ast
from collections import defaultdict
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
PACKAGES = {"forex_trading": "src/forex_trading", "mfx_research": "mfx_research",
            "mfx_cache": "mfx_cache"}
SCOPE = "docs/MFX_H2_MODULE_SCOPE.json"
CORE_FORBIDDEN = {"mfx_research", "mfx_cache", "tools", "requests", "httpx",
                  "googleapiclient", "boto3", "sqlite3"}


def source_files(root):
    files = {}
    for package, directory in PACKAGES.items():
        folder = root / directory
        if not folder.is_dir() or folder.is_symlink():
            raise ValueError("H2_PACKAGE_MISSING:" + package)
        for file in sorted(folder.rglob("*.py")):
            if not file.is_file() or any(p.is_symlink() for p in
                    (file, *[p for p in file.parents if p != root and root in p.parents])):
                raise ValueError("H2_UNSAFE_SOURCE:" + file.name)
            rel = file.relative_to(folder).with_suffix("")
            name = ".".join((package, *rel.parts))
            files[name] = file
        if package + ".__init__" not in files:
            raise ValueError("H2_INIT_MISSING:" + package)
    return files


def type_checking_import_nodes(tree):
    """Only a direct module-level typing.TYPE_CHECKING binding, never a guessed guard.

    Retain these imports in the full architecture graph; separate runtime graph
    only for the proven, unshadowed imported typing constant.
    """
    binding = [node for node in tree.body
               if isinstance(node, ast.ImportFrom) and node.level == 0
               and node.module == "typing"
               and any(a.name == "TYPE_CHECKING" and a.asname is None for a in node.names)]
    if len(binding) != 1:
        return set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Name) and node.id == "TYPE_CHECKING" and not isinstance(node.ctx, ast.Load):
            return set()
        if isinstance(node, ast.arg) and node.arg == "TYPE_CHECKING":
            return set()
        if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == "TYPE_CHECKING":
            return set()
        if isinstance(node, (ast.Import, ast.ImportFrom)) and node is not binding[0]:
            if any((a.asname or a.name.split(".")[0]) == "TYPE_CHECKING" for a in node.names):
                return set()
        if isinstance(node, ast.ExceptHandler) and node.name == "TYPE_CHECKING":
            return set()
        if isinstance(node, (ast.MatchAs, ast.MatchStar)) and node.name == "TYPE_CHECKING":
            return set()
        if isinstance(node, ast.MatchMapping) and node.rest == "TYPE_CHECKING":
            return set()
    result = set()
    for node in tree.body:
        if (isinstance(node, ast.If) and node.lineno > binding[0].lineno
                and isinstance(node.test, ast.Name) and node.test.id == "TYPE_CHECKING"):
            for statement in node.body:
                result.update(n for n in ast.walk(statement) if isinstance(n, (ast.Import, ast.ImportFrom)))
    return result


def import_targets(tree, current, known, skip=()):
    internal, external, unresolved = set(), set(), set()

    def resolve(target, optional=False):
        root = target.split(".")[0]
        if root not in PACKAGES:
            external.add(root)
        elif target in known:
            internal.add(target)
        elif target + ".__init__" in known:
            internal.add(target + ".__init__")
        elif not optional:
            unresolved.add(target)

    for node in ast.walk(tree):
        if node in skip:
            continue
        if isinstance(node, ast.Import):
            for alias in node.names:
                resolve(alias.name)
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                parts = current.split(".")[:-1]
                if not parts or node.level > len(parts):
                    unresolved.add("relative-level:" + str(node.level))
                    continue
                prefix = ".".join(parts[:len(parts) - node.level + 1])
                target = prefix + ("." + node.module if node.module else "")
            else:
                target = node.module or ""
            if not target:
                continue
            # A from-import may import a module or a re-exported symbol. For
            # packages, map actual submodules where known; avoid inventing edges.
            if target in known:
                resolve(target)
            elif target + ".__init__" in known:
                mapped = False
                for alias in node.names:
                    candidate = target + "." + alias.name
                    if candidate in known or candidate + ".__init__" in known:
                        resolve(candidate)
                        mapped = True
                if not mapped and current != target + ".__init__":
                    resolve(target)
            else:
                resolve(target)
    return internal, external, unresolved


def cycles(edges):
    visited, active, found = set(), [], set()

    def visit(name):
        if name in active:
            found.add(tuple(active[active.index(name):] + [name]))
            return
        if name in visited:
            return
        active.append(name)
        for child in sorted(edges[name]):
            if child in edges:
                visit(child)
        active.pop()
        visited.add(name)

    for name in sorted(edges):
        visit(name)
    return tuple(sorted(found))


def analyze(root=ROOT):
    files = source_files(root)
    expected = json.loads((root / SCOPE).read_text(encoding="utf-8"))
    actual = sorted(p.relative_to(root).as_posix() for p in files.values())
    if (expected.get("schema") != "mfx.h2.scope.v1" or
            expected.get("paths") != actual):
        raise ValueError("H2_EXACT_MODULE_SCOPE_DRIFT")
    known = set(files)
    tests = sorted((root / "tests").rglob("test_*.py"))
    if not tests:
        raise ValueError("H2_TEST_SCOPE_EMPTY")
    refs = defaultdict(set)
    for p in tests:
        if p.is_symlink():
            raise ValueError("H2_UNSAFE_TEST:" + p.name)
        parsed = ast.parse(p.read_text(encoding="utf-8"), filename=p.name)
        internal, _, _ = import_targets(parsed, "tests." + p.stem, known)
        for name in internal:
            refs[name].add(p.relative_to(root).as_posix())
    modules, violations, deps, runtime_deps = [], [], {}, {}
    for name, path in sorted(files.items()):
        source = path.read_text(encoding="utf-8")
        parsed = ast.parse(source, filename=path.name)
        internal, external, unresolved = import_targets(parsed, name, known)
        deps[name] = internal
        runtime, _, _ = import_targets(parsed, name, known, type_checking_import_nodes(parsed))
        runtime_deps[name] = runtime
        if unresolved:
            violations.append("UNRESOLVED_IMPORT:" + name + ":" + ",".join(sorted(unresolved)))
        owner = name.split(".")[0]
        if owner == "forex_trading":
            leak = sorted({x for x in external | internal if x.split(".")[0] in CORE_FORBIDDEN})
            if leak:
                violations.append("CORE_IMPORTS_INFRASTRUCTURE:" + name + ":" + ",".join(leak))
        modules.append({"module": name, "path": path.relative_to(root).as_posix(),
                        "owner": owner, "lines": len(source.splitlines()),
                        "internal_imports": sorted(internal), "runtime_imports": sorted(runtime),
                        "type_only_imports": sorted(internal - runtime), "external_imports": sorted(external),
                        "direct_test_files": sorted(refs[name])})
    runtime_cycles = cycles(runtime_deps)
    static_cycles = cycles(deps)
    for loop in runtime_cycles:
        violations.append("IMPORT_CYCLE:" + "->".join(loop))
    type_cycles = ["->".join(loop) for loop in static_cycles if loop not in runtime_cycles]
    consumers = defaultdict(list)
    for name, imports in deps.items():
        for child in imports:
            consumers[child].append(name)
    return {"schema": "mfx.h2.architecture.inventory.v1",
            "scope": "offline_static_ast_not_runtime_coverage",
            "source_module_count": len(modules), "test_file_count": len(tests),
            "missing_direct_test_modules": [m["module"] for m in modules
                if not m["direct_test_files"] and not m["module"].endswith(".__init__")],
            "high_fan_in": [{"module": name, "consumer_count": len(v), "consumers": sorted(v)}
                for name, v in sorted(consumers.items(), key=lambda x: (-len(x[1]), x[0]))[:12]],
            "modules": modules, "violations": sorted(violations),
            "static_cycle_paths": ["->".join(loop) for loop in static_cycles],
            "type_only_cycle_warnings": type_cycles,
            "passes_static_gate": not violations, "source_authorized": False,
            "runtime_release_approved": False, "backtest_oos_verified": False}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--json-out", type=Path)
    args = parser.parse_args(argv)
    report = analyze()
    if args.json_out:
        args.json_out.write_text(json.dumps(report, sort_keys=True, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({k: report[k] for k in ("schema", "source_module_count", "test_file_count",
        "missing_direct_test_modules", "high_fan_in", "violations", "type_only_cycle_warnings", "passes_static_gate")}, sort_keys=True))
    return int(args.check and bool(report["violations"]))


if __name__ == "__main__":
    sys.exit(main())
