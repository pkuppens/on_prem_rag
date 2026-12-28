"""Report which OpenSpec scenarios have tests.

A test claims a scenario with ``@pytest.mark.requirement("<capability>", "<scenario name>")``. The capability is the
folder name below ``openspec/specs/``; the scenario name is the text after ``#### Scenario:``. The marker may sit on a
test function, a test class or in ``pytestmark``. Test files are read, not imported. A frontend test claims a scenario
with a comment line ``// requirement: <capability> / <scenario name>`` in ``src/frontend/tests``.

Usage:
    uv run python scripts/requirement_trace.py

Exit status is 1 when a marker names a scenario that no spec has, or a spec repeats a scenario name. A scenario without a
test is reported, but does not fail the run. See docs/testing/TEST_STRATEGY.md.
"""

from __future__ import annotations

import argparse
import ast
import sys
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
_SCENARIO_HEADING = "#### Scenario:"


@dataclass(frozen=True)
class Reference:
    """One requirement marker found in a test file."""

    capability: str
    scenario: str
    location: str


@dataclass
class Trace:
    """Scenarios of the specs, matched with the markers of the tests."""

    scenarios: dict[tuple[str, str], list[str]]
    errors: list[str]

    @property
    def untested(self) -> list[tuple[str, str]]:
        return [key for key, locations in self.scenarios.items() if not locations]


def read_scenarios(specs_dir: Path) -> tuple[list[tuple[str, str]], list[str]]:
    """Return the (capability, scenario) pairs of all specs, and an error for each repeated name."""
    scenarios: list[tuple[str, str]] = []
    errors: list[str] = []
    for spec in sorted(specs_dir.glob("*/spec.md")):
        for line in spec.read_text(encoding="utf-8").splitlines():
            if not line.startswith(_SCENARIO_HEADING):
                continue
            key = (spec.parent.name, line.removeprefix(_SCENARIO_HEADING).strip())
            if key in scenarios:
                errors.append(f"{key[0]}: scenario name used twice: {key[1]!r}")
            else:
                scenarios.append(key)
    return scenarios, errors


def _is_requirement_marker(node: ast.AST) -> bool:
    return isinstance(node, ast.Call) and ast.unparse(node.func) == "pytest.mark.requirement"


def read_references(tests_dir: Path) -> tuple[list[Reference], list[str]]:
    """Return the requirement markers of all test files, and an error for each marker that cannot be read."""
    references: list[Reference] = []
    errors: list[str] = []
    for path in sorted(tests_dir.rglob("test_*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8-sig"), filename=str(path))
        for node in filter(_is_requirement_marker, ast.walk(tree)):
            location = f"{path.relative_to(tests_dir.parent).as_posix()}:{node.lineno}"
            values = [arg.value for arg in node.args if isinstance(arg, ast.Constant) and isinstance(arg.value, str)]
            if len(node.args) != 2 or len(values) != 2:
                errors.append(f"{location}: requirement marker needs two literal strings: capability and scenario name")
                continue
            references.append(Reference(values[0], values[1], location))
    return references, errors


def read_frontend_references(root: Path) -> list[Reference]:
    """Return the requirement comments of the frontend tests."""
    references: list[Reference] = []
    for path in sorted((root / "src" / "frontend" / "tests").rglob("*.spec.ts")):
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
            marker = line.strip().removeprefix("// requirement:")
            if marker != line.strip():
                capability, _, scenario = marker.partition("/")
                location = f"{path.relative_to(root).as_posix()}:{number}"
                references.append(Reference(capability.strip(), scenario.strip(), location))
    return references


def trace(root: Path = ROOT) -> Trace:
    """Match the scenarios under ``root/openspec/specs`` with the markers under ``root/tests``."""
    scenarios, spec_errors = read_scenarios(root / "openspec" / "specs")
    references, marker_errors = read_references(root / "tests")
    result = Trace(scenarios={key: [] for key in scenarios}, errors=spec_errors + marker_errors)
    for reference in references + read_frontend_references(root):
        key = (reference.capability, reference.scenario)
        if key in result.scenarios:
            result.scenarios[key].append(reference.location)
        else:
            result.errors.append(f"{reference.location}: no scenario {reference.scenario!r} in spec {reference.capability!r}")
    return result


def render(result: Trace) -> str:
    """Markdown report: totals per capability, then the scenarios without tests and the errors."""
    lines = ["## Requirement traceability", "", "| Capability | Scenarios | With tests |", "|---|---:|---:|"]
    for capability in dict.fromkeys(capability for capability, _ in result.scenarios):
        counts = [bool(locations) for (name, _), locations in result.scenarios.items() if name == capability]
        lines.append(f"| {capability} | {len(counts)} | {sum(counts)} |")
    lines += ["", "### Scenarios without tests", ""]
    lines += [f"- {capability}: {scenario}" for capability, scenario in result.untested] or ["None."]
    if result.errors:
        lines += ["", "### Errors", ""] + [f"- {error}" for error in result.errors]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Report which OpenSpec scenarios have tests.")
    parser.add_argument("--root", type=Path, default=ROOT, help="repository root")
    result = trace(parser.parse_args(argv).root)
    print(render(result))
    return 1 if result.errors else 0


if __name__ == "__main__":
    sys.exit(main())
