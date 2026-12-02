"""Async PulsarM protocol device client."""

from __future__ import annotations

from collections.abc import Collection
import datetime
import logging
import math
import struct
from typing import Any

from homeassistant.util import dt as dt_util

from .const import (
    ADDR_SIZE,
    CRC_SIZE,
    EPSILON,
    ERROR_MESSAGES,
    ERROR_RESPONSE_FUNC_CODE,
    FUNC_SIZE,
    FUNCTION_READ_CHANNELS,
    ID_SIZE,
    LEN_SIZE,
    MAX_REQUEST_ID,
    SERVICE_SIZE,
    UNAVAILABLE_FLOAT_MARKER,
)
from .device_specs import DataSpec, DevicePropertySpec, DeviceTypeMetadata
from .exceptions import (
    PulsarAddressError,
    PulsarConnectionError,
    PulsarCRCError,
    PulsarDataError,
    PulsarFrameError,
    PulsarProtocolError,
    PulsarRequestIdError,
)
from .transport import PulsarTransport

_LOGGER = logging.getLogger(__name__)


class PulsarDevice:
    """Async PulsarM protocol client for a single Pulsar meter."""

    def __init__(
        self,
        transport: PulsarTransport,
        metadata: DeviceTypeMetadata,
        name: str,
        serial_number: int,
    ) -> None:
        """Initialize Pulsar device."""
        self._transport = transport
        self._metadata = metadata
        self._name = name
        self._serial_number = serial_number
        self._request_id = 0

    def calculate_crc16(self, buf: bytearray | bytes, size: int, offset: int) -> int:
        """Calculate CRC-16-ModBus checksum."""
        poly = 0xA001
        crc = 0xFFFF
        for i in range(size):
            crc ^= 0xFF & buf[i + offset]
            for _ in range(8):
                if crc & 0x0001:
                    crc = ((crc >> 1) & 0xFFFF) ^ poly
                else:
                    crc = (crc >> 1) & 0xFFFF
        return crc

    def write_bcd(
        self, val: int, buf: bytearray, size: int, offset: int, big_endian: bool
    ) -> bytearray:
        """Write integer as BCD to buffer."""
        for i in range(size):
            byte_val = int(val % 10)
            val //= 10
            byte_val |= int(val % 10) << 4
            val //= 10
            buf[size - i - 1 + offset if big_endian else i + offset] = byte_val
        return buf

    def write_hex(
        self, val: int, buf: bytearray, size: int, offset: int, big_endian: bool
    ) -> bytearray:
        """Write integer as hex bytes to buffer."""
        for i in range(size):
            buf[size - i - 1 + offset if big_endian else i + offset] = val & 0xFF
            val >>= 8
        return buf

    def read_bcd(
        self, buf: bytearray | bytes, size: int, offset: int, big_endian: bool
    ) -> int:
        """Read BCD integer from buffer."""
        res = 0
        for i in range(size):
            res *= 100
            bcd_byte = buf[i + offset if big_endian else size - i - 1 + offset]
            dec_byte = (bcd_byte & 0x0F) + 10 * ((bcd_byte >> 4) & 0x0F)
            res += dec_byte
        return res

    def read_int_from_hex(
        self, buf: bytearray | bytes, size: int, offset: int, big_endian: bool
    ) -> int:
        """Read integer from hex buffer."""
        res = 0
        for i in range(size):
            res <<= 8
            res |= buf[i + offset if big_endian else size - i - 1 + offset]
        return res

    def read_float_from_hex(
        self, buf: bytearray | bytes, size: int, offset: int, big_endian: bool
    ) -> float | None:
        """Read IEEE-754 float from buffer."""
        format_str = ">" if big_endian else "<"
        if size == 4:
            format_str += "f"
        elif size == 8:
            format_str += "d"
        elif size == 2:
            format_str += "e"
        else:
            raise PulsarDataError(f"Unsupported float size: {size}")

        val = struct.unpack(format_str, buf[offset : size + offset])
        return val[0] if val else None

    def prepare_request(
        self, payload: bytes, function: bytes, addr: int, request_id: int
    ) -> bytes:
        """Build a complete PulsarM request frame."""
        if len(function) != 1:
            raise PulsarProtocolError(
                f"Function code must be 1 byte, got {len(function)}"
            )

        payload_size = len(payload)
        request_size = payload_size + SERVICE_SIZE
        request = bytearray(request_size)

        self.write_bcd(addr, request, ADDR_SIZE, 0, True)
        request[4] = function[0]
        request[5] = request_size

        offset = ADDR_SIZE + FUNC_SIZE + LEN_SIZE
        request[offset : offset + payload_size] = payload

        self.write_hex(request_id, request, ID_SIZE, request_size - 4, False)
        crc = self.calculate_crc16(request, request_size - CRC_SIZE, 0)
        self.write_hex(crc, request, CRC_SIZE, request_size - CRC_SIZE, False)

        return bytes(request)

    def check_response(
        self, response: bytes, expected_response_size: int, addr: int, request_id: int
    ) -> bool:
        """Validate response frame geometry, CRC, address, and request ID."""
        response_size = len(response)

        if response_size < SERVICE_SIZE:
            raise PulsarFrameError(f"Frame too short: {response_size} < {SERVICE_SIZE}")

        if response_size != expected_response_size:
            raise PulsarFrameError(
                f"Unexpected frame size: {response_size} != {expected_response_size}"
            )

        if expected_response_size != response[5]:
            raise PulsarFrameError(
                f"Frame length mismatch: {expected_response_size} != {response[5]}"
            )

        response_crc = self.read_int_from_hex(
            response, CRC_SIZE, response_size - CRC_SIZE, False
        )
        calc_response_crc = self.calculate_crc16(response, response_size - CRC_SIZE, 0)
        if response_crc != calc_response_crc:
            raise PulsarCRCError(
                f"CRC mismatch: {response_crc:04X} != {calc_response_crc:04X}"
            )

        response_addr = self.read_bcd(response, ADDR_SIZE, 0, True)
        if response_addr != addr:
            raise PulsarAddressError(f"Address mismatch: {response_addr} != {addr}")

        response_request_id = self.read_int_from_hex(
            response, ID_SIZE, response_size - ID_SIZE - CRC_SIZE, False
        )
        if response_request_id != request_id:
            raise PulsarRequestIdError(
                f"Request ID mismatch: {response_request_id} != {request_id}"
            )

        return True

    async def async_send_request(self, message: bytes, response_size: int) -> bytes:
        """Send request over transport and validate response frame."""
        addr = self.read_bcd(message, ADDR_SIZE, 0, True)
        request_id = self.read_int_from_hex(
            message, ID_SIZE, len(message) - ID_SIZE - CRC_SIZE, False
        )

        response = await self._transport.async_send(message, response_size)

        if len(response) >= 5 and response[4] == ERROR_RESPONSE_FUNC_CODE:
            return response

        self.check_response(response, response_size, addr, request_id)
        return response

    async def async_send_payload(
        self,
        payload: bytes,
        function: bytes,
        addr: int,
        request_id: int,
        expected_payload_size: int,
    ) -> bytes:
        """Send payload and return validated response payload bytes."""
        request = self.prepare_request(payload, function, addr, request_id)
        response = await self.async_send_request(
            request, expected_payload_size + SERVICE_SIZE
        )

        if len(response) >= 5 and response[4] == ERROR_RESPONSE_FUNC_CODE:
            error_code = response[6] if len(response) > 6 else 0
            error_msg = ERROR_MESSAGES.get(
                error_code, f"Unknown error code: 0x{error_code:02X}"
            )
            raise PulsarProtocolError(f"Device returned error: {error_msg}")

        start_ind = ADDR_SIZE + FUNC_SIZE + LEN_SIZE
        end_ind = -ID_SIZE - CRC_SIZE
        return response[start_ind:end_ind]

    @property
    def name(self) -> str:
        """Return configured meter name."""
        return self._name

    @property
    def metadata(self) -> DeviceTypeMetadata:
        """Return device type metadata."""
        return self._metadata

    @property
    def serial_number(self) -> int:
        """Return device serial number (RS-485 address)."""
        return self._serial_number

    def next_request_id(self) -> int:
        """Return next request ID with 16-bit wraparound."""
        self._request_id += 1
        if self._request_id > MAX_REQUEST_ID:
            self._request_id = 0
        return self._request_id

    async def _async_read_spec(
        self, spec: DataSpec | DevicePropertySpec
    ) -> int | float | str | datetime.datetime | None:
        """Read a single data or property spec (caller must hold transport session)."""
        if spec.payload_size == 0:
            payload = b""
        else:
            buf = bytearray(spec.payload_size)
            self.write_hex(spec.address, buf, spec.payload_size, 0, False)
            payload = bytes(buf)

        function = bytes([spec.function_code])
        response_payload = await self.async_send_payload(
            payload,
            function,
            self._serial_number,
            self.next_request_id(),
            spec.response_size,
        )
        value = self._parse_response(response_payload, spec.data_type, spec)
        if spec.data_type == "datetime":
            return value

        scale_factor = getattr(spec, "scale_factor", 1.0)
        return self._apply_scale_factor(value, scale_factor)

    async def async_read_data(
        self, spec: DataSpec | DevicePropertySpec
    ) -> int | float | str | datetime.datetime | None:
        """Read a single channel/parameter spec, logging non-fatal protocol errors."""
        data_type_label = (
            "channel" if spec.function_code == FUNCTION_READ_CHANNELS else "parameter"
        )
        try:
            return await self._async_read_spec(spec)
        except PulsarFrameError as err:
            _LOGGER.warning(
                "Device %s (%s) failed to read %s %s (addr: 0x%04X, func: 0x%02X): %s",
                self._name,
                self._metadata.model_name,
                data_type_label,
                spec.key,
                spec.address,
                spec.function_code,
                err,
            )
            return None
        except PulsarProtocolError as err:
            _LOGGER.warning(
                "Device %s (%s) returned error for %s %s (0x%04X): %s",
                self._name,
                self._metadata.model_name,
                data_type_label,
                spec.key,
                spec.address,
                err,
            )
            return None

    async def async_read_properties(self) -> dict[str, Any]:
        """Read static device properties (firmware/hardware versions) once."""
        properties: dict[str, Any] = {}
        async with self._transport.session():
            for property_spec in self._metadata.property_specs:
                value = await self.async_read_data(property_spec)
                if value is not None:
                    properties[property_spec.key] = value

        if self._metadata.property_parser:
            properties.update(self._metadata.property_parser(properties))
        return properties

    def _specs_for_keys(self, keys: Collection[str] | None) -> tuple[DataSpec, ...]:
        """Return data specs matching ``keys``, or all specs if ``keys`` is None."""
        if keys is None:
            return self._metadata.data_specs
        key_set = set(keys)
        return tuple(spec for spec in self._metadata.data_specs if spec.key in key_set)

    async def async_poll(self, keys: Collection[str] | None = None) -> dict[str, Any]:
        """Poll configured sensor specs for this meter atomically on the bus.

        When ``keys`` is provided, only specs whose key is in ``keys`` are polled.
        """
        results: dict[str, Any] = {}
        specs_to_poll = self._specs_for_keys(keys)
        if not specs_to_poll:
            return results

        frame_errors = 0
        responded = False

        async with self._transport.session():
            for data_spec in specs_to_poll:
                data_type_label = (
                    "channel"
                    if data_spec.function_code == FUNCTION_READ_CHANNELS
                    else "parameter"
                )
                try:
                    value = await self._async_read_spec(data_spec)
                except PulsarFrameError as err:
                    frame_errors += 1
                    _LOGGER.warning(
                        "Device %s (%s) failed to read %s %s (addr: 0x%04X, func: 0x%02X): %s",
                        self._name,
                        self._metadata.model_name,
                        data_type_label,
                        data_spec.key,
                        data_spec.address,
                        data_spec.function_code,
                        err,
                    )
                except PulsarProtocolError as err:
                    # A valid error frame proves the meter is reachable on the bus.
                    responded = True
                    _LOGGER.warning(
                        "Device %s (%s) returned error for %s %s (0x%04X): %s",
                        self._name,
                        self._metadata.model_name,
                        data_type_label,
                        data_spec.key,
                        data_spec.address,
                        err,
                    )
                else:
                    responded = True
                    if value is not None:
                        results[data_spec.key] = value

        if not responded and frame_errors > 0:
            raise PulsarConnectionError(
                f"No valid response from meter {self._name} "
                f"(address {self._serial_number})"
            )

        return results

    async def async_probe(self) -> dict[str, Any]:
        """Verify that this meter responds on the bus and return properties if available."""
        async with self._transport.session():
            # Try first data spec or property spec to confirm meter is reachable.
            probe_specs: list[DataSpec | DevicePropertySpec] = [
                *self._metadata.property_specs,
                *self._metadata.data_specs[:1],
            ]
            last_err: Exception | None = None
            properties: dict[str, Any] = {}
            responded = False
            for spec in probe_specs:
                try:
                    value = await self._async_read_spec(spec)
                except PulsarFrameError as err:
                    last_err = err
                    continue
                except PulsarProtocolError:
                    responded = True
                    continue
                else:
                    responded = True
                    if isinstance(spec, DevicePropertySpec) and value is not None:
                        properties[spec.key] = value
                    break

            if not responded:
                raise PulsarConnectionError(
                    f"Meter {self._name} (address {self._serial_number}) did not respond"
                    + (f": {last_err}" if last_err else "")
                )

        if self._metadata.property_parser and properties:
            properties.update(self._metadata.property_parser(properties))
        return properties

    def _is_unavailable_float(
        self, value: float, spec: DataSpec | DevicePropertySpec
    ) -> bool:
        """Check if a float value indicates unavailable sensor data."""
        if not math.isfinite(value):
            _LOGGER.warning(
                "Device %s (%s) sensor %s returned non-finite value (NaN/Inf), treating as unavailable",
                self._name,
                self._metadata.model_name,
                spec.key,
            )
            return True

        if abs(abs(value) - UNAVAILABLE_FLOAT_MARKER) < EPSILON:
            _LOGGER.warning(
                "Device %s (%s) sensor %s returned special float value %f indicating unavailable data",
                self._name,
                self._metadata.model_name,
                spec.key,
                value,
            )
            return True
        return False

    def _parse_int_response(self, payload: bytes, data_type: str) -> int | None:
        """Parse integer data types from response payload."""
        if data_type == "int32":
            return self._convert_to_signed(
                self.read_int_from_hex(payload, 4, 0, False), 32
            )
        if data_type == "uint32":
            return self.read_int_from_hex(payload, 4, 0, False)
        if data_type == "uint64":
            return self.read_int_from_hex(payload, 8, 0, False)
        if data_type == "uint16":
            return self.read_int_from_hex(payload, 2, 0, False)
        if data_type == "uint8":
            return payload[0]
        if data_type == "int8":
            return self._convert_to_signed(payload[0], 8)
        return None

    def _parse_response(
        self,
        response_payload: bytes,
        data_type: str,
        spec: DataSpec | DevicePropertySpec,
    ) -> int | float | str | datetime.datetime | None:
        """Parse response payload based on data type."""
        if data_type == "float32":
            value = self.read_float_from_hex(response_payload, 4, 0, False)
            if value is None or self._is_unavailable_float(value, spec):
                return None
            return value
        if data_type == "string":
            return response_payload.decode("ascii", errors="ignore").rstrip("\x00")
        if data_type == "datetime":
            return self._parse_datetime(response_payload)
        return self._parse_int_response(response_payload, data_type)

    def _parse_datetime(self, response_payload: bytes) -> datetime.datetime | None:
        """Parse 6-byte device datetime (Y, M, D, H, M, S) in HA's local timezone."""
        year, month, day, hour, minute, seconds = struct.unpack("6B", response_payload)
        try:
            return datetime.datetime(
                2000 + year,
                month,
                day,
                hour,
                minute,
                seconds,
                tzinfo=dt_util.get_default_time_zone(),
            )
        except ValueError:
            _LOGGER.warning(
                "Device %s (%s) returned invalid datetime bytes: %s",
                self._name,
                self._metadata.model_name,
                response_payload.hex(" "),
            )
            return None

    def _convert_to_signed(self, value: int, bit_width: int) -> int:
        """Convert unsigned integer to signed two's complement."""
        sign_bit = 1 << (bit_width - 1)
        if value & sign_bit:
            return value - (1 << bit_width)
        return value

    def _apply_scale_factor(
        self,
        value: int | float | str | datetime.datetime | None,
        scale_factor: float,
    ) -> int | float | str | datetime.datetime | None:
        """Apply scale factor to numeric value."""
        if (
            value is not None
            and scale_factor != 1.0
            and isinstance(value, (int, float))
        ):
            return value * scale_factor
        return value
