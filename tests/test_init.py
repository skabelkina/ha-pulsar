"""Tests for Pulsar Meters integration lifecycle (setup, multi-meter, unload)."""

from __future__ import annotations

from typing import Any
from unittest.mock import AsyncMock

from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant

from custom_components.pulsar.device_specs import DeviceType
from custom_components.pulsar.exceptions import PulsarConnectionError
from tests.conftest import make_meter_subentry, make_tcp_entry


async def test_setup_and_unload_multi_meter_bus(
    hass: HomeAssistant,
    mock_pulsar_io: dict[str, AsyncMock],
    sample_water_data: dict[str, Any],
    sample_heat_data: dict[str, Any],
) -> None:
    mock_pulsar_io["poll"].side_effect = [sample_water_data, sample_heat_data]

    entry = make_tcp_entry(
        subentries=[
            make_meter_subentry(
                device_type=DeviceType.WATER_TYPE_A,
                title="Cold Water",
                serial_id=12345678,
            ),
            make_meter_subentry(
                device_type=DeviceType.HEAT_TYPE_A,
                title="Apartment Heat",
                serial_id=87654321,
            ),
        ]
    )
    entry.add_to_hass(hass)

    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED
    assert len(entry.runtime_data.coordinators) == 2

    assert hass.states.get("sensor.cold_water_volume").state == "123456"  # type: ignore[union-attr]
    assert hass.states.get("sensor.apartment_heat_heat_energy").state == "123.45"  # type: ignore[union-attr]

    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.NOT_LOADED
    mock_pulsar_io["close"].assert_awaited_once()


async def test_setup_all_meters_unreachable_retries(
    hass: HomeAssistant,
    mock_pulsar_io: dict[str, AsyncMock],
) -> None:
    mock_pulsar_io["read_properties"].side_effect = PulsarConnectionError("timeout")
    entry = make_tcp_entry()
    entry.add_to_hass(hass)

    assert not await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.SETUP_RETRY
    mock_pulsar_io["close"].assert_awaited_once()


async def test_multi_meter_partial_offline_still_loads_healthy_meter(
    hass: HomeAssistant,
    mock_pulsar_io: dict[str, AsyncMock],
    sample_properties: dict[str, Any],
    sample_water_data: dict[str, Any],
) -> None:
    mock_pulsar_io["read_properties"].side_effect = [
        sample_properties,
        PulsarConnectionError("offline"),
    ]
    mock_pulsar_io["poll"].side_effect = [sample_water_data]

    entry = make_tcp_entry(
        subentries=[
            make_meter_subentry(title="Online Meter", serial_id=11111111),
            make_meter_subentry(title="Offline Meter", serial_id=22222222),
        ]
    )
    entry.add_to_hass(hass)

    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED
    assert len(entry.runtime_data.coordinators) == 2
    assert hass.states.get("sensor.online_meter_volume").state == "123456"  # type: ignore[union-attr]
    assert hass.states.get("sensor.offline_meter_volume").state == "unavailable"  # type: ignore[union-attr]
