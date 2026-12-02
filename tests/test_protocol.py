"""Unit tests for PulsarM protocol framing, parsing, and polling."""

from __future__ import annotations

from contextlib import asynccontextmanager
import logging
import math
import struct
from unittest.mock import AsyncMock, MagicMock

import pytest

from custom_components.pulsar.const import (
    CONNECTION_TYPE_TCP,
    ERR_INVALID_CHANNEL_MASK,
    ERR_PARAMETER_MISSING,
    ERROR_RESPONSE_FUNC_CODE,
    FUNCTION_READ_CHANNELS,
    FUNCTION_READ_PARAMETERS,
)
from custom_components.pulsar.device_specs import (
    WATER_TYPE_A_METADATA,
    WATER_TYPE_C_METADATA,
    parse_firmware_info,
)
from custom_components.pulsar.exceptions import (
    PulsarAddressError,
    PulsarConnectionError,
    PulsarCRCError,
    PulsarDataError,
    PulsarFrameError,
    PulsarProtocolError,
    PulsarRequestIdError,
)
from custom_components.pulsar.pulsardevice import PulsarDevice
from custom_components.pulsar.transport import PulsarTransport


def _make_mock_transport() -> MagicMock:
    transport = MagicMock(spec=PulsarTransport)
    transport.async_send = AsyncMock()

    @asynccontextmanager
    async def _session():
        yield transport

    transport.session = _session
    return transport


def _build_response(
    device: PulsarDevice,
    addr: int,
    func: int,
    payload: bytes,
    request_id: int,
) -> bytes:
    """Build a valid PulsarM response frame using device helpers."""
    return device.prepare_request(payload, bytes([func]), addr, request_id)


def test_bcd_and_hex_roundtrip() -> None:
    device = PulsarDevice(
        _make_mock_transport(), WATER_TYPE_A_METADATA, "Test", 12345678
    )
    buf = bytearray(4)
    device.write_bcd(12345678, buf, 4, 0, True)
    assert buf == bytearray(b"\x12\x34\x56\x78")
    assert device.read_bcd(buf, 4, 0, True) == 12345678

    hex_buf = bytearray(4)
    device.write_hex(0x01020304, hex_buf, 4, 0, False)
    assert device.read_int_from_hex(hex_buf, 4, 0, False) == 0x01020304


def test_prepare_request_and_check_response_errors() -> None:
    device = PulsarDevice(
        _make_mock_transport(), WATER_TYPE_A_METADATA, "Test", 12345678
    )
    frame = device.prepare_request(b"\x01\x00\x00\x00", b"\x01", 12345678, 1)
    assert device.check_response(frame, len(frame), 12345678, 1) is True

    with pytest.raises(PulsarProtocolError):
        device.prepare_request(b"", b"\x01\x02", 12345678, 1)

    with pytest.raises(PulsarFrameError):
        device.check_response(b"\x00\x01", 14, 12345678, 1)

    with pytest.raises(PulsarFrameError):
        device.check_response(frame, len(frame) + 2, 12345678, 1)

    # Corrupt length byte
    bad_len = bytearray(frame)
    bad_len[5] = 99
    with pytest.raises(PulsarFrameError):
        device.check_response(bytes(bad_len), len(frame), 12345678, 1)

    # Corrupt CRC
    bad_crc = bytearray(frame)
    bad_crc[-1] ^= 0xFF
    with pytest.raises(PulsarCRCError):
        device.check_response(bytes(bad_crc), len(frame), 12345678, 1)

    # Wrong address (recompute valid CRC)
    wrong_addr = _build_response(device, 87654321, 1, b"\x01\x00\x00\x00", 1)
    with pytest.raises(PulsarAddressError):
        device.check_response(wrong_addr, len(wrong_addr), 12345678, 1)

    # Wrong request ID
    wrong_id = _build_response(device, 12345678, 1, b"\x01\x00\x00\x00", 2)
    with pytest.raises(PulsarRequestIdError):
        device.check_response(wrong_id, len(wrong_id), 12345678, 1)


def test_parse_float_unavailable_and_signed_and_datetime() -> None:
    device = PulsarDevice(
        _make_mock_transport(), WATER_TYPE_C_METADATA, "Test", 12345678
    )
    spec = WATER_TYPE_C_METADATA.data_specs[0]

    assert device._parse_response(struct.pack("<f", 12.5), "float32", spec) == 12.5
    assert device._parse_response(struct.pack("<f", math.nan), "float32", spec) is None
    assert device._parse_response(struct.pack("<f", math.inf), "float32", spec) is None
    assert device._parse_response(struct.pack("<f", 999.0), "float32", spec) is None
    assert device._parse_response(struct.pack("<f", -999.0), "float32", spec) is None

    assert device._convert_to_signed(0xFE, 8) == -2
    assert device._convert_to_signed(0xFFFFFFFE, 32) == -2

    with pytest.raises(PulsarDataError):
        device.read_float_from_hex(b"\x00\x00\x00", 3, 0, False)

    dt = device._parse_datetime(bytes([26, 5, 10, 14, 30, 45]))
    assert dt is not None
    assert (dt.year, dt.month, dt.day, dt.hour, dt.minute, dt.second) == (
        2026,
        5,
        10,
        14,
        30,
        45,
    )
    assert dt.tzinfo is not None

    # Invalid month (0) returns None cleanly
    assert device._parse_datetime(bytes([26, 0, 10, 14, 30, 45])) is None


def test_parse_firmware_info() -> None:
    raw = (250 << 32) | (11 << 16) | 150
    parsed = parse_firmware_info({"firmware_info": raw})
    assert parsed == {"sw_version": 250, "hw_version": 11}
    assert parse_firmware_info({}) == {}


async def test_async_poll_success_and_error_frame_handling() -> None:
    transport = _make_mock_transport()
    device = PulsarDevice(transport, WATER_TYPE_A_METADATA, "Cold", 12345678)

    # Water Type A has 5 specs: volume (int32), battery_voltage (uint16*0.001),
    # temperature (int8), error_flags (uint16), device_date_time (6 bytes)
    responses = [
        _build_response(
            device, 12345678, FUNCTION_READ_CHANNELS, struct.pack("<I", 5000), 1
        ),
        _build_response(
            device, 12345678, FUNCTION_READ_PARAMETERS, struct.pack("<Q", 3600), 2
        ),
        # Simulate protocol error (parameter missing) for temperature
        _build_response(
            device,
            12345678,
            ERROR_RESPONSE_FUNC_CODE,
            bytes([ERR_PARAMETER_MISSING]),
            3,
        ),
        _build_response(
            device, 12345678, FUNCTION_READ_PARAMETERS, struct.pack("<Q", 0), 4
        ),
        _build_response(device, 12345678, 0x04, bytes([26, 5, 1, 10, 20, 30]), 5),
    ]
    transport.async_send.side_effect = responses

    data = await device.async_poll()
    assert data["volume"] == 5000
    assert data["battery_voltage"] == pytest.approx(3.6)
    assert "temperature" not in data
    assert data["error_flags"] == 0
    assert data["device_date_time"].year == 2026


async def test_async_poll_all_silent_raises_connection_error() -> None:
    transport = _make_mock_transport()
    transport.async_send.return_value = b""
    device = PulsarDevice(transport, WATER_TYPE_A_METADATA, "Silent", 12345678)

    with pytest.raises(PulsarConnectionError):
        await device.async_poll()


async def test_async_probe_succeeds_and_fails() -> None:
    transport = _make_mock_transport()
    device = PulsarDevice(transport, WATER_TYPE_A_METADATA, "Probe", 12345678)

    fw_raw = (200 << 32) | (10 << 16) | 100
    transport.async_send.return_value = _build_response(
        device, 12345678, FUNCTION_READ_PARAMETERS, struct.pack("<Q", fw_raw), 1
    )
    props = await device.async_probe()
    assert props["sw_version"] == 200
    assert props["hw_version"] == 10

    # When silent, probe raises PulsarConnectionError
    transport.async_send.return_value = b""
    with pytest.raises(PulsarConnectionError):
        await device.async_probe()

    # Check transport endpoint helper as well
    real_transport = PulsarTransport(
        connection_type=CONNECTION_TYPE_TCP, host="127.0.0.1", port=9601
    )
    assert real_transport.endpoint == "127.0.0.1:9601"


async def test_async_poll_filters_keys_and_skips_empty() -> None:
    transport = _make_mock_transport()
    device = PulsarDevice(transport, WATER_TYPE_A_METADATA, "Cold", 12345678)

    transport.async_send.side_effect = [
        _build_response(
            device, 12345678, FUNCTION_READ_CHANNELS, struct.pack("<I", 5000), 1
        ),
        _build_response(
            device, 12345678, FUNCTION_READ_PARAMETERS, struct.pack("<Q", 0), 2
        ),
    ]

    data = await device.async_poll(keys={"volume", "error_flags"})
    assert data == {"volume": 5000, "error_flags": 0}
    assert transport.async_send.await_count == 2

    # Empty keys set returns immediately without touching transport
    transport.async_send.reset_mock()
    assert await device.async_poll(keys=set()) == {}
    transport.async_send.assert_not_awaited()


async def test_async_poll_warns_for_enabled_error_and_nan(
    caplog: pytest.LogCaptureFixture,
) -> None:
    transport = _make_mock_transport()
    device = PulsarDevice(transport, WATER_TYPE_C_METADATA, "Meter", 12345678)

    transport.async_send.side_effect = [
        _build_response(
            device,
            12345678,
            FUNCTION_READ_CHANNELS,
            struct.pack("<f", math.nan),
            1,
        ),
        _build_response(
            device,
            12345678,
            ERROR_RESPONSE_FUNC_CODE,
            bytes([ERR_INVALID_CHANNEL_MASK]),
            2,
        ),
    ]

    with caplog.at_level(logging.WARNING):
        data = await device.async_poll(keys={"volume", "flow_rate"})

    assert data == {}
    assert "non-finite value" in caplog.text
    assert "Invalid channel mask" in caplog.text
