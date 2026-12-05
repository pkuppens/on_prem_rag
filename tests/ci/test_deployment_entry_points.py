"""Deployment files start applications through import paths that exist."""

import importlib.util
import re
from pathlib import Path

ROOT = Path(__file__).parents[2]
DEPLOYMENT_GLOBS = ("docker-compose*.yml", "k8s/*.yaml", "docker/**/*", "Dockerfile*")
APP_PATH = re.compile(r"\b((?:src\.)?(?:backend|frontend)(?:\.\w+)+):app\b")


def test_deployment_files_use_installed_import_paths():
    """As an administrator I want the services to start, so a deployment does not fail on a module that does not exist."""
    found = [
        (path.relative_to(ROOT).as_posix(), module)
        for pattern in DEPLOYMENT_GLOBS
        for path in ROOT.glob(pattern)
        if path.is_file()
        for module in APP_PATH.findall(path.read_text(encoding="utf-8", errors="ignore"))
    ]

    assert any("auth_service" in module for _, module in found), "expected the auth service to be started somewhere"
    assert [(f, m) for f, m in found if m.startswith("src.") or importlib.util.find_spec(m) is None] == []
