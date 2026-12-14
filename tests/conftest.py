"""Shared pytest fixtures for Pulsar Meters integration tests."""

from __future__ import annotations

from collections.abc import Generator
import datetime
from typing import Any
from unittest.mock import AsyncMock, patch

from homeassistant.config_entries import ConfigSubentryData
from homeassistant.const import CONF_HOST, CONF_PORT
from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry, mock_component

from custom_components.pulsar.client import DetectionResult, DeviceInfoData
from custom_components.pulsar.const import (
    CONF_BAUDRATE,
    CONF_CONNECTION_TYPE,
    CONF_MODEL,
    CONF_SERIAL_ID,
    CONF_SERIAL_PORT,
    CONNECTION_TYPE_SERIAL,
    CONNECTION_TYPE_TCP,
    DEFAULT_BAUDRATE,
    DOMAIN,
    SUBENTRY_TYPE_METER,
)
from custom_components.pulsar.device_specs import MeterModel


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(
    hass: HomeAssistant,
    enable_custom_integrations: None,
) -> None:
    """Enable loading custom integrations and stub usb dependency in HA tests."""
    del enable_custom_integrations
    mock_component(hass, "usb")


@pytest.fixture
def sample_device_info() -> DeviceInfoData:
    """Return sample static meter identification & firmware metadata."""
    return DeviceInfoData(
        device_id=319,
        sw_version="100-10.200-01.00",
        hw_version="10",
    )


@pytest.fixture
def sample_detection() -> DetectionResult:
    """Return sample auto-detection result."""
    return DetectionResult(device_id=319, model=MeterModel.WATER_MODULE)


@pytest.fixture
def sample_water_data() -> dict[str, Any]:
    """Return realistic polled measurements for Water Meter Module."""
    return {
        "volume": 123456,
        "battery_voltage": 3.62,
        "device_temperature": 22,
        "error_flags": 0,
        "device_date_time": datetime.datetime(
            2026, 5, 1, 12, 30, 0, tzinfo=dt_util.get_default_time_zone()
        ),
    }


@pytest.fixture
def sample_heat_data() -> dict[str, Any]:
    """Return realistic polled measurements for Apartment Heat Meter."""
    return {
        "volume": 567890.0,
        "temp_supply": 75.5,
        "temp_return": 45.2,
        "temp_diff": 30.3,
        "device_temperature": 21,
        "energy_heat": 123.45,
        "power_heat": 581.5,
        "flow_rate": 500.0,
        "battery_voltage": 3.7,
        "operating_time": 8760,
        "error_flags": 0,
    }


def make_meter_subentry(
    *,
    model: MeterModel | str = MeterModel.WATER_MODULE,
    title: str = "Cold Water",
    serial_id: int = 12345678,
) -> ConfigSubentryData:
    """Create a meter ConfigSubentryData helper."""
    model_val = model.value if isinstance(model, MeterModel) else str(model)
    return ConfigSubentryData(
        data={
            CONF_MODEL: model_val,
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
    subentries: list[ConfigSubentryData] | None = None,
) -> MockConfigEntry:
    """Create a MockConfigEntry for a TCP gateway hub."""
    if subentries is None:
        subentries = [make_meter_subentry()]
    return MockConfigEntry(
        domain=DOMAIN,
        version=3,
        title=f"Pulsar ({host}:{port})",
        unique_id=f"tcp:{host.lower()}:{port}",
        data={
            CONF_CONNECTION_TYPE: CONNECTION_TYPE_TCP,
            CONF_HOST: host,
            CONF_PORT: port,
        },
        subentries_data=subentries,
    )


def make_serial_entry(
    *,
    serial_port: str = "/dev/ttyUSB0",
    baudrate: int = DEFAULT_BAUDRATE,
    subentries: list[ConfigSubentryData] | None = None,
) -> MockConfigEntry:
    """Create a MockConfigEntry for a serial port hub."""
    if subentries is None:
        subentries = [make_meter_subentry()]
    return MockConfigEntry(
        domain=DOMAIN,
        version=3,
        title=f"Pulsar ({serial_port})",
        unique_id=f"serial:{serial_port}",
        data={
            CONF_CONNECTION_TYPE: CONNECTION_TYPE_SERIAL,
            CONF_SERIAL_PORT: serial_port,
            CONF_BAUDRATE: baudrate,
        },
        subentries_data=subentries,
    )


@pytest.fixture
def mock_pulsar_io(
    sample_device_info: DeviceInfoData,
    sample_detection: DetectionResult,
    sample_water_data: dict[str, Any],
) -> Generator[dict[str, AsyncMock]]:
    """Patch PulsarTransport and PulsarClient I/O methods."""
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
            "custom_components.pulsar.client.PulsarClient.async_detect_device",
            new_callable=AsyncMock,
            return_value=sample_detection,
        ) as mock_detect,
        patch(
            "custom_components.pulsar.client.PulsarClient.async_read_device_info",
            new_callable=AsyncMock,
            return_value=sample_device_info,
        ) as mock_read_info,
        patch(
            "custom_components.pulsar.client.PulsarClient.async_poll",
            new_callable=AsyncMock,
            return_value=sample_water_data,
        ) as mock_poll,
        patch(
            "custom_components.pulsar.client.PulsarClient.async_probe",
            new_callable=AsyncMock,
            return_value=sample_device_info,
        ) as mock_probe,
    ):
        yield {
            "test_connection": mock_test_conn,
            "close": mock_close,
            "detect": mock_detect,
            "read_device_info": mock_read_info,
            "poll": mock_poll,
            "probe": mock_probe,
        }
