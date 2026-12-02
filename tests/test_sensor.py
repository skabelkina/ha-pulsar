"""Tests for Pulsar Meters sensor entities and device registry metadata."""

from __future__ import annotations

from typing import Any
from unittest.mock import AsyncMock

from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr, entity_registry as er

from custom_components.pulsar.const import DOMAIN, MANUFACTURER
from custom_components.pulsar.device_specs import DEVICE_TYPE_REGISTRY, DeviceType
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


def test_pulse_inputs_are_diagnostic_and_disabled_by_default() -> None:
    pulse_specs = [
        spec
        for metadata in DEVICE_TYPE_REGISTRY.values()
        for spec in metadata.data_specs
        if spec.key.startswith("pulse_input_")
    ]
    assert len(pulse_specs) == 16
    for spec in pulse_specs:
        assert spec.entity_category is EntityCategory.DIAGNOSTIC
        assert spec.enabled_default is False


async def test_coordinator_polls_only_enabled_entities(
    hass: HomeAssistant,
    mock_pulsar_io: dict[str, AsyncMock],
    sample_heat_data: dict[str, Any],
) -> None:
    mock_pulsar_io["poll"].return_value = sample_heat_data

    entry = make_tcp_entry(
        subentries=[
            make_meter_subentry(
                device_type=DeviceType.HEAT_TYPE_A,
                title="Apartment Heat",
                serial_id=87654321,
            )
        ]
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    # Initial refresh polls only enabled_default=True specs
    initial_keys: set[str] = mock_pulsar_io["poll"].call_args.kwargs["keys"]
    assert "volume_supply" in initial_keys
    assert "volume_return" in initial_keys
    assert "pressure_supply" in initial_keys
    assert "energy_cooling" not in initial_keys
    assert "device_date_time" not in initial_keys
    for i in range(1, 5):
        assert f"pulse_input_{i}" not in initial_keys

    # Pulse inputs are registered under Diagnostics and disabled by default
    ent_reg = er.async_get(hass)
    for i in range(1, 5):
        pulse_entity_id = ent_reg.async_get_entity_id(
            "sensor", DOMAIN, f"87654321_pulse_input_{i}"
        )
        assert pulse_entity_id is not None
        pulse_entry = ent_reg.async_get(pulse_entity_id)
        assert pulse_entry is not None
        assert pulse_entry.entity_category is EntityCategory.DIAGNOSTIC
        assert pulse_entry.disabled_by is er.RegistryEntryDisabler.INTEGRATION

    # Manually disable volume_return & pressure_supply, and enable pulse_input_1
    vol_ret_id = ent_reg.async_get_entity_id("sensor", DOMAIN, "87654321_volume_return")
    press_sup_id = ent_reg.async_get_entity_id(
        "sensor", DOMAIN, "87654321_pressure_supply"
    )
    pulse_1_id = ent_reg.async_get_entity_id("sensor", DOMAIN, "87654321_pulse_input_1")
    assert vol_ret_id is not None
    assert press_sup_id is not None
    assert pulse_1_id is not None

    ent_reg.async_update_entity(vol_ret_id, disabled_by=er.RegistryEntryDisabler.USER)
    ent_reg.async_update_entity(press_sup_id, disabled_by=er.RegistryEntryDisabler.USER)
    ent_reg.async_update_entity(pulse_1_id, disabled_by=None)

    subentry_id = next(iter(entry.subentries))
    coordinator = entry.runtime_data.coordinators[subentry_id]
    await coordinator.async_refresh()

    refreshed_keys: set[str] = mock_pulsar_io["poll"].call_args.kwargs["keys"]
    assert "volume_return" not in refreshed_keys
    assert "pressure_supply" not in refreshed_keys
    assert "pulse_input_1" in refreshed_keys
    assert "pulse_input_2" not in refreshed_keys
