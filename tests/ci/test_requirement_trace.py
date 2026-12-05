"""Tests for the report that traces OpenSpec scenarios to tests (#273)."""

from pathlib import Path

import pytest

from scripts.requirement_trace import main, trace

SPEC = """# demo Specification

### Requirement: Greeting

#### Scenario: Known name

#### Scenario: Unknown name
"""


@pytest.fixture
def project(tmp_path: Path):
    """A repository root with one spec; call the result with the source of one test file."""
    spec = tmp_path / "openspec" / "specs" / "demo" / "spec.md"
    spec.parent.mkdir(parents=True)
    spec.write_text(SPEC, encoding="utf-8")
    (tmp_path / "tests").mkdir()

    def write(source: str) -> Path:
        (tmp_path / "tests" / "test_demo.py").write_text(f"import pytest\n{source}", encoding="utf-8")
        return tmp_path

    return write


def test_scenario_without_a_test_is_reported_but_does_not_fail(project, capsys):
    root = project('@pytest.mark.requirement("demo", "Known name")\ndef test_known(): ...\n')

    assert main(["--root", str(root)]) == 0

    report = capsys.readouterr().out
    assert "| demo | 2 | 1 |" in report
    assert "- demo: Unknown name" in report
    assert "- demo: Known name" not in report


@pytest.mark.parametrize(
    "source",
    [
        '@pytest.mark.requirement("demo", "Unknown name")\nclass TestDemo: ...\n',
        'pytestmark = pytest.mark.requirement("demo", "Unknown name")\n',
        'pytestmark = [pytest.mark.requirement("demo", "Unknown name")]\n',
    ],
    ids=["class", "module", "module-list"],
)
def test_marker_on_a_class_or_module_counts(project, source):
    assert ("demo", "Unknown name") not in trace(project(source)).untested


@pytest.mark.parametrize(
    ("marker", "message"),
    [
        ('"demo", "Renamed scenario"', "no scenario 'Renamed scenario'"),
        ('"other", "Known name"', "no scenario 'Known name' in spec 'other'"),
        ('"demo"', "needs two literal strings"),
        ('"demo", NAME', "needs two literal strings"),
    ],
)
def test_marker_that_matches_no_scenario_fails_the_run(project, capsys, marker, message):
    root = project(f'NAME = "Known name"\n@pytest.mark.requirement({marker})\ndef test_demo(): ...\n')

    assert main(["--root", str(root)]) == 1
    assert message in capsys.readouterr().out


def test_repeated_scenario_name_fails_the_run(project):
    root = project("")
    spec = root / "openspec" / "specs" / "demo" / "spec.md"
    spec.write_text(SPEC + "\n#### Scenario: Known name\n", encoding="utf-8")

    assert "scenario name used twice" in trace(root).errors[0]


def test_markers_of_this_repository_match_its_specs():
    """Renaming a scenario without updating its tests fails the unit job."""
    assert trace().errors == []


def test_pilot_spec_has_a_test_for_every_scenario():
    assert [key for key in trace().untested if key[0] == "health-readiness"] == []
