"""The updater, install/updater/update-box, against a GitHub of the test's own.

A small web server stands in for the API and the downloads. Most tests give the
updater a release whose installer only notes how it was called; the last ones run
the real installer on the staged box of ``test_installer.py``.
"""

from __future__ import annotations

import hashlib
import http.server
import importlib.machinery
import importlib.util
import json
import re
import socket
import sys
import threading
import time
from pathlib import Path

import pytest

import test_dist
from test_installer import Box

REPO = Path(__file__).resolve().parents[1]
UPDATER = REPO / "install/updater/update-box"
SOURCE = "by-carlos/github-actions-runner-box"
INSTALLER = """#!/usr/bin/env bash
echo "$*" >>"{log}"
[[ $* != *--dry-run* ]] || {{ {dry}; exit; }}
{real}
"""


def load():
    loader = importlib.machinery.SourceFileLoader("update_box", str(UPDATER))
    spec = importlib.util.spec_from_loader("update_box", loader)
    module = importlib.util.module_from_spec(spec)
    kept, sys.dont_write_bytecode = sys.dont_write_bytecode, True
    try:
        loader.exec_module(module)
    finally:
        sys.dont_write_bytecode = kept
    return module


class GitHub:
    """Answers GET for the paths it was given; 404 for the rest."""

    def __init__(self) -> None:
        self.answers: dict[str, tuple[int, bytes]] = {}
        self.asked: list[str] = []
        fake = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                fake.asked.append(self.path)
                code, body = fake.answers.get(self.path, (404, b"{}"))
                self.send_response(code)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args):
                pass

        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.server.server_port}"

    def tag(self, version: str, status: str = "behind", code: int = 200) -> None:
        path = f"/repos/{SOURCE}/compare/main...refs/tags/v{version}"
        self.answers[path] = (code, json.dumps({"status": status}).encode())

    def publish(self, version: str, data: bytes) -> str:
        path = f"/{SOURCE}/releases/download/v{version}/runnerbox-{version}.tar.gz"
        self.answers[path] = (200, data)
        return hashlib.sha256(data).hexdigest()


class Updater:
    """The updater with a folder, a config and a GitHub of its own."""

    def __init__(self, tmp: Path, github: GitHub, monkeypatch) -> None:
        self.module, self.github = load(), github
        self.home, self.log = tmp / "update", tmp / "calls"
        self.home.mkdir()
        self.config = tmp / "stand-in.env"
        self.config.write_text("SLOTS=2\n")
        self.set_home(self.home)
        for name, value in (("API", github.url), ("DOWNLOADS", github.url)):
            monkeypatch.setattr(self.module, name, value)
        monkeypatch.setattr(self.module, "CONFIG", str(self.config))
        self.record("1.0.0")

    def set_home(self, home: Path) -> None:
        self.home = self.module.HOME = home

    def record(self, version: str) -> None:
        (self.home / "version").write_text(f"{version}\n")

    def release(self, version: str, dry: str = "true", real: str = "true", **files) -> str:
        """Publish a release with a stand-in installer; return its SHA-256."""
        script = INSTALLER.format(log=self.log, dry=dry, real=real)
        content = {
            "VERSION": f"{version}\n",
            "install/install.sh": script,
            "install/updater/update-box": "#!/usr/bin/python3\n",
            **files,
        }
        packed = [(name, 0o644, text.encode()) for name, text in content.items() if text]
        self.github.tag(version)
        return self.github.publish(
            version, test_dist.dist.pack(packed, f"runnerbox-{version}", test_dist.WHEN)
        )

    def ask(self, line: str | bytes) -> tuple[int, str]:
        """What the updater ends with, and what the asker is told."""
        ours, theirs = socket.socketpair()
        with ours:
            ours.sendall(line if isinstance(line, bytes) else line.encode())
            code = self.module.serve(theirs)
            theirs.close()
            told = b""
            while data := ours.recv(4096):
                told += data
        return code, told.decode()

    def refusal(self, line: str | bytes) -> str:
        """Ask for what must be refused; nothing may change. The reason."""
        before = self.files()
        code, told = self.ask(line)
        assert code == 1
        assert told.startswith("refused: ") and told.endswith("\n") and told.count("\n") == 1
        assert self.files() == before
        assert not any("--dry-run" not in call for call in self.calls)
        return told.removeprefix("refused: ").rstrip("\n")

    def files(self) -> dict[str, bytes]:
        found = sorted(self.home.rglob("*"))
        return {str(p): p.read_bytes() if p.is_file() else b"" for p in found}

    @property
    def calls(self) -> list[str]:
        return self.log.read_text().splitlines() if self.log.exists() else []


@pytest.fixture
def github():
    fake = GitHub()
    yield fake
    fake.server.shutdown()
    fake.server.server_close()


@pytest.fixture
def updater(tmp_path, github, monkeypatch) -> Updater:
    return Updater(tmp_path, github, monkeypatch)


# --- An update ----------------------------------------------------------------------


def test_an_update_checks_answers_and_runs_the_installer(updater):
    digest = updater.release("1.1.0")
    assert updater.ask(f"1.1.0 {digest} 1.0.0\n") == (0, "accepted\n")
    config = f"--config {updater.config}"
    assert updater.calls == [f"{config} --dry-run", config]
    release = updater.home / "releases/1.1.0"
    assert (release / "VERSION").read_text() == "1.1.0\n"
    assert sorted(p.name for p in updater.home.iterdir()) == ["releases", "version"]


def test_a_release_candidate_can_be_asked_for(updater):
    digest = updater.release("1.1.0-rc.2")
    assert updater.ask(f"1.1.0-rc.2 {digest} 1.0.0\n") == (0, "accepted\n")


def test_the_installed_version_can_be_asked_for_again(updater):
    digest = updater.release("1.0.0")
    for _ in range(2):
        assert updater.ask(f"1.0.0 {digest} 1.0.0\n") == (0, "accepted\n")
    assert len(updater.calls) == 4


def test_the_answer_comes_before_the_installer_ends(updater, tmp_path):
    go_on = tmp_path / "go-on"
    digest = updater.release("1.1.0", real=f'until [[ -e "{go_on}" ]]; do sleep 0.05; done')
    ours, theirs = socket.socketpair()
    held = theirs.dup()  # as systemd holds the connection for as long as the service runs
    codes = []
    thread = threading.Thread(target=lambda: codes.append(updater.module.serve(theirs)))
    ours.settimeout(20)
    ours.sendall(f"1.1.0 {digest} 1.0.0\n".encode())
    thread.start()
    told = b""
    while data := ours.recv(100):
        told += data
    assert (told, codes) == (b"accepted\n", [])
    ours.close()
    go_on.touch()
    thread.join(timeout=20)
    held.close()
    assert codes == [0]


def test_an_asker_that_has_gone_does_not_stop_the_update(updater):
    digest = updater.release("1.1.0")
    ours, theirs = socket.socketpair()
    ours.sendall(f"1.1.0 {digest} 1.0.0\n".encode())
    ours.close()
    assert updater.module.serve(theirs) == 0
    assert len(updater.calls) == 2


def test_the_last_two_releases_are_kept(updater):
    kept = {}
    for replaced, version in [
        ("1.0.0", "1.1.0"), ("1.1.0", "1.2.0"), ("1.2.0", "1.3.0"), ("1.3.0", "1.2.0"),
    ]:  # fmt: skip
        updater.record(replaced)
        digest = updater.release(version)
        assert updater.ask(f"{version} {digest} {replaced}\n")[0] == 0
        kept[version] = sorted(p.name for p in (updater.home / "releases").iterdir())
    assert kept == {
        "1.1.0": ["1.1.0"],
        "1.2.0": ["1.2.0", "1.3.0"],
        "1.3.0": ["1.2.0", "1.3.0"],
    }


def test_what_a_killed_update_left_is_removed(updater):
    (updater.home / "new.abc/runnerbox-1.0.5").mkdir(parents=True)
    digest = updater.release("1.1.0")
    assert updater.ask(f"1.1.0 {digest} 1.0.0\n")[0] == 0
    assert not (updater.home / "new.abc").exists()


# --- How the installer ended ---------------------------------------------------------


def test_an_installer_that_gave_up_early_is_recorded(updater):
    digest = updater.release("1.1.0", real="exit 3")
    assert updater.ask(f"1.1.0 {digest} 1.0.0\n") == (1, "accepted\n")
    last = dict(line.split("=", 1) for line in (updater.home / "last").read_text().splitlines())
    assert (last["RESULT"], last["FROM"], last["TO"]) == ("not-started", "1.0.0", "1.1.0")
    assert abs(int(last["ENDED"]) - time.time()) < 60


def test_the_installers_own_record_is_left_alone(updater):
    (updater.home / "last").write_text("RESULT=done\n")
    write = f'echo RESULT=failed >"{updater.home}/x"; mv "{updater.home}/x" "{updater.home}/last"'
    digest = updater.release("1.1.0", real=f"{write}; exit 1")
    assert updater.ask(f"1.1.0 {digest} 1.0.0\n")[0] == 1
    assert (updater.home / "last").read_text() == "RESULT=failed\n"


# --- Refusals -------------------------------------------------------------------------

A = "a" * 64


@pytest.mark.parametrize(
    "line",
    [
        "",
        "\n",
        f"1.1.0 {A}\n",
        f"1.1.0 {A} 1.0.0",  # cut off
        f"1.1.0 {A} 1.0.0\r\n",
        f"1.1.0 {A} 1.0.0 \n",
        f"1.1.0 {A} 1.0.0\nmore",
        f"1.1.0  {A} 1.0.0\n",
        f"v1.1.0 {A} 1.0.0\n",
        f"1.1 {A} 1.0.0\n",
        f"1.1.0-beta {A} 1.0.0\n",
        f"../1.1.0 {A} 1.0.0\n",
        f"1.1.0;id {A} 1.0.0\n",
        f"$(id) {A} 1.0.0\n",
        f"1.1.0 {A.upper()} 1.0.0\n",
        f"1.1.0 {A[1:]} 1.0.0\n",
        f"1.1.0 {A} unreleased\n",
        f"1.1.\u0661 {A} 1.0.0\n",
        b"\xff\x00\n",
        "1" * 400,
    ],
)
def test_a_request_of_another_form_is_refused(updater, github, line, monkeypatch):
    monkeypatch.setattr(updater.module, "REQUEST_WITHIN", 0.2)
    reason = updater.refusal(line)
    assert re.search("not `<version> <sha256>|no complete request", reason)
    assert github.asked == []


def test_a_silent_asker_does_not_hold_the_updater(updater, monkeypatch):
    monkeypatch.setattr(updater.module, "REQUEST_WITHIN", 0.2)
    ours, theirs = socket.socketpair()
    with ours:
        started = time.monotonic()
        assert updater.module.serve(theirs) == 1
        assert time.monotonic() - started < 10


def test_another_version_than_the_recorded_one_is_refused(updater, github):
    digest = updater.release("1.1.0")
    assert updater.refusal(f"1.1.0 {digest} 1.0.1\n") == "this box has version 1.0.0, not 1.0.1"
    (updater.home / "version").unlink()
    assert "no recorded version" in updater.refusal(f"1.1.0 {digest} 1.0.0\n")
    assert github.asked == []


def test_a_missing_tag_is_refused(updater):
    assert updater.refusal(f"1.1.0 {A} 1.0.0\n") == "there is no tag v1.1.0"


@pytest.mark.parametrize("status", ["ahead", "diverged", None])
def test_a_tag_that_is_not_on_main_is_refused(updater, github, status):
    digest = updater.release("1.1.0")
    github.tag("1.1.0", status)
    reason = updater.refusal(f"1.1.0 {digest} 1.0.0\n")
    assert reason == "the commit of v1.1.0 is not on main"


@pytest.mark.parametrize(
    ("code", "body"), [(403, b"{}"), (500, b""), (200, b"[]"), (200, b"{"), (200, b"{}")]
)
def test_a_github_that_does_not_say_is_no_yes(updater, github, code, body):
    digest = updater.release("1.1.0")
    path = f"/repos/{SOURCE}/compare/main...refs/tags/v1.1.0"
    github.answers[path] = (code, body)
    assert "GitHub" in updater.refusal(f"1.1.0 {digest} 1.0.0\n")


def test_another_sha256_is_refused(updater):
    digest = updater.release("1.1.0")
    reason = updater.refusal(f"1.1.0 {A} 1.0.0\n")
    assert reason == (f"runnerbox-1.1.0.tar.gz has the SHA-256 {digest}, not the requested one")
    assert updater.calls == []


def test_a_tag_without_a_tarball_is_refused(updater, github):
    github.tag("1.1.0")
    assert "could not download" in updater.refusal(f"1.1.0 {A} 1.0.0\n")


def test_a_download_without_end_is_refused(updater, monkeypatch):
    digest = updater.release("1.1.0")
    monkeypatch.setattr(updater.module, "TARBALL_MAX", 100)
    assert "is larger than" in updater.refusal(f"1.1.0 {digest} 1.0.0\n")


@pytest.mark.parametrize("missing", ["install/updater/update-box", "VERSION"])
def test_a_release_that_cannot_update_itself_is_refused(updater, missing):
    digest = updater.release("0.2.1", **{missing: ""})
    reason = updater.refusal(f"0.2.1 {digest} 1.0.0\n")
    assert reason == f"version 0.2.1 cannot update itself (no {missing}); use the console"
    assert updater.calls == []


def test_a_release_that_names_another_version_is_refused(updater):
    digest = updater.release("1.1.0", VERSION="1.2.0\n")
    assert "does not call itself" in updater.refusal(f"1.1.0 {digest} 1.0.0\n")


def test_a_file_that_is_no_tarball_is_refused(updater, github):
    github.tag("1.1.0")
    digest = github.publish("1.1.0", b"not a tarball")
    assert "does not unpack" in updater.refusal(f"1.1.0 {digest} 1.0.0\n")


def test_a_release_that_would_unpack_outside_its_folder_is_refused(updater):
    digest = updater.release("1.1.0", **{"../../../escaped": "x"})
    assert "does not unpack" in updater.refusal(f"1.1.0 {digest} 1.0.0\n")
    assert not list(updater.home.parent.rglob("escaped"))


def test_a_release_that_refuses_the_config_is_refused_with_the_reason(updater):
    said = "config error: /etc/runnerbox/box.env:3: unknown-key: NEW_KEY is not a known key"
    digest = updater.release("1.1.0", dry=f"echo chatter; echo '{said}' >&2; exit 2")
    reason = updater.refusal(f"1.1.0 {digest} 1.0.0\n")
    assert reason == f"version 1.1.0 does not accept this box: {said}"


def test_a_failure_of_the_updater_itself_is_a_refusal(updater, monkeypatch):
    def broken(*args):
        raise RuntimeError("no\nluck")

    monkeypatch.setattr(updater.module, "check_config", broken)
    digest = updater.release("1.1.0")
    before, (ours, theirs) = updater.files(), socket.socketpair()
    with ours:
        ours.sendall(f"1.1.0 {digest} 1.0.0\n".encode())
        with pytest.raises(RuntimeError):
            updater.module.serve(theirs)
        theirs.close()
        assert ours.recv(4096) == b"refused: the updater failed: RuntimeError: no?luck\n"
    assert updater.files() == before


# --- The real installer ----------------------------------------------------------------


@pytest.fixture
def real(tmp_path, github, monkeypatch) -> tuple[Box, Updater]:
    """An installed staged box, and the updater working on it."""
    box = Box(tmp_path)
    (box.release / "VERSION").write_text("1.0.0\n")
    proc = box.install()
    assert proc.returncode == 0, proc.stderr
    updater = Updater(tmp_path, github, monkeypatch)
    updater.set_home(box.path("/var/lib/runnerbox-update"))
    environment = {
        "PATH": f"{box.bin}:/usr/sbin:/usr/bin:/sbin:/bin",
        "RB_ROOT": str(box.root),
        "MOCK_STATE": str(box.state),
    }
    monkeypatch.setattr(updater.module, "ENVIRONMENT", environment)
    monkeypatch.setattr(updater.module, "CONFIG", str(box.config))
    return box, updater


def publish(box: Box, updater: Updater, version: str) -> str:
    """The staged release as it is now, as that version."""
    files = [
        (str(path.relative_to(box.release)), path.stat().st_mode & 0o755, path.read_bytes())
        for path in box.release.rglob("*")
        if path.is_file() and path.name != "VERSION" and "__pycache__" not in path.parts
    ]
    files.append(("VERSION", 0o644, f"{version}\n".encode()))
    updater.github.tag(version)
    data = test_dist.dist.pack(files, f"runnerbox-{version}", test_dist.WHEN)
    return updater.github.publish(version, data)


def test_forward_and_back_with_the_real_installer(real):
    box, updater = real
    old, new = publish(box, updater, "1.0.0"), publish(box, updater, "1.1.0")
    for version, digest, replaced in (("1.1.0", new, "1.0.0"), ("1.0.0", old, "1.1.0")):
        assert updater.ask(f"{version} {digest} {replaced}\n") == (0, "accepted\n")
        assert box.read("/var/lib/runnerbox-update/version") == f"{version}\n"
        last = box.read("/var/lib/runnerbox-update/last")
        assert last.startswith(f"RESULT=done\nFROM={replaced}\nTO={version}\n")


def test_a_failed_update_is_repaired_by_asking_again(real):
    box, updater = real
    box.doctor(1)
    broken = publish(box, updater, "1.1.0")
    assert updater.ask(f"1.1.0 {broken} 1.0.0\n") == (1, "accepted\n")
    marker = box.path("/var/lib/runnerbox-update/marker")
    assert "STATE=failed\n" in marker.read_text() and "STEP=doctor\n" in marker.read_text()
    # The box is what was at fault, and is sound again: the same release passes.
    box.doctor(0)
    digest = publish(box, updater, "1.1.0")
    assert updater.ask(f"1.1.0 {digest} 1.0.0\n") == (0, "accepted\n")
    assert not marker.exists()
    assert box.read("/var/lib/runnerbox-update/version") == "1.1.0\n"


def test_the_real_installer_names_an_unknown_setting(real):
    box, updater = real
    reader = box.release / "install/lib/config.sh"
    reader.write_text(reader.read_text().replace("\tDRAIN_WAIT_MINUTES\n", ""))
    digest = publish(box, updater, "0.9.0")
    before = box.snapshot()
    code, told = updater.ask(f"0.9.0 {digest} 1.0.0\n")
    assert code == 1
    assert "unknown-key: DRAIN_WAIT_MINUTES is not a known key" in told
    assert box.snapshot() == before
