from __future__ import annotations

import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def imported_modules(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    modules: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            modules.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            modules.add(node.module)
    return modules


def test_application_and_domain_do_not_import_concrete_adapters():
    offenders = []
    for folder in (ROOT / "repo_atlas" / "app", ROOT / "repo_atlas" / "domain"):
        for path in folder.glob("*.py"):
            for module in imported_modules(path):
                if module == "repo_atlas.adapters" or module.startswith("repo_atlas.adapters."):
                    offenders.append(f"{path.relative_to(ROOT)} -> {module}")
    assert offenders == []


def test_ports_do_not_import_adapters_or_application_services():
    offenders = []
    for path in (ROOT / "repo_atlas" / "ports").glob("*.py"):
        for module in imported_modules(path):
            if module.startswith(("repo_atlas.adapters", "repo_atlas.app", "repo_atlas.iface")):
                offenders.append(f"{path.relative_to(ROOT)} -> {module}")
    assert offenders == []
