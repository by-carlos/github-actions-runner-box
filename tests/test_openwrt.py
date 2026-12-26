"""The OpenWrt CI-segment script against a stub ``uci`` (design D13, stage S10).

Every test runs under each ash-like shell present: dash, and BusyBox ash, the
shell the router has.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from test_config import load_cases

REPO = Path(__file__).resolve().parents[1]
SCRIPT = REPO / "network" / "openwrt" / "ci-segment.sh"
EXAMPLE = REPO / "network" / "openwrt" / "network.env.example"
GOLDEN = REPO / "tests" / "golden" / "openwrt-dry-run.txt"
MOCK_UCI = REPO / "tests" / "mocks" / "uci"

CONFIG = {
    "CI_VLAN_PARENT": "lan4",
    "CI_VLAN_ID": "20",
    "CI_ROUTER_IP": "192.0.2.1",
    "CI_NETMASK": "255.255.255.0",
    "ROUTER_WAN_IP": "203.0.113.7",
    "TRUSTED_SSH_CIDR": "198.51.100.8,198.51.100.16/28",
    "METRICS_PORTS": "9100,9101",
    "METRICS_CIDR": "198.51.100.40",
}
OPTIONAL = {"ROUTER_WAN_IP", "METRICS_PORTS", "METRICS_CIDR"}
CHECKS = ["uci changes network", "uci changes dhcp", "uci changes firewall"]
COMMITS = ["uci commit network", "uci commit dhcp", "uci commit firewall"]
RELOADS = ["network reload", "dnsmasq reload", "firewall reload"]

SHELLS = {"dash": ["dash"], "busybox": ["busybox", "ash"]}


@pytest.fixture(params=SHELLS)
def shell(request):
    if shutil.which(SHELLS[request.param][0]) is None:
        pytest.skip(f"{request.param} is not installed")
    return SHELLS[request.param]


class Router:
    """Runs the script with the stub ``uci`` and stub init scripts, one log."""

    def __init__(self, tmp_path: Path, shell: list[str]):
        self.shell = shell
        self.config = tmp_path / "network.env"
        self.log = tmp_path / "calls.log"
        self.initd = tmp_path / "init.d"
        self.initd.mkdir()
        self.bin = tmp_path / "bin"
        self.bin.mkdir()
        shutil.copyfile(MOCK_UCI, self.bin / "uci")
        (self.bin / "uci").chmod(0o755)
        for name in ("network", "dnsmasq", "firewall"):
            self.service(name, 0)
        self.write(CONFIG)

    def service(self, name: str, code: int) -> None:
        path = self.initd / name
        path.write_text(f'#!/bin/sh\necho "{name} $*" >>"$UCI_MOCK_LOG"\nexit {code}\n')
        path.chmod(0o755)

    def write(self, values: dict[str, str]) -> None:
        self.config.write_text("".join(f"{k}={v}\n" for k, v in values.items()))

    def run(self, *args: str, **env: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [*self.shell, str(SCRIPT), "--config", str(self.config), *args],
            capture_output=True,
            text=True,
            env={
                "PATH": f"{self.bin}:{os.environ['PATH']}",
                "RB_INITD": str(self.initd),
                "UCI_MOCK_LOG": str(self.log),
                **env,
            },
            check=False,
        )

    def calls(self) -> list[str]:
        return self.log.read_text().splitlines() if self.log.exists() else []


@pytest.fixture
def router(tmp_path, shell):
    return Router(tmp_path, shell)


def test_dry_run_is_the_default_and_matches_the_golden_file(router):
    proc = router.run()
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout == GOLDEN.read_text()
    assert "dry run: nothing changed" in proc.stderr
    assert router.calls() == []


def test_apply_runs_exactly_the_golden_batch_then_commits_and_reloads(router):
    proc = router.run("--apply")
    assert proc.returncode == 0, proc.stderr
    batch = GOLDEN.read_text().splitlines()
    assert router.calls() == [*CHECKS, "uci batch", *batch, *COMMITS, *RELOADS]


def test_every_section_starts_empty_so_a_second_run_adds_no_duplicates():
    lines = GOLDEN.read_text().splitlines()
    sections = [line for line in dict.fromkeys(lines) if re.fullmatch(r"set \w+\.\w+=\w+", line)]
    # An earlier version's DHCP rule is only removed.
    sections.remove("set firewall.ci_dhcp=rule")
    assert len(sections) == 8
    for line in sections:
        name = line.split()[1].split("=")[0]
        start = lines.index(line)
        assert lines[start : start + 3] == [line, f"delete {name}", line]
        assert not any(f" {name}." in earlier for earlier in lines[:start])


def test_no_dhcp_on_the_segment_and_nothing_let_into_the_router(router):
    lines = router.run().stdout.splitlines()
    # ignore, not a missing section: dnsmasq would still answer, from the LAN's
    # pool, a request that claims to be relayed from the LAN.
    assert "set dhcp.ci.ignore='1'" in lines
    assert not [line for line in lines if line.startswith(("add_list dhcp.", "set dhcp.ci.start"))]
    start = lines.index("set firewall.ci_dhcp=rule")
    assert lines[start + 1] == "delete firewall.ci_dhcp"
    assert not [line for line in lines if line.startswith("set firewall.ci_dhcp.")]


@pytest.mark.parametrize("key", ["CI_DHCP_START", "CI_DHCP_LIMIT", "CI_DNS"])
def test_a_dhcp_key_of_an_earlier_version_is_refused(router, key):
    router.config.write_text(f"{key}=1\n")
    refused(router, 1, "unknown-key")


NO_METRICS_RULE = "set firewall.ci_metrics=rule\ndelete firewall.ci_metrics\n"


def golden_without_metrics_rule() -> str:
    """The golden batch with the scraper's rule removed, not just left out:
    an earlier run may have made one."""
    before, _ = GOLDEN.read_text().split(NO_METRICS_RULE)
    return before + NO_METRICS_RULE


def test_without_a_scraper_of_its_own_the_trusted_side_reads_the_metrics(router):
    router.write({**CONFIG, "METRICS_CIDR": ""})
    proc = router.run()
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout == golden_without_metrics_rule().replace(
        "ci_trusted.dest_port='22'", "ci_trusted.dest_port='22 9100 9101'"
    )


# A scraper without ports must get no rule: one without dest_port admits every port.
@pytest.mark.parametrize("scraper", ["", "198.51.100.40"])
def test_optional_values_left_empty(router, scraper):
    router.write({**CONFIG, "ROUTER_WAN_IP": "", "METRICS_PORTS": "", "METRICS_CIDR": scraper})
    proc = router.run()
    assert proc.returncode == 0, proc.stderr
    expected = golden_without_metrics_rule()
    expected = expected.replace("add_list firewall.ci_reject.dest_ip='203.0.113.7'\n", "")
    assert proc.stdout == expected


def test_apply_refuses_when_changes_are_pending(router):
    proc = router.run("--apply", UCI_MOCK_PENDING="firewall")
    assert proc.returncode == 1
    assert "firewall has uncommitted changes" in proc.stderr
    assert router.calls() == CHECKS


@pytest.mark.parametrize("env", [{"UCI_MOCK_BATCH_ERROR": "uci: x"}, {"UCI_MOCK_FAIL": "batch"}])
def test_a_failed_batch_is_reverted_and_never_committed(router, env):
    proc = router.run("--apply", **env)
    assert proc.returncode == 1
    assert "nothing committed" in proc.stderr
    calls = router.calls()
    assert calls[-3:] == ["uci revert network", "uci revert dhcp", "uci revert firewall"]
    assert not set(calls) & {*COMMITS, *RELOADS}


def test_a_failed_commit_stops_before_any_reload(router):
    proc = router.run("--apply", UCI_MOCK_FAIL="commit dhcp")
    assert proc.returncode == 1
    assert "commit of dhcp failed" in proc.stderr
    assert not set(router.calls()) & set(RELOADS)


def test_a_failed_reload_is_reported_and_the_others_still_run(router):
    router.service("network", 1)
    proc = router.run("--apply")
    assert proc.returncode == 1
    assert "reported a failure: network" in proc.stderr
    assert router.calls()[-3:] == RELOADS


def refused(router: Router, line: int, kind: str) -> None:
    """The script exits 2 with that error, prints no batch and calls nothing."""
    proc = router.run("--apply")
    assert proc.returncode == 2, proc.stderr
    assert f"config error: {router.config}:{line}: {kind}: " in proc.stderr
    assert proc.stdout == ""
    assert router.calls() == []


@pytest.mark.parametrize(("verdict", "line", "expect"), load_cases())
def test_the_parser_follows_the_shared_config_rules(router, verdict, line, expect):
    """tests/config_cases.txt holds box keys. A line the box readers accept gets
    as far as the unknown-key check here, or, for a key both configs have, past
    the parser to the check for the missing keys."""
    router.config.write_bytes(line + b"\n")
    if verdict == "reject":
        refused(router, 1, expect[0])
    elif verdict == "accept" and expect[0] not in CONFIG:
        refused(router, 1, "unknown-key")
    else:
        refused(router, 0, "missing")


def test_the_config_is_never_run_as_shell(router, tmp_path):
    marker = tmp_path / "ran"
    router.write({**CONFIG, "TRUSTED_SSH_CIDR": f"$(touch {marker})"})
    refused(router, 6, "value")
    assert not marker.exists()


@pytest.mark.parametrize("key", [key for key in CONFIG if key not in OPTIONAL])
def test_a_required_key_must_be_set(router, key):
    router.write({k: v for k, v in CONFIG.items() if k != key})
    refused(router, 0, "missing")


FILE_CASES = {
    "duplicate": (b"CI_VLAN_ID=20\n\nCI_VLAN_ID=30\n", 3, "duplicate"),
    "nul-byte": (b"CI_VLAN_ID=2\x000\n", 0, "binary"),
    "crlf": (b"CI_VLAN_ID=20\r\n", 1, "value"),
    "no-final-newline": (b"# c\nci_vlan_id=20", 2, "syntax"),
}


@pytest.mark.parametrize("name", FILE_CASES)
def test_file_level_rules(router, name):
    data, line, kind = FILE_CASES[name]
    router.config.write_bytes(data)
    refused(router, line, kind)


def test_a_missing_config_file(router):
    router.config.unlink()
    refused(router, 0, "unreadable")


BAD_VALUES = [
    ("CI_VLAN_PARENT", "lan4,lan5"),
    ("CI_VLAN_PARENT", "averylongdevice"),
    ("CI_VLAN_ID", "0"),
    ("CI_VLAN_ID", "4095"),
    ("CI_VLAN_ID", "020"),
    ("CI_ROUTER_IP", "192.0.2"),
    ("CI_ROUTER_IP", "192.0.2.1."),
    ("CI_ROUTER_IP", "192.0.2.256"),
    ("CI_ROUTER_IP", "192.0..1"),
    ("CI_ROUTER_IP", "2001:db8::1"),
    ("CI_NETMASK", "24"),
    ("ROUTER_WAN_IP", "203.0.113.0/24"),
    ("TRUSTED_SSH_CIDR", "198.51.100.0/33"),
    ("TRUSTED_SSH_CIDR", "198.51.100.0/"),
    ("TRUSTED_SSH_CIDR", ",198.51.100.8"),
    ("METRICS_PORTS", "9100,65536"),
    ("METRICS_PORTS", "9100-9200"),
    ("METRICS_CIDR", "198.51.100.0/33"),
    ("METRICS_CIDR", "198.51.100.40,"),
]


@pytest.mark.parametrize(("key", "value"), BAD_VALUES)
def test_a_value_of_the_wrong_shape_is_refused(router, key, value):
    router.write({**CONFIG, key: value})
    refused(router, 0, "value")


@pytest.mark.parametrize("args", [[], ["--config"], ["--config", "x", "--force"]])
def test_usage_errors(shell, args):
    proc = subprocess.run([*shell, str(SCRIPT), *args], capture_output=True, text=True, check=False)
    assert proc.returncode == 2
    assert "usage:" in proc.stderr


def test_example_holds_every_key_once_as_a_placeholder():
    lines = [line for line in EXAMPLE.read_text().splitlines() if line and not line.startswith("#")]
    keys = [re.fullmatch(r"([A-Z_]+)=\[placeholder: [^\]]+\]", line).group(1) for line in lines]
    assert keys == list(CONFIG)
