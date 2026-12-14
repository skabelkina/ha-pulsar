"""Pure PulsarM wire-protocol framing, CRC-16, BCD, and value decoding."""

from __future__ import annotations

import datetime
import math
import struct

from .const import (
    ADDR_SIZE,
    CRC_SIZE,
    EPSILON,
    ERROR_MESSAGES,
    ERROR_RESPONSE_FUNC_CODE,
    FUNC_SIZE,
    FUNCTION_READ_CHANNELS,
    FUNCTION_READ_PARAMETERS,
    FUNCTION_READ_SYSTEM_TIME,
    ID_SIZE,
    LEN_SIZE,
    SERVICE_SIZE,
    UNAVAILABLE_FLOAT_MARKER,
)
from .exceptions import (
    PulsarAddressError,
    PulsarCRCError,
    PulsarDataError,
    PulsarDeviceError,
    PulsarFrameError,
    PulsarProtocolError,
    PulsarRequestIdError,
)

# Byte widths for PulsarM channel/parameter scalar types
DATA_TYPE_SIZES: dict[str, int] = {
    "uint8": 1,
    "int8": 1,
    "uint16": 2,
    "int16": 2,
    "uint32": 4,
    "int32": 4,
    "float32": 4,
    "uint64": 8,
    "float64": 8,
    "datetime": 6,
}

_INT_FORMATS: dict[str, tuple[str, int]] = {
    "uint8": ("<B", 1),
    "int8": ("<b", 1),
    "uint16": ("<H", 2),
    "int16": ("<h", 2),
    "uint32": ("<I", 4),
    "int32": ("<i", 4),
    "uint64": ("<Q", 8),
}

_FLOAT_FORMATS: dict[str, tuple[str, int]] = {
    "float32": ("<f", 4),
    "float64": ("<d", 8),
}


def calculate_crc16(
    buf: bytes | bytearray,
    size: int | None = None,
    offset: int = 0,
) -> int:
    """Calculate CRC-16-IBM (ModBus, polynomial 0xA001, init 0xFFFF)."""
    length = len(buf) - offset if size is None else size
    poly = 0xA001
    crc = 0xFFFF
    for idx in range(offset, offset + length):
        crc ^= buf[idx] & 0xFF
        for _ in range(8):
            if crc & 0x0001:
                crc = ((crc >> 1) & 0xFFFF) ^ poly
            else:
                crc = (crc >> 1) & 0xFFFF
    return crc


def encode_bcd(
    value: int,
    size: int = ADDR_SIZE,
    *,
    big_endian: bool = True,
) -> bytes:
    """Encode a non-negative integer as packed BCD bytes."""
    if value < 0:
        raise PulsarDataError(f"BCD value must be non-negative: {value}")
    buf = bytearray(size)
    remaining = value
    for i in range(size):
        low = remaining % 10
        remaining //= 10
        high = remaining % 10
        remaining //= 10
        byte_val = (high << 4) | low
        buf[size - i - 1 if big_endian else i] = byte_val
    return bytes(buf)


def decode_bcd(
    buf: bytes | bytearray,
    size: int = ADDR_SIZE,
    offset: int = 0,
    *,
    big_endian: bool = True,
) -> int:
    """Decode packed BCD bytes to an integer."""
    if offset + size > len(buf):
        raise PulsarDataError("Buffer too short to decode BCD value")
    result = 0
    for i in range(size):
        bcd_byte = buf[offset + i if big_endian else offset + size - i - 1]
        high = (bcd_byte >> 4) & 0x0F
        low = bcd_byte & 0x0F
        if high > 9 or low > 9:
            raise PulsarDataError(f"Invalid BCD byte: 0x{bcd_byte:02X}")
        result = result * 100 + high * 10 + low
    return result


def encode_uint(value: int, size: int, *, big_endian: bool = False) -> bytes:
    """Encode an unsigned integer to bytes."""
    return value.to_bytes(size, "big" if big_endian else "little")


def decode_uint(
    buf: bytes | bytearray,
    size: int,
    offset: int = 0,
    *,
    big_endian: bool = False,
) -> int:
    """Decode an unsigned integer from bytes."""
    if offset + size > len(buf):
        raise PulsarDataError("Buffer too short to decode integer value")
    return int.from_bytes(
        buf[offset : offset + size],
        "big" if big_endian else "little",
    )


def build_read_channels_payload(channel_mask: int) -> bytes:
    """Build 4-byte channel mask payload for function 0x01."""
    return encode_uint(channel_mask, 4)


def build_read_parameter_payload(param_index: int) -> bytes:
    """Build 2-byte parameter index payload for function 0x0A."""
    return encode_uint(param_index, 2)


def expected_response_size(function_code: int, data_type: str) -> int:
    """Return expected response payload byte length for a function/data_type pair."""
    if function_code == FUNCTION_READ_SYSTEM_TIME:
        return 6
    if function_code == FUNCTION_READ_PARAMETERS:
        return 8
    if function_code == FUNCTION_READ_CHANNELS:
        if data_type not in DATA_TYPE_SIZES:
            raise PulsarDataError(f"Unsupported channel data type: {data_type}")
        return DATA_TYPE_SIZES[data_type]
    raise PulsarProtocolError(f"Unsupported function code: 0x{function_code:02X}")


def build_request_frame(
    addr: int,
    function_code: int,
    payload: bytes,
    request_id: int,
) -> bytes:
    """Build a complete PulsarM request frame with BCD address, ID, and CRC-16."""
    if not (0 <= function_code <= 0xFF):
        raise PulsarProtocolError(f"Function code out of byte range: {function_code}")

    payload_size = len(payload)
    request_size = payload_size + SERVICE_SIZE
    if request_size > 0xFF:
        raise PulsarProtocolError(f"Request frame too long: {request_size} bytes")

    frame = bytearray(request_size)
    frame[0:ADDR_SIZE] = encode_bcd(addr, ADDR_SIZE, big_endian=True)
    frame[ADDR_SIZE] = function_code
    frame[ADDR_SIZE + FUNC_SIZE] = request_size

    payload_offset = ADDR_SIZE + FUNC_SIZE + LEN_SIZE
    frame[payload_offset : payload_offset + payload_size] = payload

    id_offset = request_size - ID_SIZE - CRC_SIZE
    frame[id_offset : id_offset + ID_SIZE] = encode_uint(
        request_id & 0xFFFF, ID_SIZE, big_endian=False
    )
    crc = calculate_crc16(frame, request_size - CRC_SIZE, 0)
    frame[request_size - CRC_SIZE : request_size] = encode_uint(
        crc, CRC_SIZE, big_endian=False
    )
    return bytes(frame)


def parse_response_frame(
    response: bytes,
    expected_payload_size: int,
    addr: int,
    request_id: int,
    *,
    expected_function: int | None = None,
) -> bytes:
    """Validate a PulsarM response frame and return its payload bytes.

    Raises:
        PulsarFrameError: Frame is too short or has mismatched length/function.
        PulsarCRCError: CRC-16 validation failed.
        PulsarAddressError: Meter address does not match expected address.
        PulsarRequestIdError: Request ID does not match expected request ID.
        PulsarDeviceError: Meter returned an error frame (function 0x00).

    """
    response_size = len(response)
    if response_size < SERVICE_SIZE:
        raise PulsarFrameError(f"Frame too short: {response_size} < {SERVICE_SIZE}")

    declared_size = response[ADDR_SIZE + FUNC_SIZE]
    if response_size != declared_size:
        raise PulsarFrameError(
            f"Frame length mismatch: received {response_size} != declared {declared_size}"
        )

    response_crc = decode_uint(response, CRC_SIZE, response_size - CRC_SIZE)
    calc_crc = calculate_crc16(response, response_size - CRC_SIZE, 0)
    if response_crc != calc_crc:
        raise PulsarCRCError(f"CRC mismatch: {response_crc:04X} != {calc_crc:04X}")

    try:
        response_addr = decode_bcd(response, ADDR_SIZE, 0, big_endian=True)
    except PulsarDataError as err:
        raise PulsarAddressError(f"Invalid BCD address in response: {err}") from err
    if response_addr != addr:
        raise PulsarAddressError(f"Address mismatch: {response_addr} != {addr}")

    response_request_id = decode_uint(
        response, ID_SIZE, response_size - ID_SIZE - CRC_SIZE
    )
    if response_request_id != (request_id & 0xFFFF):
        raise PulsarRequestIdError(
            f"Request ID mismatch: {response_request_id} != {request_id & 0xFFFF}"
        )

    response_func = response[ADDR_SIZE]
    if response_func == ERROR_RESPONSE_FUNC_CODE:
        error_code = (
            response[ADDR_SIZE + FUNC_SIZE + LEN_SIZE]
            if response_size > SERVICE_SIZE
            else 0
        )
        error_msg = ERROR_MESSAGES.get(
            error_code, f"Unknown error code: 0x{error_code:02X}"
        )
        raise PulsarDeviceError(error_code, f"Device returned error: {error_msg}")

    if expected_function is not None and response_func != expected_function:
        raise PulsarFrameError(
            f"Unexpected function code: 0x{response_func:02X} != 0x{expected_function:02X}"
        )

    expected_response_size_bytes = expected_payload_size + SERVICE_SIZE
    if response_size != expected_response_size_bytes:
        raise PulsarFrameError(
            f"Unexpected frame size: {response_size} != {expected_response_size_bytes}"
        )

    payload_start = ADDR_SIZE + FUNC_SIZE + LEN_SIZE
    payload_end = response_size - ID_SIZE - CRC_SIZE
    return response[payload_start:payload_end]


def is_unavailable_float(value: float) -> bool:
    """Return True if a floating-point value marks an unavailable reading."""
    if not math.isfinite(value):
        return True
    return abs(abs(value) - UNAVAILABLE_FLOAT_MARKER) < EPSILON


def decode_datetime(
    payload: bytes,
    *,
    tzinfo: datetime.tzinfo | None = None,
) -> datetime.datetime | None:
    """Decode a 6-byte PulsarM datetime (Y, M, D, H, M, S)."""
    if len(payload) < 6:
        raise PulsarDataError(f"Datetime payload too short: {len(payload)} < 6")
    year, month, day, hour, minute, second = struct.unpack_from("6B", payload, 0)
    try:
        return datetime.datetime(
            2000 + year,
            month,
            day,
            hour,
            minute,
            second,
            tzinfo=tzinfo,
        )
    except ValueError:
        return None


def decode_value(
    payload: bytes,
    data_type: str,
    *,
    scale_factor: float = 1.0,
    tzinfo: datetime.tzinfo | None = None,
) -> int | float | str | datetime.datetime | None:
    """Decode a PulsarM response payload according to ``data_type`` and scale it."""
    if data_type == "datetime":
        return decode_datetime(payload, tzinfo=tzinfo)

    if data_type == "string":
        return payload.decode("ascii", errors="ignore").rstrip("\x00")

    if data_type in _FLOAT_FORMATS:
        fmt, size = _FLOAT_FORMATS[data_type]
        if len(payload) < size:
            raise PulsarDataError(
                f"Payload too short for {data_type}: {len(payload)} < {size}"
            )
        float_val: float = struct.unpack_from(fmt, payload, 0)[0]
        if is_unavailable_float(float_val):
            return None
        return float_val * scale_factor if scale_factor != 1.0 else float_val

    if data_type in _INT_FORMATS:
        fmt, size = _INT_FORMATS[data_type]
        if len(payload) < size:
            raise PulsarDataError(
                f"Payload too short for {data_type}: {len(payload)} < {size}"
            )
        int_val: int = struct.unpack_from(fmt, payload, 0)[0]
        return int_val * scale_factor if scale_factor != 1.0 else int_val

    raise PulsarDataError(f"Unsupported data type: {data_type}")


def decode_modern_firmware(payload: bytes) -> tuple[str, str]:
    """Decode modern 8-byte firmware parameter (0x0002).

    Layout: ``<HHHBB`` -> ``(fw_num, hw_ver, sw_ver, revision, modification)``.
    Returns ``(sw_version_string, hw_version_string)``, e.g.
    ``("060-03.008-01.11", "3")``.
    """
    if len(payload) < 8:
        raise PulsarDataError(f"Modern firmware payload too short: {len(payload)} < 8")
    fw_num, hw_ver, sw_ver, revision, modification = struct.unpack_from(
        "<HHHBB", payload, 0
    )
    sw_str = f"{fw_num:03d}-{hw_ver:02d}.{sw_ver:03d}-{revision:02d}.{modification:02d}"
    return sw_str, str(hw_ver)


def decode_legacy_firmware(payload: bytes) -> tuple[str, str | None]:
    """Decode legacy firmware parameter (0x0005, uint16).

    Returns ``(sw_version_string, None)``.
    """
    if len(payload) < 2:
        raise PulsarDataError(f"Legacy firmware payload too short: {len(payload)} < 2")
    (fw_ver,) = struct.unpack_from("<H", payload, 0)
    return str(fw_ver), None
