"""Guards on the CI setup (#282): what the checks verify, and what they install."""

import re
import tomllib
from pathlib import Path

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
