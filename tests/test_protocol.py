"""Tests for the ChefBBQ protocol."""

import pytest

from custom_components.chefbbq.protocol import (
    BaseStatus,
    ProbeStatus,
    base_command,
    parse,
    probe_command,
    start_command,
)

from .conftest import base_frame, frame, probe_frame


def test_parse_probe() -> None:
    """Test the little-endian values of a probe."""
    status = parse(probe_frame(core=8447, target=7700, ambient=16383, limit=30000))
    assert status == ProbeStatus(
        channel=1,
        raw_battery=158,
        core=84.47,
        ambient=163.83,
        raw_target=7700,
        raw_limit=30000,
        target_reached=False,
    )
    assert status.battery == 100
    assert status.target == 77
    assert status.limit == 300


@pytest.mark.parametrize(("flags", "reached"), [(0x44, False), (0x46, True)])
def test_parse_probe_target_reached(flags: int, reached: bool) -> None:  # noqa: FBT001
    """Test the flag, with values seen on a real thermometer."""
    status = parse(probe_frame(channel=3, flags=flags))
    assert isinstance(status, ProbeStatus)
    assert status.channel == 3
    assert status.target_reached is reached


@pytest.mark.parametrize("raw", [0, 0xFFFF])
def test_parse_probe_without_temperature(raw: int) -> None:
    """Test a channel without a probe."""
    status = parse(probe_frame(core=raw, ambient=raw, target=raw, limit=raw))
    assert isinstance(status, ProbeStatus)
    assert (status.core, status.ambient, status.target, status.limit) == (None,) * 4


@pytest.mark.parametrize(
    ("raw", "alarm", "reached", "fahrenheit"),
    [
        # Seen on a real thermometer
        (0x00, False, False, False),
        (0x40, False, True, False),
        (0x42, True, True, False),
        (0x01, False, False, True),
        # Alarm on before the target is reached
        (0x02, True, False, False),
    ],
)
def test_parse_base(
    raw: int,
    alarm: bool,  # noqa: FBT001
    reached: bool,  # noqa: FBT001
    fahrenheit: bool,  # noqa: FBT001
) -> None:
    """Test a reached target does not count as an alarm that is on."""
    assert parse(base_frame(raw)) == BaseStatus(
        raw_battery=129, alarm=alarm, target_reached=reached, fahrenheit=fahrenheit
    )


@pytest.mark.parametrize(
    ("raw", "battery"), [(90, 0), (100, 0), (158, 100), (200, 100)]
)
def test_battery_limits(raw: int, battery: int) -> None:
    """Test the battery level stays between 0 and 100 %."""
    status = parse(base_frame(battery=raw))
    assert status is not None
    assert status.battery == battery


@pytest.mark.parametrize(
    "data",
    [
        b"",
        b"\xcc\xdd\x10",
        b"\xcc\xaa" + probe_frame()[2:],
        b"\xcc\xdd\x01\x00\x00",
        probe_frame()[:-1],
        probe_frame()[:-1] + b"\x00",
        frame(b"\xc5" + bytes(11)),
        frame(b"\xc1\x00"),
        frame(b"\x0f\x01"),
    ],
)
def test_parse_ignores_other_data(data: bytes) -> None:
    """Test broken and unknown frames."""
    assert parse(data) is None


def test_commands() -> None:
    """Test the commands that a real thermometer accepted."""
    assert start_command() == bytes.fromhex("ccaa06fe019f")
    assert base_command(alarm=True, fahrenheit=False) == bytes.fromhex(
        "ccaa0a0f012c0002004c"
    )
    assert base_command(alarm=False, fahrenheit=False) == bytes.fromhex(
        "ccaa0a0f012c0000004e"
    )
    assert base_command(alarm=True, fahrenheit=True)[7] == 0x03
    assert probe_command(1, 7700, 30000) == bytes.fromhex(
        "ccaa10c1180040 2020 141e 2020 3075 a0"
    )
    assert probe_command(2, 7700, 17000) == bytes.fromhex(
        "ccaa10c2180040 8480 141e 4949 6842 c8"
    )
