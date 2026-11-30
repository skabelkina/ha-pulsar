"""Unit tests for PulsarTransport using serialx and asyncio TCP streams."""

from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
import serialx

from custom_components.pulsar.const import (
    CONF_BAUDRATE,
    CONF_CONNECTION_TYPE,
    CONF_SERIAL_PORT,
    CONNECTION_TYPE_SERIAL,
    CONNECTION_TYPE_TCP,
)
from custom_components.pulsar.exceptions import PulsarConnectionError
from custom_components.pulsar.transport import PulsarTransport


def _make_mock_streams(chunks: list[bytes]) -> tuple[MagicMock, MagicMock]:
    reader = MagicMock(spec=asyncio.StreamReader)
    reader.at_eof.return_value = False
    # First call is stale drain (raises TimeoutError), subsequent calls return chunks
    reader.read = AsyncMock(side_effect=[TimeoutError(), *chunks])

    writer = MagicMock(spec=asyncio.StreamWriter)
    writer.is_closing.return_value = False
    writer.write = MagicMock()
    writer.drain = AsyncMock()
    writer.close = MagicMock()
    writer.wait_closed = AsyncMock()
    return reader, writer


async def test_serial_transport_opens_via_serialx_and_sends() -> None:
    reader, writer = _make_mock_streams([b"\x12\x34\x56\x78\x01\x0a\x01\x00\xaa\xbb"])
    transport = PulsarTransport.from_config(
        {
            CONF_CONNECTION_TYPE: CONNECTION_TYPE_SERIAL,
            CONF_SERIAL_PORT: "/dev/ttyUSB0",
            CONF_BAUDRATE: 9600,
        }
    )
    assert transport.endpoint == "/dev/ttyUSB0"

    with patch(
        "custom_components.pulsar.transport.serialx.open_serial_connection",
        new_callable=AsyncMock,
        return_value=(reader, writer),
    ) as mock_open:
        async with transport.session():
            response = await transport.async_send(b"\x12\x34", 10)

        mock_open.assert_awaited_once_with(
            url="/dev/ttyUSB0",
            baudrate=9600,
            byte_size=8,
            parity=serialx.Parity.NONE,
            stopbits=serialx.StopBits.ONE,
        )
        assert response == b"\x12\x34\x56\x78\x01\x0a\x01\x00\xaa\xbb"
        writer.write.assert_called_once_with(b"\x12\x34")
        await transport.async_close()
        writer.close.assert_called_once()


async def test_tcp_transport_opens_and_handles_short_error_frame() -> None:
    # 11-byte error frame (func=0x00, len=11) even though response_size=18
    error_frame = b"\x12\x34\x56\x78\x00\x0b\x04\x01\x00\xaa\xbb"
    reader, writer = _make_mock_streams([error_frame])

    transport = PulsarTransport(
        connection_type=CONNECTION_TYPE_TCP,
        host="192.168.1.50",
        port=4001,
        inter_command_delay=0.0,
    )
    assert transport.endpoint == "192.168.1.50:4001"

    with patch(
        "custom_components.pulsar.transport.asyncio.open_connection",
        new_callable=AsyncMock,
        return_value=(reader, writer),
    ) as mock_open:
        async with transport.session():
            response = await transport.async_send(b"\x01", 18)

        mock_open.assert_awaited_once_with("192.168.1.50", 4001)
        assert response == error_frame
        await transport.async_close()


async def test_serial_open_error_raises_pulsar_connection_error() -> None:
    transport = PulsarTransport(
        connection_type=CONNECTION_TYPE_SERIAL,
        serial_port="/dev/nonexistent",
    )
    with (
        patch(
            "custom_components.pulsar.transport.serialx.open_serial_connection",
            new_callable=AsyncMock,
            side_effect=serialx.SerialException("No such device"),
        ),
        pytest.raises(PulsarConnectionError),
    ):
        await transport.async_test_connection()


async def test_tcp_missing_host_or_oserror_raises_connection_error() -> None:
    transport_no_host = PulsarTransport(connection_type=CONNECTION_TYPE_TCP, host="")
    with pytest.raises(PulsarConnectionError):
        await transport_no_host.async_test_connection()

    transport_tcp = PulsarTransport(
        connection_type=CONNECTION_TYPE_TCP, host="127.0.0.1", port=9999
    )
    with (
        patch(
            "custom_components.pulsar.transport.asyncio.open_connection",
            new_callable=AsyncMock,
            side_effect=OSError("Connection refused"),
        ),
        pytest.raises(PulsarConnectionError),
    ):
        await transport_tcp.async_test_connection()
