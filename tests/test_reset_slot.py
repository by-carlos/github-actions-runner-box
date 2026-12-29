"""reset-slot against a staged root, without root (plan stage S14).

``RB_ROOT`` points every path at a staged root whose ``/proc`` holds made-up
processes and whose slot user has this test's own uid, so files made here
count as the slot's. Small stand-ins log what they are asked to do together
with what exists at that moment, which is how the order of the steps is
checked. ``find`` and ``rm`` are real; the script never leaves the staged root.
"""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
SCRIPT = REPO / "install" / "libexec" / "reset-slot"
# Above the kernel's highest possible pid, should a real kill ever see one.
SLOT_PID, SUBID_PID, SAVED_PID, OTHER_PID, ZOMBIE_PID = range(9_999_901, 9_999_906)

pytestmark = pytest.mark.skipif(os.geteuid() == 0, reason="the slot user is never uid 0")

LOG = r"""#!/bin/bash
r=$RB_ROOT/run/runnerbox
has() { [[ -e $1 ]] && echo yes || echo no; }
args=$*
echo "$(basename "$0") ${args//$'\n'/ } | ready=$(has "$r/state/1/ready")" \
    "home=$(has "$RB_ROOT/srv/runnerbox/slots/1/workspace")" >>"$STUBS/log"
"""
STUBS = {
    "nft": '[[ ! -e $STUBS/no-table ]] || { echo "No such file or directory" >&2; exit 1; }',
    "kill": """
for pid in "${@:2}"; do
    grep -qx "$pid" "$STUBS/unkillable" 2>/dev/null || rm -r "$RB_ROOT/proc/$pid"
done""",
    "findmnt": """
if [[ $* == *-T* ]]; then
    echo "$RB_ROOT/srv/runnerbox/slots xfs rw,nosuid,nodev,prjquota"
else
    cat "$STUBS/mounts"
fi""",
    "setpriv": "[[ ! -e $STUBS/no-keyctl ]]",
    "chown": "",
    "xfs_quota": "",
    "find": 'exec /usr/bin/find "$@"',
}


class Slot:
    def __init__(self, tmp: Path):
        self.root, self.stubs, self.bin = tmp / "root", tmp / "stubs", tmp / "bin"
        self.outside = tmp / "outside"
        for path in (self.stubs, self.bin, self.outside):
            path.mkdir()
        for name, body in STUBS.items():
            (self.bin / name).write_text(LOG + body + "\n")
            (self.bin / name).chmod(0o755)
        self.state = self.dir("run/runnerbox/state/1")
        self.drop = self.dir("run/runnerbox/drop/1")
        self.xdg = self.dir("run/runnerbox/xdg/1")
        self.home = self.dir("srv/runnerbox/slots/1")
        self.tmp, self.shm = self.dir("var/tmp"), self.dir("dev/shm")
        self.dir("etc")
        self.accounts(os.getuid())
        (self.root / "etc/subuid").write_text("rbslot1:1000000:65536\nrbslot2:1065536:65536\n")
        self.mounts(f"{self.tmp} ext4 rw,relatime", f"{self.shm} tmpfs rw,nosuid,nodev")
        self.process(1, 0)
        (self.home / "workspace").mkdir()
        (self.home / "workspace" / "secret").write_text("from the last job")
        (self.xdg / "docker.sock").touch()
        (self.drop / "jit").write_text("spent")
        (self.state / "ready").touch()

    def dir(self, name: str) -> Path:
        path = self.root / name
        path.mkdir(parents=True)
        return path

    def accounts(self, uid: int) -> None:
        lines = f"root:x:0:0::/root:/bin/sh\nrbslot1:x:{uid}:{os.getgid() or 1}::/:/bin/false\n"
        (self.root / "etc/passwd").write_text(lines)

    def mounts(self, *lines: str) -> None:
        (self.stubs / "mounts").write_text("\n".join(lines) + "\n")

    def process(self, pid: int, *uids: int, state: str = "S (sleeping)", threads: int = 1) -> None:
        ids = "\t".join(str(uid) for uid in (list(uids) * 4)[:4])
        status = f"Name:\tx\nUmask:\t0022\nState:\t{state}\nPid:\t{pid}\nUid:\t{ids}\nGid:\t0\n"
        status += f"Threads:\t{threads}\nSigQ:\t0/1\n"
        path = self.root / "proc" / str(pid)
        path.mkdir(parents=True)
        (path / "status").write_text(status)

    def run(self, *args: str) -> subprocess.CompletedProcess[str]:
        proc = subprocess.run(
            [str(SCRIPT), *(args or ("1",))],
            capture_output=True,
            text=True,
            check=False,
            env={
                "PATH": f"{self.bin}:/usr/bin:/bin",
                "RB_ROOT": str(self.root),
                "STUBS": str(self.stubs),
            },
        )
        print(proc.stdout + proc.stderr)
        return proc

    def calls(self, name: str) -> list[str]:
        path = self.stubs / "log"
        lines = path.read_text().splitlines() if path.exists() else []
        return [line for line in lines if line.startswith(name + " ")]

    @property
    def markers(self) -> set[str]:
        return {path.name for path in self.state.iterdir()}


@pytest.fixture
def slot(tmp_path: Path) -> Slot:
    return Slot(tmp_path)


# --- The good path --------------------------------------------------------------


def test_reset_leaves_an_empty_ready_slot(slot):
    proc = slot.run()
    assert proc.returncode == 0, proc.stderr
    assert slot.markers == {"ready"}
    for path in (slot.home, slot.xdg):
        assert path.stat().st_mode & 0o777 == 0o700
    assert list(slot.xdg.iterdir()) == []
    temporary = [slot.home / "tmp", slot.home / "var-tmp"]
    runtime = slot.home / "xdg"
    assert sorted(slot.home.iterdir()) == [*temporary, runtime]
    assert list(runtime.iterdir()) == []
    assert runtime.stat().st_mode & 0o7777 == 0o700
    for path in temporary:
        assert list(path.iterdir()) == []
        assert path.stat().st_mode & 0o7777 == 0o1777
    assert list(slot.drop.iterdir()) == []
    ids = f"{os.getuid()}:{os.getgid()}"
    assert [call.split(" |")[0] for call in slot.calls("chown")] == [
        f"chown {ids} {slot.home}",
        f"chown {ids} {slot.xdg}",
        f"chown {ids} {slot.home}/tmp",
        f"chown {ids} {slot.home}/var-tmp",
        f"chown {ids} {slot.home}/xdg",
    ]


def test_ready_goes_first_and_the_kill_comes_before_the_wipe(slot):
    slot.process(SLOT_PID, os.getuid())
    assert slot.run().returncode == 0
    kills = slot.calls("kill")
    assert kills == [f"kill -KILL {SLOT_PID} | ready=no home=yes"]
    # Every command the reset ran found the ready marker gone already.
    calls = (slot.stubs / "log").read_text().splitlines()
    assert calls and all("ready=no" in call for call in calls)
    # Keyrings are cleared, and the disk cap set, on a wiped slot.
    assert all("home=no" in call for call in slot.calls("setpriv") + slot.calls("xfs_quota"))


def test_new_home_joins_the_disk_cap_project(slot):
    assert slot.run().returncode == 0
    (call,) = slot.calls("xfs_quota")
    assert f"project -s -p {slot.home} 1001 {slot.root}/srv/runnerbox/slots |" in call


def test_keyrings_are_cleared_as_the_slot_user(slot):
    assert slot.run().returncode == 0
    (call,) = slot.calls("setpriv")
    assert f"--reuid={os.getuid()} --regid={os.getgid()} --clear-groups keyctl session" in call


# --- Kill -----------------------------------------------------------------------


def test_kills_by_every_kind_of_uid_and_leaves_the_rest(slot):
    mine = os.getuid()
    slot.process(SLOT_PID, mine)
    slot.process(SUBID_PID, 1_065_535)  # the last subordinate id
    slot.process(SAVED_PID, 0, 0, mine, 0)
    slot.process(OTHER_PID, 1_065_536)  # the first one of slot 2
    slot.process(ZOMBIE_PID, mine, state="Z (zombie)")
    assert slot.run().returncode == 0
    (call,) = slot.calls("kill")
    assert call.split(" |")[0] == f"kill -KILL {SLOT_PID} {SUBID_PID} {SAVED_PID}"
    assert (slot.root / f"proc/{OTHER_PID}").exists()


def test_process_whose_first_thread_has_ended_is_killed(slot):
    """It shows as a zombie while its other threads run (issue #45)."""
    slot.process(SLOT_PID, os.getuid(), state="Z (zombie)", threads=2)
    assert slot.run().returncode == 0
    (call,) = slot.calls("kill")
    assert call.split(" |")[0] == f"kill -KILL {SLOT_PID}"


def test_process_whose_first_thread_has_ended_quarantines_when_it_survives(slot):
    slot.process(SLOT_PID, os.getuid(), state="Z (zombie)", threads=2)
    (slot.stubs / "unkillable").write_text(f"{SLOT_PID}\n")
    proc = slot.run()
    assert proc.returncode == 1
    assert f"QUARANTINED: 1 process(es) left: {SLOT_PID}" in proc.stderr


def test_process_that_survives_quarantines_the_slot(slot):
    slot.process(SLOT_PID, os.getuid())
    (slot.stubs / "unkillable").write_text(f"{SLOT_PID}\n")
    proc = slot.run()
    assert proc.returncode == 1
    assert slot.markers == {"quarantined"}
    assert len(slot.calls("kill")) == 20
    assert f"QUARANTINED: 1 process(es) left: {SLOT_PID}" in proc.stderr


def test_unreadable_process_list_quarantines_the_slot(slot):
    (slot.root / "proc/1/status").unlink()
    proc = slot.run()
    assert proc.returncode == 1
    assert slot.markers == {"quarantined"}
    assert "the process list could not be read" in proc.stderr


# --- Wipe -----------------------------------------------------------------------


def test_never_follows_a_symlink_out_of_the_slot(slot):
    precious = slot.outside / "precious"
    precious.write_text("keep")
    traps = [
        slot.home / "to-dir",
        slot.home / "workspace" / "to-file",
        slot.xdg / "to-dir",
        slot.drop / "jit.tmp",
        slot.tmp / "to-dir",
    ]
    for trap in traps:
        trap.symlink_to(precious if trap.name in ("to-file", "jit.tmp") else slot.outside)
    assert slot.run().returncode == 0
    assert precious.read_text() == "keep"
    assert not any(trap.is_symlink() for trap in traps)


def test_deletes_strays_on_writable_mounts_with_odd_names(slot):
    slot.mounts(f"{slot.root}/a\\x20mount tmpfs rw", f"{slot.shm} tmpfs rw")
    strays = [slot.dir("a mount") / "new\nline", slot.shm / "-delete", slot.shm / "deep" / "x"]
    strays[2].parent.mkdir()
    for stray in strays:
        stray.touch()
    assert slot.run().returncode == 0
    assert not any(stray.exists() for stray in strays)


def test_cron_and_at_jobs_go(slot):
    jobs = [
        slot.dir("var/spool/cron/crontabs") / "rbslot1",
        slot.dir("var/spool/cron/atjobs") / "a0000101",
    ]
    for job in jobs:
        job.touch()
    assert slot.run().returncode == 0
    assert not any(job.exists() for job in jobs)


def test_lingering_goes_for_this_slot_only(slot):
    """root owns the file, so the search by owner does not find it."""
    linger = slot.dir("var/lib/systemd/linger")
    for user in ("rbslot1", "rbslot2"):
        (linger / user).touch()
    assert slot.run().returncode == 0
    assert [path.name for path in linger.iterdir()] == ["rbslot2"]


def test_lingering_that_cannot_be_removed_quarantines_the_slot(slot):
    linger = slot.dir("var/lib/systemd/linger")
    (linger / "rbslot1").touch()
    linger.chmod(0o555)
    try:
        proc = slot.run()
    finally:
        linger.chmod(0o755)
    assert proc.returncode == 1
    assert slot.markers == {"quarantined"}
    assert "linger/rbslot1 could not be deleted" in proc.stderr


def test_files_of_others_and_other_places_are_left_alone(slot):
    # Mounts it must not search: read-only, a kernel interface, outside the root.
    skipped = [slot.dir("ro"), slot.dir("sys"), slot.outside]
    slot.mounts(
        f"{skipped[0]} ext4 ro,relatime",
        f"{skipped[1]} sysfs rw",
        f"{skipped[2]} ext4 rw",
        f"{slot.tmp} ext4 rw",
    )
    for path in skipped:
        (path / "file").touch()
    assert slot.run().returncode == 0
    assert all((path / "file").exists() for path in skipped)

    # A file whose owner is neither the slot user nor in its range.
    slot.accounts(54_321)
    other = slot.tmp / "other"
    other.touch()
    assert slot.run().returncode == 0
    assert other.exists()


def test_searches_the_whole_subordinate_range(slot):
    assert slot.run().returncode == 0
    searches = [call for call in slot.calls("find") if str(slot.tmp) in call]
    wanted = f"( -uid {os.getuid()} -o ( -uid +999999 -uid -1065536 ) )"
    assert len(searches) == 2  # delete, then verify
    assert all(wanted in call and "-xdev" in call for call in searches)


# --- Verify and quarantine --------------------------------------------------------


@pytest.fixture
def planted(slot):
    """A slot with a stray file that cannot be deleted."""
    keep = slot.tmp / "keep"
    keep.mkdir()
    (keep / "stray\x1b[31m").touch()
    keep.chmod(0o555)
    yield slot
    if keep.exists():
        keep.chmod(0o755)


def test_planted_stray_file_quarantines_with_an_error_line(planted):
    proc = planted.run()
    assert proc.returncode == 1
    assert planted.markers == {"quarantined"}
    (line,) = proc.stderr.splitlines()
    # <3> is the journal's prefix for the priority "error".
    assert line.startswith("<3>reset-slot: slot 1: QUARANTINED: 2 stray file(s) left: ")
    assert "/var/tmp/keep/" in line and "\x1b" not in line


def test_quarantine_stays_until_root_removes_the_marker(planted):
    assert planted.run().returncode == 1
    marker = planted.state / "quarantined"
    os.utime(marker, (1_000_000, 1_000_000))
    (planted.tmp / "keep").chmod(0o755)
    (planted.drop / "jit").touch()
    proc = planted.run()
    assert proc.returncode == 1
    assert "<3>reset-slot: slot 1: still quarantined" in proc.stderr
    # Its age, which the quarantine alert reads, is not reset by the retries.
    assert marker.stat().st_mtime == 1_000_000
    assert list(planted.drop.iterdir()) == []

    marker.unlink()
    assert planted.run().returncode == 0
    assert planted.markers == {"ready"}


def test_a_mount_that_goes_away_during_the_search_is_no_quarantine(slot):
    """An admin's logout unmounts /run/user/<uid>; the retry has to notice."""
    slot.mounts(f"{slot.root}/run/user/1001 tmpfs rw", f"{slot.tmp} ext4 rw")
    findmnt = slot.bin / "findmnt"
    calls = slot.stubs / "findmnt-calls"
    findmnt.write_text(
        findmnt.read_text().replace(
            'cat "$STUBS/mounts"',
            f'echo >>"{calls}"; cat "$STUBS/mounts"; sed -i /1001/d "$STUBS/mounts"',
        )
    )
    proc = slot.run()
    assert proc.returncode == 0, proc.stderr
    assert slot.markers == {"ready"}
    assert len(calls.read_text().splitlines()) > 1


def test_failed_search_quarantines(slot):
    slot.mounts(f"{slot.root}/gone ext4 rw")
    proc = slot.run()
    assert proc.returncode == 1
    assert "the search for stray files failed" in proc.stderr
    assert slot.markers == {"quarantined"}


def test_keyrings_that_stay_quarantine(slot):
    (slot.stubs / "no-keyctl").touch()
    assert slot.run().returncode == 1
    assert slot.markers == {"quarantined"}


# --- Refusals ---------------------------------------------------------------------


@pytest.mark.parametrize(
    ("name", "text"),
    [
        ("etc/passwd", "root:x:0:0::/root:/bin/sh\n"),
        ("etc/passwd", "rbslot1:x:0:0::/:/bin/sh\n"),
        ("etc/subuid", "rbslot2:1065536:65536\n"),
        ("etc/subuid", "rbslot1:0:65536\n"),
        ("etc/subuid", "rbslot1:1000:65536\n"),
    ],
    ids=["no-user", "root-as-slot", "no-range", "range-from-0", "range-over-real-ids"],
)
def test_unsafe_identity_deletes_nothing(slot, name, text):
    (slot.root / name).write_text(text)
    assert slot.run().returncode == 1
    assert (slot.home / "workspace" / "secret").exists()
    assert slot.markers == set()  # not ready either


def test_no_mounts_deletes_nothing(slot):
    slot.mounts()
    assert slot.run().returncode == 1
    assert (slot.home / "workspace" / "secret").exists()


@pytest.mark.parametrize("args", [("0",), ("../2",), ("1", "2"), ("1x",), ("--check-table",)])
def test_usage_errors_exit_2(slot, args):
    assert slot.run(*args).returncode == 2
    assert slot.markers == {"ready"}


def test_refuses_to_run_without_root():
    proc = subprocess.run([str(SCRIPT), "1"], capture_output=True, text=True, check=False, env={})
    assert proc.returncode == 2
    assert "run as root" in proc.stderr


# --- The table check ----------------------------------------------------------------


def test_missing_firewall_table_takes_the_slot_out_of_service(slot):
    (slot.stubs / "no-table").touch()
    proc = slot.run("--check-table", "1")
    assert proc.returncode == 1
    assert "<3>reset-slot: slot 1: the nftables table inet runnerbox is not loaded" in proc.stderr
    # Neither ready nor busy, so the controller reports it; not a quarantine.
    assert slot.markers == set()
    assert list(slot.drop.iterdir()) == []


def test_loaded_table_passes_the_check(slot):
    assert slot.run("--check-table", "1").returncode == 0
    assert slot.markers == set()
    assert slot.calls("nft")[0].startswith("nft list table inet runnerbox |")
    assert (slot.home / "workspace").exists()  # the check wipes nothing


# --- Errors from the stray search -------------------------------------------------


def break_search(slot: Slot, *errors: str, status: int = 1) -> None:
    """Every stray search also reports these errors and ends with this status."""
    (slot.stubs / "search-errors").write_text("".join(line + "\n" for line in errors))
    find = slot.bin / "find"
    find.write_text(
        find.read_text().replace(
            'exec /usr/bin/find "$@"',
            "if [[ $* == *-print0 ]]; then\n"
            '    /usr/bin/find "$@"\n'
            '    cat "$STUBS/search-errors" >&2\n'
            f"    exit {status}\n"
            "fi\n"
            'exec /usr/bin/find "$@"',
        )
    )


def vanished(path: str) -> str:
    return f"find: '{path}': No such file or directory"


def test_folders_that_vanish_during_the_search_do_not_quarantine(slot):
    break_search(slot, vanished(f"{slot.root}/srv/runnerbox/slots/2/tmp/a"), vanished("x'y"))
    proc = slot.run()
    assert proc.returncode == 0, proc.stderr
    assert slot.markers == {"ready"}
    assert "2 folder(s) vanished during the search for stray files" in proc.stdout


@pytest.mark.parametrize(
    ("errors", "status"),
    [
        ((vanished("a"), "find: 'b': Permission denied"), 1),
        (
            (
                "find: failed to read file names from file system at or below 'a': No such file or "
                "directory",
            ),
            1,
        ),
        ((), 1),
        ((vanished("a"),), 137),
    ],
    ids=["other-error", "walk-cut-short", "silent", "killed"],
)
def test_other_search_failures_quarantine_and_name_the_error(slot, errors, status):
    break_search(slot, *errors, status=status)
    proc = slot.run()
    assert proc.returncode == 1
    assert "the search for stray files failed" in proc.stderr
    assert f"exit {status}" in proc.stderr
    if errors:
        assert errors[-1].split(":")[-1].strip().split()[0] in proc.stderr
    assert slot.markers == {"quarantined"}


def test_a_vanished_mount_point_still_quarantines(slot):
    break_search(slot, vanished(str(slot.tmp)))
    assert slot.run().returncode == 1
    assert slot.markers == {"quarantined"}


def test_a_stray_file_still_quarantines_when_a_folder_vanishes(slot):
    keep = slot.tmp / "keep"
    keep.mkdir()
    (keep / "stray").touch()
    keep.chmod(0o500)
    break_search(slot, vanished("a"))
    try:
        proc = slot.run()
    finally:
        keep.chmod(0o700)
    assert proc.returncode == 1
    assert "stray file(s) left" in proc.stderr
