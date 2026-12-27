"""Coordinator for the ChefBBQ integration."""

from datetime import timedelta

from homeassistant.components.bluetooth import (
    BluetoothCallbackMatcher,
    BluetoothChange,
    BluetoothScanningMode,
    BluetoothServiceInfoBleak,
    async_ble_device_from_address,
    async_register_callback,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .const import DOMAIN, LOGGER
from .device import ChefBBQDevice, ChefBBQError

type ChefBBQConfigEntry = ConfigEntry[ChefBBQCoordinator]

# The thermometer pushes its status. The interval repeats the start command
# while it is connected, and tries to connect again while it is not.
UPDATE_INTERVAL = timedelta(seconds=30)

# A connection can look alive through a Bluetooth proxy although no data
# arrives any more.
SILENCE_SECONDS = 90


class ChefBBQCoordinator(DataUpdateCoordinator[None]):
    """Keep the connection to a thermometer and push its status."""

    config_entry: ChefBBQConfigEntry

    def __init__(
        self, hass: HomeAssistant, entry: ChefBBQConfigEntry, device: ChefBBQDevice
    ) -> None:
        """Initialize the coordinator."""
        super().__init__(
            hass,
            LOGGER,
            config_entry=entry,
            name=f"{DOMAIN} {device.address}",
            update_interval=UPDATE_INTERVAL,
        )
        self.device = device

    @callback
    def async_start(self) -> None:
        """Follow the status, the connection and the advertisements."""
        entry = self.config_entry
        entry.async_on_unload(self.device.register_callback(self._handle_update))
        # The thermometer advertises when nothing is connected to it.
        entry.async_on_unload(
            async_register_callback(
                self.hass,
                self._handle_advertisement,
                BluetoothCallbackMatcher(address=self.device.address, connectable=True),
                BluetoothScanningMode.ACTIVE,
            )
        )

    async def async_shutdown(self) -> None:
        """Disconnect, so the app or another client can connect."""
        await super().async_shutdown()
        await self.device.disconnect()

    async def _async_update_data(self) -> None:
        """Keep the connection alive, or connect again."""
        device = self.device
        if device.connected:
            if device.seconds_since_notification < SILENCE_SECONDS:
                try:
                    await device.keep_alive()
                except ChefBBQError as err:
                    LOGGER.debug("%s: keep alive failed: %s", device.address, err)
                if device.connected:
                    return
            else:
                LOGGER.debug("%s: no data, connecting again", device.address)
                await device.disconnect()

        ble_device = async_ble_device_from_address(
            self.hass, device.address, connectable=True
        )
        if ble_device is None:
            raise UpdateFailed(
                translation_domain=DOMAIN,
                translation_key="device_not_found",
                translation_placeholders={"address": device.address},
            )
        device.set_ble_device(ble_device)
        try:
            await device.connect()
        except ChefBBQError as err:
            raise UpdateFailed(
                translation_domain=DOMAIN,
                translation_key="cannot_connect",
                translation_placeholders={
                    "address": device.address,
                    "error": str(err),
                },
            ) from err

    @callback
    def _handle_update(self) -> None:
        if self.device.connected:
            if not self.last_update_success:
                LOGGER.info("Connected to %s again", self.config_entry.title)
                self.last_update_success = True
            # Not async_set_updated_data, which would restart the interval with
            # each new status, so the start command would never be repeated.
            self.async_update_listeners()
            return
        if self.last_update_success:
            # Expected, as the thermometer is off most of the time.
            LOGGER.info("Lost the connection to %s", self.config_entry.title)
            self.last_update_success = False
            self.async_update_listeners()

    @callback
    def _handle_advertisement(
        self, service_info: BluetoothServiceInfoBleak, change: BluetoothChange
    ) -> None:
        if not self.device.connected:
            self.config_entry.async_create_background_task(
                self.hass, self.async_request_refresh(), f"{self.name} connect"
            )
