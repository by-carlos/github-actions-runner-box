"""``runnerbox upgrade`` against a socket of the test's own."""

from __future__ import annotations

import os
import re
import socket
import threading
from pathlib import Path

import pytest

from runnerbox import cmd_upgrade
from test_update_box import load

REPO = Path(__file__).resolve().parents[1]
DIGEST = "0123456789abcdef" * 4
ARGS = ["1.1.0", DIGEST, "1.0.0"]


@pytest.fixture
def path(tmp_path, monkeypatch) -> str:
    monkeypatch.chdir(tmp_path)  # a socket's path has room for about 100 characters
    return "s"


def updater(path: str, reply: bytes | None) -> list[bytes]:
    """Take one connection, read its line, answer; what was read."""
    server, got = socket.socket(socket.AF_UNIX), []
    server.bind(path)
    server.listen()

    def serve():
        with server, server.accept()[0] as connection:
            if reply is not None:  # else hang up at once, as systemd does
                got.append(connection.recv(4096))
                connection.sendall(reply)

    threading.Thread(target=serve, daemon=True).start()
    return got


def test_an_accepted_request(path, capsys):
    got = updater(path, b"accepted\n")
    assert cmd_upgrade.main(ARGS, path) == 0
    assert capsys.readouterr().out == "accepted\n"
    assert got == [f"1.1.0 {DIGEST} 1.0.0\n".encode()]
    # Exactly the form the updater takes.
    assert load().REQUEST.fullmatch(got[0].decode()).groups() == tuple(ARGS)


@pytest.mark.parametrize(
    ("reply", "said"),
    [
        (b"refused: there is no tag v1.1.0\n", "refused: there is no tag v1.1.0"),
        (b"refused: \x1b[2Jgone\n", "refused: ?[2Jgone"),
        (b"", "another update may be running"),
        (None, "another update may be running"),
    ],
)
def test_anything_else_is_a_failure(path, capsys, reply, said):
    updater(path, reply)
    assert cmd_upgrade.main(ARGS, path) == 1
    shown = capsys.readouterr()
    assert shown.out == ""
    assert said in shown.err


def test_no_answer_in_time(path, capsys, monkeypatch):
    monkeypatch.setattr(cmd_upgrade, "ANSWER_WITHIN", 0.2)
    with socket.socket(socket.AF_UNIX) as server:
        server.bind(path)
        server.listen()
        assert cmd_upgrade.main(ARGS, path) == 1
    assert "no answer yet" in capsys.readouterr().err


def test_no_socket(path, capsys):
    assert cmd_upgrade.main(ARGS, path) == 1
    assert "does not exist" in capsys.readouterr().err


@pytest.mark.skipif(os.geteuid() == 0, reason="root can use every socket")
def test_another_user(path, capsys):
    updater(path, b"accepted\n")
    Path(path).chmod(0)
    assert cmd_upgrade.main(ARGS, path) == 1
    assert "ADMIN_USER" in capsys.readouterr().err


@pytest.mark.parametrize(
    "args",
    [
        [],
        ARGS[:2],
        ["v1.1.0", *ARGS[1:]],
        ["1.1.0-beta", *ARGS[1:]],
        ["1.1.0", DIGEST.upper(), "1.0.0"],
        ["1.1.0", DIGEST, "latest"],
        [*ARGS, "more"],
    ],
)
def test_usage_errors_exit_2_and_send_nothing(path, args):
    with pytest.raises(SystemExit) as error:
        cmd_upgrade.main(args, path)
    assert error.value.code == 2


def test_the_command_and_the_unit_name_the_same_socket():
    unit = (REPO / "install/systemd/runnerbox-update.socket").read_text()
    assert re.search(r"^ListenStream=(.*)$", unit, re.M)[1] == cmd_upgrade.SOCKET
