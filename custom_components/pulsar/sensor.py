"""Sensor platform for the Pulsar Meters integration."""

from __future__ import annotations

import datetime

from homeassistant.components.sensor import SensorEntity, SensorEntityDescription
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.typing import StateType

from . import PulsarConfigEntry
from .coordinator import PulsarDataUpdateCoordinator
from .device_specs import DeviceTypeMetadata
from .entity import PulsarEntity

PARALLEL_UPDATES = 0


def create_sensor_descriptions(
    metadata: DeviceTypeMetadata,
) -> tuple[SensorEntityDescription, ...]:
    """Create sensor descriptions from device metadata."""
    return tuple(
        SensorEntityDescription(
            key=data_spec.key,
            translation_key=data_spec.translation_key or data_spec.key,
            device_class=data_spec.device_class,
            state_class=data_spec.state_class,
            native_unit_of_measurement=data_spec.unit,
            suggested_display_precision=data_spec.display_precision,
            entity_category=data_spec.entity_category,
            entity_registry_enabled_default=data_spec.enabled_default,
        )
        for data_spec in metadata.data_specs
    )


async def async_setup_entry(
    hass: HomeAssistant,
    entry: PulsarConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up Pulsar sensors dynamically from each meter subentry."""
    del hass
    for subentry_id, coordinator in entry.runtime_data.coordinators.items():
        descriptions = create_sensor_descriptions(coordinator.device.metadata)
        async_add_entities(
            (
                PulsarSensorEntity(coordinator, description)
                for description in descriptions
            ),
            config_subentry_id=subentry_id,
        )


class PulsarSensorEntity(PulsarEntity, SensorEntity):
    """Representation of a Pulsar meter sensor entity."""

    def __init__(
        self,
        coordinator: PulsarDataUpdateCoordinator,
        description: SensorEntityDescription,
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
