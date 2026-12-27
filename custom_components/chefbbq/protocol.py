"""The Bluetooth protocol of ChefBBQ thermometers.

Frames from the thermometer: ``CC DD <length> <payload> <checksum>``
Frames to the thermometer:   ``CC AA <length> <payload> <checksum>``

The length counts the whole frame. The checksum is the XOR of all bytes before
it. Temperatures are little-endian uint16 values in 1/100 °C.
"""

from dataclasses import dataclass
from functools import reduce
from operator import xor
import struct
from typing import Final

NOTIFY_CHAR_UUID: Final = "000084cf-f7e3-55b4-6c4c-9fd140100a17"
WRITE_CHAR_UUID: Final = "000084cf-f7e3-55b4-6c4c-9fd140100a16"

CHANNELS: Final = (1, 2, 3, 4)

_HEADER_FROM_DEVICE: Final = b"\xcc\xdd"
_HEADER_TO_DEVICE: Final = b"\xcc\xaa"
_BASE: Final = 0x0F
_PROBE: Final = 0xC0
_MIN_LENGTH: Final = 5
_BASE_LENGTH: Final = 10
_PROBE_LENGTH: Final = 16

# Raw values of 0 or above this one mean that there is no value.
_MAX_RAW_TEMPERATURE: Final = 40000

# Raw battery values of an empty and of a freshly charged battery.
_BATTERY_EMPTY: Final = 100
_BATTERY_FULL: Final = 158

_PROBE_TARGET_REACHED: Final = 0x02
_BASE_FAHRENHEIT: Final = 0x01
_BASE_ALARM_ON: Final = 0x02
_BASE_TARGET_REACHED: Final = 0x40


@dataclass(frozen=True, slots=True)
class BaseStatus:
    """The status of the base station.

    The raw battery value is probably the voltage. It jumps up while the base
    station charges, so the level is too high then. The thermometer reports
    neither that it charges nor that a probe is in the base station.
    """

    raw_battery: int
    alarm: bool
    target_reached: bool
    # Only the display. The temperatures in the frames always are in °C.
    fahrenheit: bool

    @property
    def battery(self) -> int:
        """Return the approximate battery level in percent."""
        return _battery(self.raw_battery)


@dataclass(frozen=True, slots=True)
class ProbeStatus:
    """The status of one probe.

    The raw target and limit are kept, as the thermometer only accepts both in
    one command.
    """

    channel: int
    raw_battery: int
    core: float | None
    ambient: float | None
    raw_target: int
    raw_limit: int
    target_reached: bool

    @property
    def battery(self) -> int:
        """Return the approximate battery level in percent."""
        return _battery(self.raw_battery)

    @property
    def target(self) -> float | None:
        """Return the target core temperature in °C."""
        return _temperature(self.raw_target)

    @property
    def limit(self) -> float | None:
        """Return the temperature limit in °C."""
        return _temperature(self.raw_limit)


def _checksum(data: bytes) -> int:
    return reduce(xor, data, 0)


def _temperature(raw: int) -> float | None:
    if not 0 < raw <= _MAX_RAW_TEMPERATURE:
        return None
    return raw / 100


def _battery(raw: int) -> int:
    percentage = (raw - _BATTERY_EMPTY) * 100 / (_BATTERY_FULL - _BATTERY_EMPTY)
    return round(min(100, max(0, percentage)))


def parse(data: bytes) -> BaseStatus | ProbeStatus | None:
    """Parse a notification, and return None if it holds no known status."""
    if len(data) < _MIN_LENGTH or data[:2] != _HEADER_FROM_DEVICE:
        return None
    length = data[2]
    if length < _MIN_LENGTH or len(data) < length:
        return None
    frame = data[:length]
    if _checksum(frame[:-1]) != frame[-1]:
        return None

    kind = frame[3]
    if kind == _BASE and length >= _BASE_LENGTH:
        status = frame[7]
        return BaseStatus(
            raw_battery=frame[6],
            alarm=bool(status & _BASE_ALARM_ON),
            target_reached=bool(status & _BASE_TARGET_REACHED),
            fahrenheit=bool(status & _BASE_FAHRENHEIT),
        )
    channel = kind - _PROBE
    if channel in CHANNELS and length >= _PROBE_LENGTH:
        core, target, ambient, limit = struct.unpack_from("<4H", frame, 7)
        return ProbeStatus(
            channel=channel,
            raw_battery=frame[4],
            core=_temperature(core),
            ambient=_temperature(ambient),
            raw_target=target,
            raw_limit=limit,
            target_reached=bool(frame[6] & _PROBE_TARGET_REACHED),
        )
    return None


def _command(payload: bytes) -> bytes:
    frame = _HEADER_TO_DEVICE + bytes([len(payload) + 4]) + payload
    return frame + bytes([_checksum(frame)])


def start_command() -> bytes:
    """Return the command that starts the notifications."""
    return _command(b"\xfe\x01")


def base_command(*, alarm: bool, fahrenheit: bool) -> bytes:
    """Return the command that sets the alarm and the unit of the display.

    The command always holds both. Sending only the alarm switches a display in
    °F back to °C.
    """
    status = _BASE_ALARM_ON * alarm | _BASE_FAHRENHEIT * fahrenheit
    return _command(bytes([_BASE, 0x01, 0x2C, 0x00, status, 0x00]))


def probe_command(channel: int, raw_target: int, raw_limit: int) -> bytes:
    """Return the command that sets the target and the limit of a probe.

    The command always holds both. Sending only a fixed limit, as other
    implementations do, silently changes the limit of the probe.
    """
    # The probe reports 00 44 after a command with the bytes 00 40. It was also seen
    # with 07 04, for an unknown reason. Charging, the probe in the base station, the
    # unit and a target set at the base station do not change these bytes.
    # The app fills the fields of the current values with these bytes.
    core, ambient = (0x2020, 0x2020) if channel == 1 else (0x8084, 0x4949)
    return _command(
        bytes([_PROBE + channel, 0x18, 0x00, 0x40])
        + struct.pack("<4H", core, raw_target, ambient, raw_limit)
    )
