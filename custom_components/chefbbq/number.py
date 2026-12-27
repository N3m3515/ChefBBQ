"""Number platform for the ChefBBQ integration."""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from homeassistant.components.number import (
    NumberDeviceClass,
    NumberEntity,
    NumberEntityDescription,
    NumberMode,
)
from homeassistant.const import EntityCategory, UnitOfTemperature
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import MAX_LIMIT, MAX_TARGET, MIN_LIMIT, MIN_TARGET
from .coordinator import ChefBBQConfigEntry
from .device import ChefBBQDevice, ChefBBQError
from .entity import ChefBBQProbeEntity, async_add_probe_entities, command_error
from .protocol import ProbeStatus

# Send one command at a time.
PARALLEL_UPDATES = 1


@dataclass(frozen=True, kw_only=True)
class ChefBBQNumberDescription(NumberEntityDescription):
    """Describes a number of a probe."""

    value_fn: Callable[[ProbeStatus], float | None]
    set_fn: Callable[[ChefBBQDevice, int, float], Awaitable[None]]


NUMBERS = (
    ChefBBQNumberDescription(
        key="target_temperature",
        translation_key="target_temperature",
        device_class=NumberDeviceClass.TEMPERATURE,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        native_min_value=MIN_TARGET,
        native_max_value=MAX_TARGET,
        native_step=1,
        mode=NumberMode.BOX,
        value_fn=lambda probe: probe.target,
        set_fn=lambda device, channel, value: device.set_target(channel, value),
    ),
    ChefBBQNumberDescription(
        key="temperature_limit",
        translation_key="temperature_limit",
        device_class=NumberDeviceClass.TEMPERATURE,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        native_min_value=MIN_LIMIT,
        native_max_value=MAX_LIMIT,
        native_step=1,
        mode=NumberMode.BOX,
        entity_category=EntityCategory.CONFIG,
        value_fn=lambda probe: probe.limit,
        set_fn=lambda device, channel, value: device.set_limit(channel, value),
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ChefBBQConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the ChefBBQ numbers."""
    async_add_probe_entities(
        entry,
        async_add_entities,
        lambda channel: [
            ChefBBQNumber(entry.runtime_data, description, channel)
            for description in NUMBERS
        ],
    )


class ChefBBQNumber(ChefBBQProbeEntity, NumberEntity):
    """A temperature that the user can set.

    The state only changes once the thermometer confirms the new value.
    """

    entity_description: ChefBBQNumberDescription

    @property
    def native_value(self) -> float | None:
        """Return the value that the thermometer reports."""
        return self.entity_description.value_fn(self.probe)

    async def async_set_native_value(self, value: float) -> None:
        """Send a new value to the thermometer."""
        try:
            await self.entity_description.set_fn(
                self.coordinator.device, self.channel, value
            )
        except ChefBBQError as err:
            raise command_error(err) from err
