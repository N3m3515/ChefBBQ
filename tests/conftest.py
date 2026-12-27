"""Fixtures for the ChefBBQ integration tests."""

from collections.abc import Callable, Generator
import struct
from typing import Any
from unittest.mock import MagicMock, patch

from bleak.exc import BleakError
from homeassistant.core import HomeAssistant
from homeassistant.helpers.service_info.bluetooth import BluetoothServiceInfo
import pytest
from pytest_homeassistant.common import MockConfigEntry
from pytest_homeassistant.components.bluetooth import inject_bluetooth_service_info

from custom_components.chefbbq.const import DOMAIN
from custom_components.chefbbq.protocol import NOTIFY_CHAR_UUID, WRITE_CHAR_UUID

ADDRESS = "AA:BB:CC:DD:91:DE"
OTHER_ADDRESS = "AA:BB:CC:DD:00:01"


def service_info(
    address: str = ADDRESS, name: str = "CHEFBBQ", counter: int = 0, rssi: int = -60
) -> BluetoothServiceInfo:
    """Return an advertisement. Home Assistant ignores repeated data."""
    return BluetoothServiceInfo(
        name=name,
        address=address,
        rssi=rssi,
        manufacturer_data={1: bytes([counter])},
        service_data={},
        service_uuids=[],
        source="local",
    )


def frame(payload: bytes) -> bytes:
    """Return a frame from the thermometer."""
    data = bytes([0xCC, 0xDD, len(payload) + 4]) + payload
    checksum = 0
    for byte in data:
        checksum ^= byte
    return data + bytes([checksum])


def probe_frame(
    channel: int = 1,
    core: int = 2500,
    target: int = 7700,
    ambient: int = 2600,
    limit: int = 30000,
    battery: int = 158,
    flags: int = 0x44,
) -> bytes:
    """Return the status of a probe with raw temperatures."""
    return frame(
        bytes([0xC0 + channel, battery, 0, flags])
        + struct.pack("<4H", core, target, ambient, limit)
    )


def base_frame(status: int = 0, battery: int = 129) -> bytes:
    """Return the status of the base station."""
    return frame(bytes([0x0F, 0x01, 0x2C, battery, status, 0x01]))


class FakeThermometer:
    """A thermometer that answers like a real one."""

    def __init__(self) -> None:
        """Initialize the thermometer."""
        self.supported = True
        self.connect_error: Exception | None = None
        self.write_error: Exception | None = None
        self.is_connected = False
        self.written: list[bytes] = []
        self.connections = 0
        self.frames = [probe_frame(), base_frame()]
        self._notify: Callable[[Any, bytearray], None] | None = None
        self._disconnected: Callable[[Any], None] | None = None
        self.services = self

    async def establish(
        self, _client_class: type, device: Any, _name: str, **kwargs: Any
    ) -> FakeThermometer:
        """Replace establish_connection."""
        if self.connect_error:
            raise self.connect_error
        self.connections += 1
        self.is_connected = True
        self._disconnected = kwargs["disconnected_callback"]
        return self

    def get_characteristic(self, uuid: str) -> MagicMock | None:
        """Return a characteristic."""
        if not self.supported or uuid not in (NOTIFY_CHAR_UUID, WRITE_CHAR_UUID):
            return None
        return MagicMock(uuid=uuid, properties=["write-without-response", "notify"])

    async def start_notify(
        self, _characteristic: Any, callback: Callable[[Any, bytearray], None]
    ) -> None:
        """Start the notifications."""
        self._notify = callback

    async def write_gatt_char(
        self, _characteristic: Any, data: bytes, *, response: bool
    ) -> None:
        """Receive a command."""
        assert response is False
        if self.write_error:
            raise self.write_error
        self.written.append(bytes(data))
        if data == bytes.fromhex("ccaa06fe019f"):
            for status in self.frames:
                self.send(status)

    async def disconnect(self) -> None:
        """Disconnect."""
        self.drop()

    def send(self, data: bytes) -> None:
        """Send a notification."""
        assert self._notify is not None
        self._notify(None, bytearray(data))

    def drop(self) -> None:
        """Lose the connection."""
        if self.is_connected:
            self.is_connected = False
            assert self._disconnected is not None
            self._disconnected(self)


@pytest.fixture(autouse=True)
def mock_bluetooth(enable_bluetooth: None) -> None:
    """Mock Bluetooth in all tests."""


@pytest.fixture
def thermometer() -> Generator[FakeThermometer]:
    """Mock the connection to a thermometer."""
    fake = FakeThermometer()
    with patch("custom_components.chefbbq.device.establish_connection", fake.establish):
        yield fake


@pytest.fixture
def out_of_range(thermometer: FakeThermometer) -> FakeThermometer:
    """Return a thermometer that refuses connections."""
    thermometer.connect_error = BleakError("Out of range")
    return thermometer


@pytest.fixture
def config_entry() -> MockConfigEntry:
    """Return a config entry."""
    return MockConfigEntry(domain=DOMAIN, title="ChefBBQ 91DE", unique_id=ADDRESS)


@pytest.fixture
async def setup(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    thermometer: FakeThermometer,
) -> FakeThermometer:
    """Set up the integration with a connected thermometer."""
    inject_bluetooth_service_info(hass, service_info())
    config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()
    return thermometer
