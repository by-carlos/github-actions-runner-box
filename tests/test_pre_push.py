"""The tracked pre-push hook blocks a push that carries an estate pattern.

Each test builds a throwaway repository with a bare remote, copies the hook
and the check entry point into it, and plants a made-up pattern in its
.git/info/estate-patterns.
"""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
PATTERN = "planted-host.example"


def git(cwd: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", *args], cwd=cwd, capture_output=True, text=True, check=check, env=ENV
    )


ENV: dict[str, str] = {}


@pytest.fixture
def work(tmp_path: Path) -> Path:
    ENV.clear()
    ENV.update(
        PATH=os.environ["PATH"],
        HOME=str(tmp_path),
        GIT_CONFIG_NOSYSTEM="1",
        GIT_AUTHOR_NAME="Test",
        GIT_AUTHOR_EMAIL="test@example.invalid",
        GIT_COMMITTER_NAME="Test",
        GIT_COMMITTER_EMAIL="test@example.invalid",
    )
    remote = tmp_path / "remote" / "box.git"
    work = tmp_path / "work"
    git(tmp_path, "init", "-q", "--bare", "-b", "main", str(remote))
    git(tmp_path, "init", "-q", "-b", "main", str(work))
    (work / "tools" / "hooks").mkdir(parents=True)
    shutil.copy2(REPO / "tools" / "check.py", work / "tools" / "check.py")
    shutil.copy2(REPO / "tools" / "hooks" / "pre-push", work / "tools" / "hooks" / "pre-push")
    git(work, "config", "core.hooksPath", "tools/hooks")
    # A GitHub address, for which git uses the bare repository instead.
    git(work, "config", f"url.{remote.parent}/.insteadOf", "https://github.com/example-owner/")
    git(work, "remote", "add", "origin", "https://github.com/example-owner/box.git")
    (work / ".git" / "info" / "estate-patterns").write_text(f"# local only\n{PATTERN}\n")
    (work / "README").write_text("clean\n")
    git(work, "add", ".")
    git(work, "commit", "-q", "-m", "clean start")
    return work


def push(work: Path, branch: str = "main") -> subprocess.CompletedProcess[str]:
    return git(work, "push", "-q", "origin", branch, check=False)


def remote_has(work: Path, branch: str) -> bool:
    return git(work, "ls-remote", "--heads", "origin", branch).stdout.strip() != ""


def test_hook_is_tracked_executable_and_calls_the_estate_mode():
    hook = REPO / "tools" / "hooks" / "pre-push"
    assert hook.stat().st_mode & 0o111
    text = hook.read_text()
    assert "git config core.hooksPath tools/hooks" in text.splitlines()[1]
    assert 'tools/check.py" --estate-patterns' in text


def test_clean_push_goes_through(work):
    result = push(work)
    assert result.returncode == 0, result.stderr
    assert remote_has(work, "main")


def test_push_with_planted_pattern_in_a_file_is_refused(work):
    assert push(work).returncode == 0
    (work / "notes.txt").write_text("ssh to Planted-Host.Example for logs\n")
    git(work, "add", "notes.txt")
    git(work, "commit", "-q", "-m", "add notes")
    result = push(work)
    assert result.returncode != 0
    assert "push refused" in result.stderr
    assert PATTERN not in result.stdout + result.stderr  # the report leaks nothing
    remote_head = git(work, "ls-remote", "origin", "main").stdout.split()[0]
    assert remote_head == git(work, "rev-parse", "HEAD~1").stdout.strip()


def test_pattern_in_a_commit_message_of_a_new_branch_is_refused(work):
    git(work, "switch", "-q", "-c", "topic")
    (work / "a.txt").write_text("fine\n")
    git(work, "add", "a.txt")
    git(work, "commit", "-q", "-m", f"fix for {PATTERN}")
    assert push(work, "topic").returncode != 0
    assert not remote_has(work, "topic")


def test_pattern_removed_later_is_still_refused(work):
    (work / "a.txt").write_text(f"{PATTERN}\n")
    git(work, "add", "a.txt")
    git(work, "commit", "-q", "-m", "oops")
    (work / "a.txt").write_text("clean\n")
    git(work, "commit", "-q", "-am", "remove it")
    assert push(work).returncode != 0  # history keeps it, so it never leaves


def test_no_pattern_file_skips_with_a_warning(work):
    (work / ".git" / "info" / "estate-patterns").unlink()
    (work / "a.txt").write_text(f"{PATTERN}\n")
    git(work, "add", "a.txt")
    git(work, "commit", "-q", "-m", "x")
    result = push(work)
    assert result.returncode == 0
    assert "estate scan skipped" in result.stderr


def commit_file(work: Path, name: str, content: str, message: str) -> None:
    (work / name).write_text(content)
    git(work, "add", name)
    git(work, "commit", "-q", "-m", message)


def scan_history(work: Path) -> subprocess.CompletedProcess[str]:
    command = ["python3", "tools/check.py", "--estate-patterns", ".git/info/estate-patterns"]
    command += ["--commits", "--", "HEAD"]
    return subprocess.run(command, cwd=work, capture_output=True, text=True, check=False, env=ENV)


def short_id(work: Path, rev: str) -> str:
    return git(work, "rev-parse", rev).stdout.strip()[:12]


def test_pattern_typed_while_resolving_a_merge_conflict_is_refused(work):
    commit_file(work, "a.txt", "base\n", "base")
    git(work, "switch", "-q", "-c", "topic")
    commit_file(work, "a.txt", "topic\n", "topic side")
    git(work, "switch", "-q", "main")
    commit_file(work, "a.txt", "main\n", "main side")
    assert push(work).returncode == 0
    assert git(work, "merge", "-q", "topic", check=False).returncode != 0  # conflict
    commit_file(work, "a.txt", f"{PATTERN}\n", "merge topic")

    scan = scan_history(work)
    assert scan.returncode == 1, scan.stdout + scan.stderr
    assert f"commit {short_id(work, 'HEAD')}: matches pattern line 2" in scan.stdout
    assert push(work).returncode != 0


OWNER_EMAIL = "1234567+example-owner@users.noreply.github.com"


def commit_as(work: Path, name: str, email: str, message: str = "a change") -> None:
    for role in ("AUTHOR", "COMMITTER"):
        ENV.update({f"GIT_{role}_NAME": name, f"GIT_{role}_EMAIL": email})
    commit_file(work, "a.txt", "fine\n", message)


@pytest.fixture
def owner_listed(work):
    """The pattern file also lists a part of the repository owner's account name."""
    assert push(work).returncode == 0  # the first commit's own text says "owner"
    with (work / ".git/info/estate-patterns").open("a") as handle:
        handle.write("Owner\n")
    return work


def test_the_owners_own_commits_can_be_pushed(owner_listed):
    commit_as(owner_listed, "Owner Person", OWNER_EMAIL)
    result = push(owner_listed)
    assert result.returncode == 0, result.stdout + result.stderr


@pytest.mark.parametrize(
    ("name", "email", "message"),
    [
        ("Owner Person", "owner@example.invalid", "a change"),
        ("Owner Person", "1+not-example-owner@users.noreply.github.com", "a change"),
        ("Owner Person", f"{OWNER_EMAIL}.example.invalid", "a change"),
        (f"Owner at {PATTERN}", OWNER_EMAIL, "a change"),
        ("Owner Person", OWNER_EMAIL, "ask the owner"),
        ("Owner Person", OWNER_EMAIL, f"a change\n\nOwner Person <{OWNER_EMAIL}>"),
    ],
    ids=["other-address", "other-account", "longer-domain", "other-pattern", "message", "trailer"],
)
def test_nothing_else_about_the_owner_is_let_through(owner_listed, name, email, message):
    commit_as(owner_listed, name, email, message)
    assert push(owner_listed).returncode != 0


def test_every_matching_commit_is_named(work):
    commit_file(work, "a.txt", "one\n", f"first {PATTERN}")
    commit_file(work, "a.txt", "two\n", f"second {PATTERN}")
    scan = scan_history(work)
    assert scan.returncode == 1
    for rev in ("HEAD", "HEAD~1"):
        assert f"commit {short_id(work, rev)}: matches pattern line 2" in scan.stdout


def test_tracked_file_scan(work):
    check = ["python3", "tools/check.py", "--estate-patterns", ".git/info/estate-patterns"]
    clean = subprocess.run(check, cwd=work, capture_output=True, text=True, check=False)
    assert clean.returncode == 0, clean.stdout + clean.stderr
    (work / "b.txt").write_text(f"x\n{PATTERN.upper()}\n")
    git(work, "add", "b.txt")
    dirty = subprocess.run(check, cwd=work, capture_output=True, text=True, check=False)
    assert dirty.returncode == 1
    assert "b.txt:2: matches pattern line 2" in dirty.stdout
