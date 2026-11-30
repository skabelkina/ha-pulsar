"""Tests for Pulsar Meters sensor entities and device registry metadata."""

from __future__ import annotations

from unittest.mock import AsyncMock

from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr, entity_registry as er

from custom_components.pulsar.const import DOMAIN, MANUFACTURER
from custom_components.pulsar.device_specs import DeviceType
from tests.conftest import make_meter_subentry, make_tcp_entry


async def test_water_meter_sensors_and_device_info(
    hass: HomeAssistant,
    mock_pulsar_io: dict[str, AsyncMock],
) -> None:
    del mock_pulsar_io
    entry = make_tcp_entry(
        subentries=[
            make_meter_subentry(
                device_type=DeviceType.WATER_TYPE_A,
                title="Bathroom Cold",
                serial_id=12345678,
            )
        ]
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    # Enabled by default sensors
    volume = hass.states.get("sensor.bathroom_cold_volume")
    assert volume is not None
    assert volume.state == "123456"
    assert volume.attributes["unit_of_measurement"] == "L"
    assert volume.attributes["device_class"] == "water"
    assert volume.attributes["state_class"] == "total_increasing"

    battery = hass.states.get("sensor.bathroom_cold_battery_voltage")
    assert battery is not None
    assert battery.state == "3.62"

    # Disabled by default sensor (device_date_time) is registered as disabled
    ent_reg = er.async_get(hass)
    dt_entity = ent_reg.async_get("sensor.bathroom_cold_device_clock")
    assert dt_entity is not None
    assert dt_entity.disabled_by is er.RegistryEntryDisabler.INTEGRATION

    # Device registry metadata populated from coordinator properties
    dev_reg = dr.async_get(hass)
    device = dev_reg.async_get_device_by_identifier(
        (DOMAIN, "12345678"), entry.entry_id
    )
    assert device is not None
    assert device.manufacturer == MANUFACTURER
    assert device.model == "Water Meter: Pulse Module"
    assert device.sw_version == "200"
    assert device.hw_version == "10"
    assert device.serial_number == "12345678"
