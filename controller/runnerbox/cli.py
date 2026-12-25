"""The ``runnerbox`` command: dispatch a subcommand to its module.

Each subcommand lives in its own module, which exposes
``main(argv: list[str]) -> int`` and parses its own arguments. Modules are
imported only when their subcommand runs, so a module that does not exist
yet reports "not implemented" instead of breaking the others.
"""

from __future__ import annotations

import importlib
import sys

NOT_IMPLEMENTED = 20

SUBCOMMANDS: dict[str, str] = {
    "daemon": "runnerbox.daemon",
    "doctor": "runnerbox.cmd_doctor",
    "status": "runnerbox.cmd_status",
    "failover": "runnerbox.cmd_failover",
    "runner-upgrade": "runnerbox.cmd_runner_upgrade",
    "upgrade": "runnerbox.cmd_upgrade",
    "set": "runnerbox.cmd_set",
    "memory": "runnerbox.cmd_memory",
    "admin-service": "runnerbox.admin_service",
}

USAGE = "usage: runnerbox {" + ",".join(SUBCOMMANDS) + "} [args...]"


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if not args or args[0] in ("-h", "--help"):
        print(USAGE, file=sys.stdout if args else sys.stderr)
        return 0 if args else 2
    name, rest = args[0], args[1:]
    module_name = SUBCOMMANDS.get(name)
    if module_name is None:
        print(f"runnerbox: unknown subcommand {name!r}\n{USAGE}", file=sys.stderr)
        return 2
    try:
        module = importlib.import_module(module_name)
    except ModuleNotFoundError as err:
        if err.name != module_name:
            raise
        print(f"{name}: not implemented", file=sys.stderr)
        return NOT_IMPLEMENTED
    return module.main(rest)
