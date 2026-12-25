"""One request of the box's admin, answered as root: ``runnerbox admin-service``.

``runnerbox-admin.socket`` starts it for each connection, which is its standard
input. It reads one line of a fixed form, and nothing in it is used before the
whole line has matched:

* ``set KEY=VALUE`` changes one of the settings in ``box_settings.SETTABLE``. The
  answer is ``accepted`` or ``refused: <reason>``.
* ``doctor`` runs the full ``runnerbox doctor``. The answer is its output and a
  last line ``exit <code>``.

A setting is applied the way every other change of the config is: by the
installer of the release the box has, with the new config. So it waits for
running jobs, holds the lock of an upgrade, replaces nothing when the wait runs
out, and ends with ``doctor``. When it fails after it began to replace files, the
same installer runs again with the config as it was. The answer comes before the
installer starts, because that takes as long as the running jobs do.

The installer replaces this package while it runs, so every module it needs is
imported at the start.
"""

from __future__ import annotations

import argparse
import fcntl
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from contextlib import suppress
from dataclasses import dataclass, field
from pathlib import Path

from runnerbox import box_settings, config, update_state
from runnerbox.box_settings import Capacity, Refused

REQUEST = re.compile(r"(doctor)|set ([A-Z_]{1,40}=[0-9A-Za-z]{1,10})", re.ASCII)
REQUEST_MAX = 128  # bytes
REQUEST_WITHIN = 10.0  # seconds
SEND_WITHIN = 10.0  # seconds before a reader that does not read is given up
CHECK_WITHIN = 120  # seconds for the installer's own look at the new config
NEEDED = ("install/install.sh", "controller/runnerbox/__init__.py", "VERSION")
# Everything the installer and what it calls get from the outside.
ENVIRONMENT = {
    "PATH": "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin",
    "HOME": "/root",
    "LANG": "C.UTF-8",
}


def capacity(slots: Path, meminfo: Path = Path("/proc/meminfo")) -> Capacity:
    memory = disk = None
    with suppress(OSError):
        found = re.search(r"^MemTotal: +(\d+) kB$", meminfo.read_text(), re.M)
        memory = int(found[1]) * 1024 if found else None
    with suppress(OSError):
        volume = os.statvfs(slots)
        disk = volume.f_blocks * volume.f_frsize
    return Capacity(memory, disk)


@dataclass
class Box:
    """The paths the service works on; the tests stage them."""

    root: Path = Path("/")
    environment: dict[str, str] = field(default_factory=lambda: dict(ENVIRONMENT))

    def path(self, name: str) -> Path:
        return self.root / name.lstrip("/")

    @property
    def config(self) -> Path:
        return self.path("/etc/runnerbox/box.env")

    @property
    def home(self) -> Path:
        return self.path("/var/lib/runnerbox-update")

    @property
    def lock(self) -> Path:
        return self.path("/run/lock/runnerbox-upgrade.lock")

    @property
    def command(self) -> Path:
        return self.path("/usr/local/bin/runnerbox")

    def capacity(self) -> Capacity:
        return capacity(self.path("/srv/runnerbox/slots"))


# --- The connection -------------------------------------------------------------------


def read_request(connection: socket.socket) -> str | None:
    """The change that is asked for, None for ``doctor``; or Refused."""
    line, deadline = b"", time.monotonic() + REQUEST_WITHIN
    try:
        while b"\n" not in line and len(line) <= REQUEST_MAX:
            connection.settimeout(max(0.01, deadline - time.monotonic()))
            data = connection.recv(REQUEST_MAX)
            if not data:
                break
            line += data
    except OSError:
        raise Refused("no complete request came in time") from None
    text = line.decode("ascii", "replace")
    match = REQUEST.fullmatch(text[:-1]) if text.endswith("\n") else None
    if match is None:
        raise Refused("the request is neither `doctor` nor `set KEY=VALUE`")
    return match[2]


class Answer:
    """Lines for whoever asked, who may be gone or slow; the work goes on."""

    def __init__(self, connection: socket.socket) -> None:
        self._connection: socket.socket | None = connection

    def send(self, text: str) -> None:
        if self._connection is None:
            return
        line = "".join(c if c.isprintable() else "?" for c in text)[:2000]
        try:
            self._connection.settimeout(SEND_WITHIN)
            self._connection.sendall(f"{line}\n".encode())
        except OSError:
            self.close()

    def close(self) -> None:
        if self._connection is None:
            return
        with suppress(OSError):
            self._connection.shutdown(socket.SHUT_RDWR)  # systemd holds it open too
        self._connection.close()
        self._connection = None


# --- A change of the config -------------------------------------------------------------


def with_change(text: str, key: str, value: str) -> str:
    """The config with that one line changed, or added when it is not there."""
    changed, count = re.subn(rf"^{key}=.*$", f"{key}={value}", text, count=1, flags=re.M)
    if count:
        return changed
    return text + ("" if text.endswith("\n") or not text else "\n") + f"{key}={value}\n"


def find_release(box: Box) -> Path:
    """The kept release the box runs, whose installer applies the change."""
    version = update_state.read_version(box.home) or ""
    if not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+(-[0-9A-Za-z.-]+)?", version, re.ASCII):
        raise Refused("this box has no recorded version; change the setting from the console")
    release = box.home / "releases" / version
    if not all((release / name).is_file() for name in NEEDED) or (
        (release / "VERSION").read_text(encoding="utf-8", errors="replace").strip() != version
    ):
        raise Refused(f"the box kept no copy of version {version}; use the console")
    return release


def check_lock(box: Box) -> None:
    """No installer runs. One that starts later takes the lock itself; this look
    lets the asker know at once, and keeps a doctor out of an upgrade's way."""
    try:
        fd = os.open(box.lock, os.O_WRONLY | os.O_CREAT | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600)
    except OSError as error:
        raise Refused(f"the lock of an upgrade could not be opened: {error.strerror}") from None
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        raise Refused("an upgrade or another change is running; ask again later") from None
    finally:
        os.close(fd)


def installer(release: Path, config_file: Path, *options: str) -> list[str]:
    script = str(release / "install/install.sh")
    return ["/bin/bash", script, "--config", str(config_file), *options]


def try_out(box: Box, release: Path, config_file: Path) -> None:
    """The installer accepts the new config and would run."""
    try:
        done = subprocess.run(
            installer(release, config_file, "--dry-run"),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            timeout=CHECK_WITHIN,
            env=box.environment,
            cwd="/",
            check=False,
        )
    except subprocess.TimeoutExpired:
        raise Refused("the installer's dry run did not end") from None
    if done.returncode == 0:
        return
    lines = done.stdout.decode("utf-8", "replace").splitlines()
    problems = [line for line in lines if line.startswith("config error: ")] or lines[-3:]
    raise Refused("the installer does not accept the change: " + "; ".join(problems))


def install(box: Box, release: Path, config_file: Path) -> int:
    return subprocess.run(
        installer(release, config_file),
        stdin=subprocess.DEVNULL,
        env=box.environment,
        cwd="/",
        check=False,
    ).returncode


def apply(box: Box, release: Path, new: Path, old: Path) -> str:
    """Run the installer with the new config; how that ended (``update_state``)."""
    code = install(box, release, new)
    print(f"the installer ended with exit code {code}", flush=True)
    if code == 0:
        return update_state.DONE
    # There was no marker before, so this one is from the run that just failed.
    if update_state.read_marker(box.home) is None:
        return update_state.NOT_STARTED
    print("putting the settings back as they were", flush=True)
    code = install(box, release, old)
    print(f"the installer ended with exit code {code}", flush=True)
    return update_state.PUT_BACK if code == 0 else update_state.FAILED


def change_setting(box: Box, change: str, answer: Answer) -> int:
    for stale in box.home.glob("new-settings.*"):  # left by a killed run
        shutil.rmtree(stale, ignore_errors=True)
    key, value = box_settings.parse(change)
    if update_state.read_marker(box.home) is not None:
        raise Refused("an upgrade is under way or has failed; see `runnerbox status`")
    check_lock(box)
    release = find_release(box)
    text = box.config.read_text(encoding="ascii")
    values = config.parse_lines(config.split_lines(text.encode("ascii")))
    before = values.get(key, "")
    if before == value:
        raise Refused(f"{key} is already {value}")
    box_settings.check_box(key, value, values, box.capacity())
    # Root's alone (0700): the config holds the heartbeat address.
    with tempfile.TemporaryDirectory(prefix="new-settings.", dir=box.home) as folder:
        new, old = Path(folder, "new.env"), Path(folder, "old.env")
        old.write_text(text, encoding="ascii")
        new.write_text(with_change(text, key, value), encoding="ascii")
        try_out(box, release, new)
        answer.send("accepted")
        answer.close()
        record = update_state.Change(key, before, value, float(int(time.time())))
        update_state.write_change(box.home, record)
        result = apply(box, release, new, old)
        update_state.write_change(box.home, record.ended_now(result))
    print(f"{key}={value}: {result}", flush=True)
    return 0 if result == update_state.DONE else 1


# --- The full doctor ----------------------------------------------------------------------


def run_doctor(box: Box, answer: Answer) -> int:
    """Its own locks keep it apart from the probes' timer and other runs."""
    check_lock(box)
    with subprocess.Popen(
        [str(box.command), "doctor"],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        env=box.environment,
        cwd="/",
    ) as doctor:
        for line in doctor.stdout:
            answer.send(line.decode("utf-8", "replace").rstrip("\n"))
        code = doctor.wait()
    answer.send(f"exit {code}")
    print(f"doctor ended with exit code {code}", flush=True)
    return 0


# --- Entry point --------------------------------------------------------------------------


def serve(connection: socket.socket, box: Box) -> int:
    answer = Answer(connection)
    try:
        change = read_request(connection)
        print("asked for " + ("doctor" if change is None else change), flush=True)
        return run_doctor(box, answer) if change is None else change_setting(box, change, answer)
    except Refused as refusal:
        print(f"refused: {refusal}", flush=True)
        answer.send(f"refused: {refusal}")
        return 1
    except Exception as error:
        # Never the error's own text: it could quote the config.
        answer.send(f"refused: the service failed: {type(error).__name__}")
        raise
    finally:
        answer.close()


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        prog="runnerbox admin-service",
        description="answer one request on standard input; runnerbox-admin.socket starts it",
    )
    parser.parse_args(argv)
    if os.geteuid() != 0:
        print("runnerbox admin-service: only the box's own unit runs it", file=sys.stderr)
        return 2
    return serve(socket.socket(fileno=os.dup(0)), Box())
