"""Tests for Pulsar Meters integration lifecycle, recovery, shutdown, and device removal."""

from __future__ import annotations

from typing import Any
from unittest.mock import AsyncMock

from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import EVENT_HOMEASSISTANT_STOP
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr

from custom_components.pulsar import async_remove_config_entry_device
from custom_components.pulsar.client import DeviceInfoData
from custom_components.pulsar.const import DOMAIN
from custom_components.pulsar.device_specs import MeterModel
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
                model=MeterModel.WATER_MODULE,
                title="Cold Water",
                serial_id=12345678,
            ),
            make_meter_subentry(
                model=MeterModel.HEAT_METER,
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
    mock_pulsar_io["read_device_info"].side_effect = PulsarConnectionError("timeout")
    entry = make_tcp_entry()
    entry.add_to_hass(hass)

    assert not await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.SETUP_RETRY
    mock_pulsar_io["close"].assert_awaited_once()


async def test_partial_offline_and_dynamic_device_registry_update_on_recovery(
    hass: HomeAssistant,
    mock_pulsar_io: dict[str, AsyncMock],
    sample_device_info: DeviceInfoData,
    sample_water_data: dict[str, Any],
) -> None:
    recovered_info = DeviceInfoData(
        device_id=319, sw_version="100-10.205-02.00", hw_version="10"
    )
    mock_pulsar_io["read_device_info"].side_effect = [
        sample_device_info,
        PulsarConnectionError("offline"),
        recovered_info,
    ]
    mock_pulsar_io["poll"].side_effect = [sample_water_data, sample_water_data]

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
    assert hass.states.get("sensor.online_meter_volume").state == "123456"  # type: ignore[union-attr]
    assert hass.states.get("sensor.offline_meter_volume").state == "unavailable"  # type: ignore[union-attr]

    dev_reg = dr.async_get(hass)
    offline_dev = dev_reg.async_get_device_by_identifier(
        (DOMAIN, "22222222"), entry.entry_id
    )
    assert offline_dev is not None
    assert offline_dev.sw_version is None

    # Simulate offline meter coming back online on next refresh
    offline_sub_id = next(
        sid for sid, sub in entry.subentries.items() if sub.title == "Offline Meter"
    )
    offline_coord = entry.runtime_data.coordinators[offline_sub_id]
    await offline_coord.async_refresh()
    await hass.async_block_till_done()

    assert hass.states.get("sensor.offline_meter_volume").state == "123456"  # type: ignore[union-attr]
    updated_dev = dev_reg.async_get_device_by_identifier(
        (DOMAIN, "22222222"), entry.entry_id
    )
    assert updated_dev is not None
    assert updated_dev.sw_version == "100-10.205-02.00"
    assert updated_dev.hw_version == "10"


async def test_stop_event_and_remove_config_entry_device(
    hass: HomeAssistant,
    mock_pulsar_io: dict[str, AsyncMock],
) -> None:
    entry = make_tcp_entry(
        subentries=[make_meter_subentry(title="Active Meter", serial_id=12345678)]
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    dev_reg = dr.async_get(hass)
    active_dev = dev_reg.async_get_device_by_identifier(
        (DOMAIN, "12345678"), entry.entry_id
    )
    assert active_dev is not None
    assert await async_remove_config_entry_device(hass, entry, active_dev) is False

    stale_dev = dev_reg.async_get_or_create(
        config_entry_id=entry.entry_id,
        identifiers={(DOMAIN, "99999999")},
        name="Removed Meter",
    )
    assert await async_remove_config_entry_device(hass, entry, stale_dev) is True

    # Firing EVENT_HOMEASSISTANT_STOP closes the transport
    hass.bus.async_fire(EVENT_HOMEASSISTANT_STOP)
    await hass.async_block_till_done()
    mock_pulsar_io["close"].assert_awaited_once()
