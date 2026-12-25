"""The release tarball builder, tools/dist.py."""

from __future__ import annotations

import hashlib
import importlib.util
import os
import subprocess
import sys
import tarfile
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
DIST = REPO / "tools" / "dist.py"

spec = importlib.util.spec_from_file_location("dist", DIST)
dist = importlib.util.module_from_spec(spec)
spec.loader.exec_module(dist)

WHEN = 1_700_000_000


def git(repo: Path, *args: str) -> None:
    env = {
        **os.environ,
        "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_CONFIG_SYSTEM": os.devnull,
        "GIT_AUTHOR_NAME": "t",
        "GIT_AUTHOR_EMAIL": "t@example.com",
        "GIT_COMMITTER_NAME": "t",
        "GIT_COMMITTER_EMAIL": "t@example.com",
        "GIT_AUTHOR_DATE": f"{WHEN} +0000",
        "GIT_COMMITTER_DATE": f"{WHEN} +0000",
    }
    subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, env=env)


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    root = tmp_path / "repo"
    for path in (
        "install/install.sh",
        "install/box.env.example",
        "README.md",
        ".plan/PLAN.md",
        "app-key.pem",
        "sub/dir/id.key",
        "sub/box.env",
        "HANDOFF.md",
    ):
        file = root / path
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(f"{path}\n")
    (root / "install/install.sh").chmod(0o755)
    git(root, "init", "-q")
    git(root, "add", "-f", ".")
    git(root, "commit", "-q", "-m", "one")
    return root


def names(tarball: Path) -> list[str]:
    with tarfile.open(tarball) as tar:
        return tar.getnames()


def test_two_builds_are_identical(repo: Path, tmp_path: Path) -> None:
    first, digest = dist.build(repo, "1.2.3", tmp_path / "a")
    os.utime(repo / "README.md", (1, 1))
    second, again = dist.build(repo, "1.2.3", tmp_path / "b")
    assert first.read_bytes() == second.read_bytes()
    assert digest == again


def test_same_bytes_on_every_machine() -> None:
    """The verified file is built on one machine and the released one on
    another, so the bytes must not depend on the Python or zlib in use. This
    fails where they do; rebuild the release where it passes."""
    lines = (f"{n} {hashlib.sha256(str(n).encode()).hexdigest()}\n" for n in range(4000))
    text = "".join(lines).encode()
    data = dist.pack([("b", 0o755, text), ("a", 0o644, b"a\n")], "top", WHEN)
    assert (
        hashlib.sha256(data).hexdigest()
        == "13e6a0143973ad786fe3f1f92e165c6d3bf3915facfeb3c4f06a5e894c855813"
    )


def test_layout_and_exclusions(repo: Path, tmp_path: Path) -> None:
    tarball, _ = dist.build(repo, "1.2.3", tmp_path / "out")
    assert tarball.name == "runnerbox-1.2.3.tar.gz"
    assert names(tarball) == [
        "runnerbox-1.2.3/README.md",
        "runnerbox-1.2.3/VERSION",
        "runnerbox-1.2.3/install/box.env.example",
        "runnerbox-1.2.3/install/install.sh",
    ]


def test_the_tarball_names_its_version(repo: Path, tmp_path: Path) -> None:
    versions = ("1.2.3", "1.2.3-rc.4")
    for version in versions:
        tarball, digest = dist.build(repo, version, tmp_path / "out")
        with tarfile.open(tarball) as tar:
            assert tar.extractfile(f"runnerbox-{version}/VERSION").read() == f"{version}\n".encode()
        assert dist.build(repo, version, tmp_path / "again")[1] == digest


def test_a_committed_version_file_is_refused(repo: Path, tmp_path: Path) -> None:
    (repo / "VERSION").write_text("9.9.9\n")
    git(repo, "add", "VERSION")
    git(repo, "commit", "-q", "-m", "version")
    with pytest.raises(dist.DistError, match="must not be committed"):
        dist.build(repo, "1.2.3", tmp_path / "out")


def test_owner_mode_and_time_are_fixed(repo: Path, tmp_path: Path) -> None:
    tarball, _ = dist.build(repo, "1.2.3", tmp_path / "out")
    with tarfile.open(tarball) as tar:
        members = tar.getmembers()
    assert {(m.uid, m.gid, m.uname, m.gname, m.mtime) for m in members} == {
        (0, 0, "root", "root", WHEN)
    }
    assert [oct(m.mode) for m in members] == ["0o644", "0o644", "0o644", "0o755"]


def test_working_tree_changes_stay_out(repo: Path, tmp_path: Path) -> None:
    _, before = dist.build(repo, "1.2.3", tmp_path / "a")
    (repo / "README.md").write_text("edited\n")
    (repo / "untracked.txt").write_text("local\n")
    git(repo, "add", "untracked.txt")
    _, after = dist.build(repo, "1.2.3", tmp_path / "b")
    assert before == after


def test_checksum_file(repo: Path, tmp_path: Path) -> None:
    out = tmp_path / "out"
    tarball, digest = dist.build(repo, "1.2.3", out)
    assert hashlib.sha256(tarball.read_bytes()).hexdigest() == digest
    check = ["sha256sum", "--check", "--strict", f"{tarball.name}.sha256"]
    subprocess.run(check, cwd=out, check=True)


def test_symlink_is_refused(repo: Path, tmp_path: Path) -> None:
    (repo / "link").symlink_to("README.md")
    git(repo, "add", "link")
    git(repo, "commit", "-q", "-m", "link")
    with pytest.raises(dist.DistError, match="link: not a regular file"):
        dist.build(repo, "1.2.3", tmp_path / "out")


def run(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run([sys.executable, str(DIST), *args], capture_output=True, text=True)


def test_this_repository(tmp_path: Path) -> None:
    """The real repository builds, with the installer where D17 puts it."""
    proc = run("--version", "0.0.1", "--out", str(tmp_path))
    assert proc.returncode == 0, proc.stderr
    with tarfile.open(tmp_path / "runnerbox-0.0.1.tar.gz") as tar:
        members = {m.name.removeprefix("runnerbox-0.0.1/"): m for m in tar.getmembers()}
    assert members["install/install.sh"].mode == 0o755
    assert "install/runner.pin" in members
    assert "controller/runnerbox/__main__.py" in members
    assert not [n for n in members if n.startswith((".plan", ".git/"))]
    assert not [n for n in members if n.endswith((".pem", ".key", ".env"))]


@pytest.mark.parametrize("version", ["v1.2.3", "1.2", "01.2.3", "1.2.3/x", "1.2.3\n", ""])
def test_bad_version(version: str, tmp_path: Path) -> None:
    assert run("--version", version, "--out", str(tmp_path)).returncode == 2


def test_unknown_ref(tmp_path: Path) -> None:
    proc = run("--version", "1.2.3", "--out", str(tmp_path), "--ref", "no-such-ref")
    assert proc.returncode == 1
    assert proc.stderr.startswith("dist: ")
