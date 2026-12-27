"""Config flow for the ChefBBQ integration."""

from typing import Any

from homeassistant.components.bluetooth import (
    BluetoothServiceInfoBleak,
    async_ble_device_from_address,
    async_discovered_service_info,
)
from homeassistant.config_entries import ConfigFlow, ConfigFlowResult
from homeassistant.const import CONF_ADDRESS
import probatio

from .const import DOMAIN, LOGGER
from .device import ChefBBQDevice, ChefBBQError, ChefBBQUnsupportedError


def _is_chefbbq(service_info: BluetoothServiceInfoBleak) -> bool:
    return service_info.name.lower().startswith("chefbbq")


def _title(address: str) -> str:
    """Return a name that tells thermometers apart."""
    return f"ChefBBQ {address[-5:].replace(':', '')}"


class ChefBBQConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle a config flow for ChefBBQ."""

    VERSION = 1

    def __init__(self) -> None:
        """Initialize the config flow."""
        self._address: str | None = None

    async def async_step_bluetooth(
        self, discovery_info: BluetoothServiceInfoBleak
    ) -> ConfigFlowResult:
        """Handle a thermometer that Bluetooth discovery found."""
        await self.async_set_unique_id(discovery_info.address)
        self._abort_if_unique_id_configured()
        self._address = discovery_info.address
        self.context["title_placeholders"] = {"name": _title(self._address)}
        return await self.async_step_bluetooth_confirm()

    async def async_step_bluetooth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Confirm the discovered thermometer."""
        assert self._address is not None  # noqa: S101
        errors: dict[str, str] = {}
        if user_input is not None:
            if not (error := await self._async_test_connection(self._address)):
                return self.async_create_entry(title=_title(self._address), data={})
            errors["base"] = error
        else:
            self._set_confirm_only()
        return self.async_show_form(
            step_id="bluetooth_confirm",
            description_placeholders={"name": _title(self._address)},
            errors=errors,
        )

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Let the user pick a device that Home Assistant can connect to."""
        errors: dict[str, str] = {}
        if user_input is not None:
            address = user_input[CONF_ADDRESS]
            await self.async_set_unique_id(address, raise_on_progress=False)
            self._abort_if_unique_id_configured()
            if not (error := await self._async_test_connection(address)):
                return self.async_create_entry(title=_title(address), data={})
            errors["base"] = error

        configured = self._async_current_ids(include_ignore=False)
        # Rebranded models can have any name, so offer all devices. Those with
        # a known name and those with a strong signal come first.
        devices = sorted(
            (
                service_info
                for service_info in async_discovered_service_info(
                    self.hass, connectable=True
                )
                if service_info.address not in configured
            ),
            key=lambda service_info: (
                not _is_chefbbq(service_info),
                -service_info.rssi,
            ),
        )
        if not devices:
            return self.async_abort(reason="no_devices_found")
        return self.async_show_form(
            step_id="user",
            data_schema=probatio.Schema(
                {
                    probatio.Required(CONF_ADDRESS): probatio.In(
                        {
                            device.address: (
                                f"{device.name} ({device.address})"
                                if device.name != device.address
                                else device.address
                            )
                            for device in devices
                        }
                    )
                }
            ),
            errors=errors,
        )

    async def _async_test_connection(self, address: str) -> str | None:
        """Return an error if there is no ChefBBQ thermometer at the address."""
        ble_device = async_ble_device_from_address(self.hass, address, connectable=True)
        if ble_device is None:
            return "cannot_connect"
        device = ChefBBQDevice(ble_device)
        try:
            await device.connect()
        except ChefBBQUnsupportedError:
            return "not_supported"
        except ChefBBQError as err:
            LOGGER.debug("Could not connect to %s: %s", address, err)
            return "cannot_connect"
        finally:
            await device.disconnect()
        return None
