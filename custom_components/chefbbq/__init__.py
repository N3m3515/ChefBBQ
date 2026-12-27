"""The ChefBBQ integration."""

from homeassistant.components.bluetooth import async_ble_device_from_address
from homeassistant.const import EVENT_HOMEASSISTANT_STOP, Platform
from homeassistant.core import Event, HomeAssistant
from homeassistant.exceptions import ConfigEntryNotReady

from .const import DOMAIN
from .coordinator import ChefBBQConfigEntry, ChefBBQCoordinator
from .device import ChefBBQDevice, ChefBBQError

PLATFORMS = [
    Platform.BINARY_SENSOR,
    Platform.NUMBER,
    Platform.SELECT,
    Platform.SENSOR,
    Platform.SWITCH,
]


async def async_setup_entry(hass: HomeAssistant, entry: ChefBBQConfigEntry) -> bool:
    """Set up a ChefBBQ thermometer from a config entry."""
    address = entry.unique_id
    # The config flow sets the address as the unique ID.
    assert address is not None  # noqa: S101
    # The thermometer is often off. Home Assistant tries the setup again.
    ble_device = async_ble_device_from_address(hass, address, connectable=True)
    if ble_device is None:
        raise ConfigEntryNotReady(
            translation_domain=DOMAIN,
            translation_key="device_not_found",
            translation_placeholders={"address": address},
        )
    device = ChefBBQDevice(ble_device)
    try:
        await device.connect()
    except ChefBBQError as err:
        raise ConfigEntryNotReady(
            translation_domain=DOMAIN,
            translation_key="cannot_connect",
            translation_placeholders={"address": address, "error": str(err)},
        ) from err

    coordinator = ChefBBQCoordinator(hass, entry, device)
    coordinator.async_start()
    entry.runtime_data = coordinator

    async def _async_stop(event: Event) -> None:
        """Free the connection slot of the Bluetooth proxy."""
        await device.disconnect()

    entry.async_on_unload(hass.bus.async_listen(EVENT_HOMEASSISTANT_STOP, _async_stop))
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ChefBBQConfigEntry) -> bool:
    """Unload a config entry."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
