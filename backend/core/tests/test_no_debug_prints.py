"""Application code reports through `logging`, never `print`.

A `print` in a view or graph node writes to the server's output on every
request, with no level, no timestamp and no way to switch it off. Management
commands are excluded: writing to the terminal is their job.
"""

from __future__ import annotations

import ast
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[2]
EXCLUDED = ("migrations", "management", "tests")


def _print_calls(path: Path) -> list[int]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    return [
        node.lineno
        for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id == "print"
    ]


def test_application_code_does_not_print():
    found = []
    for package in ("core", "agent"):
        for path in sorted((BACKEND / package).rglob("*.py")):
            if any(part in EXCLUDED for part in path.parts):
                continue
            found += [f"{path.relative_to(BACKEND)}:{line}" for line in _print_calls(path)]
    assert found == []
