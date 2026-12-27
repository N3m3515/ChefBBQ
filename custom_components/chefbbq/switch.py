"""Switch platform for the ChefBBQ integration."""

from typing import Any

from homeassistant.components.switch import SwitchEntity, SwitchEntityDescription
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import ChefBBQConfigEntry
from .device import ChefBBQError
from .entity import ChefBBQBaseEntity, command_error

# Send one command at a time.
PARALLEL_UPDATES = 1

ALARM = SwitchEntityDescription(key="alarm", translation_key="alarm")


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ChefBBQConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the ChefBBQ switch."""
    async_add_entities([ChefBBQAlarm(entry.runtime_data, ALARM)])


class ChefBBQAlarm(ChefBBQBaseEntity, SwitchEntity):
    """The alarm of the base station.

    The base station beeps while the alarm is on and a target is reached. The
    state only changes once the base station confirms it.
    """

    @property
    def is_on(self) -> bool | None:
        """Return if the alarm is on."""
        return self.base.alarm if self.base else None

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Turn the alarm on."""
        await self._async_set(on=True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Turn the alarm off."""
        await self._async_set(on=False)

    async def _async_set(self, *, on: bool) -> None:
        try:
            await self.coordinator.device.set_alarm(on=on)
        except ChefBBQError as err:
            raise command_error(err) from err
