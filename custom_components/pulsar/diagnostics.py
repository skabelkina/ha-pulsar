"""Diagnostics support for the Pulsar Meters integration."""

from __future__ import annotations

from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.const import CONF_HOST
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceEntry

from . import PulsarConfigEntry
from .const import CONF_SERIAL_ID, CONF_SERIAL_PORT, DOMAIN
from .coordinator import PulsarCoordinator

TO_REDACT = {
    CONF_HOST,
    CONF_SERIAL_ID,
    CONF_SERIAL_PORT,
    "serial_number",
    "title",
    "unique_id",
}


def _coordinator_diagnostics(coordinator: PulsarCoordinator) -> dict[str, Any]:
    """Serialize diagnostics for a single meter coordinator."""
    data: dict[str, Any] | None = None
    if coordinator.data is not None:
        data = {
            key: value.isoformat() if hasattr(value, "isoformat") else value
            for key, value in coordinator.data.items()
        }

    return {
        "name": coordinator.subentry.title,
        "model": coordinator.spec.model.value,
        "model_name": coordinator.spec.name,
        "device_id": coordinator.device_id,
        "serial_number": coordinator.client.serial_number,
        "sw_version": coordinator.sw_version,
        "hw_version": coordinator.hw_version,
        "last_update_success": coordinator.last_update_success,
        "unsupported_keys": sorted(coordinator.client.unsupported_keys),
        "data": data,
    }


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant,
    entry: PulsarConfigEntry,
) -> dict[str, Any]:
    """Return redacted diagnostics for a Pulsar config entry."""
    del hass
    return async_redact_data(
        {
            "entry": {
                "title": entry.title,
                "unique_id": entry.unique_id,
                "data": dict(entry.data),
                "subentries": [
                    subentry.as_dict() for subentry in entry.subentries.values()
                ],
            },
            "meters": {
                subentry_id: _coordinator_diagnostics(coordinator)
                for subentry_id, coordinator in entry.runtime_data.coordinators.items()
            },
        },
        TO_REDACT,
    )


async def async_get_device_diagnostics(
    hass: HomeAssistant,
    entry: PulsarConfigEntry,
    device: DeviceEntry,
) -> dict[str, Any]:
    """Return redacted diagnostics for a single Pulsar meter device."""
    del hass
    for coordinator in entry.runtime_data.coordinators.values():
        if (DOMAIN, coordinator.device_identifier) in device.identifiers:
            return async_redact_data(_coordinator_diagnostics(coordinator), TO_REDACT)
    return {}
