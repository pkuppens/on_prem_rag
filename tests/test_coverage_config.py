"""Guards on the coverage measurement itself: exclusion rules must not hide real code."""

import tomllib
from pathlib import Path

import coverage
import pytest
import yaml

PYPROJECT = Path(__file__).resolve().parents[1] / "pyproject.toml"


def excluded_lines(source: str, tmp_path: Path) -> list[int]:
    """Return the line numbers that the project's coverage configuration excludes from `source`."""
    module = tmp_path / "sample.py"
    module.write_text(source, encoding="utf-8")

    cov = coverage.Coverage(config_file=str(PYPROJECT), data_file=None)

    return cov.analysis2(str(module))[2]


@pytest.mark.parametrize(
    "source",
    [
        "def get_password_hash(password):\n    return password\n",
        "bypass = False\n",
        "passed = 1\n",
        "message = 'all tests pass'\n",
    ],
    ids=["password-function", "bypass-variable", "passed-variable", "pass-in-string"],
)
def test_coverage_exclusions_code_containing_pass_is_measured(source, tmp_path):
    """Code that merely contains the letters 'pass' counts towards coverage."""
    assert excluded_lines(source, tmp_path) == []


@pytest.mark.parametrize("statement", ["pass", "pass  # nothing to do"], ids=["bare", "with-comment"])
def test_coverage_exclusions_empty_pass_statement_is_excluded(statement, tmp_path):
    """A `pass` statement on its own line stays excluded."""
    source = f"try:\n    value = 1\nexcept ValueError:\n    {statement}\n"

    assert 4 in excluded_lines(source, tmp_path)


@pytest.mark.parametrize("source", ["src/backend", "streamlit_app"])
def test_coverage_measures_every_tested_application(source):
    """The backend and the Streamlit app both count, each guarded by a floor (#291)."""
    config = coverage.Coverage(config_file=str(PYPROJECT), data_file=None).config
    floors = tomllib.loads((PYPROJECT.parent / "coverage_floors.toml").read_text(encoding="utf-8"))["packages"]

    assert source in config.source
    assert source == "src/backend" or source in floors


def test_ci_unit_tests_measure_the_configured_sources():
    """CI passes a bare --cov, so it cannot narrow the sources in pyproject.toml (#291)."""
    workflow = yaml.safe_load((PYPROJECT.parent / ".github" / "workflows" / "python-ci.yml").read_text(encoding="utf-8"))
    commands = "\n".join(step.get("run", "") for step in workflow["jobs"]["test-unit"]["steps"])

    assert " --cov " in commands
    assert "--cov=" not in commands
