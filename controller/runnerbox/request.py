"""Ask one of the box's root services for something, over its socket.

The admin has no root. What needs it is asked for in one line, written to a
socket that only ``ADMIN_USER`` can open, and a service started by systemd
answers in lines of text. That service checks everything itself.
"""

from __future__ import annotations

import socket
from collections.abc import Iterator

from runnerbox.cmd_status import clean

LINE_MAX = 1 << 16  # bytes


class Unanswered(Exception):
    """The service could not be asked; the text says why."""


def ask(line: str, path: str, unit: str, journal: str, within: float) -> Iterator[str]:
    """The answer's lines as they come, none when the service hung up at once.

    ``within`` is the most seconds between two pieces of the answer.
    """
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as connection:
            connection.settimeout(within)
            connection.connect(path)
            pending = b""
            try:
                connection.sendall(line.encode("ascii"))
                while data := connection.recv(4096):
                    *whole, pending = (pending + data).split(b"\n")
                    for found in whole:
                        yield clean(found.decode("utf-8", "replace"))
                    if len(pending) > LINE_MAX:
                        break
            except (BrokenPipeError, ConnectionResetError):
                pass  # what systemd does to a second connection
            if pending:
                yield clean(pending.decode("utf-8", "replace"))
    except FileNotFoundError:
        raise Unanswered(f"{path} does not exist: is {unit} running?") from None
    except ConnectionRefusedError:
        raise Unanswered(f"nothing listens on {path}: is {unit} running?") from None
    except PermissionError:
        raise Unanswered(f"{path} is not yours to use: run this as the box's ADMIN_USER") from None
    except TimeoutError:
        raise Unanswered(f"no answer yet; see `runnerbox status` and {journal}") from None
