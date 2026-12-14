"""Sensor platform for the Pulsar Meters integration."""

from __future__ import annotations

import datetime
from typing import Any

from homeassistant.components.sensor import SensorEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.typing import StateType

from . import PulsarConfigEntry
from .coordinator import PulsarCoordinator
from .device_specs import PulsarSensorEntityDescription
from .entity import PulsarEntity
from .error_flags import format_error_flags_attributes, format_reed_switch_attributes

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: PulsarConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up Pulsar sensors declaratively from each meter subentry."""
    del hass
    for subentry_id, coordinator in entry.runtime_data.coordinators.items():
        async_add_entities(
            (
                PulsarSensorEntity(coordinator, description)
                for description in coordinator.spec.sensors
            ),
            config_subentry_id=subentry_id,
        )


class PulsarSensorEntity(PulsarEntity, SensorEntity):
    """Representation of a Pulsar meter sensor entity."""

    entity_description: PulsarSensorEntityDescription

    def __init__(
        self,
        coordinator: PulsarCoordinator,
        description: PulsarSensorEntityDescription,
    ) -> None:
        """Initialize Pulsar sensor entity."""
        super().__init__(coordinator)
        self.entity_description = description
        self._attr_unique_id = f"{coordinator.device_identifier}_{description.key}"

    @property
    def available(self) -> bool:
        """Return True if the coordinator succeeded and reported this sensor key."""
        return (
            super().available
            and self.coordinator.data is not None
            and self.entity_description.key in self.coordinator.data
        )

    @property
    def native_value(self) -> StateType | datetime.datetime:
        """Return the value reported by the sensor."""
        if self.coordinator.data is None:
            return None
        return self.coordinator.data.get(self.entity_description.key)

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        """Return natively translatable decoded bitmask attributes when applicable."""
        if self.coordinator.data is None:
            return None
        raw = self.coordinator.data.get(self.entity_description.key)
        if not isinstance(raw, int) or isinstance(raw, bool):
            return None
        if (
            self.entity_description.key == "error_flags"
            and self.coordinator.spec.error_profile is not None
        ):
            return format_error_flags_attributes(
                raw, self.coordinator.spec.error_profile
            )
        if self.entity_description.key == "reed_switch":
            return format_reed_switch_attributes(raw)
        return None
