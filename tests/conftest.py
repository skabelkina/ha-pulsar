"""Shared pytest fixtures for Pulsar Meters integration tests."""

from __future__ import annotations

from collections.abc import Generator
import datetime
from typing import Any
from unittest.mock import AsyncMock, patch

from homeassistant.config_entries import ConfigSubentryData
from homeassistant.const import CONF_HOST, CONF_PORT
from homeassistant.util import dt as dt_util
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.pulsar.const import (
    CONF_BAUDRATE,
    CONF_CONNECTION_TYPE,
    CONF_SCAN_INTERVAL,
    CONF_SERIAL_ID,
    CONF_SERIAL_PORT,
    CONF_TYPE,
    CONNECTION_TYPE_SERIAL,
    CONNECTION_TYPE_TCP,
    DEFAULT_BAUDRATE,
    DEFAULT_SCAN_INTERVAL_SECONDS,
    DOMAIN,
    SUBENTRY_TYPE_METER,
)
from custom_components.pulsar.device_specs import DeviceType


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(
    enable_custom_integrations: None,
) -> None:
    """Enable loading custom integrations in all HA tests."""
    del enable_custom_integrations


@pytest.fixture
def sample_properties() -> dict[str, Any]:
    """Return sample static meter properties (firmware/hardware versions)."""
    return {
        "firmware_info": (200 << 32) | (10 << 16) | 100,
        "sw_version": 200,
        "hw_version": 10,
    }


@pytest.fixture
def sample_water_data() -> dict[str, Any]:
    """Return realistic polled measurements for Water Meter Type A."""
    return {
        "volume": 123456,
        "battery_voltage": 3.62,
        "temperature": 22,
        "error_flags": 0,
        "device_date_time": datetime.datetime(
            2026, 5, 1, 12, 30, 0, tzinfo=dt_util.get_default_time_zone()
        ),
    }


@pytest.fixture
def sample_heat_data() -> dict[str, Any]:
    """Return realistic polled measurements for Heat Meter Type A."""
    return {
        "volume_supply": 567890.0,
        "volume_return": 565120.0,
        "temp_supply": 75.5,
        "temp_return": 45.2,
        "temp_diff": 30.3,
        "environment_temp": 21,
        "energy_heat": 123.45,
        "energy_cooling": 0.0,
        "power_heat": 581.5,
        "flow_rate": 500.0,
        "pressure_supply": 500.0,
        "pressure_return": 400.0,
        "battery_voltage": 3.7,
        "operating_time": 8760,
        "error_flags": 0,
    }


def make_meter_subentry(
    *,
    device_type: DeviceType | str = DeviceType.WATER_TYPE_A,
    title: str = "Cold Water",
    serial_id: int = 12345678,
) -> ConfigSubentryData:
    """Create a meter ConfigSubentryData helper."""
    type_val = (
        device_type.value if isinstance(device_type, DeviceType) else str(device_type)
    )
    return ConfigSubentryData(
        data={
            CONF_TYPE: type_val,
            CONF_SERIAL_ID: serial_id,
        },
        subentry_type=SUBENTRY_TYPE_METER,
        title=title,
        unique_id=str(serial_id),
    )


def make_tcp_entry(
    *,
    host: str = "127.0.0.1",
    port: int = 9601,
    scan_interval: int = DEFAULT_SCAN_INTERVAL_SECONDS,
    subentries: list[ConfigSubentryData] | None = None,
) -> MockConfigEntry:
    """Create a MockConfigEntry for a TCP gateway hub."""
    if subentries is None:
        subentries = [make_meter_subentry()]
    return MockConfigEntry(
        domain=DOMAIN,
        version=2,
        title=f"Pulsar ({host}:{port})",
        unique_id=f"tcp:{host.lower()}:{port}",
        data={
            CONF_CONNECTION_TYPE: CONNECTION_TYPE_TCP,
            CONF_HOST: host,
            CONF_PORT: port,
            CONF_SCAN_INTERVAL: scan_interval,
        },
        subentries_data=subentries,
    )


def make_serial_entry(
    *,
    serial_port: str = "/dev/ttyUSB0",
    baudrate: int = DEFAULT_BAUDRATE,
    scan_interval: int = DEFAULT_SCAN_INTERVAL_SECONDS,
    subentries: list[ConfigSubentryData] | None = None,
) -> MockConfigEntry:
    """Create a MockConfigEntry for a serial port hub."""
    if subentries is None:
        subentries = [make_meter_subentry()]
    return MockConfigEntry(
        domain=DOMAIN,
        version=2,
        title=f"Pulsar ({serial_port})",
        unique_id=f"serial:{serial_port}",
        data={
            CONF_CONNECTION_TYPE: CONNECTION_TYPE_SERIAL,
            CONF_SERIAL_PORT: serial_port,
            CONF_BAUDRATE: baudrate,
            CONF_SCAN_INTERVAL: scan_interval,
        },
        subentries_data=subentries,
    )


@pytest.fixture
def mock_pulsar_io(
    sample_properties: dict[str, Any],
    sample_water_data: dict[str, Any],
) -> Generator[dict[str, AsyncMock]]:
    """Patch PulsarTransport and PulsarDevice I/O methods."""
    with (
        patch(
            "custom_components.pulsar.transport.PulsarTransport.async_test_connection",
            new_callable=AsyncMock,
        ) as mock_test_conn,
        patch(
            "custom_components.pulsar.transport.PulsarTransport.async_close",
            new_callable=AsyncMock,
        ) as mock_close,
        patch(
            "custom_components.pulsar.pulsardevice.PulsarDevice.async_read_properties",
            new_callable=AsyncMock,
            return_value=sample_properties,
        ) as mock_read_props,
        patch(
            "custom_components.pulsar.pulsardevice.PulsarDevice.async_poll",
            new_callable=AsyncMock,
            return_value=sample_water_data,
        ) as mock_poll,
        patch(
            "custom_components.pulsar.pulsardevice.PulsarDevice.async_probe",
            new_callable=AsyncMock,
            return_value=sample_properties,
        ) as mock_probe,
    ):
        yield {
            "test_connection": mock_test_conn,
            "close": mock_close,
            "read_properties": mock_read_props,
            "poll": mock_poll,
            "probe": mock_probe,
        }
