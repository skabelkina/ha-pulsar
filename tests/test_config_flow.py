"""Tests for Pulsar Meters 2-step config flow, auto-detection, direct reconfigure, and subentries."""

from __future__ import annotations

from unittest.mock import AsyncMock

from homeassistant.config_entries import SOURCE_RECONFIGURE, SOURCE_USER
from homeassistant.const import CONF_HOST, CONF_NAME, CONF_PORT
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType

from custom_components.pulsar.client import DetectionResult
from custom_components.pulsar.config_flow import (
    SECTION_MORE_OPTIONS,
    _bus_title,
    _default_meter_name,
)
from custom_components.pulsar.const import (
    CONF_BAUDRATE,
    CONF_CONNECTION_TYPE,
    CONF_MODEL,
    CONF_SERIAL_ID,
    CONF_SERIAL_PORT,
    CONNECTION_TYPE_SERIAL,
    CONNECTION_TYPE_TCP,
    DOMAIN,
    MODEL_AUTO,
    SUBENTRY_TYPE_METER,
)
from custom_components.pulsar.device_specs import MeterModel
from custom_components.pulsar.exceptions import PulsarConnectionError
from tests.conftest import make_meter_subentry, make_serial_entry, make_tcp_entry


def test_bus_title_and_default_meter_name_helpers() -> None:
    assert (
        _bus_title(CONNECTION_TYPE_TCP, host="10.0.0.1", port=4001)
        == "Pulsar (10.0.0.1:4001)"
    )
    assert (
        _bus_title(CONNECTION_TYPE_SERIAL, serial_port="/dev/ttyUSB0")
        == "Pulsar (/dev/ttyUSB0)"
    )
    assert (
        _bus_title(
            CONNECTION_TYPE_SERIAL, serial_port="esphome://192.168.1.50/rs485_bus"
        )
        == "Pulsar (ESPHome 192.168.1.50 (rs485_bus))"
    )
    assert (
        _bus_title(
            CONNECTION_TYPE_SERIAL,
            serial_port="esphome-hass://abc123?port_name=uart_pulsar",
        )
        == "Pulsar (ESPHome abc123 (uart_pulsar))"
    )
    assert (
        _bus_title(CONNECTION_TYPE_SERIAL, serial_port="esphome://device.local")
        == "Pulsar (ESPHome (device.local))"
    )

    assert (
        _default_meter_name(87654321, "Heat Meter (Apartment, Standard)")
        == "Heat Meter 87654321"
    )
    assert (
        _default_meter_name(87654321, "Теплосчётчик квартирный (стандартный)")
        == "Теплосчётчик квартирный 87654321"
    )
    assert _default_meter_name(12345678, None) == "Pulsar 12345678"


async def test_config_flow_russian_localized_default_meter_name(
    hass: HomeAssistant,
    mock_pulsar_io: dict[str, AsyncMock],
) -> None:
    hass.config.language = "ru"
    mock_pulsar_io["detect"].return_value = DetectionResult(
        device_id=420, model=MeterModel.HEAT_METER
    )

    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"next_step_id": CONNECTION_TYPE_TCP}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {CONF_HOST: "192.0.2.10", CONF_PORT: 4001, CONF_SERIAL_ID: 87654321},
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["subentries"][0]["title"] == "Теплосчётчик квартирный 87654321"


async def test_tcp_config_flow_2_step_auto_detect_creates_entry(
    hass: HomeAssistant,
    mock_pulsar_io: dict[str, AsyncMock],
) -> None:
    mock_pulsar_io["detect"].return_value = DetectionResult(
        device_id=420, model=MeterModel.HEAT_METER
    )

    # Step 1: Choose connection type (TCP vs Serial)
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    assert result["type"] is FlowResultType.MENU
    assert result["step_id"] == "user"
    assert result["menu_options"] == [CONNECTION_TYPE_TCP, CONNECTION_TYPE_SERIAL]

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"next_step_id": CONNECTION_TYPE_TCP}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "tcp"

    # Step 2: Connection params + first meter serial -> auto-detects & creates entry immediately!
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            CONF_HOST: "192.168.1.10",
            CONF_PORT: 4001,
            CONF_SERIAL_ID: 87654321,
        },
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Pulsar (192.168.1.10:4001)"
    assert result["data"] == {
        CONF_CONNECTION_TYPE: CONNECTION_TYPE_TCP,
        CONF_HOST: "192.168.1.10",
        CONF_PORT: 4001,
    }
    assert len(result["subentries"]) == 1
    assert result["subentries"][0]["title"] == "Heat Meter 87654321"
    assert result["subentries"][0]["data"] == {
        CONF_MODEL: MeterModel.HEAT_METER.value,
        CONF_SERIAL_ID: 87654321,
    }
    mock_pulsar_io["detect"].assert_awaited_once()


async def test_serial_config_flow_collapsed_baudrate_and_manual_fallback(
    hass: HomeAssistant,
    mock_pulsar_io: dict[str, AsyncMock],
) -> None:
    mock_pulsar_io["detect"].return_value = DetectionResult(
        device_id=444,
        model=None,
        unsupported_reason="Electricity Meter 1F4T (SPODES/DLMS)",
    )

    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"next_step_id": CONNECTION_TYPE_SERIAL}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "serial"

    # Serial form has baudrate inside collapsed more_options section
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            CONF_SERIAL_PORT: "esphome://192.168.1.25/uart_rs485",
            CONF_SERIAL_ID: 12345678,
            SECTION_MORE_OPTIONS: {CONF_BAUDRATE: "19200"},
        },
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "meter_model"
    assert result["errors"] == {"base": "unsupported_device"}

    # Manual fallback picker creates entry with auto-generated name for chosen model
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {CONF_MODEL: MeterModel.ELECTRIC_1P4T.value},
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Pulsar (ESPHome 192.168.1.25 (uart_rs485))"
    assert result["data"][CONF_CONNECTION_TYPE] == CONNECTION_TYPE_SERIAL
    assert result["data"][CONF_BAUDRATE] == 19200
    assert (
        result["subentries"][0]["title"]
        == "Electricity Meter 1-Phase 4-Tariff 12345678"
    )
    assert result["subentries"][0]["data"][CONF_MODEL] == MeterModel.ELECTRIC_1P4T.value
    mock_pulsar_io["probe"].assert_awaited_once()


async def test_tcp_connection_error_and_duplicate_abort(
    hass: HomeAssistant,
    mock_pulsar_io: dict[str, AsyncMock],
) -> None:
    mock_pulsar_io["test_connection"].side_effect = PulsarConnectionError("refused")

    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"next_step_id": CONNECTION_TYPE_TCP}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            CONF_HOST: "10.0.0.5",
            CONF_PORT: 4001,
            CONF_SERIAL_ID: 12345678,
        },
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "cannot_connect"}

    existing = make_tcp_entry(host="10.0.0.5", port=4001)
    existing.add_to_hass(hass)
    mock_pulsar_io["test_connection"].side_effect = None

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            CONF_HOST: "10.0.0.5",
            CONF_PORT: 4001,
            CONF_SERIAL_ID: 12345678,
        },
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"


async def test_reconfigure_bus_opens_current_type_and_releases_live_transport(
    hass: HomeAssistant,
    mock_pulsar_io: dict[str, AsyncMock],
) -> None:
    entry = make_tcp_entry(host="127.0.0.1", port=9601)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    events: list[str] = []

    async def _record_close() -> None:
        events.append("close")

    async def _record_test() -> None:
        events.append("test")

    mock_pulsar_io["close"].side_effect = _record_close
    mock_pulsar_io["test_connection"].side_effect = _record_test

    # Reconfigure opens TCP form directly without intermediate menu
    result = await hass.config_entries.flow.async_init(
        DOMAIN,
        context={"source": SOURCE_RECONFIGURE, "entry_id": entry.entry_id},
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == CONNECTION_TYPE_TCP
    assert CONF_SERIAL_ID not in {k.schema for k in result["data_schema"].schema}

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {CONF_HOST: "127.0.0.1", CONF_PORT: 9607},
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    assert entry.data[CONF_PORT] == 9607
    assert entry.title == "Pulsar (127.0.0.1:9607)"
    assert events[:2] == ["close", "test"]


async def test_reconfigure_serial_bus_preserves_collapsed_baudrate(
    hass: HomeAssistant,
    mock_pulsar_io: dict[str, AsyncMock],
) -> None:
    del mock_pulsar_io
    entry = make_serial_entry(serial_port="/dev/ttyUSB0", baudrate=9600)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    result = await hass.config_entries.flow.async_init(
        DOMAIN,
        context={"source": SOURCE_RECONFIGURE, "entry_id": entry.entry_id},
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == CONNECTION_TYPE_SERIAL

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            CONF_SERIAL_PORT: "/dev/ttyUSB1",
            SECTION_MORE_OPTIONS: {CONF_BAUDRATE: "19200"},
        },
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    assert entry.data[CONF_SERIAL_PORT] == "/dev/ttyUSB1"
    assert entry.data[CONF_BAUDRATE] == 19200


async def test_meter_subentry_1_step_add_fallback_and_reconfigure(
    hass: HomeAssistant,
    mock_pulsar_io: dict[str, AsyncMock],
) -> None:
    entry = make_tcp_entry(
        subentries=[make_meter_subentry(title="Cold Water", serial_id=12345678)]
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    # Add meter asks only for serial number
    result = await hass.config_entries.subentries.async_init(
        (entry.entry_id, SUBENTRY_TYPE_METER),
        context={"source": SOURCE_USER},
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "user"

    # Duplicate serial number fails immediately
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"],
        {CONF_SERIAL_ID: 12345678},
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "address_already_configured"}

    # Auto-detect succeeds -> creates subentry immediately in 1 step!
    mock_pulsar_io["detect"].return_value = DetectionResult(
        device_id=435, model=MeterModel.GAS_METER
    )
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"],
        {CONF_SERIAL_ID: 22222222},
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Gas Meter 22222222"
    assert result["data"][CONF_MODEL] == MeterModel.GAS_METER.value
    assert len(entry.subentries) == 2

    # Unknown ID -> manual fallback picker
    mock_pulsar_io["detect"].return_value = DetectionResult(device_id=999, model=None)
    result = await hass.config_entries.subentries.async_init(
        (entry.entry_id, SUBENTRY_TYPE_METER),
        context={"source": SOURCE_USER},
    )
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"],
        {CONF_SERIAL_ID: 33333333},
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "meter_model"

    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"],
        {CONF_MODEL: MeterModel.PULSE_COUNTER_LEGACY.value},
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Pulse Counter Pulsar 2M–16M / GPRS 33333333"
    assert result["data"][CONF_MODEL] == MeterModel.PULSE_COUNTER_LEGACY.value

    # Reconfigure existing subentry using MODEL_AUTO (and custom name)
    subentry_id = next(iter(entry.subentries))
    mock_pulsar_io["detect"].return_value = DetectionResult(
        device_id=439, model=MeterModel.WATER_METER
    )
    result = await hass.config_entries.subentries.async_init(
        (entry.entry_id, SUBENTRY_TYPE_METER),
        context={"source": SOURCE_RECONFIGURE, "subentry_id": subentry_id},
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "reconfigure"

    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"],
        {
            CONF_NAME: "Cold Water Auto",
            CONF_MODEL: MODEL_AUTO,
            CONF_SERIAL_ID: 12345678,
        },
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    updated_sub = entry.subentries[subentry_id]
    assert updated_sub.title == "Cold Water Auto"
    assert updated_sub.data[CONF_MODEL] == MeterModel.WATER_METER.value

    # Reconfigure with MODEL_AUTO failing detection shows detection_failed error
    mock_pulsar_io["detect"].return_value = DetectionResult(device_id=None, model=None)
    result = await hass.config_entries.subentries.async_init(
        (entry.entry_id, SUBENTRY_TYPE_METER),
        context={"source": SOURCE_RECONFIGURE, "subentry_id": subentry_id},
    )
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"],
        {
            CONF_NAME: "Cold Water Auto",
            CONF_MODEL: MODEL_AUTO,
            CONF_SERIAL_ID: 12345678,
        },
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "detection_failed"}
