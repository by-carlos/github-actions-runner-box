"""``runnerbox set`` and ``runnerbox doctor --full`` against a socket of the test's own."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from runnerbox import admin_service, cmd_doctor, cmd_set
from test_cmd_upgrade import path, updater  # noqa: F401

REPO = Path(__file__).resolve().parents[1]


def test_an_accepted_change(path, capsys):  # noqa: F811
    got = updater(path, b"accepted\n")
    assert cmd_set.main(["SLOTS=3"], path) == 0
    assert capsys.readouterr().out == "accepted\n"
    assert got == [b"set SLOTS=3\n"]
    # Exactly the form the service takes.
    assert admin_service.REQUEST.fullmatch(got[0].decode()[:-1])[2] == "SLOTS=3"


@pytest.mark.parametrize(
    ("reply", "said"),
    [
        (b"refused: SLOTS is already 3\n", "refused: SLOTS is already 3"),
        (b"refused: \x1b[2Jgone\n", "refused: ?[2Jgone"),
        (b"", "another request may be running"),
        (None, "another request may be running"),
    ],
)
def test_anything_else_is_a_failure(path, capsys, reply, said):  # noqa: F811
    updater(path, reply)
    assert cmd_set.main(["SLOTS=3"], path) == 1
    shown = capsys.readouterr()
    assert shown.out == ""
    assert said in shown.err


@pytest.mark.parametrize(
    "args",
    [[], ["SLOTS"], ["SLOTS=0"], ["SLOTS", "3"], ["SLOTS_MAX=3"], ["HEARTBEAT_URL=x"], ["a=b"]],
)
def test_usage_errors_exit_2_and_send_nothing(path, args):  # noqa: F811
    with pytest.raises(SystemExit) as error:
        cmd_set.main(args, path)
    assert error.value.code == 2


def test_no_socket(path, capsys):  # noqa: F811
    assert cmd_set.main(["SLOTS=3"], path) == 1
    assert "is runnerbox-admin.socket running?" in capsys.readouterr().err


def test_the_command_and_the_unit_name_the_same_socket():
    unit = (REPO / "install/systemd/runnerbox-admin.socket").read_text()
    assert re.search(r"^ListenStream=(.*)$", unit, re.M)[1] == cmd_set.SOCKET


# --- doctor --full ----------------------------------------------------------------------


@pytest.mark.parametrize("code", [0, 1])
def test_a_full_doctor_shows_its_output_and_ends_the_same(path, capsys, code):  # noqa: F811
    got = updater(path, f"ok   kernel: 6.8\ndoctor: said\nexit {code}\n".encode())
    assert cmd_doctor.ask_for_full_run(path) == code
    assert capsys.readouterr().out == "ok   kernel: 6.8\ndoctor: said\n"
    assert got == [b"doctor\n"]


@pytest.mark.parametrize(
    ("reply", "said"),
    [
        (b"ok   kernel: 6.8\nok   clo", "ok   clo"),  # the service was stopped
        (b"refused: the service failed: OSError\n", "refused: the service failed: OSError"),
        (None, "another request may be running"),
    ],
)
def test_a_doctor_without_a_result_is_not_a_pass(path, capsys, reply, said):  # noqa: F811
    updater(path, reply)
    assert cmd_doctor.ask_for_full_run(path) == 1
    assert said in capsys.readouterr().err


def test_full_asks_only_without_root(monkeypatch, tmp_path):
    asked = []
    monkeypatch.setattr(cmd_doctor, "ask_for_full_run", lambda: asked.append(1) or 0)
    box = cmd_doctor.Box(root=tmp_path, euid=1000)
    assert cmd_doctor.main(["--full"], box) == 0
    assert asked == [1]
    # As root it is the plain run, which stops here for want of a config.
    box = cmd_doctor.Box(root=tmp_path, config=tmp_path / "gone", euid=0)
    assert cmd_doctor.main(["--full"], box) == 2
    assert asked == [1]
