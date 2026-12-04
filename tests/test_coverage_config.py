"""Guards on the coverage measurement itself: exclusion rules must not hide real code."""

from pathlib import Path

import coverage
import pytest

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
