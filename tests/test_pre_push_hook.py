"""Behaviour of the tracked pre-push hook: it verifies, and never edits or stages files (#280).

The hook runs for real in a throwaway git repository, with the real ruff. Only `uv` is replaced,
so no dependencies are synced and no test tiers are started.
"""

import os
import shutil
import subprocess
from pathlib import Path

import pytest

HOOK = Path(__file__).resolve().parents[1] / "githooks" / "pre-push"

FAKE_UV = """#!/bin/sh
if [ "$1" = "run" ] && [ "$2" = "ruff" ]; then
    shift 2
    exec "$REAL_RUFF" "$@"
fi
exit 0
"""

# The CI unit-test container has no git; these run in the pre-push tier on developer machines, where the hook is used.
REQUIRED_TOOLS = ("git", "sh", "ruff")
pytestmark = pytest.mark.skipif(not all(map(shutil.which, REQUIRED_TOOLS)), reason="needs git, sh and ruff on PATH")


def _environment(fake_bin: Path) -> dict[str, str]:
    # GIT_* variables are set while tests run from a real hook; they would point git at this repository.
    env = {key: value for key, value in os.environ.items() if not key.startswith("GIT_") and key != "PRE_PUSH_SELF_TEST"}
    env["PATH"] = f"{fake_bin}{os.pathsep}{env['PATH']}"
    env["REAL_RUFF"] = Path(shutil.which("ruff")).as_posix()
    return env


def _git(repo: Path, env: dict[str, str], *args: str) -> str:
    return subprocess.run(["git", *args], cwd=repo, env=env, check=True, capture_output=True, text=True).stdout


def _state(repo: Path, env: dict[str, str]) -> tuple[str, str, str]:
    """Return status, unstaged diff and staged diff."""
    return _git(repo, env, "status", "--porcelain"), _git(repo, env, "diff"), _git(repo, env, "diff", "--cached")


@pytest.fixture
def run_hook(tmp_path: Path):
    """Commit `committed` as module.py, leave `work_in_progress` unstaged, run the hook, return result and states."""
    fake_bin = tmp_path / "bin"
    fake_bin.mkdir()
    (fake_bin / "uv").write_bytes(FAKE_UV.encode())
    (fake_bin / "uv").chmod(0o755)
    repo = tmp_path / "repo"
    repo.mkdir()
    env = _environment(fake_bin)

    def run(committed: str, work_in_progress: str = "draft\n"):
        (repo / "pyproject.toml").write_bytes(b"[tool.ruff]\nline-length = 132\n")
        (repo / "module.py").write_bytes(committed.encode())
        (repo / "notes.txt").write_bytes(b"original\n")
        _git(repo, env, "init", "-q")
        _git(repo, env, "config", "core.autocrlf", "false")
        _git(repo, env, "add", ".")
        _git(repo, env, "-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-qm", "init", "--no-verify")
        (repo / "notes.txt").write_bytes(work_in_progress.encode())
        before = _state(repo, env)

        result = subprocess.run(["sh", HOOK.as_posix()], cwd=repo, env=env, capture_output=True, text=True)

        return result, before, _state(repo, env)

    return run


def test_pre_push_hook_clean_code_passes_and_leaves_work_in_progress_unstaged(run_hook):
    """A push of clean code succeeds and does not touch the index or the working tree."""
    result, before, after = run_hook("VALUE = 1\n")

    assert result.returncode == 0, result.stdout + result.stderr
    assert after == before


@pytest.mark.parametrize(
    ("committed", "fix_command"),
    [("VALUE   =   1\n", "uv run ruff format ."), ("import os\nimport abc\n", "uv run ruff check --fix .")],
    ids=["unformatted", "lint-error"],
)
def test_pre_push_hook_dirty_code_blocks_push_without_changing_files(run_hook, committed, fix_command):
    """A push of unclean code is blocked, names the command to run, and changes nothing."""
    result, before, after = run_hook(committed)

    assert result.returncode == 1
    assert fix_command in result.stdout
    assert after == before
