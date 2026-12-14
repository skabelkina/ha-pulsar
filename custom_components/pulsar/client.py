"""Async PulsarM protocol client with device detection and unsupported-key caching."""

from __future__ import annotations

from collections.abc import Collection
from dataclasses import dataclass
import datetime
import logging
from typing import Any

from homeassistant.util import dt as dt_util

from .const import (
    FUNCTION_READ_CHANNELS,
    FUNCTION_READ_PARAMETERS,
    FUNCTION_READ_SYSTEM_TIME,
    MAX_REQUEST_ID,
    PARAM_DEVICE_ID,
    PARAM_FIRMWARE_LEGACY,
    PARAM_FIRMWARE_MODERN,
    SERVICE_SIZE,
    UNSUPPORTED_ERROR_CODES,
)
from .device_specs import (
    UNSUPPORTED_DEVICE_IDS,
    FirmwareFormat,
    MeterModel,
    MeterSpec,
    PulsarSensorEntityDescription,
    resolve_device_id,
)
from .exceptions import (
    PulsarConnectionError,
    PulsarDataError,
    PulsarDeviceError,
    PulsarFrameError,
    PulsarProtocolError,
)
from .protocol import (
    build_read_channels_payload,
    build_read_parameter_payload,
    build_request_frame,
    decode_legacy_firmware,
    decode_modern_firmware,
    decode_value,
    parse_response_frame,
)
from .transport import PulsarTransport

_LOGGER = logging.getLogger(__name__)


@dataclass(frozen=True)
class DeviceInfoData:
    """Static identification and firmware metadata read from a Pulsar meter."""

    device_id: int | None = None
    sw_version: str | None = None
    hw_version: str | None = None


@dataclass(frozen=True)
class DetectionResult:
    """Result of auto-detecting a Pulsar meter via parameter 0x0000."""

    device_id: int | None = None
    model: MeterModel | None = None
    unsupported_reason: str | None = None


class PulsarClient:
    """Async PulsarM protocol client for a single RS-485 meter."""

    def __init__(
        self,
        transport: PulsarTransport,
        serial_number: int,
        spec: MeterSpec | None = None,
        name: str | None = None,
    ) -> None:
        """Initialize client bound to a shared transport and meter address."""
        self._transport = transport
        self._serial_number = serial_number
        self._spec = spec
        self._name = name or str(serial_number)
        self._request_id = 0
        self._unsupported: set[str] = set()

    @property
    def name(self) -> str:
        """Return configured meter display name."""
        return self._name

    @property
    def serial_number(self) -> int:
        """Return meter serial number (RS-485 BCD address)."""
        return self._serial_number

    @property
    def spec(self) -> MeterSpec | None:
        """Return configured meter specification, if bound."""
        return self._spec

    @property
    def unsupported_keys(self) -> frozenset[str]:
        """Return sensor keys cached as permanently unsupported by this meter."""
        return frozenset(self._unsupported)

    def clear_unsupported_cache(self) -> None:
        """Clear cached unsupported channel/parameter keys."""
        self._unsupported.clear()

    def next_request_id(self) -> int:
        """Return next 16-bit request ID with wraparound."""
        self._request_id = (self._request_id + 1) & MAX_REQUEST_ID
        return self._request_id

    async def _async_exchange(
        self,
        function_code: int,
        payload: bytes,
        expected_payload_size: int,
    ) -> bytes:
        """Send one request frame and return validated response payload bytes.

        Caller must hold ``self._transport.session()``.
        """
        request_id = self.next_request_id()
        request = build_request_frame(
            self._serial_number, function_code, payload, request_id
        )
        response = await self._transport.async_send(
            request, expected_payload_size + SERVICE_SIZE
        )
        return parse_response_frame(
            response,
            expected_payload_size,
            self._serial_number,
            request_id,
            expected_function=function_code,
        )

    async def _async_read_parameter(self, param_index: int) -> bytes:
        """Read an 8-byte parameter via function 0x0A (caller holds session)."""
        return await self._async_exchange(
            FUNCTION_READ_PARAMETERS,
            build_read_parameter_payload(param_index),
            8,
        )

    async def _async_read_sensor(
        self, desc: PulsarSensorEntityDescription
    ) -> int | float | str | datetime.datetime | None:
        """Read and decode a single sensor description (caller holds session)."""
        if desc.function_code == FUNCTION_READ_CHANNELS:
            payload = build_read_channels_payload(desc.address)
        elif desc.function_code == FUNCTION_READ_SYSTEM_TIME:
            payload = b""
        else:
            payload = build_read_parameter_payload(desc.address)

        response_payload = await self._async_exchange(
            desc.function_code, payload, desc.response_size
        )
        return decode_value(
            response_payload,
            desc.data_type,
            scale_factor=desc.scale_factor,
            tzinfo=dt_util.get_default_time_zone(),
        )

    async def async_detect_device(self) -> DetectionResult:
        """Query parameter 0x0000 to identify the meter model.

        If parameter 0x0000 times out or returns a framing error, falls back to
        function 0x04 (system clock) to verify meter liveness before returning
        an unresolved ``DetectionResult`` for manual model selection.

        Raises:
            PulsarConnectionError: Transport error or no response from meter.

        """
        async with self._transport.session():
            try:
                payload = await self._async_read_parameter(PARAM_DEVICE_ID)
            except PulsarDeviceError:
                # Meter is alive on the bus, but does not expose parameter 0x0000.
                return DetectionResult()
            except PulsarFrameError as first_err:
                # Some legacy meters ignore 0x0000; probe system clock (0x04) for liveness.
                try:
                    await self._async_exchange(FUNCTION_READ_SYSTEM_TIME, b"", 6)
                except PulsarDeviceError:
                    return DetectionResult()
                except PulsarFrameError as err:
                    raise PulsarConnectionError(
                        f"Meter {self._name} (address {self._serial_number}) "
                        f"did not respond: {first_err}"
                    ) from err
                else:
                    return DetectionResult()

        raw_id = decode_value(payload, "uint16")
        if not isinstance(raw_id, int):
            return DetectionResult()

        model = resolve_device_id(raw_id)
        if model is not None:
            return DetectionResult(device_id=raw_id, model=model)

        return DetectionResult(
            device_id=raw_id,
            model=None,
            unsupported_reason=UNSUPPORTED_DEVICE_IDS.get(raw_id),
        )

    async def _async_read_optional_parameter(
        self, param_index: int
    ) -> tuple[bytes | None, bool, Exception | None]:
        """Attempt reading a parameter, returning ``(payload, responded, frame_err)``."""
        try:
            payload = await self._async_read_parameter(param_index)
        except PulsarDeviceError:
            return None, True, None
        except PulsarFrameError as err:
            return None, False, err
        return payload, True, None

    def _decode_firmware(self, fw_payload: bytes) -> tuple[str | None, str | None]:
        """Decode modern or legacy firmware payload according to bound MeterSpec."""
        if self._spec is None:
            return None, None
        try:
            if self._spec.firmware_format is FirmwareFormat.MODERN:
                return decode_modern_firmware(fw_payload)
            return decode_legacy_firmware(fw_payload)
        except PulsarDataError as err:
            _LOGGER.debug(
                "Failed to decode firmware for %s (%s): %s",
                self._name,
                self._spec.model.value,
                err,
            )
            return None, None

    async def async_read_device_info(self) -> DeviceInfoData:
        """Read static identification and firmware metadata from the meter.

        Raises:
            PulsarProtocolError: Client has no bound MeterSpec.
            PulsarConnectionError: Meter did not respond to any metadata query.

        """
        if self._spec is None:
            raise PulsarProtocolError("MeterSpec is required to read device info")

        fw_param = (
            PARAM_FIRMWARE_MODERN
            if self._spec.firmware_format is FirmwareFormat.MODERN
            else PARAM_FIRMWARE_LEGACY
        )

        async with self._transport.session():
            id_payload, id_ok, id_err = await self._async_read_optional_parameter(
                PARAM_DEVICE_ID
            )
            fw_payload, fw_ok, fw_err = await self._async_read_optional_parameter(
                fw_param
            )

        if not id_ok and not fw_ok:
            last_err = fw_err or id_err
            raise PulsarConnectionError(
                f"Meter {self._name} (address {self._serial_number}) did not respond: "
                f"{last_err}"
            ) from last_err

        raw_id = decode_value(id_payload, "uint16") if id_payload is not None else None
        device_id = raw_id if isinstance(raw_id, int) else None
        sw_version, hw_version = (
            self._decode_firmware(fw_payload)
            if fw_payload is not None
            else (None, None)
        )

        return DeviceInfoData(
            device_id=device_id,
            sw_version=sw_version,
            hw_version=hw_version,
        )

    async def async_probe(self) -> DeviceInfoData:
        """Verify meter reachability on the bus and return device info if available."""
        if self._spec is None:
            result = await self.async_detect_device()
            return DeviceInfoData(device_id=result.device_id)

        try:
            return await self.async_read_device_info()
        except PulsarConnectionError:
            # Fallback: try reading the first defined sensor or system clock.
            async with self._transport.session():
                if self._spec.sensors:
                    try:
                        await self._async_read_sensor(self._spec.sensors[0])
                    except PulsarDeviceError:
                        return DeviceInfoData()
                    except PulsarFrameError:
                        pass
                    else:
                        return DeviceInfoData()
                try:
                    await self._async_exchange(FUNCTION_READ_SYSTEM_TIME, b"", 6)
                except PulsarDeviceError:
                    return DeviceInfoData()
                except PulsarFrameError as err:
                    raise PulsarConnectionError(
                        f"Meter {self._name} (address {self._serial_number}) "
                        f"did not respond: {err}"
                    ) from err
                else:
                    return DeviceInfoData()

    def _sensors_for_keys(
        self, keys: Collection[str] | None
    ) -> tuple[PulsarSensorEntityDescription, ...]:
        """Return sensor descriptions to poll, skipping cached unsupported keys."""
        if self._spec is None:
            raise PulsarProtocolError("MeterSpec is required to poll sensors")
        key_set = set(keys) if keys is not None else None
        return tuple(
            desc
            for desc in self._spec.sensors
            if desc.key not in self._unsupported
            and (key_set is None or desc.key in key_set)
        )

    async def async_poll(self, keys: Collection[str] | None = None) -> dict[str, Any]:
        """Poll requested sensor descriptions atomically over the RS-485 bus.

        Permanently unsupported optional channels/parameters (error codes 0x01,
        0x02, 0x04) are cached in ``_unsupported`` and skipped on subsequent
        polls.
        """
        sensors_to_poll = self._sensors_for_keys(keys)
        if not sensors_to_poll or self._spec is None:
            return {}

        results: dict[str, Any] = {}
        frame_errors = 0
        responded = False

        async with self._transport.session():
            for desc in sensors_to_poll:
                kind = (
                    "channel"
                    if desc.function_code == FUNCTION_READ_CHANNELS
                    else "parameter"
                )
                try:
                    value = await self._async_read_sensor(desc)
                except PulsarDeviceError as err:
                    responded = True
                    if err.error_code in UNSUPPORTED_ERROR_CODES:
                        self._unsupported.add(desc.key)
                        _LOGGER.info(
                            "Meter %s (%s) does not support %s %s "
                            "(0x%04X, error 0x%02X); skipping in future polls",
                            self._name,
                            self._spec.model.value,
                            kind,
                            desc.key,
                            desc.address,
                            err.error_code,
                        )
                    else:
                        _LOGGER.warning(
                            "Meter %s (%s) returned error for %s %s (0x%04X): %s",
                            self._name,
                            self._spec.model.value,
                            kind,
                            desc.key,
                            desc.address,
                            err,
                        )
                except PulsarFrameError as err:
                    frame_errors += 1
                    _LOGGER.warning(
                        "Meter %s (%s) failed to read %s %s (0x%04X, func 0x%02X): %s",
                        self._name,
                        self._spec.model.value,
                        kind,
                        desc.key,
                        desc.address,
                        desc.function_code,
                        err,
                    )
                except PulsarDataError as err:
                    responded = True
                    _LOGGER.warning(
                        "Meter %s (%s) failed to decode %s %s: %s",
                        self._name,
                        self._spec.model.value,
                        kind,
                        desc.key,
                        err,
                    )
                else:
                    responded = True
                    if value is not None:
                        results[desc.key] = value
                    else:
                        _LOGGER.debug(
                            "Meter %s (%s) sensor %s returned unavailable marker",
                            self._name,
                            self._spec.model.value,
                            desc.key,
                        )

        if not responded and frame_errors > 0:
            raise PulsarConnectionError(
                f"No valid response from meter {self._name} "
                f"(address {self._serial_number})"
            )

        return results
