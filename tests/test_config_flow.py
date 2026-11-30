"""Tests for Pulsar Meters config flow, reconfigure, and meter subentry flows."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from homeassistant.config_entries import SOURCE_RECONFIGURE, SOURCE_USER
from homeassistant.const import CONF_HOST, CONF_NAME, CONF_PORT
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType

from custom_components.pulsar.const import (
    CONF_BAUDRATE,
    CONF_CONNECTION_TYPE,
    CONF_SCAN_INTERVAL,
    CONF_SERIAL_ID,
    CONF_SERIAL_PORT,
    CONF_TYPE,
    CONNECTION_TYPE_SERIAL,
    CONNECTION_TYPE_TCP,
    DOMAIN,
    SUBENTRY_TYPE_METER,
)
from custom_components.pulsar.device_specs import DeviceType
from custom_components.pulsar.exceptions import PulsarConnectionError
from tests.conftest import make_meter_subentry, make_tcp_entry


async def test_tcp_config_flow_creates_entry_with_subentry(
    hass: HomeAssistant,
    mock_pulsar_io: dict[str, AsyncMock],
) -> None:
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    assert result["type"] is FlowResultType.MENU
    assert result["step_id"] == "user"

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"next_step_id": CONNECTION_TYPE_TCP}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "tcp"

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {CONF_HOST: "192.168.1.10", CONF_PORT: 4001, CONF_SCAN_INTERVAL: 30},
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "meter"

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            CONF_NAME: "Kitchen Cold",
            CONF_TYPE: DeviceType.WATER_TYPE_A.value,
            CONF_SERIAL_ID: 12345678,
        },
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Pulsar (192.168.1.10:4001)"
    assert result["data"] == {
        CONF_CONNECTION_TYPE: CONNECTION_TYPE_TCP,
        CONF_HOST: "192.168.1.10",
        CONF_PORT: 4001,
        CONF_SCAN_INTERVAL: 30,
    }
    assert len(result["subentries"]) == 1
    assert result["subentries"][0]["title"] == "Kitchen Cold"
    assert result["subentries"][0]["data"][CONF_SERIAL_ID] == 12345678
    mock_pulsar_io["probe"].assert_awaited_once()


async def test_serial_config_flow_with_serialx_port_discovery(
    hass: HomeAssistant,
    mock_pulsar_io: dict[str, AsyncMock],
) -> None:
    fake_port = SimpleNamespace(
        device="/dev/serial/by-id/usb-FTDI_RS485",
        manufacturer="FTDI",
        product="USB-RS485",
        serial_number="A12345",
    )

    with patch(
        "custom_components.pulsar.config_flow.serialx.async_list_serial_ports",
        new_callable=AsyncMock,
        return_value=[fake_port],
    ):
        result = await hass.config_entries.flow.async_init(
            DOMAIN, context={"source": SOURCE_USER}
        )
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {"next_step_id": CONNECTION_TYPE_SERIAL}
        )
        assert result["type"] is FlowResultType.FORM
        assert result["step_id"] == "serial"

        result = await hass.config_entries.flow.async_configure(
            result["flow_id"],
            {
                CONF_SERIAL_PORT: "/dev/serial/by-id/usb-FTDI_RS485",
                CONF_BAUDRATE: "9600",
                CONF_SCAN_INTERVAL: 60,
            },
        )
        assert result["type"] is FlowResultType.FORM
        assert result["step_id"] == "meter"

        result = await hass.config_entries.flow.async_configure(
            result["flow_id"],
            {
                CONF_NAME: "Main Heat",
                CONF_TYPE: DeviceType.HEAT_TYPE_A.value,
                CONF_SERIAL_ID: 87654321,
            },
        )
        assert result["type"] is FlowResultType.CREATE_ENTRY
        assert result["data"][CONF_CONNECTION_TYPE] == CONNECTION_TYPE_SERIAL
        assert result["data"][CONF_SERIAL_PORT] == "/dev/serial/by-id/usb-FTDI_RS485"
        assert result["data"][CONF_BAUDRATE] == 9600
        mock_pulsar_io["test_connection"].assert_awaited_once()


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
        {CONF_HOST: "10.0.0.5", CONF_PORT: 4001, CONF_SCAN_INTERVAL: 60},
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "cannot_connect"}

    # Duplicate TCP bus aborts
    existing = make_tcp_entry(host="10.0.0.5", port=4001)
    existing.add_to_hass(hass)
    mock_pulsar_io["test_connection"].side_effect = None

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {CONF_HOST: "10.0.0.5", CONF_PORT: 4001, CONF_SCAN_INTERVAL: 60},
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"


async def test_reconfigure_bus_flow(
    hass: HomeAssistant,
    mock_pulsar_io: dict[str, AsyncMock],
) -> None:
    entry = make_tcp_entry(host="127.0.0.1", port=9601)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    result = await hass.config_entries.flow.async_init(
        DOMAIN,
        context={"source": SOURCE_RECONFIGURE, "entry_id": entry.entry_id},
    )
    assert result["type"] is FlowResultType.MENU
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"next_step_id": CONNECTION_TYPE_TCP}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {CONF_HOST: "127.0.0.1", CONF_PORT: 9607, CONF_SCAN_INTERVAL: 45},
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    assert entry.data[CONF_PORT] == 9607
    assert entry.data[CONF_SCAN_INTERVAL] == 45
    assert entry.title == "Pulsar (127.0.0.1:9607)"


async def test_meter_subentry_add_duplicate_and_reconfigure(
    hass: HomeAssistant,
    mock_pulsar_io: dict[str, AsyncMock],
) -> None:
    entry = make_tcp_entry(
        subentries=[make_meter_subentry(title="Cold Water", serial_id=12345678)]
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    # Start add meter subentry flow
    result = await hass.config_entries.subentries.async_init(
        (entry.entry_id, SUBENTRY_TYPE_METER),
        context={"source": SOURCE_USER},
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "user"

    # Duplicate serial number fails
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"],
        {
            CONF_NAME: "Hot Water",
            CONF_TYPE: DeviceType.WATER_TYPE_A.value,
            CONF_SERIAL_ID: 12345678,
        },
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "address_already_configured"}

    # Duplicate name fails
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"],
        {
            CONF_NAME: "Cold Water",
            CONF_TYPE: DeviceType.WATER_TYPE_A.value,
            CONF_SERIAL_ID: 22222222,
        },
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "name_already_exists"}

    # Valid new meter succeeds
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"],
        {
            CONF_NAME: "Hot Water",
            CONF_TYPE: DeviceType.WATER_TYPE_B.value,
            CONF_SERIAL_ID: 22222222,
        },
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Hot Water"
    assert len(entry.subentries) == 2

    # Reconfigure existing subentry
    subentry_id = next(iter(entry.subentries))
    result = await hass.config_entries.subentries.async_init(
        (entry.entry_id, SUBENTRY_TYPE_METER),
        context={"source": SOURCE_RECONFIGURE, "subentry_id": subentry_id},
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "reconfigure"

    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"],
        {
            CONF_NAME: "Cold Water Renamed",
            CONF_TYPE: DeviceType.WATER_TYPE_C.value,
            CONF_SERIAL_ID: 12345678,
        },
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    updated_sub = entry.subentries[subentry_id]
    assert updated_sub.title == "Cold Water Renamed"
    assert updated_sub.data[CONF_TYPE] == DeviceType.WATER_TYPE_C.value
