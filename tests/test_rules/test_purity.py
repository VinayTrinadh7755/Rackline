import ast
from pathlib import Path

RULES = Path(__file__).resolve().parents[2] / "rackline" / "rules"
PURE_MODULES = {"dataclasses", "datetime", "decimal", "types", "typing"}


def test_rules_import_only_pure_standard_library_and_each_other():
    modules = list(RULES.rglob("*.py"))
    assert modules
    for module in modules:
        tree = ast.parse(module.read_text(encoding="utf-8"), filename=str(module))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                assert all(alias.name.split(".")[0] in PURE_MODULES for alias in node.names), module
            elif isinstance(node, ast.ImportFrom) and not node.level:
                assert node.module and node.module.split(".")[0] in PURE_MODULES, module
            elif isinstance(node, ast.ImportFrom):
                assert node.level == 1, module
            elif isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
                assert node.func.id not in {"open", "__import__", "exec", "eval"}, module
