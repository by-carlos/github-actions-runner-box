"""Does a DHCP server answer the box? The installer asks before an upgrade.

Such a box would fail ``doctor`` after the upgrade and take no job, so the
installer refuses while the old version still runs (design D8).
"""

from __future__ import annotations

from pathlib import Path

from runnerbox import config, probes
from runnerbox.cmd_doctor import Box, ProbeError, Targets, dhcp_probe, find_network

UNKNOWN = 1
ANSWERED = 10  # the installer refuses on this exit code alone


def main(argv: list[str], box: Box | None = None) -> int:
    """``argv``: the config file. Prints what was found, unless nothing was."""
    box = box or Box()
    try:
        targets = Targets.from_config(config.load(Path(argv[0])))
        result = box.attempt(dhcp_probe(find_network(box), targets))
    except (config.ConfigError, OSError, ProbeError) as exc:
        print(exc)
        return UNKNOWN
    if result.outcome == probes.BLOCKED:
        return 0
    print(result.detail)
    return ANSWERED if result.outcome == probes.REACHED else UNKNOWN
