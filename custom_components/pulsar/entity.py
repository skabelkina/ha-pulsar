"""Base entity for the Pulsar Meters integration."""

from __future__ import annotations

from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN, MANUFACTURER
from .coordinator import PulsarDataUpdateCoordinator


class PulsarEntity(CoordinatorEntity[PulsarDataUpdateCoordinator]):
    """Base entity linked to a Pulsar meter coordinator and device."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: PulsarDataUpdateCoordinator) -> None:
        """Initialize base entity with declarative device registry info."""
        super().__init__(coordinator)
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, coordinator.device_identifier)},
            manufacturer=MANUFACTURER,
            model=coordinator.device.metadata.model_name,
            name=coordinator.subentry.title,
            sw_version=coordinator.sw_version,
            hw_version=coordinator.hw_version,
            serial_number=str(coordinator.device.serial_number),
        )
