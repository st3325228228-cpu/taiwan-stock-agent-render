"""Guard the dependency direction between layers.

domain  <- application  <- api
   ^            ^
   |            |
infrastructure (adapters only)

domain must not import application, infrastructure or api.
application must not import infrastructure or api (it depends on ports).
"""

from __future__ import annotations

import ast
from pathlib import Path

APP = Path(__file__).resolve().parents[1] / "app"
LAYERS = ("domain", "application", "infrastructure", "api")


def imported_modules(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    modules: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            modules.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            modules.add(node.module or "")
    return modules


def layer_files(layer: str) -> list[Path]:
    return sorted((APP / layer).rglob("*.py"))


def test_layers_exist():
    for layer in LAYERS:
        assert (APP / layer).is_dir(), f"missing layer directory: app/{layer}"


def test_domain_does_not_import_outer_layers():
    violations = []
    for path in layer_files("domain"):
        for module in imported_modules(path):
            if module.startswith("app.") and any(
                module.startswith(f"app.{outer}") for outer in ("application", "infrastructure", "api")
            ):
                violations.append(f"{path.relative_to(APP.parent)}: {module}")
    assert not violations, violations


def test_application_depends_on_ports_not_adapters():
    violations = []
    for path in layer_files("application"):
        for module in imported_modules(path):
            if module.startswith(("app.infrastructure", "app.api")):
                violations.append(f"{path.relative_to(APP.parent)}: {module}")
    assert not violations, violations


def test_domain_modules_are_io_free():
    """Domain code must not import network or database libraries."""
    banned = ("requests", "sqlite3", "yfinance", "openai", "flask")
    violations = []
    for path in layer_files("domain"):
        for module in imported_modules(path):
            root = module.split(".")[0]
            if root in banned:
                violations.append(f"{path.relative_to(APP.parent)}: {module}")
    assert not violations, violations
