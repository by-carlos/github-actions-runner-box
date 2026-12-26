"""Which settings are shown and which can be changed, with their limits."""

from __future__ import annotations

from pathlib import Path

import pytest

from runnerbox import box_settings
from runnerbox.box_settings import GIB, SETTABLE, Capacity, Refused, check_box, parse
from runnerbox.config import KNOWN_KEYS
from runnerbox.slots import DiskFree

BOX = {"SLOTS": "2", "SLOTS_MAX": "4", "SLOT_DISK_GB": "15", "SLOT_MEMORY_MAX": "2G"}
ROOMY = Capacity(memory=8 * GIB, slot_disk=200 * GIB)


def test_every_known_setting_is_either_shown_or_kept_back():
    """A new key fails here until someone decides whether the admin may see it."""
    assert sorted(box_settings.SHOWN + box_settings.NOT_SHOWN) == sorted(KNOWN_KEYS)
    assert "HEARTBEAT_URL" in box_settings.NOT_SHOWN


def test_only_these_can_be_set():
    assert set(SETTABLE) == {
        "SLOTS",
        "MAX_SLOTS_PER_REPO",
        "SLOT_MEMORY_MAX",
        "POLL_INTERVAL",
        "SLOT_FS_MIN_FREE_PERCENT",
    }
    for key in set(KNOWN_KEYS) - set(SETTABLE):
        with pytest.raises(Refused, match="only these can be set"):
            parse(f"{key}=1")


@pytest.mark.parametrize(
    "text",
    [
        "SLOTS=1",
        "SLOTS=9999",
        "MAX_SLOTS_PER_REPO=2",
        "SLOT_MEMORY_MAX=512M",
        "SLOT_MEMORY_MAX=1536M",
        "SLOT_MEMORY_MAX=1G",
        "POLL_INTERVAL=10",
        "POLL_INTERVAL=300",
        "SLOT_FS_MIN_FREE_PERCENT=1",
        "SLOT_FS_MIN_FREE_PERCENT=50",
    ],
)
def test_values_within_the_limits(text):
    assert parse(text) == tuple(text.split("="))


@pytest.mark.parametrize(
    "text",
    [
        "SLOTS",
        "SLOTS=",
        "SLOTS=0",
        "SLOTS=-1",
        "SLOTS=02",
        "SLOTS=+2",
        "SLOTS=2 ",
        "SLOTS=2\n",
        "SLOTS=2=3",
        "SLOTS=\u0662",
        "SLOTS=10000",
        " SLOTS=2",
        "slots=2",
        "MAX_SLOTS_PER_REPO=0",
        "SLOT_MEMORY_MAX=2",
        "SLOT_MEMORY_MAX=511M",
        "SLOT_MEMORY_MAX=0G",
        "SLOT_MEMORY_MAX=1T",
        "SLOT_MEMORY_MAX=1048576K",
        "SLOT_MEMORY_MAX=infinity",
        "SLOT_MEMORY_MAX=50%",
        "POLL_INTERVAL=9",
        "POLL_INTERVAL=301",
        "SLOT_FS_MIN_FREE_PERCENT=0",
        "SLOT_FS_MIN_FREE_PERCENT=51",
        "HEARTBEAT_URL=https://hc.example.invalid/x",
        "SLOTS_MAX=9",
        "",
    ],
)
def test_anything_else_is_refused(text):
    with pytest.raises(Refused):
        parse(text)


@pytest.mark.parametrize("key", ["SLOTS", "MAX_SLOTS_PER_REPO"])
def test_nothing_goes_above_slots_max(key):
    check_box(key, "4", BOX, ROOMY)
    with pytest.raises(Refused, match="above SLOTS_MAX, which is 4"):
        check_box(key, "5", BOX, ROOMY)


def test_a_slot_count_the_disk_cannot_hold_is_refused():
    # A 45 GB disk, less what the filesystem takes for itself.
    box = Capacity(memory=8 * GIB, slot_disk=45 * GIB - 100 * (1 << 20))
    check_box("SLOTS", "3", BOX, box)
    with pytest.raises(Refused, match="holds 45 GB, and 4 slots of 15 GB need 60 GB"):
        check_box("SLOTS", "4", BOX, box)


def test_fewer_slots_always_fit():
    """Also on a box whose disk was too small to begin with."""
    check_box("SLOTS", "1", BOX, Capacity(memory=None, slot_disk=None))


def test_a_disk_that_cannot_be_read_holds_nothing_more():
    with pytest.raises(Refused, match="could not be read"):
        check_box("SLOTS", "3", BOX, Capacity(memory=8 * GIB, slot_disk=None))


def test_a_slot_gets_no_more_memory_than_the_box_has():
    check_box("SLOT_MEMORY_MAX", "8G", BOX, ROOMY)
    with pytest.raises(Refused, match="more than the box's memory, 8192M"):
        check_box("SLOT_MEMORY_MAX", "8193M", BOX, ROOMY)
    with pytest.raises(Refused, match="could not be read"):
        check_box("SLOT_MEMORY_MAX", "1G", BOX, Capacity(memory=None, slot_disk=None))


def test_no_more_free_space_is_asked_for_than_there_is():
    box = Capacity(None, None, DiskFree(Path("/"), 20.4, 0.0))
    check_box("SLOT_FS_MIN_FREE_PERCENT", "20", BOX, box)
    with pytest.raises(Refused, match="has 20% free, so no slot would get a job"):
        check_box("SLOT_FS_MIN_FREE_PERCENT", "21", BOX, box)
    with pytest.raises(Refused, match="could not be read"):
        check_box("SLOT_FS_MIN_FREE_PERCENT", "5", BOX, Capacity(None, None))


def test_a_box_config_that_makes_no_sense_is_a_refusal():
    with pytest.raises(Refused, match="SLOTS_MAX is not a number"):
        check_box("SLOTS", "3", {**BOX, "SLOTS_MAX": "many"}, ROOMY)
