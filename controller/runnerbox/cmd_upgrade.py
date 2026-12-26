"""``runnerbox upgrade``: ask the box to install a published version.

The admin runs it, without root. It writes one line to the update socket and
prints the answer: ``accepted``, or why the updater refused. The updater
(``install/updater/update-box``) checks everything itself; what this command
checks first only saves a round trip. Once accepted, the update goes on without
the connection: follow it with ``runnerbox status`` or in the journal.

Exit codes: 0 accepted, 1 refused or no answer, 2 usage error.
"""

from __future__ import annotations

import argparse
import re
import sys

from runnerbox import request

SOCKET = "/run/runnerbox-update.sock"
UNIT = "runnerbox-update.socket"
VERSION = re.compile(r"[0-9]{1,5}(\.[0-9]{1,5}){2}(-rc\.[0-9]{1,5})?", re.ASCII)
SHA256 = re.compile(r"[0-9a-f]{64}")
ANSWER_WITHIN = 600.0  # seconds; the updater downloads and checks before it answers
JOURNAL = "journalctl -u 'runnerbox-update@*'"


def _version(text: str) -> str:
    if not VERSION.fullmatch(text):
        raise argparse.ArgumentTypeError("not a version such as 1.2.3 or 1.2.3-rc.1")
    return text


def _sha256(text: str) -> str:
    if not SHA256.fullmatch(text):
        raise argparse.ArgumentTypeError("not a SHA-256: 64 digits, a to f in lower case")
    return text


def main(argv: list[str], path: str = SOCKET) -> int:
    parser = argparse.ArgumentParser(
        prog="runnerbox upgrade", description="ask the box to install a published version"
    )
    parser.add_argument("version", type=_version, help="the version to install, without the v")
    parser.add_argument("sha256", type=_sha256, help="of its tarball, from the release page")
    parser.add_argument("replaces", type=_version, help="the version `runnerbox status` shows")
    args = parser.parse_args(argv)
    line = f"{args.version} {args.sha256} {args.replaces}\n"
    try:
        answer = next(request.ask(line, path, UNIT, JOURNAL, ANSWER_WITHIN), "")
    except request.Unanswered as why:
        problem = str(why)
    else:
        if answer == "accepted":
            print(answer)
            return 0
        problem = answer or f"no answer: another update may be running; see {JOURNAL}"
    print(f"runnerbox upgrade: {problem}", file=sys.stderr)
    return 1
