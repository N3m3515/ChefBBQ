"""Base entities for the ChefBBQ integration."""

from collections.abc import Callable, Iterable

from homeassistant.core import callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.device_registry import CONNECTION_BLUETOOTH, DeviceInfo
from homeassistant.helpers.entity import Entity, EntityDescription
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import ChefBBQConfigEntry, ChefBBQCoordinator
from .device import ChefBBQError
from .protocol import BaseStatus, ProbeStatus


class ChefBBQEntity(CoordinatorEntity[ChefBBQCoordinator]):
    """Base class for ChefBBQ entities."""

    _attr_has_entity_name = True

    def __init__(
        self,
        coordinator: ChefBBQCoordinator,
        description: EntityDescription,
        unique_id: str,
    ) -> None:
        """Initialize the entity."""
        super().__init__(coordinator)
        self.entity_description = description
        address = coordinator.device.address
        self._attr_unique_id = f"{address}_{unique_id}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, address)},
            connections={(CONNECTION_BLUETOOTH, address)},
            name=coordinator.config_entry.title,
            manufacturer="ChefBBQ",
        )


class ChefBBQBaseEntity(ChefBBQEntity):
    """An entity of the base station."""

    def __init__(
        self, coordinator: ChefBBQCoordinator, description: EntityDescription
    ) -> None:
        """Initialize the entity."""
        super().__init__(coordinator, description, f"base_{description.key}")

    @property
    def base(self) -> BaseStatus | None:
        """Return the status of the base station."""
        return self.coordinator.device.base


class ChefBBQProbeEntity(ChefBBQEntity):
    """An entity of a probe."""

    def __init__(
        self,
        coordinator: ChefBBQCoordinator,
        description: EntityDescription,
        channel: int,
    ) -> None:
        """Initialize the entity."""
        super().__init__(coordinator, description, f"probe_{channel}_{description.key}")
        self.channel = channel
        # Most thermometers have one probe, so only the others get a number.
        if channel > 1:
            self._attr_translation_key = f"{description.translation_key}_numbered"
            self._attr_translation_placeholders = {"number": str(channel)}

    @property
    def probe(self) -> ProbeStatus:
        """Return the status of the probe."""
        return self.coordinator.device.probes[self.channel]

    @property
    def available(self) -> bool:
        """Return if the probe sends temperatures."""
        return super().available and self.probe.core is not None


@callback
def async_add_probe_entities(
    entry: ChefBBQConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
    create: Callable[[int], Iterable[Entity]],
) -> None:
    """Add the entities of each probe once the thermometer reports it."""
    coordinator = entry.runtime_data
    known: set[int] = set()

    @callback
    def _add_new_probes() -> None:
        new = {
            channel
            for channel, probe in coordinator.device.probes.items()
            if channel not in known and probe.core is not None
        }
        if new:
            known.update(new)
            async_add_entities(
                entity for channel in sorted(new) for entity in create(channel)
            )

    entry.async_on_unload(coordinator.async_add_listener(_add_new_probes))
    _add_new_probes()


def command_error(err: ChefBBQError) -> HomeAssistantError:
    """Return the error for a command that the thermometer did not get."""
    return HomeAssistantError(
        translation_domain=DOMAIN,
        translation_key="command_failed",
        translation_placeholders={"error": str(err)},
    )
