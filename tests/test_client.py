"""Unit tests for async PulsarClient: detection, device info, polling & caching."""

from __future__ import annotations

from contextlib import asynccontextmanager
import math
import struct
from unittest.mock import AsyncMock, MagicMock

import pytest

from custom_components.pulsar.client import PulsarClient
from custom_components.pulsar.const import (
    ERR_INVALID_CHANNEL_MASK,
    ERR_PARAMETER_MISSING,
    ERR_VALUE_OUT_OF_RANGE,
    ERROR_RESPONSE_FUNC_CODE,
    FUNCTION_READ_CHANNELS,
    FUNCTION_READ_PARAMETERS,
    FUNCTION_READ_SYSTEM_TIME,
    MAX_REQUEST_ID,
)
from custom_components.pulsar.device_specs import MeterModel, get_meter_spec
from custom_components.pulsar.exceptions import (
    PulsarConnectionError,
    PulsarProtocolError,
)
from custom_components.pulsar.protocol import build_request_frame
from custom_components.pulsar.transport import PulsarTransport


def _make_mock_transport() -> MagicMock:
    transport = MagicMock(spec=PulsarTransport)
    transport.async_send = AsyncMock()

    @asynccontextmanager
    async def _session():
        yield transport

    transport.session = _session
    return transport


def _frame(addr: int, func: int, payload: bytes, req_id: int) -> bytes:
    return build_request_frame(addr, func, payload, req_id)


async def test_detect_device_known_unsupported_and_unknown_ids() -> None:
    transport = _make_mock_transport()
    client = PulsarClient(transport, 87654321, name="Heat")

    # Known ID 420 -> MeterModel.HEAT_METER
    transport.async_send.return_value = _frame(
        87654321, FUNCTION_READ_PARAMETERS, struct.pack("<H6x", 420), 1
    )
    res = await client.async_detect_device()
    assert res.device_id == 420
    assert res.model is MeterModel.HEAT_METER
    assert res.unsupported_reason is None

    # Unsupported ID 444 -> SPODES/DLMS
    transport.async_send.return_value = _frame(
        87654321, FUNCTION_READ_PARAMETERS, struct.pack("<H6x", 444), 2
    )
    res = await client.async_detect_device()
    assert res.device_id == 444
    assert res.model is None
    assert res.unsupported_reason == "Electricity Meter 1F4T (SPODES/DLMS)"

    # Unknown future ID 9999
    transport.async_send.return_value = _frame(
        87654321, FUNCTION_READ_PARAMETERS, struct.pack("<H6x", 9999), 3
    )
    res = await client.async_detect_device()
    assert res.device_id == 9999
    assert res.model is None
    assert res.unsupported_reason is None


async def test_detect_device_error_and_clock_fallback() -> None:
    transport = _make_mock_transport()
    client = PulsarClient(transport, 12345678, name="Legacy")

    # Meter responds with ERR_PARAMETER_MISSING to 0x0000 -> alive, unresolved
    transport.async_send.return_value = _frame(
        12345678, ERROR_RESPONSE_FUNC_CODE, bytes([ERR_PARAMETER_MISSING]), 1
    )
    res = await client.async_detect_device()
    assert res.device_id is None
    assert res.model is None

    # 0x0000 times out (empty frame), 0x04 clock answers -> alive, unresolved
    transport.async_send.side_effect = [
        b"",
        _frame(12345678, FUNCTION_READ_SYSTEM_TIME, bytes([26, 5, 1, 12, 0, 0]), 3),
    ]
    res = await client.async_detect_device()
    assert res.device_id is None
    assert res.model is None

    # 0x0000 times out AND 0x04 clock times out -> PulsarConnectionError
    transport.async_send.side_effect = [b"", b""]
    with pytest.raises(PulsarConnectionError):
        await client.async_detect_device()


async def test_read_device_info_modern_and_legacy() -> None:
    transport = _make_mock_transport()

    # Modern heat meter (ID 420, FW 060-03.008-01.11)
    heat_client = PulsarClient(
        transport, 87654321, spec=get_meter_spec(MeterModel.HEAT_METER), name="Heat"
    )
    transport.async_send.side_effect = [
        _frame(87654321, FUNCTION_READ_PARAMETERS, struct.pack("<H6x", 420), 1),
        _frame(
            87654321,
            FUNCTION_READ_PARAMETERS,
            struct.pack("<HHHBB", 60, 3, 8, 1, 11),
            2,
        ),
    ]
    info = await heat_client.async_read_device_info()
    assert info.device_id == 420
    assert info.sw_version == "060-03.008-01.11"
    assert info.hw_version == "3"

    # Legacy pulse counter (ID 172, 0x0005 uint16 FW 402)
    legacy_client = PulsarClient(
        transport,
        12345680,
        spec=get_meter_spec(MeterModel.PULSE_COUNTER_LEGACY),
        name="Legacy",
    )
    transport.async_send.side_effect = [
        _frame(12345680, FUNCTION_READ_PARAMETERS, struct.pack("<H6x", 172), 1),
        _frame(12345680, FUNCTION_READ_PARAMETERS, struct.pack("<H6x", 402), 2),
    ]
    legacy_info = await legacy_client.async_read_device_info()
    assert legacy_info.device_id == 172
    assert legacy_info.sw_version == "402"
    assert legacy_info.hw_version is None

    # Silent meter raises PulsarConnectionError
    transport.async_send.side_effect = [b"", b""]
    with pytest.raises(PulsarConnectionError):
        await legacy_client.async_read_device_info()

    # Unbound client raises PulsarProtocolError
    unbound = PulsarClient(transport, 12345678)
    with pytest.raises(PulsarProtocolError):
        await unbound.async_read_device_info()


async def test_poll_caches_unsupported_channels_and_skips_them() -> None:
    transport = _make_mock_transport()
    client = PulsarClient(
        transport, 87654321, spec=get_meter_spec(MeterModel.HEAT_METER), name="Heat"
    )

    # First poll: volume OK, volume_reverse -> ERR_INVALID_CHANNEL_MASK (cached),
    # energy_cooling -> 999.0 unavailable marker (not cached),
    # flow_rate -> ERR_VALUE_OUT_OF_RANGE (transient, not cached)
    transport.async_send.side_effect = [
        _frame(87654321, FUNCTION_READ_CHANNELS, struct.pack("<f", 12.345), 1),
        _frame(
            87654321, ERROR_RESPONSE_FUNC_CODE, bytes([ERR_INVALID_CHANNEL_MASK]), 2
        ),
        _frame(87654321, FUNCTION_READ_CHANNELS, struct.pack("<f", 999.0), 3),
        _frame(87654321, ERROR_RESPONSE_FUNC_CODE, bytes([ERR_VALUE_OUT_OF_RANGE]), 4),
    ]
    keys = {"volume", "volume_reverse", "energy_cooling", "flow_rate"}
    first = await client.async_poll(keys=keys)
    assert first["volume"] == pytest.approx(12345.0)
    assert "volume_reverse" not in first
    assert "energy_cooling" not in first
    assert "flow_rate" not in first
    assert client.unsupported_keys == frozenset({"volume_reverse"})
    assert transport.async_send.await_count == 4

    # Second poll: volume_reverse MUST be skipped (only 3 bus exchanges!)
    transport.async_send.reset_mock()
    transport.async_send.side_effect = [
        _frame(87654321, FUNCTION_READ_CHANNELS, struct.pack("<f", 12.500), 5),
        _frame(87654321, FUNCTION_READ_CHANNELS, struct.pack("<f", math.nan), 6),
        _frame(87654321, FUNCTION_READ_PARAMETERS, struct.pack("<f4x", 0.4), 7),
    ]
    second = await client.async_poll(keys=keys)
    assert transport.async_send.await_count == 3
    assert second["volume"] == pytest.approx(12500.0)
    assert second["flow_rate"] == pytest.approx(400.0)
    assert "energy_cooling" not in second

    # Clearing cache re-enables polling of previously unsupported keys
    client.clear_unsupported_cache()
    assert client.unsupported_keys == frozenset()


async def test_poll_empty_keys_all_silent_and_probe_fallback() -> None:
    transport = _make_mock_transport()
    client = PulsarClient(
        transport, 12345678, spec=get_meter_spec(MeterModel.WATER_MODULE), name="Water"
    )

    assert await client.async_poll(keys=set()) == {}
    transport.async_send.assert_not_awaited()

    # Request ID wraps at 16-bit boundary
    client._request_id = MAX_REQUEST_ID
    assert client.next_request_id() == 0
    assert client.next_request_id() == 1

    # All-silent poll raises PulsarConnectionError
    transport.async_send.return_value = b""
    with pytest.raises(PulsarConnectionError):
        await client.async_poll(keys={"volume"})

    # Probe falls back to first sensor when device info times out
    client._request_id = 0
    transport.async_send.side_effect = [
        b"",  # 0x0000
        b"",  # 0x0002
        _frame(12345678, FUNCTION_READ_CHANNELS, struct.pack("<i", 500), 3),
    ]
    probe_info = await client.async_probe()
    assert probe_info.device_id is None

    # Probe raises PulsarConnectionError if sensor + clock both time out
    transport.async_send.side_effect = [b"", b"", b"", b""]
    with pytest.raises(PulsarConnectionError):
        await client.async_probe()
