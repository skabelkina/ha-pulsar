"""Tests for Pulsar Meters sensor entities, categories, defaults, and enabled-key polling."""

from __future__ import annotations

from typing import Any
from unittest.mock import AsyncMock

from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr, entity_registry as er

from custom_components.pulsar.const import DOMAIN, MANUFACTURER
from custom_components.pulsar.device_specs import METER_SPECS, MeterModel
from tests.conftest import make_meter_subentry, make_tcp_entry


async def test_water_module_sensors_and_device_info(
    hass: HomeAssistant,
    mock_pulsar_io: dict[str, AsyncMock],
) -> None:
    del mock_pulsar_io
    entry = make_tcp_entry(
        subentries=[
            make_meter_subentry(
                model=MeterModel.WATER_MODULE,
                title="Bathroom Cold",
                serial_id=12345678,
            )
        ]
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    subentry_id = next(iter(entry.subentries))
    coordinator = entry.runtime_data.coordinators[subentry_id]
    assert coordinator.always_update is False

    volume = hass.states.get("sensor.bathroom_cold_volume")
    assert volume is not None
    assert volume.state == "123456"
    assert volume.attributes["unit_of_measurement"] == "L"
    assert volume.attributes["device_class"] == "water"
    assert volume.attributes["state_class"] == "total_increasing"

    battery = hass.states.get("sensor.bathroom_cold_battery_voltage")
    assert battery is not None
    assert battery.state == "3.62"

    ent_reg = er.async_get(hass)
    dt_entity = ent_reg.async_get("sensor.bathroom_cold_device_clock")
    assert dt_entity is not None
    assert dt_entity.disabled_by is er.RegistryEntryDisabler.INTEGRATION

    temp_entity = ent_reg.async_get("sensor.bathroom_cold_device_temperature")
    assert temp_entity is not None
    assert temp_entity.entity_category is EntityCategory.DIAGNOSTIC
    assert temp_entity.disabled_by is er.RegistryEntryDisabler.INTEGRATION

    dev_reg = dr.async_get(hass)
    device = dev_reg.async_get_device_by_identifier(
        (DOMAIN, "12345678"), entry.entry_id
    )
    assert device is not None
    assert device.manufacturer == MANUFACTURER
    assert device.model == "Water Meter Module (V1 / Mini)"
    assert device.model_id == "319"
    assert device.sw_version == "100-10.200-01.00"
    assert device.hw_version == "10"
    assert device.serial_number == "12345678"


async def test_russian_localized_device_info_model(
    hass: HomeAssistant,
    mock_pulsar_io: dict[str, AsyncMock],
) -> None:
    del mock_pulsar_io
    hass.config.language = "ru"
    entry = make_tcp_entry(
        subentries=[
            make_meter_subentry(
                model=MeterModel.WATER_MODULE,
                title="Холодная вода",
                serial_id=12345678,
            )
        ]
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    dev_reg = dr.async_get(hass)
    device = dev_reg.async_get_device_by_identifier(
        (DOMAIN, "12345678"), entry.entry_id
    )
    assert device is not None
    assert device.model == "Модуль счётчика воды (V1 / Mini)"
    assert device.model_id == "319"


def test_sensor_categories_and_default_enabled_policies() -> None:
    """Verify entity categories and default-enabled rules across all 21 models."""
    pulse_specs = [
        desc
        for spec in METER_SPECS.values()
        for desc in spec.sensors
        if desc.key.startswith("pulse_input_")
    ]
    assert len(pulse_specs) == 21
    for desc in pulse_specs:
        assert desc.entity_category is None
        assert desc.entity_registry_enabled_default is False

    device_temp_specs = [
        desc
        for spec in METER_SPECS.values()
        for desc in spec.sensors
        if desc.key == "device_temperature"
    ]
    assert len(device_temp_specs) == 11
    for desc in device_temp_specs:
        assert desc.entity_category is EntityCategory.DIAGNOSTIC
        assert desc.entity_registry_enabled_default is False

    operating_time_specs = [
        desc
        for spec in METER_SPECS.values()
        for desc in spec.sensors
        if desc.key == "operating_time"
    ]
    assert len(operating_time_specs) == 9
    for desc in operating_time_specs:
        assert desc.entity_category is EntityCategory.DIAGNOSTIC
        assert desc.entity_registry_enabled_default is False

    electric_secondary_specs = [
        desc
        for spec in METER_SPECS.values()
        for desc in spec.sensors
        if desc.key == "frequency" or desc.key.startswith("power_factor")
    ]
    assert len(electric_secondary_specs) == 11
    for desc in electric_secondary_specs:
        assert desc.entity_category is None
        assert desc.entity_registry_enabled_default is False


async def test_coordinator_polls_only_enabled_entities(
    hass: HomeAssistant,
    mock_pulsar_io: dict[str, AsyncMock],
    sample_heat_data: dict[str, Any],
) -> None:
    mock_pulsar_io["poll"].return_value = sample_heat_data

    entry = make_tcp_entry(
        subentries=[
            make_meter_subentry(
                model=MeterModel.HEAT_METER,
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
    assert "volume" in initial_keys
    assert "temp_supply" in initial_keys
    assert "device_temperature" not in initial_keys
    assert "operating_time" not in initial_keys
    assert "volume_reverse" not in initial_keys
    assert "pressure_supply" not in initial_keys
    assert "pressure_return" not in initial_keys
    assert "energy_cooling" not in initial_keys
    assert "device_date_time" not in initial_keys
    for i in range(1, 5):
        assert f"pulse_input_{i}" not in initial_keys

    # Enable device_temperature & pressure_supply, and disable temp_return
    ent_reg = er.async_get(hass)
    temp_ret_id = ent_reg.async_get_entity_id("sensor", DOMAIN, "87654321_temp_return")
    press_sup_id = ent_reg.async_get_entity_id(
        "sensor", DOMAIN, "87654321_pressure_supply"
    )
    dev_temp_id = ent_reg.async_get_entity_id(
        "sensor", DOMAIN, "87654321_device_temperature"
    )
    assert temp_ret_id is not None
    assert press_sup_id is not None
    assert dev_temp_id is not None

    ent_reg.async_update_entity(temp_ret_id, disabled_by=er.RegistryEntryDisabler.USER)
    ent_reg.async_update_entity(press_sup_id, disabled_by=None)
    ent_reg.async_update_entity(dev_temp_id, disabled_by=None)

    subentry_id = next(iter(entry.subentries))
    coordinator = entry.runtime_data.coordinators[subentry_id]
    await coordinator.async_refresh()

    refreshed_keys: set[str] = mock_pulsar_io["poll"].call_args.kwargs["keys"]
    assert "temp_return" not in refreshed_keys
    assert "pressure_supply" in refreshed_keys
    assert "device_temperature" in refreshed_keys


async def test_error_flags_decoded_extra_state_attributes(
    hass: HomeAssistant,
    mock_pulsar_io: dict[str, AsyncMock],
) -> None:
    """Verify error_flags sensor exposes decoded active_errors and hex_value attributes."""
    mock_pulsar_io["poll"].return_value = {
        "volume": 100.0,
        "error_flags": (1 << 3) | (1 << 7) | (1 << 16),
    }

    entry = make_tcp_entry(
        subentries=[
            make_meter_subentry(
                model=MeterModel.HEAT_METER,
                title="Apartment Heat",
                serial_id=87654321,
            )
        ]
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    err_state = hass.states.get("sensor.apartment_heat_error_flags")
    assert err_state is not None
    assert err_state.state == str((1 << 3) | (1 << 7) | (1 << 16))
    assert err_state.attributes["active_errors"] == [
        "battery_low",
        "reverse_flow",
        "supply_thermometer_error",
    ]
    assert err_state.attributes["hex_value"] == "0x00010088"

    # Regular sensors must not carry decoded error attributes
    vol_state = hass.states.get("sensor.apartment_heat_volume")
    assert vol_state is not None
    assert "active_errors" not in vol_state.attributes


async def test_reed_switch_decoded_extra_state_attributes(
    hass: HomeAssistant,
    mock_pulsar_io: dict[str, AsyncMock],
) -> None:
    """Verify water_meter_digital reed_switch exposes reed_state and trigger_count."""
    mock_pulsar_io["poll"].return_value = {
        "volume": 500.0,
        "reed_switch": (3 << 1) | 1,
    }

    entry = make_tcp_entry(
        subentries=[
            make_meter_subentry(
                model=MeterModel.WATER_METER_DIGITAL,
                title="Digital Water",
                serial_id=11223344,
            )
        ]
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    reed_state = hass.states.get("sensor.digital_water_reed_switch")
    assert reed_state is not None
    assert reed_state.state == "7"
    assert reed_state.attributes["reed_state"] == "closed"
    assert reed_state.attributes["trigger_count"] == 3
