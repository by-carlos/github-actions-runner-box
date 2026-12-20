"""``runnerbox failover`` against a mock ``gh`` on the path (stage S7)."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
MOCKS = REPO / "tests" / "mocks"

LIST = "--status queued --json databaseId,workflowName,headBranch --limit 100"
QUEUED = {"acme/a": [{"databaseId": 11, "workflowName": "CI", "headBranch": "main"},
                     {"databaseId": 12, "workflowName": "CI", "headBranch": "dev"}]}  # fmt: skip


@pytest.fixture
def env(tmp_path, monkeypatch):
    log = tmp_path / "gh.log"
    monkeypatch.setenv("PATH", f"{MOCKS}:{__import__('os').environ['PATH']}")
    monkeypatch.setenv("GH_MOCK_LOG", str(log))
    monkeypatch.setenv("GH_MOCK_QUEUED", json.dumps(QUEUED))
    return log


def run(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "runnerbox", "failover", *args],
        capture_output=True, text=True, cwd=REPO / "controller", check=False,
    )  # fmt: skip


def calls(log: Path) -> list[str]:
    return log.read_text().splitlines() if log.exists() else []


def test_off_deletes_variable_and_lists_queued_runs(env):
    proc = run("--off", "acme/a", "acme/b")
    assert proc.returncode == 0, proc.stderr
    assert calls(env) == [
        "variable delete CI_RUNNER --repo acme/a",
        f"run list --repo acme/a {LIST}",
        "variable delete CI_RUNNER --repo acme/b",
        f"run list --repo acme/b {LIST}",
    ]
    assert "acme/a: ok: CI_RUNNER deleted" in proc.stdout
    assert "acme/a: 2 queued run(s) did not move" in proc.stdout
    assert "gh run cancel 11 --repo acme/a && gh run rerun 11 --repo acme/a" in proc.stdout
    assert "acme/b: no queued runs" in proc.stdout
    # the queued-run commands are printed, never run
    assert not any(c.startswith(("run cancel", "run rerun")) for c in calls(env))


def test_on_sets_variable_to_label(env):
    proc = run("--on", "--label", "box2", "acme/a")
    assert proc.returncode == 0, proc.stderr
    assert calls(env)[0] == "variable set CI_RUNNER --body box2 --repo acme/a"
    assert "acme/a: ok: CI_RUNNER set to box2" in proc.stdout


def test_on_defaults_to_runnerbox_label(env):
    assert run("--on", "acme/a").returncode == 0
    assert calls(env)[0] == "variable set CI_RUNNER --body runnerbox --repo acme/a"


def test_dry_run_changes_nothing(env):
    proc = run("--off", "--dry-run", "acme/a")
    assert proc.returncode == 0
    assert calls(env) == []
    assert "acme/a: dry run: gh variable delete CI_RUNNER --repo acme/a" in proc.stdout


def test_one_failing_repo_exits_nonzero_and_others_still_run(env, monkeypatch):
    monkeypatch.setenv("GH_MOCK_FAIL", "acme/b")
    proc = run("--off", "acme/a", "acme/b", "acme/c")
    assert proc.returncode == 1
    assert "acme/b: FAILED: HTTP 403" in proc.stdout
    assert "acme/c: ok: CI_RUNNER deleted" in proc.stdout
    assert "variable delete CI_RUNNER --repo acme/c" in calls(env)
    assert "1 of 3 repositories failed" in proc.stderr


def test_off_on_an_already_unset_variable_is_ok(env, monkeypatch):
    monkeypatch.setenv("GH_MOCK_UNSET", "acme/a")
    proc = run("--off", "acme/a")
    assert proc.returncode == 0
    assert "was already unset" in proc.stdout


def test_repos_from_file_with_comments_and_duplicates(env, tmp_path):
    listing = tmp_path / "repos.txt"
    listing.write_text("# served\nacme/a\n\nacme/b  # second\nacme/a\n")
    proc = run("--on", "--repos-file", str(listing))
    assert proc.returncode == 0
    sets = [c for c in calls(env) if c.startswith("variable set")]
    assert [c.rsplit(" ", 1)[1] for c in sets] == ["acme/a", "acme/b"]


def test_no_repos_and_missing_file_are_usage_errors(env, tmp_path):
    assert run("--off").returncode == 2
    assert run("--off", "--repos-file", str(tmp_path / "nope")).returncode == 2
    assert calls(env) == []


def test_off_and_on_are_exclusive(env):
    assert run("--off", "--on", "acme/a").returncode == 2
    assert run("acme/a").returncode == 2
