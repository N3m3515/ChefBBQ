"""The connection to a ChefBBQ thermometer."""

import asyncio
from collections.abc import Callable
from contextlib import suppress
import time

from bleak import BleakClient
from bleak.backends.characteristic import BleakGATTCharacteristic
from bleak.backends.device import BLEDevice
from bleak.exc import BleakError
from bleak_retry_connector import BleakClientWithServiceCache, establish_connection

from .const import LOGGER
from .protocol import (
    NOTIFY_CHAR_UUID,
    WRITE_CHAR_UUID,
    BaseStatus,
    ProbeStatus,
    base_command,
    parse,
    probe_command,
    start_command,
)

# How long sent settings count, until the thermometer reports them.
PENDING_SECONDS = 5


class ChefBBQError(Exception):
    """The thermometer could not be reached."""


class ChefBBQUnsupportedError(ChefBBQError):
    """The device is no ChefBBQ thermometer."""


class ChefBBQDevice:
    """A ChefBBQ thermometer that stays connected and pushes its status."""

    def __init__(self, ble_device: BLEDevice) -> None:
        """Initialize the thermometer."""
        self._ble_device = ble_device
        self._client: BleakClient | None = None
        self._write_char: BleakGATTCharacteristic | None = None
        self._connect_lock = asyncio.Lock()
        self._write_lock = asyncio.Lock()
        self._callbacks: list[Callable[[], None]] = []
        self._pending: dict[int, tuple[int, int, float]] = {}
        self._pending_base: tuple[bool, bool, float] | None = None
        self._last_notification = 0.0
        self.base: BaseStatus | None = None
        self.probes: dict[int, ProbeStatus] = {}
        self.last_frames: dict[str, str] = {}

    @property
    def address(self) -> str:
        """Return the Bluetooth address."""
        return self._ble_device.address

    @property
    def connected(self) -> bool:
        """Return if the thermometer is connected."""
        return self._client is not None and self._client.is_connected

    @property
    def seconds_since_notification(self) -> float:
        """Return how long ago the thermometer last sent its status."""
        return time.monotonic() - self._last_notification

    def set_ble_device(self, ble_device: BLEDevice) -> None:
        """Use a newer BLEDevice, for example from a proxy with a better signal."""
        self._ble_device = ble_device

    def register_callback(self, callback: Callable[[], None]) -> Callable[[], None]:
        """Call the callback on a new status, and when the connection changes."""
        self._callbacks.append(callback)

        def _unregister() -> None:
            self._callbacks.remove(callback)

        return _unregister

    def _fire_callbacks(self) -> None:
        for callback in list(self._callbacks):
            callback()

    async def connect(self) -> None:
        """Connect and start the notifications."""
        async with self._connect_lock:
            if self.connected:
                return
            try:
                client = await establish_connection(
                    BleakClientWithServiceCache,
                    self._ble_device,
                    self._ble_device.name or self._ble_device.address,
                    disconnected_callback=self._on_disconnect,
                )
            except (BleakError, TimeoutError) as err:
                msg = str(err) or type(err).__name__
                raise ChefBBQError(msg) from err

            self._client = client
            try:
                await self._start(client)
            except BaseException as err:
                self._client = None
                with suppress(BleakError, TimeoutError):
                    await client.disconnect()
                if isinstance(err, (BleakError, TimeoutError)):
                    msg = str(err) or type(err).__name__
                    raise ChefBBQError(msg) from err
                raise
        self._fire_callbacks()

    async def _start(self, client: BleakClient) -> None:
        notify_char = client.services.get_characteristic(NOTIFY_CHAR_UUID)
        write_char = client.services.get_characteristic(WRITE_CHAR_UUID)
        if notify_char is None or write_char is None:
            msg = "The device has no ChefBBQ characteristics"
            raise ChefBBQUnsupportedError(msg)
        self._write_char = write_char
        self._pending.clear()
        self._pending_base = None
        self._last_notification = time.monotonic()
        await client.start_notify(notify_char, self._on_notification)
        # Some models start to send their status after this single byte, and
        # the base station only sends its own after the start command.
        await self._write_raw(client, b"\x01")
        await self._write_raw(client, start_command())

    async def disconnect(self) -> None:
        """Disconnect, so another client can connect."""
        client, self._client = self._client, None
        if client is not None:
            with suppress(BleakError, TimeoutError):
                await client.disconnect()
            self._fire_callbacks()

    async def keep_alive(self) -> None:
        """Repeat the start command, as the app does."""
        await self._write(start_command())

    async def set_alarm(self, *, on: bool) -> None:
        """Turn the alarm of the base station on or off."""
        _, fahrenheit = self._alarm_and_unit()
        await self._set_base(alarm=on, fahrenheit=fahrenheit)

    async def set_fahrenheit(self, *, on: bool) -> None:
        """Show °F instead of °C on the display."""
        alarm, _ = self._alarm_and_unit()
        await self._set_base(alarm=alarm, fahrenheit=on)

    def _alarm_and_unit(self) -> tuple[bool, bool]:
        """Return the settings that the next command must keep."""
        if (pending := self._pending_base) and (
            time.monotonic() - pending[2] < PENDING_SECONDS
        ):
            return pending[0], pending[1]
        if self.base is None:
            msg = "No status of the base station yet"
            raise ChefBBQError(msg)
        return self.base.alarm, self.base.fahrenheit

    async def _set_base(self, *, alarm: bool, fahrenheit: bool) -> None:
        previous = self._pending_base
        self._pending_base = (alarm, fahrenheit, time.monotonic())
        try:
            await self._write(base_command(alarm=alarm, fahrenheit=fahrenheit))
        except ChefBBQError:
            self._pending_base = previous
            raise

    async def set_target(self, channel: int, target: float) -> None:
        """Set the target core temperature of a probe in °C."""
        _, raw_limit = self._target_and_limit(channel)
        await self._set_probe(channel, round(target) * 100, raw_limit)

    async def set_limit(self, channel: int, limit: float) -> None:
        """Set the temperature limit of a probe in °C."""
        raw_target, _ = self._target_and_limit(channel)
        await self._set_probe(channel, raw_target, round(limit) * 100)

    def _target_and_limit(self, channel: int) -> tuple[int, int]:
        """Return the raw values that the next command must keep.

        A value that was just sent counts, although the thermometer has not
        reported it yet. Otherwise, setting the target and the limit in quick
        succession would undo the first change.
        """
        if (pending := self._pending.get(channel)) and (
            time.monotonic() - pending[2] < PENDING_SECONDS
        ):
            return pending[0], pending[1]
        if (probe := self.probes.get(channel)) is None:
            msg = f"No status of probe {channel} yet"
            raise ChefBBQError(msg)
        return probe.raw_target, probe.raw_limit

    async def _set_probe(self, channel: int, raw_target: int, raw_limit: int) -> None:
        previous = self._pending.get(channel)
        self._pending[channel] = (raw_target, raw_limit, time.monotonic())
        try:
            await self._write(probe_command(channel, raw_target, raw_limit))
        except ChefBBQError:
            if previous is None:
                self._pending.pop(channel, None)
            else:
                self._pending[channel] = previous
            raise

    async def _write(self, data: bytes) -> None:
        client = self._client
        if client is None or not client.is_connected:
            msg = "The thermometer is not connected"
            raise ChefBBQError(msg)
        try:
            await self._write_raw(client, data)
        except (BleakError, TimeoutError) as err:
            msg = str(err) or type(err).__name__
            raise ChefBBQError(msg) from err

    async def _write_raw(self, client: BleakClient, data: bytes) -> None:
        assert self._write_char is not None  # noqa: S101
        async with self._write_lock:
            LOGGER.debug("%s: sending %s", self.address, data.hex(" "))
            await client.write_gatt_char(
                self._write_char,
                data,
                response="write-without-response" not in self._write_char.properties,
            )

    def _on_disconnect(self, client: BleakClient) -> None:
        if client is not self._client:
            return
        LOGGER.debug("%s: disconnected", self.address)
        self._client = None
        self._fire_callbacks()

    def _on_notification(
        self, _characteristic: BleakGATTCharacteristic, data: bytearray
    ) -> None:
        LOGGER.debug("%s: received %s", self.address, data.hex(" "))
        status = parse(bytes(data))
        if status is None:
            self.last_frames["unknown"] = data.hex(" ")
            return
        self._last_notification = time.monotonic()
        if isinstance(status, BaseStatus):
            self.last_frames["base"] = data.hex(" ")
            changed = status != self.base
            self.base = status
            pending_base = self._pending_base
            if pending_base and pending_base[:2] == (status.alarm, status.fahrenheit):
                self._pending_base = None
        else:
            self.last_frames[f"probe_{status.channel}"] = data.hex(" ")
            changed = status != self.probes.get(status.channel)
            self.probes[status.channel] = status
            pending = self._pending.get(status.channel)
            if pending and pending[:2] == (status.raw_target, status.raw_limit):
                del self._pending[status.channel]
        if changed:
            self._fire_callbacks()
