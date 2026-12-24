"""Tests for scripts/e2e_smoke.py (#398): where an auto-started Ollama runs from."""

import os
import subprocess
from pathlib import Path

import pytest

from scripts import e2e_smoke


@pytest.fixture
def linked_worktree(tmp_path, monkeypatch) -> tuple[Path, Path]:
    """A throwaway repository with one linked worktree."""
    # The pre-push hook runs tests with GIT_DIR set, which would point these git calls at the real repository.
    for name in [name for name in os.environ if name.startswith("GIT_")]:
        monkeypatch.delenv(name)
    main, worktree = tmp_path / "main", tmp_path / "worktree"

    def git(*args: str) -> None:
        subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", *args], check=True, capture_output=True)

    git("init", str(main))
    git("-C", str(main), "commit", "--allow-empty", "--no-verify", "-m", "init")
    git("-C", str(main), "worktree", "add", str(worktree))
    return main, worktree


def test_auto_started_ollama_runs_from_the_main_checkout(linked_worktree, monkeypatch):
    """As a developer I can remove a worktree after a push, because Ollama does not hold it open."""
    main, worktree = linked_worktree
    answers = iter([None, [], []])
    started = {}
    monkeypatch.setattr(e2e_smoke, "ROOT", worktree)
    monkeypatch.setattr(e2e_smoke, "ollama_models", lambda url: next(answers))
    monkeypatch.setattr(e2e_smoke.shutil, "which", lambda name: "ollama")
    real_popen = subprocess.Popen

    def fake_popen(command, **kwargs):
        if command[0] != "ollama":
            return real_popen(command, **kwargs)
        started.update(kwargs)

    monkeypatch.setattr(e2e_smoke.subprocess, "Popen", fake_popen)

    e2e_smoke.ensure_ollama("http://localhost:11434")

    assert Path(started["cwd"]).samefile(main)
