# CI/CD Setup Documentation

This document describes the CI/CD setup configuration, Python version constraints, and troubleshooting guide for the GitHub Actions workflow.

## Overview

The project uses GitHub Actions for continuous integration with a multi-job workflow that includes setup, linting, testing, and security scanning. The setup is designed to be reliable and efficient with proper caching and dependency management.

## Python Version Constraints

### Current Configuration

- **Python Version**: 3.13, for development, CI and the shipped containers (#287)
- **Constraint**: `>=3.13,<3.14` in `pyproject.toml`

### Rationale

| Version | Upstream status (2026-12) | Verdict |
|---|---|---|
| 3.12 | Security fixes only, until 2028-10 | Replaced |
| **3.13** | Security fixes until 2029-10 | **Chosen**: already the development version, so CI tests what developers run |
| 3.14 | Bugfix releases, until 2030-10 | Next candidate, not adopted yet |

3.14 evaluation (2026-12, Linux, with only the version constraint changed): the dependencies resolve with minor updates
(pydantic, tiktoken), install, and 1194 unit tests pass; the 3 failures are the tests that assert the version
constraint. The earlier blocker (`pypika` failing to build) is gone with `pypika` 0.51. Not covered by that run:
slow, integration, GPU and Ollama tiers, and the Docker images.

### Version Management

The Python version is named in these places; `tests/ci/test_ci_efficiency.py` fails when they disagree:

- `pyproject.toml`: `requires-python`
- `.github/workflows/*.yml`: `python-version`
- `Dockerfile` and `docker/backend/Dockerfile`: `FROM python:...`

## GitHub Actions Workflow

### Job Structure

All checks start at once; only the coverage comment and the summary wait for other jobs (#285).

| Job | Installs | Runs |
|---|---|---|
| Lint | `lint` dependency group (ruff) | `ruff check --no-fix` and `ruff format --check` |
| Security Scan | `audit` dependency group (bandit, safety) | bandit on `src/`; safety on the exported lockfile (non-blocking) |
| Unit Tests | all dependencies | Fast tests with coverage, one pytest worker per physical core |
| Performance Tests | all dependencies | Slow tests, sequential |
| Integration Tests | all dependencies | Internet-dependent tests, sequential |
| Frontend | npm dependencies, Chromium | Audit, lint, build, Playwright |
| Coverage comment | nothing | After the unit tests, on pull requests |
| CI Summary | nothing | After all of the above |

The runner has 2 physical and 4 logical cores. Measured once each on CI (#285): 2 workers ran the unit tests in 71 s, 4
workers in 87 s, so `-n auto` stays.

There is no warm-up job: each test job restores the uv and HuggingFace caches and downloads what is missing.

### No CI container (#286)

All jobs run directly on `ubuntu-latest`; `uv` with its cache provides Python and the dependencies. Options compared:

| Option | Image size (uncompressed) | Verdict |
|---|---:|---|
| Own `ci-base-3.12` (`pkuppens/pkuppens`) | 585 MB | Used before. No project dependencies or models, so every job still installed everything, after pulling the image and adding a compiler |
| Own `ci-hf-base-3.12` | 7.0 GB | Models baked in, but too large for the disk and pull time budget |
| Public `ghcr.io/astral-sh/uv` (Python slim) | 173 MB | Small, but adds nothing the runner with `setup-uv` does not already do; no `git`, no compiler |
| Project image with the locked dependencies | more than 3 GB | Fastest install in theory, but needs publishing and rebuilding on every `uv.lock` change |
| **Plain runner with uv cache** | none | **Chosen**: nothing to pull, compiler and `git` present, Python version independent of an image |

The images in `pkuppens/pkuppens` are not changed; other repositories can keep using them.

### Model Download Only (Manual)

The **Model Download Only** workflow (`.github/workflows/model-download-only.yml`) runs the model-download job in isolation. Use it for fast iteration when debugging model-download CI failures (~4 min vs full pipeline). Follows the Cleanup pattern; subject to `cleanup-github-actions.sh`. On success, uploads `huggingface-models` artifact for debugging.

**Trigger**: Actions → Model Download Only → Run workflow (select branch)

### Cloud LLM Test (Manual)

The **Cloud LLM Test** workflow (`.github/workflows/cloud-llm.yml`) runs separately and is triggered manually only. Use it when Cloud LLM code (e.g. Gemini, llm_config) is changed. If `GEMINI_API_KEY` is not set, the test skips gracefully. Trigger via Actions → Cloud LLM Test → Run workflow.

### Environment Variables

Per-step shell exports for HuggingFace model caching (do **not** set `HF_HOME` at workflow root to `github.workspace` — it conflicts with `~/.cache` used by `actions/cache`):

```yaml
# Inside a run: step (test-unit, etc.)
run: |
  export HF_HOME=$HOME/.cache/huggingface
  export TRANSFORMERS_CACHE=$HOME/.cache/huggingface/hub
  export SENTENCE_TRANSFORMERS_HOME=$HOME/.cache/huggingface/sentence_transformers
```

For steps that download models, additional env vars prevent encoding and progress-bar issues in CI:

```yaml
env:
  PYTHONIOENCODING: utf-8
  HF_HUB_DISABLE_PROGRESS_BARS: "1"
  LANG: C.UTF-8
  LC_ALL: C.UTF-8
```

### Caching Strategy

The workflow uses multiple cache layers:

1. **Python and uv** (via `astral-sh/setup-uv`): Python installs and UV dependency cache. Invalidates when `uv.lock` or `pyproject.toml` changes. First runs are slower; cached runs skip Python/UV install.
2. **HuggingFace Models**: Cached based on `pyproject.toml` and `uv.lock` hash—invalidates when deps change. Setup script tweaks do not invalidate. Restore-keys allow fallback to older cache. The test jobs run **`scripts/setup_embedding_models.py --ci`** after the cache restore (network allowed for that step), so models exist when the restore misses.
3. **Pytest Cache**: Cached based on test files and pyproject.toml. Speeds up test collection on subsequent runs.

## Local Validation

### Running CI Setup Tests

Before pushing changes, validate the setup locally:

```bash
# Run CI setup validation tests
uv run pytest tests/ci/test_github_actions_setup.py -v -m ci_setup

# Run all tests to ensure nothing is broken
uv run pytest -m "not internet and not slow"
```

### Heavy Test Tiers in Pre-Push (Dev PC)

CI deselects `ollama` and `docker` tests, and `slow` tests in the unit job (no GPU, no LLM). The heavy tiers run
in the pre-push hook instead (`githooks/pre-push` → `scripts/pre_push_tiers.py`), on whichever machine
can run them:

| Tier     | Runs                                                   | Needs                                                  |
| -------- | ------------------------------------------------------ | ------------------------------------------------------ |
| `fast`   | `pytest -m "not slow and not ollama and ..."`          | always                                                 |
| `slow`   | `pytest -m "slow and not ollama and ..."`              | NVIDIA GPU (`nvidia-smi -L` lists one)                 |
| `ollama` | `pytest -m "ollama and ..."`                           | Ollama reachable (started if installed locally)        |
| `e2e`    | `scripts/e2e_smoke.py --skip-streamlit` (`just e2e`)   | Ollama reachable                                       |

Every tier excludes `internet`, `docker` and `cloud_llm`. The tiers get `OLLAMA_BASE_URL` with
`host.docker.internal` mapped to `localhost`, so a container-oriented `.env` still reaches the native
Ollama. If every test in a gated tier (`slow`, `ollama`) skips although its capability was detected,
the tier fails rather than passing silently. A failing tier blocks the push, and the tiers
after it do not run. On a machine without a GPU or Ollama, only `fast` runs, and the hook prints which
tiers it skipped and why. GPU detection uses `nvidia-smi` rather than `torch.cuda`, because
`uv sync` installs the CPU build of torch.

- `PRE_PUSH_FAST=1 git push` runs the fast tier only.
- `PRE_PUSH_DRY_RUN=1 git push` (or `just pre-push --dry-run`) prints the detected capabilities and the tier plan without running tests; from the hook it then blocks the push, so a dry run never pushes untested code.
- Each run writes `tmp/github/pr-bodies/<issue>-local-test-report.md` (issue number from the branch name).
  Post it on the PR with `gh pr comment <PR> --body-file tmp/github/pr-bodies/<issue>-local-test-report.md`.

After changing `githooks/pre-push`, reinstall it with `uv run python scripts/setup_git_hooks.py`.
A self-hosted GitHub runner was considered and rejected, because the dev PC is not always online (#212).

### Manual Setup Validation

Test the setup process manually:

```bash
# Check Python version
python --version  # Should be 3.13.x

# Test uv sync
uv sync --dev

# Test embedding model setup
uv run python scripts/setup_embedding_models.py
```

## Disk Space

The repository is public. A `ubuntu-latest` runner started with 87 GB free (run 47296841113), and the Linux virtual
environment is about 3 GB with CPU torch (#283), so no job removes preinstalled tools. The former
`jlumbroso/free-disk-space` step cost 2 to 3.5 minutes per job (#284).

## Job Timeouts

| Job              | Timeout | Rationale                                                       |
| ---------------- | ------- | --------------------------------------------------------------- |
| test-unit        | 30 min  | Temporary; reduce once runs stabilize. Includes setup + pytest. |
| test-performance | 10 min  | Slow tests; sequential execution.                               |
| test-integration | 15 min  | Internet-dependent; sequential execution.                       |

## Coverage Reports

After each successful Python CI run, the `test-unit` job uploads a `coverage-reports` artifact containing per-file coverage and JUnit results.

### Downloading via gh CLI (recommended)

The Artifacts section on the run page may not be visible in some account/org configurations. Use `gh run download` instead:

```bash
# Get RUN_ID from: Actions → select run → URL contains /runs/RUN_ID
# Or: gh run list --workflow "Python CI" --limit 5

gh run download <RUN_ID> --name coverage-reports --dir tmp/coverage-reports
```

After download, open `tmp/coverage-reports/htmlcov/index.html` in a browser for the per-file coverage report.

### Downloading via GitHub Web UI

1. Go to **Actions** → select the workflow run
2. Scroll to the **Artifacts** section at the bottom
3. Click **coverage-reports** to download the zip
4. Extract and open `htmlcov/index.html` for per-file coverage

### Artifact contents

| File/folder             | Purpose                                  |
| ----------------------- | ---------------------------------------- |
| `htmlcov/`              | Per-file HTML coverage (open index.html) |
| `coverage.xml`          | Raw coverage data (for tools)            |
| `test-results-unit.xml` | JUnit test results                       |

### PR comments

Coverage is posted as a PR comment only when coverage < 60% (to reduce notification noise). Coverage is always available in the job summary and artifacts.

## Troubleshooting

### Common Issues

#### 1. Wrong Python Version

**Symptoms**: `uv sync` reports that the interpreter is incompatible with `requires-python`

**Solution**:

```bash
uv python install 3.13
uv sync --python 3.13 --dev
```

#### 2. UV Installation Failures

**Symptoms**: `astral-sh/setup-uv` fails or times out

**Cause**: Network issues or GitHub Actions runner problems

**Solution**:

- Check network connectivity
- Verify the setup-uv action version (v7) is available
- Consider using a different runner or retry mechanism

#### 3. Dependency Resolution Failures

**Symptoms**: `uv sync` fails with dependency conflicts

**Cause**: Incompatible dependency versions

**Solution**:

- Check `pyproject.toml` for version constraints
- Update dependencies to compatible versions
- Use `uv lock --upgrade` to refresh lock file

#### 4. Model Download Failures

**Symptoms**: HuggingFace model download fails

**Cause**: Network issues or cache problems

**Solution**:

- Clear HuggingFace cache: `rm -rf ~/.cache/huggingface`
- Check internet connectivity
- Verify model names and versions

### Debug Mode

Enable debug logging in GitHub Actions:

```yaml
- name: Debug setup
  run: |
    echo "Python version: $(python --version)"
    echo "UV version: $(uv --version)"
    echo "Environment: ${{ toJson(env) }}"
```

### Cache Issues

If caching causes problems:

1. **Clear all caches**: Delete cache entries in GitHub Actions UI
2. **Force cache refresh**: Update cache keys in workflow
3. **Disable caching temporarily**: Comment out cache steps for debugging

## Repository Cleanup

A separate **Repository Cleanup** workflow reduces GitHub Actions storage usage:

- **Triggers**: After Python CI completes on main, or manually via `workflow_dispatch`
- **Branch cleanup**: Deletes merged remote/local branches (feature/_, task/_)
- **When cleanup runs**: The workflow only proceeds if the triggering Python CI run succeeded and there are no other **Python CI** runs for the same commit (`head_sha`) still in progress. Otherwise it skips until those runs finish (or you run cleanup manually).
- **Duplicate CI on the same branch**: **Python CI** already uses a workflow `concurrency` group with `cancel-in-progress: true` (see `.github/workflows/python-ci.yml`), so a newer push cancels an older in-progress run on the same ref. The cleanup script does **not** call `gh run cancel`; it only deletes **completed** runs per the retention rules below.
- **Workflow run cleanup** (same order as `scripts/cleanup-github-actions.sh`):
  1. Obsolete queued/waiting runs (older than 7 days)
  2. PR ref runs (`refs/pull/*`)
  3. Runs for deleted branches
  4. Superseded runs (per active workflow+branch: keep the latest **success**; keep completed failures **after** that success for debugging; delete older completed passes and older completed failures)
  5. Extra **Repository Cleanup** workflow runs (same keep rules as step 4, dedicated fetch)
  6. Orphaned runs (workflow file removed from the repo but runs still exist)
- **In-flight runs**: Steps that apply supersession (4 and 5a) never delete runs whose `status` is not `completed`.

**Manual run**: Actions → Repository Cleanup → Run workflow

## Monitoring and Maintenance

### Regular Checks

1. **Dependency Updates**: Monitor for new versions of critical dependencies
2. **Python Version Support**: Reconsider Python 3.14 (see Python Version Constraints)
3. **Workflow Performance**: Monitor job execution times and optimize as needed

### Updating Python Version

When moving to a newer Python:

1. Update `pyproject.toml` constraints
2. Update workflow matrix
3. Test locally with new version
4. Update documentation

### Performance Optimization

The workflow is optimized for cached runs:

- **astral-sh/setup-uv**: Replaces manual curl install and separate cache step. Caches both Python and UV dependencies.
- **Shallow checkout** (`fetch-depth: 1`): Faster Git clone.
- **Parallelism**: all checks start at once (see Job Structure).
- **Smart cache invalidation**: UV cache invalidates on lock file changes; HF cache invalidates on `pyproject.toml`/`uv.lock` changes (dep-driven), not on setup script or application code changes.

Monitor cache hit rates and job durations in the Actions UI.

## References

- [GitHub Actions Documentation](https://docs.github.com/en/actions)
- [UV Package Manager](https://github.com/astral-sh/uv)
- [HuggingFace Transformers](https://huggingface.co/docs/transformers)

## Code Files

- [.github/workflows/python-ci.yml](../../.github/workflows/python-ci.yml) - Main GitHub Actions workflow configuration
- [.github/workflows/model-download-only.yml](../../.github/workflows/model-download-only.yml) - Isolated model-download for fast iteration
- [.github/workflows/cleanup.yml](../../.github/workflows/cleanup.yml) - Repository and workflow run cleanup
- [scripts/cleanup-github-actions.sh](../../scripts/cleanup-github-actions.sh) - Workflow run cleanup script
- [scripts/cleanup-merged-branches.sh](../../scripts/cleanup-merged-branches.sh) - Merged branch cleanup script
- [tests/ci/test_github_actions_setup.py](../../tests/ci/test_github_actions_setup.py) - CI setup validation tests
- [pyproject.toml](../../pyproject.toml) - Project configuration with Python version constraints
- [scripts/setup_embedding_models.py](../../scripts/setup_embedding_models.py) - Embedding model setup script
