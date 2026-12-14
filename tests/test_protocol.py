"""Unit tests for pure PulsarM wire protocol framing, CRC-16, BCD, and decoders."""

from __future__ import annotations

import datetime
import math
import struct

import pytest

from custom_components.pulsar.const import (
    ERR_INVALID_CHANNEL_MASK,
    ERR_PARAMETER_MISSING,
    ERROR_RESPONSE_FUNC_CODE,
    FUNCTION_READ_CHANNELS,
    FUNCTION_READ_PARAMETERS,
    FUNCTION_READ_SYSTEM_TIME,
)
from custom_components.pulsar.exceptions import (
    PulsarAddressError,
    PulsarCRCError,
    PulsarDataError,
    PulsarDeviceError,
    PulsarFrameError,
    PulsarProtocolError,
    PulsarRequestIdError,
)
from custom_components.pulsar.protocol import (
    build_read_channels_payload,
    build_read_parameter_payload,
    build_request_frame,
    calculate_crc16,
    decode_bcd,
    decode_datetime,
    decode_legacy_firmware,
    decode_modern_firmware,
    decode_uint,
    decode_value,
    encode_bcd,
    encode_uint,
    expected_response_size,
    is_unavailable_float,
    parse_response_frame,
)


def test_bcd_and_uint_roundtrip_and_validation() -> None:
    encoded = encode_bcd(87654321, 4, big_endian=True)
    assert encoded == b"\x87\x65\x43\x21"
    assert decode_bcd(encoded, 4, 0, big_endian=True) == 87654321

    encoded_le = encode_bcd(1234, 2, big_endian=False)
    assert decode_bcd(encoded_le, 2, 0, big_endian=False) == 1234

    with pytest.raises(PulsarDataError):
        encode_bcd(-1)

    with pytest.raises(PulsarDataError):
        decode_bcd(b"\xab\x00", 2)

    with pytest.raises(PulsarDataError):
        decode_bcd(b"\x12", 4)

    raw_uint = encode_uint(0x01020304, 4, big_endian=False)
    assert decode_uint(raw_uint, 4, 0, big_endian=False) == 0x01020304
    assert build_read_channels_payload(0x1000) == b"\x00\x10\x00\x00"
    assert build_read_parameter_payload(0x0170) == b"\x70\x01"

    with pytest.raises(PulsarDataError):
        decode_uint(b"\x01", 4)


def test_expected_response_size_dynamic_widths() -> None:
    assert expected_response_size(FUNCTION_READ_CHANNELS, "uint16") == 2
    assert expected_response_size(FUNCTION_READ_CHANNELS, "int16") == 2
    assert expected_response_size(FUNCTION_READ_CHANNELS, "float32") == 4
    assert expected_response_size(FUNCTION_READ_CHANNELS, "int32") == 4
    assert expected_response_size(FUNCTION_READ_CHANNELS, "uint32") == 4
    assert expected_response_size(FUNCTION_READ_CHANNELS, "float64") == 8
    assert expected_response_size(FUNCTION_READ_SYSTEM_TIME, "datetime") == 6
    assert expected_response_size(FUNCTION_READ_PARAMETERS, "uint16") == 8

    with pytest.raises(PulsarDataError):
        expected_response_size(FUNCTION_READ_CHANNELS, "string")

    with pytest.raises(PulsarProtocolError):
        expected_response_size(0xFF, "float32")


def test_build_and_parse_response_frame_validation() -> None:
    frame = build_request_frame(
        12345678, FUNCTION_READ_CHANNELS, b"\x01\x00\x00\x00", 42
    )
    assert len(frame) == 14
    assert (
        parse_response_frame(
            frame, 4, 12345678, 42, expected_function=FUNCTION_READ_CHANNELS
        )
        == b"\x01\x00\x00\x00"
    )

    with pytest.raises(PulsarProtocolError):
        build_request_frame(12345678, 0x100, b"", 1)

    with pytest.raises(PulsarProtocolError):
        build_request_frame(12345678, 0x01, bytes(250), 1)

    # Frame too short
    with pytest.raises(PulsarFrameError):
        parse_response_frame(b"\x01\x02", 4, 12345678, 42)

    # Declared length mismatch
    bad_len = bytearray(frame)
    bad_len[5] = 99
    with pytest.raises(PulsarFrameError):
        parse_response_frame(bytes(bad_len), 4, 12345678, 42)

    # CRC mismatch
    bad_crc = bytearray(frame)
    bad_crc[-1] ^= 0xFF
    with pytest.raises(PulsarCRCError):
        parse_response_frame(bytes(bad_crc), 4, 12345678, 42)

    # Invalid BCD address with valid CRC
    bad_bcd = bytearray(frame)
    bad_bcd[0] = 0xFA
    crc = calculate_crc16(bad_bcd, len(bad_bcd) - 2)
    bad_bcd[-2:] = encode_uint(crc, 2)
    with pytest.raises(PulsarAddressError):
        parse_response_frame(bytes(bad_bcd), 4, 12345678, 42)

    # Wrong address
    wrong_addr = build_request_frame(
        87654321, FUNCTION_READ_CHANNELS, b"\x01\x00\x00\x00", 42
    )
    with pytest.raises(PulsarAddressError):
        parse_response_frame(wrong_addr, 4, 12345678, 42)

    # Wrong request ID
    wrong_id = build_request_frame(
        12345678, FUNCTION_READ_CHANNELS, b"\x01\x00\x00\x00", 99
    )
    with pytest.raises(PulsarRequestIdError):
        parse_response_frame(wrong_id, 4, 12345678, 42)

    # Unexpected function code
    with pytest.raises(PulsarFrameError):
        parse_response_frame(
            frame, 4, 12345678, 42, expected_function=FUNCTION_READ_PARAMETERS
        )

    # Unexpected payload size
    with pytest.raises(PulsarFrameError):
        parse_response_frame(frame, 8, 12345678, 42)


def test_parse_error_response_frame() -> None:
    err_frame = build_request_frame(
        12345678, ERROR_RESPONSE_FUNC_CODE, bytes([ERR_INVALID_CHANNEL_MASK]), 7
    )
    with pytest.raises(PulsarDeviceError) as exc_info:
        parse_response_frame(err_frame, 4, 12345678, 7)
    assert exc_info.value.error_code == ERR_INVALID_CHANNEL_MASK
    assert "Invalid channel mask" in str(exc_info.value)

    unknown_err = build_request_frame(
        12345678, ERROR_RESPONSE_FUNC_CODE, bytes([0xFE]), 8
    )
    with pytest.raises(PulsarDeviceError) as exc_info2:
        parse_response_frame(unknown_err, 8, 12345678, 8)
    assert exc_info2.value.error_code == 0xFE
    assert "0xFE" in str(exc_info2.value)

    param_err = build_request_frame(
        12345678, ERROR_RESPONSE_FUNC_CODE, bytes([ERR_PARAMETER_MISSING]), 9
    )
    with pytest.raises(PulsarDeviceError) as exc_info3:
        parse_response_frame(param_err, 8, 12345678, 9)
    assert exc_info3.value.error_code == ERR_PARAMETER_MISSING


def test_decode_value_all_types_and_unavailable_markers() -> None:
    assert decode_value(b"\x2a\x00\x00\x00", "uint8") == 42
    assert decode_value(struct.pack("<b", -12), "int8") == -12
    assert decode_value(
        struct.pack("<H", 2345), "uint16", scale_factor=0.01
    ) == pytest.approx(23.45)
    assert decode_value(struct.pack("<h", -185), "int16") == -185
    assert decode_value(
        struct.pack("<h", -988), "int16", scale_factor=0.001
    ) == pytest.approx(-0.988)
    assert decode_value(
        struct.pack("<I", 456789), "uint32", scale_factor=0.01
    ) == pytest.approx(4567.89)
    assert decode_value(
        struct.pack("<i", -5432), "int32", scale_factor=0.001
    ) == pytest.approx(-5.432)
    assert (
        decode_value(struct.pack("<Q", 0x1122334455667788), "uint64")
        == 0x1122334455667788
    )
    assert decode_value(struct.pack("<f", 12.5), "float32") == pytest.approx(12.5)
    assert decode_value(struct.pack("<d", 12345.6789), "float64") == pytest.approx(
        12345.6789
    )
    assert decode_value(b"HM1234\x00\x00", "string") == "HM1234"

    # Unavailable float markers (NaN, Inf, ±999.0)
    assert is_unavailable_float(math.nan)
    assert is_unavailable_float(math.inf)
    assert is_unavailable_float(999.0)
    assert is_unavailable_float(-999.0)
    assert not is_unavailable_float(998.0)

    assert decode_value(struct.pack("<f", math.nan), "float32") is None
    assert decode_value(struct.pack("<f", math.inf), "float32") is None
    assert decode_value(struct.pack("<f", 999.0), "float32") is None
    assert decode_value(struct.pack("<d", -999.0), "float64") is None

    # Datetime decoding
    dt = decode_value(bytes([26, 5, 10, 14, 30, 45]), "datetime", tzinfo=datetime.UTC)
    assert dt == datetime.datetime(2026, 5, 10, 14, 30, 45, tzinfo=datetime.UTC)
    assert decode_datetime(bytes([26, 0, 10, 14, 30, 45])) is None

    with pytest.raises(PulsarDataError):
        decode_datetime(b"\x1a\x05")
    with pytest.raises(PulsarDataError):
        decode_value(b"\x01", "int16")
    with pytest.raises(PulsarDataError):
        decode_value(b"\x01\x02", "float32")
    with pytest.raises(PulsarDataError):
        decode_value(b"\x01\x02", "complex128")


def test_decode_modern_and_legacy_firmware() -> None:
    # Modern firmware payload: fw_num=60, hw=3, sw=8, rev=1, mod=11
    modern_payload = struct.pack("<HHHBB", 60, 3, 8, 1, 11)
    assert decode_modern_firmware(modern_payload) == ("060-03.008-01.11", "3")

    legacy_payload = struct.pack("<H6x", 402)
    assert decode_legacy_firmware(legacy_payload) == ("402", None)

    with pytest.raises(PulsarDataError):
        decode_modern_firmware(b"\x00\x01")
    with pytest.raises(PulsarDataError):
        decode_legacy_firmware(b"\x01")
