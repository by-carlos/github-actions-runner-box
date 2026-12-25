"""The installer's node_exporter step against a staged root (stage S17)."""

from __future__ import annotations

import hashlib
import io
import re
import tarfile

import pytest

from test_installer import Box, box, step_lines  # noqa: F401

VERSION = "9.8.7"
UNIT = "/etc/systemd/system/runnerbox-node-exporter.service"
BINARY = f"/opt/runnerbox/node_exporter/{VERSION}/node_exporter"
NAME = f"node_exporter-{VERSION}.linux-amd64"


@pytest.fixture
def on(box: Box) -> Box:  # noqa: F811
    """A box with NODE_EXPORTER=yes and a pin that names a tiny fixture tarball."""
    data = io.BytesIO()
    with tarfile.open(fileobj=data, mode="w:gz") as tar:
        for name in ("LICENSE", "node_exporter"):
            info = tarfile.TarInfo(f"{NAME}/{name}")
            body = f"{name}\n".encode()
            info.size, info.mode = len(body), 0o755
            tar.addfile(info, io.BytesIO(body))
    (box.state / "downloads" / f"{NAME}.tar.gz").write_bytes(data.getvalue())
    pin(box, VERSION, hashlib.sha256(data.getvalue()).hexdigest())
    box.values["NODE_EXPORTER"] = "yes"
    box.values["METRICS_LISTEN"] = "192.0.2.10:9101"
    return box


def pin(b: Box, version: str, sha256: str) -> None:
    step = b.release / "install/lib/node_exporter.sh"
    text = re.sub(r'(?m)^NODE_EXPORTER_VERSION=.*$', f'NODE_EXPORTER_VERSION="{version}"',
                  step.read_text())  # fmt: skip
    text = re.sub(r"(?m)^NODE_EXPORTER_SHA256=.*$", f'NODE_EXPORTER_SHA256="{sha256}"', text)
    step.write_text(text)


def result(proc) -> str:
    return next(line for line in step_lines(proc) if line.startswith("node_exporter "))


def calls(b: Box) -> list[str]:
    return [line for line in b.log if "node" in line]


def test_enabled_installs_the_pinned_version_and_a_second_run_changes_nothing(on):
    first = on.install()
    print(first.stdout)
    assert first.returncode == 0, first.stderr
    assert result(first) == "node_exporter changed"
    assert on.read(BINARY) == "node_exporter\n"
    assert on.mode(BINARY) == "755 root:root"
    assert on.account("node_exporter")[5:] == ["/nonexistent", "/usr/sbin/nologin"]
    unit = on.read(UNIT)
    assert f"ExecStart={BINARY} --web.listen-address=192.0.2.10:9100\n" in unit
    assert "\nUser=node_exporter\n" in unit
    assert "systemctl restart runnerbox-node-exporter.service" in on.log
    assert "runnerbox-node-exporter.service" in (on.state / "enabled").read_text().split()

    before = on.snapshot()
    second = on.install()
    print(second.stdout)
    assert second.returncode == 0, second.stderr
    assert result(second) == "node_exporter ok"
    after = on.snapshot()
    assert after.pop("var/lib/runnerbox-update/last")  # this run is an upgrade
    assert after == before
    assert calls(on) == []


@pytest.mark.parametrize("value", ["no", ""])
def test_disabled_does_nothing(on, value):
    on.values["NODE_EXPORTER"] = value
    for _ in range(2):
        proc = on.install()
        print(proc.stdout)
        assert proc.returncode == 0, proc.stderr
        assert result(proc) == "node_exporter ok"
        assert calls(on) == []
        assert not [path for path in on.snapshot() if "node" in path]
        assert "node_exporter" not in on.read("/etc/passwd")


def test_turning_it_off_removes_the_unit(on):
    assert on.install().returncode == 0
    on.values["NODE_EXPORTER"] = "no"
    proc = on.install()
    assert result(proc) == "node_exporter changed"
    assert "systemctl disable --now runnerbox-node-exporter.service" in on.log
    assert not on.path(UNIT).exists()
    assert result(on.install()) == "node_exporter ok"


def test_without_a_metrics_page_it_listens_on_the_box_address(on):
    on.values["METRICS_LISTEN"] = ""
    route = on.bin / "ip"
    route.write_text("#!/bin/sh\necho '192.0.2.1 via 192.0.2.254 dev eth0 src 192.0.2.77 uid 0'\n")
    route.chmod(0o755)
    assert on.install().returncode == 0
    assert "--web.listen-address=192.0.2.77:9100\n" in on.read(UNIT)


def test_a_dry_run_plans_it_and_changes_nothing(on):
    before = on.snapshot()
    proc = on.install("--dry-run")
    assert proc.returncode == 0, proc.stderr
    assert result(proc) == "node_exporter planned"
    assert on.snapshot() == before


@pytest.mark.parametrize(
    ("change", "code", "message"),
    [
        (lambda b: pin(b, VERSION, "0" * 64), 1, "does not match the pinned SHA-256"),
        (lambda b: pin(b, "", ""), 1, "pins no node_exporter version"),
        # The config checks refuse these before any step runs.
        (lambda b: b.values.update(METRICS_LISTEN="0.0.0.0:9101"), 2, "not every address"),
        (lambda b: b.values.update(METRICS_LISTEN="box:9101"), 2, "config error: METRICS_LISTEN"),
        (lambda b: b.values.update(METRICS_LISTEN="192.0.2.10:9100"), 2, "pick another"),
    ],
    ids=["checksum", "no-pin", "wildcard", "host-name", "port-clash"],
)
def test_it_refuses_and_installs_nothing(on, change, code, message):
    change(on)
    proc = on.install()
    assert proc.returncode == code, proc.stderr
    assert message in proc.stderr
    assert not on.path(BINARY).exists()
    assert not on.path(UNIT).exists()
