"""Guards on the CI setup (#282): what the checks verify, and what they install."""

import re
import tomllib
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]


def workflow(name: str = "python-ci.yml") -> dict:
    return yaml.safe_load((ROOT / ".github" / "workflows" / name).read_text(encoding="utf-8"))


def run_lines(job: str) -> str:
    """All shell commands of a CI job."""
    return "\n".join(step.get("run", "") for step in workflow()["jobs"][job]["steps"])


def locked_version(package: str) -> str:
    lock = tomllib.loads((ROOT / "uv.lock").read_text(encoding="utf-8"))
    return next(entry["version"] for entry in lock["package"] if entry["name"] == package)


def test_ci_lint_job_verifies_without_modifying_files():
    """The lint job can fail on unclean code, because it never fixes or formats first (#288)."""
    commands = run_lines("lint")

    assert "ruff check --no-fix ." in commands
    assert "ruff format --check ." in commands
    assert "|| true" not in commands
    assert not re.search(r"ruff check --fix|ruff format \.", commands)


def test_pre_commit_ruff_version_matches_the_lockfile():
    """Developers and CI judge code with the same ruff version (#288)."""
    config = yaml.safe_load((ROOT / ".pre-commit-config.yaml").read_text(encoding="utf-8"))

    revision = next(repo["rev"] for repo in config["repos"] if repo["repo"].endswith("ruff-pre-commit"))

    assert revision == f"v{locked_version('ruff')}"


def test_lockfile_installs_no_cuda_libraries_on_linux():
    """Linux runners have no GPU, so the lockfile holds no NVIDIA packages (#283)."""
    lock = tomllib.loads((ROOT / "uv.lock").read_text(encoding="utf-8"))

    assert [entry["name"] for entry in lock["package"] if entry["name"].startswith("nvidia-")] == []


def test_ci_jobs_run_on_the_runner_without_a_container():
    """No job pulls an image and then installs the whole environment into it anyway (#286)."""
    assert [name for name, job in workflow()["jobs"].items() if "container" in job] == []


def test_no_workflow_spends_time_freeing_disk_space():
    """Public runners have far more free disk than the jobs need (#284)."""
    workflows = (ROOT / ".github" / "workflows").glob("*.yml")

    assert [path.name for path in workflows if "free-disk-space" in path.read_text(encoding="utf-8")] == []


def test_only_the_coverage_comment_and_summary_wait_for_other_jobs():
    """Checks start at once; only jobs that read another job's output wait for it (#285)."""
    waiting = {name for name, job in workflow()["jobs"].items() if "needs" in job}

    assert waiting == {"coverage-comment", "ci-summary"}


@pytest.mark.parametrize(("job", "group"), [("lint", "lint"), ("security", "audit")])
def test_tool_jobs_install_only_their_tools(job, group):
    """Linting and scanning do not install the ML dependency stack (#285)."""
    commands = run_lines(job)

    assert f"uv sync --only-group {group} --locked" in commands
    assert "uv sync --dev" not in commands


@pytest.mark.parametrize("job", ["test-unit", "test-performance", "test-integration"])
def test_test_jobs_fetch_missing_models_themselves(job):
    """No test job relies on another job having warmed the HuggingFace cache (#285)."""
    assert "setup_embedding_models.py --ci" in run_lines(job)


def test_unit_tests_let_pytest_size_the_worker_pool():
    """The worker count follows the runner instead of a fixed number (#285)."""
    assert "pytest -n auto --dist loadfile" in run_lines("test-unit")


def test_security_job_writes_the_dependency_report_it_uploads():
    """The safety report in the uploaded artifact is really produced (#285)."""
    assert "--save-json safety-report.json" in run_lines("security")


def test_workflows_and_images_run_the_python_the_project_requires():
    """CI, the shipped containers and requires-python name the same Python (#287)."""
    required = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]["requires-python"]
    minimum = re.match(r">=(\d+\.\d+)", required).group(1)
    sources = [*(ROOT / ".github" / "workflows").glob("*.yml"), ROOT / "Dockerfile", ROOT / "docker" / "backend" / "Dockerfile"]
    pattern = r"""(?:python-version: \[?["']|FROM python:|lib/python)(\d+\.\d+)"""

    versions = {(path.name, found) for path in sources for found in re.findall(pattern, path.read_text(encoding="utf-8"))}

    assert {version for _, version in versions} == {minimum}, sorted(versions)


def test_pypi_publishing_is_switched_on_by_a_repository_variable():
    """Releases publish to PyPI only after the owner opts in, without editing the workflow (#289)."""
    steps = workflow("release.yml")["jobs"]["release"]["steps"]

    publish = next(step for step in steps if step.get("name", "").startswith("Publish to PyPI"))

    assert publish["if"] == "vars.READY_FOR_PYPI == 'true'"
