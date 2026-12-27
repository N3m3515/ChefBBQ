"""Binary sensor platform for the ChefBBQ integration."""

from homeassistant.components.binary_sensor import (
    BinarySensorEntity,
    BinarySensorEntityDescription,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import ChefBBQConfigEntry
from .entity import ChefBBQProbeEntity, async_add_probe_entities

# The thermometer pushes its status.
PARALLEL_UPDATES = 0

TARGET_REACHED = BinarySensorEntityDescription(
    key="target_reached", translation_key="target_reached"
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ChefBBQConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the ChefBBQ binary sensors."""
    async_add_probe_entities(
        entry,
        async_add_entities,
        lambda channel: [
            ChefBBQTargetReached(entry.runtime_data, TARGET_REACHED, channel)
        ],
    )


class ChefBBQTargetReached(ChefBBQProbeEntity, BinarySensorEntity):
    """Whether the core temperature has reached the target."""

    @property
    def is_on(self) -> bool:
        """Return if the target is reached."""
        return self.probe.target_reached
