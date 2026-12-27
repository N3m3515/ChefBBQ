"""Diagnostics for the ChefBBQ integration."""

from dataclasses import asdict
from typing import Any

from homeassistant.components.bluetooth import async_last_service_info
from homeassistant.core import HomeAssistant

from .coordinator import ChefBBQConfigEntry


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: ChefBBQConfigEntry
) -> dict[str, Any]:
    """Return what helps to support other models, without the address."""
    device = entry.runtime_data.device
    service_info = async_last_service_info(hass, device.address, connectable=True)
    return {
        "connected": device.connected,
        "seconds_since_notification": round(device.seconds_since_notification),
        "base": asdict(device.base) if device.base else None,
        "probes": [asdict(probe) for probe in device.probes.values()],
        "last_frames": device.last_frames,
        "advertisement": {
            "name": service_info.name,
            "service_uuids": service_info.service_uuids,
            "manufacturer_ids": list(service_info.manufacturer_data),
            "rssi": service_info.rssi,
        }
        if service_info
        else None,
    }
