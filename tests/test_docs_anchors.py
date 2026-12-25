"""The guides against the code: section anchors and the commands they show."""

from __future__ import annotations

import contextlib
import importlib
import re
from pathlib import Path

import pytest

from runnerbox.cli import SUBCOMMANDS
from runnerbox.health import ANCHORS, OPERATIONS_DOC

REPO = Path(__file__).resolve().parents[1]
DOCS = (OPERATIONS_DOC, "docs/guide/install.md", "AGENTS.md")

# The fixed section names of the operations guide (plan decision D-10).
SLUGS = (
    "box-silent",
    "jobs-queue-nothing-starts",
    "slot-quarantined",
    "disk-low",
    "credential-rejected",
    "runner-cutoff-soon",
    "rate-limited",
    "github-outage",
    "reboot-mid-job",
    "required-checks-blocked",
    "outside-layer-open",
    "upgrade-failed",
)


def read(name: str) -> str:
    return (REPO / name).read_text(encoding="utf-8")


def anchors(text: str) -> set[str]:
    """GitHub's anchors for the headings outside code blocks."""
    text = re.sub(r"^ *```.*?^ *```", "", text, flags=re.M | re.S)
    headings = re.findall(r"^#{1,6} +(.+?) *$", text, re.M)
    return {re.sub(r"[^a-z0-9 _-]", "", h.lower()).replace(" ", "-") for h in headings}


def test_every_fixed_slug_is_a_heading():
    assert set(SLUGS) <= anchors(read(OPERATIONS_DOC))


def test_every_anchor_in_the_reason_table_is_a_fixed_slug():
    assert set(ANCHORS.values()) <= set(SLUGS)


def test_every_anchor_the_code_names_is_a_heading():
    named = set(ANCHORS.values())
    for folder in ("controller", "install", "provisioners", "network"):
        for path in (REPO / folder).rglob("*"):
            if path.is_file() and "__pycache__" not in path.parts:
                text = path.read_text(encoding="utf-8", errors="replace")
                named |= set(re.findall(r"operations\.md#([a-z0-9-]+)", text))
    assert named <= anchors(read(OPERATIONS_DOC))


@pytest.mark.parametrize("name", DOCS)
def test_every_link_to_a_section_resolves(name):
    for target, anchor in re.findall(r"\]\(([^)\s#:]*)(?:#([^)\s]+))?\)", read(name)):
        path = (REPO / name).parent / target if target else REPO / name
        assert path.exists(), f"{name}: no file {target}"
        if anchor:
            assert anchor in anchors(path.read_text(encoding="utf-8")), f"{name}: #{anchor}"


def commands(name: str) -> list[list[str]]:
    """Every ``runnerbox <subcommand> ...`` in a code block or code span."""
    text = read(name).replace("\\\n", " ")
    code = re.findall(r"^ *```[a-z]*\n(.*?)^ *```", text, re.M | re.S)
    code += re.findall(r"`([^`\n]+)`", re.sub(r"^ *```.*?^ *```", "", text, flags=re.M | re.S))
    found = []
    for line in "\n".join(code).splitlines():
        match = re.match(r"(?:PYTHONPATH=controller python3 -m )?runnerbox +(.+)", line.strip())
        if match and match[1].split()[0] in SUBCOMMANDS:
            found.append(match[1].split())
    return found


@pytest.mark.parametrize("name", DOCS)
def test_every_runnerbox_command_shown_has_only_known_options(name, capsys):
    shown = commands(name)
    assert shown
    for subcommand, *args in shown:
        module = importlib.import_module(SUBCOMMANDS[subcommand])
        with contextlib.suppress(SystemExit):
            module.main(["--help"])
        help_text = capsys.readouterr().out
        assert help_text, subcommand
        for option in (a for a in args if a.startswith("--")):
            assert option in help_text, f"{name}: runnerbox {subcommand} {option}"
