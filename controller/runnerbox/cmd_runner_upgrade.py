"""``runnerbox runner-upgrade``: install another pinned runner version (design D5).

``runner-upgrade <version> <sha256>`` changes only the GitHub runner, without a
release of this project. It also goes back to an earlier version. In order:

1. download the runner and check it against the SHA-256 given; a mismatch stops
   here, before anything on the box changes;
2. drain: set the drain flag and wait until no slot holds a JIT file (at most
   ``DRAIN_WAIT_MINUTES``);
3. unpack the runner read-only and switch the ``current`` link to it; the
   previous tree stays for a rollback;
4. start the new runner once (``first_start``);
5. write the box pin, so the installer keeps this version (plan decision D-9);
6. end the drain;
7. delete the runner trees that are neither this version nor the previous one.

If step 4 or 5 fails, the link goes back to the previous tree and the box pin
stays as it was. The drain ends on every way out. Slots need no restart: each
job looks the ``current`` link up when it starts.

It shares the drain flag with the installer, so both take one lock and the
second to start refuses.

Exit codes: 0 done, 1 failed (one line names the cause), 2 usage or bad config.
"""

from __future__ import annotations

import argparse
import contextlib
import fcntl
import hashlib
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from collections.abc import Iterator
from pathlib import Path

from runnerbox import config

URL = "https://github.com/actions/runner/releases/download"
CONTROLLER_UNIT = "runnerbox-controller.service"
DEFAULT_DRAIN_WAIT = "30"  # minutes (plan D-22)
DRAIN_POLL = 2.0  # seconds
START_TIMEOUT = 60  # seconds
NOBODY = 65534
VERSION = re.compile(r"[0-9]+\.[0-9]+\.[0-9]+", re.ASCII)
LOCK_FILE = "run/lock/runnerbox-upgrade.lock"  # RB_LOCK_FILE in install/lib/common.sh


class UpgradeError(Exception):
    """The upgrade failed; the message is the one line the operator sees."""


class Stopped(UpgradeError):
    """A signal asked the upgrade to stop."""


def say(text: str) -> None:
    print(text, flush=True)


def call(*command: str | Path) -> None:
    """Run a command; a failure becomes one line with its last message."""
    proc = subprocess.run([str(c) for c in command], capture_output=True, text=True, check=False)
    if proc.returncode != 0:
        lines = proc.stderr.strip().splitlines() or [f"exit {proc.returncode}"]
        raise UpgradeError(f"{command[0]} failed: {lines[-1]}")


def replace_file(path: Path, text: str) -> None:
    """Write through a rename: a link under this name is replaced, not followed."""
    fd, tmp = tempfile.mkstemp(prefix=f"{path.name}.", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="ascii") as f:
            f.write(text)
            f.flush()
            os.fchmod(f.fileno(), 0o644)
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except BaseException:
        os.unlink(tmp)
        raise


@contextlib.contextmanager
def only_upgrade(path: Path) -> Iterator[None]:
    """Hold the lock the installer takes too, or refuse at once."""
    path.parent.mkdir(parents=True, exist_ok=True)
    # Root's alone, and never through a planted link.
    fd = os.open(path, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600)
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise UpgradeError(
                f"another install.sh or runner-upgrade is running on this box (lock /{LOCK_FILE});"
                " nothing was changed; run it again when that one has finished"
            ) from None
        yield
    finally:
        os.close(fd)


class RunnerUpgrade:
    """One upgrade of the box under ``root`` (paths: plan decision D-21)."""

    def __init__(self, root: Path, version: str, sha256: str) -> None:
        self.version, self.sha256 = version, sha256
        self.config = root / "etc/runnerbox/box.env"
        self.pin = root / "etc/runnerbox/runner.pin"
        self.trees = root / "opt/runnerbox/runner"
        self.current = self.trees / "current"
        self.drop = root / "run/runnerbox/drop"
        self.drain = root / "run/runnerbox/drain"
        self.lock = root / LOCK_FILE
        self.pin_text = f"VERSION={version}\nSHA256={sha256}\n"

    def run(self) -> None:
        with only_upgrade(self.lock):
            self._upgrade()

    def _upgrade(self) -> None:
        minutes = self.drain_wait()
        previous = os.readlink(self.current) if self.current.is_symlink() else None
        pinned = self.pin.read_text() if self.pin.is_file() else ""
        if previous == self.version and pinned == self.pin_text:
            say(f"runner {self.version} is already installed and pinned")
            return
        with tempfile.TemporaryDirectory(prefix="runnerbox-upgrade.") as tmp:
            tarball = self.download(Path(tmp))
            try:
                self.start_drain()
                self.wait_until_idle(minutes)
                self.unpack(tarball)
                self.switch(previous)
            finally:
                self.drain.unlink(missing_ok=True)
                say("drain off")
        say(f"runner {self.version} is installed and pinned")
        if previous not in (None, self.version):
            say(f"runner {previous} is kept for a rollback")
            try:
                self.delete_old_trees(keep={self.version, Path(previous).name})
            except Stopped as err:
                raise UpgradeError(
                    f"{err}; runner {self.version} is installed and pinned, but old runners are"
                    " left; the next change of version deletes them"
                ) from err

    def drain_wait(self) -> int:
        minutes = config.load(self.config).get("DRAIN_WAIT_MINUTES") or DEFAULT_DRAIN_WAIT
        if not re.fullmatch(r"[0-9]{1,4}", minutes):
            raise config.ConfigError(
                str(self.config), 0, "value", "DRAIN_WAIT_MINUTES must be a whole number"
            )
        return int(minutes)

    def download(self, folder: Path) -> Path:
        name = f"actions-runner-linux-x64-{self.version}.tar.gz"
        tarball = folder / name
        call("curl", "-fsSL", "--proto", "=https", "--retry", "3", "-o", tarball,
             f"{URL}/v{self.version}/{name}")  # fmt: skip
        with tarball.open("rb") as f:
            found = hashlib.file_digest(f, "sha256").hexdigest()
        if found != self.sha256:
            raise UpgradeError(f"{name} does not match the SHA-256 given; nothing was changed")
        say(f"runner {self.version} downloaded, SHA-256 verified")
        return tarball

    def start_drain(self) -> None:
        if self.drain.exists():
            say("the box was already draining; the drain ends with this upgrade")
        replace_file(self.drain, "")
        say("drain on: no new jobs")
        # Starts by hand count against the unit's start limit: clear the count.
        with contextlib.suppress(UpgradeError):
            call("systemctl", "reset-failed", CONTROLLER_UNIT)
        # As in the installer (install/lib/upgrade.sh): the restart waits for a
        # poll that began before the flag, so no JIT file can appear afterwards.
        try:
            call("systemctl", "try-restart", CONTROLLER_UNIT)
        except UpgradeError as err:
            say(f"the controller did not restart, so it hands out nothing: {err}")

    def wait_until_idle(self, minutes: int) -> None:
        deadline = time.monotonic() + minutes * 60
        told: list[str] = []
        while busy := sorted(path.parent.name for path in self.drop.glob("*/jit")):
            if time.monotonic() >= deadline:
                raise UpgradeError(
                    f"still busy after {minutes} min: slot {', '.join(busy)}; the runner was not"
                    " changed (try again later, or raise DRAIN_WAIT_MINUTES)"
                )
            if busy != told:
                say(f"waiting for slot {', '.join(busy)}")
                told = busy
            time.sleep(DRAIN_POLL)
        say("every slot is idle")

    def unpack(self, tarball: Path) -> None:
        tree = self.trees / self.version
        # A tree gets its final name only once complete, so an existing one is whole.
        if tree.is_dir():
            say(f"runner {self.version} is already unpacked")
            return
        partial = Path(tempfile.mkdtemp(prefix=".partial.", dir=self.trees))
        try:
            call("tar", "-xzf", tarball, "-C", partial, "--no-same-owner")
            call("chmod", "-R", "a-w,a+rX", partial)
            partial.rename(tree)
        except BaseException:
            shutil.rmtree(partial, ignore_errors=True)
            raise
        say(f"runner {self.version} unpacked")

    def switch(self, previous: str | None) -> None:
        """Switch, start once, pin; or go back to ``previous``."""
        try:
            self.point_to(self.version)
            self.first_start()
            replace_file(self.pin, self.pin_text)
        except BaseException as err:
            if previous is None:
                self.current.unlink(missing_ok=True)
            else:
                self.point_to(previous)
            raise UpgradeError(
                f"{err}; back on runner {previous or 'none'}, box pin unchanged"
            ) from err

    def point_to(self, version: str) -> None:
        new = self.trees / "current.new"
        new.unlink(missing_ok=True)
        new.symlink_to(version)
        os.replace(new, self.current)  # switches the link in one move
        say(f"current runner is {version}")

    def delete_old_trees(self, keep: set[str]) -> None:
        """Delete every runner tree not in ``keep``: the version now current and
        pinned, and the one in use just before the switch, which is the way back.

        The upgrade is done by now, so a tree that cannot go is only reported.
        """
        # What a stopped run left (``.partial.*``) sorts first and so goes first: it
        # can hold the name a tree needs below. The lock is held, so none is in use.
        for tree in sorted(self.trees.iterdir()):
            left = tree.name.startswith(".partial.")
            if tree.name in keep or tree.is_symlink():
                continue
            if not left and not VERSION.fullmatch(tree.name):
                continue
            # A tree under its version's name is taken for whole (``unpack``), so
            # it loses that name before anything in it goes.
            gone = tree if left else self.trees / f".partial.{tree.name}"
            try:
                if not left:
                    tree.rename(gone)
                call("chmod", "-R", "u+w", gone)
                call("rm", "-rf", "--", gone)
            except Stopped:
                raise
            except (UpgradeError, OSError) as err:
                say(f"old runner {tree.name} was not deleted: {err}")
            else:
                say(f"old runner {tree.name} deleted")

    def first_start(self) -> None:
        """Start the runner's own program once and have it say its version.

        That loads its runtime and libraries, which is what breaks when a
        runner does not fit the box; registering needs a job. The runner
        writes into its own directory, so this starts a throwaway copy, and as
        ``nobody``, never as root.
        """
        with tempfile.TemporaryDirectory(prefix=".partial.", dir=self.trees) as tmp:
            Path(tmp).chmod(0o755)
            copy = Path(tmp) / "runner"
            call("cp", "-r", "--", self.current.resolve(), copy)
            call("chmod", "-R", "u+w", copy)
            if os.geteuid() == 0:
                os.chown(copy, NOBODY, NOBODY)
            try:
                proc = subprocess.run(
                    ["setpriv", f"--reuid={NOBODY}", f"--regid={NOBODY}", "--clear-groups",
                     "--no-new-privs", "--", str(copy / "bin/Runner.Listener"), "--version"],
                    capture_output=True,
                    text=True,
                    errors="replace",
                    check=False,
                    stdin=subprocess.DEVNULL,
                    timeout=START_TIMEOUT,
                    cwd=copy,
                    env={"PATH": os.environ.get("PATH", os.defpath), "HOME": str(copy)},
                )  # fmt: skip
            except subprocess.TimeoutExpired:
                cause = f"no answer in {START_TIMEOUT} s"
            else:
                answer = proc.stdout.strip()
                if proc.returncode == 0 and answer == self.version:
                    say(f"runner {self.version} started")
                    return
                lines = (proc.stderr.strip() or answer).splitlines() or ["no output"]
                cause = f"exit {proc.returncode}: {lines[0][:200]}"
        raise UpgradeError(f"runner {self.version} failed its first start ({cause})")


def _on_signal(number: int, _frame: object) -> None:
    # The way out must not be interrupted by a second signal.
    for other in (signal.SIGHUP, signal.SIGINT, signal.SIGTERM):
        signal.signal(other, signal.SIG_IGN)
    raise Stopped(f"stopped by {signal.Signals(number).name}")


def _version(text: str) -> str:
    if not VERSION.fullmatch(text):
        raise argparse.ArgumentTypeError("expected a version such as 2.339.1")
    return text


def _sha256(text: str) -> str:
    if not re.fullmatch(r"[0-9a-f]{64}", text.lower(), re.ASCII):
        raise argparse.ArgumentTypeError("expected 64 hexadecimal digits")
    return text.lower()


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        prog="runnerbox runner-upgrade",
        description="Install a runner version and pin the box to it. Run as root.",
    )
    parser.add_argument("version", type=_version, help="runner version, such as 2.339.1")
    parser.add_argument(
        "sha256", type=_sha256, help="SHA-256 of actions-runner-linux-x64-<version>.tar.gz"
    )
    try:
        args = parser.parse_args(argv)
    except SystemExit as exit_:
        return int(exit_.code or 0)
    # A prefix for every path, as in the installer: empty on a box.
    root = os.environ.get("RB_ROOT", "")
    if not root and os.geteuid() != 0:
        print("runner-upgrade: run as root", file=sys.stderr)
        return 2

    os.umask(0o022)
    for number in (signal.SIGHUP, signal.SIGINT, signal.SIGTERM):
        signal.signal(number, _on_signal)
    try:
        RunnerUpgrade(Path(root or "/"), args.version, args.sha256).run()
    except config.ConfigError as err:
        print(err, file=sys.stderr)
        return 2
    except (UpgradeError, OSError) as err:
        print(f"runner-upgrade: {err}", file=sys.stderr)
        return 1
    return 0
