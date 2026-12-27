"""Sensor platform for the ChefBBQ integration."""

from collections.abc import Callable
from dataclasses import dataclass

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import PERCENTAGE, EntityCategory, UnitOfTemperature
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import ChefBBQConfigEntry
from .entity import ChefBBQBaseEntity, ChefBBQProbeEntity, async_add_probe_entities
from .protocol import ProbeStatus

# The thermometer pushes its status.
PARALLEL_UPDATES = 0


@dataclass(frozen=True, kw_only=True)
class ChefBBQProbeSensorDescription(SensorEntityDescription):
    """Describes a sensor of a probe."""

    value_fn: Callable[[ProbeStatus], float | int | None]


PROBE_SENSORS = (
    ChefBBQProbeSensorDescription(
        key="core_temperature",
        translation_key="core_temperature",
        device_class=SensorDeviceClass.TEMPERATURE,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        suggested_display_precision=0,
        value_fn=lambda probe: probe.core,
    ),
    ChefBBQProbeSensorDescription(
        key="ambient_temperature",
        translation_key="ambient_temperature",
        device_class=SensorDeviceClass.TEMPERATURE,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        suggested_display_precision=0,
        value_fn=lambda probe: probe.ambient,
    ),
    ChefBBQProbeSensorDescription(
        key="battery",
        translation_key="probe_battery",
        device_class=SensorDeviceClass.BATTERY,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=PERCENTAGE,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda probe: probe.battery,
    ),
)

BASE_BATTERY = SensorEntityDescription(
    key="battery",
    translation_key="base_battery",
    device_class=SensorDeviceClass.BATTERY,
    state_class=SensorStateClass.MEASUREMENT,
    native_unit_of_measurement=PERCENTAGE,
    entity_category=EntityCategory.DIAGNOSTIC,
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ChefBBQConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the ChefBBQ sensors."""
    coordinator = entry.runtime_data
    async_add_entities([ChefBBQBaseBattery(coordinator, BASE_BATTERY)])
    async_add_probe_entities(
        entry,
        async_add_entities,
        lambda channel: [
            ChefBBQProbeSensor(coordinator, description, channel)
            for description in PROBE_SENSORS
        ],
    )


class ChefBBQProbeSensor(ChefBBQProbeEntity, SensorEntity):
    """A sensor of a probe."""

    entity_description: ChefBBQProbeSensorDescription

    @property
    def native_value(self) -> float | int | None:
        """Return the value."""
        return self.entity_description.value_fn(self.probe)


class ChefBBQBaseBattery(ChefBBQBaseEntity, SensorEntity):
    """The battery of the base station."""

    @property
    def native_value(self) -> int | None:
        """Return the battery level."""
        return self.base.battery if self.base else None
