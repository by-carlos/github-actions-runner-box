"""``runnerbox set KEY=VALUE``: ask the box to change one of its settings.

The admin runs it, without root. It writes one line to the admin socket and
prints the answer: ``accepted``, or why the box refused. The root service behind
the socket (``admin_service``) checks everything itself; what this command checks
first only saves a round trip. Once accepted, the change goes on without the
connection: follow it with ``runnerbox status`` or in the journal.

Exit codes: 0 accepted, 1 refused or no answer, 2 usage error.
"""

from __future__ import annotations

import argparse
import sys

from runnerbox import box_settings, request

SOCKET = "/run/runnerbox-admin.sock"
UNIT = "runnerbox-admin.socket"
JOURNAL = "journalctl -u 'runnerbox-admin@*'"
ANSWER_WITHIN = 180.0  # seconds; the service tries the change out before it answers


def _change(text: str) -> str:
    try:
        key, value = box_settings.parse(text)
    except box_settings.Refused as why:
        raise argparse.ArgumentTypeError(str(why)) from None
    return f"{key}={value}"


def main(argv: list[str], path: str = SOCKET) -> int:
    parser = argparse.ArgumentParser(
        prog="runnerbox set",
        description="ask the box to change one setting: " + ", ".join(box_settings.SETTABLE),
    )
    parser.add_argument("change", type=_change, metavar="KEY=VALUE", help="for example SLOTS=3")
    args = parser.parse_args(argv)
    try:
        answer = next(request.ask(f"set {args.change}\n", path, UNIT, JOURNAL, ANSWER_WITHIN), "")
    except request.Unanswered as why:
        problem = str(why)
    else:
        if answer == "accepted":
            print(answer)
            return 0
        problem = answer or f"no answer: another request may be running; see {JOURNAL}"
    print(f"runnerbox set: {problem}", file=sys.stderr)
    return 1
