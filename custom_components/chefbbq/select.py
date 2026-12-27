"""Select platform for the ChefBBQ integration."""

from homeassistant.components.select import SelectEntity, SelectEntityDescription
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import ChefBBQConfigEntry
from .device import ChefBBQError
from .entity import ChefBBQBaseEntity, command_error

# Send one command at a time.
PARALLEL_UPDATES = 1

CELSIUS = "celsius"
FAHRENHEIT = "fahrenheit"

DISPLAY_UNIT = SelectEntityDescription(
    key="display_unit",
    translation_key="display_unit",
    options=[CELSIUS, FAHRENHEIT],
    entity_category=EntityCategory.CONFIG,
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ChefBBQConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the ChefBBQ selects."""
    async_add_entities([ChefBBQDisplayUnit(entry.runtime_data, DISPLAY_UNIT)])


class ChefBBQDisplayUnit(ChefBBQBaseEntity, SelectEntity):
    """The unit on the display of the base station.

    It does not change the unit of the entities. The state only changes once
    the thermometer confirms it.
    """

    @property
    def current_option(self) -> str | None:
        """Return the unit that the base station reports."""
        if self.base is None:
            return None
        return FAHRENHEIT if self.base.fahrenheit else CELSIUS

    async def async_select_option(self, option: str) -> None:
        """Change the unit."""
        try:
            await self.coordinator.device.set_fahrenheit(on=option == FAHRENHEIT)
        except ChefBBQError as err:
            raise command_error(err) from err
