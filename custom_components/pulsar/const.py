"""Constants for the Pulsar Meters integration."""

from __future__ import annotations

from datetime import timedelta

from homeassistant.const import Platform

DOMAIN = "pulsar"
MANUFACTURER = "Pulsar"

# PulsarM protocol frame geometry
ADDR_SIZE = 4
FUNC_SIZE = 1
LEN_SIZE = 1
ID_SIZE = 2
CRC_SIZE = 2
SERVICE_SIZE = ADDR_SIZE + FUNC_SIZE + LEN_SIZE + ID_SIZE + CRC_SIZE
MAX_REQUEST_ID = 0xFFFF

# Config entry / subentry keys
CONF_CONNECTION_TYPE = "connection_type"
CONNECTION_TYPE_SERIAL = "serial"
CONNECTION_TYPE_TCP = "tcp"

CONF_SERIAL_PORT = "serial_port"
CONF_BAUDRATE = "baudrate"
CONF_SERIAL_ID = "serial_id"
CONF_MODEL = "model"

MODEL_AUTO = "auto"

SUBENTRY_TYPE_METER = "meter"

# Transport & polling defaults
DEFAULT_BAUDRATE = 9600
SUPPORTED_BAUDRATES: tuple[int, ...] = (
    1200,
    2400,
    4800,
    9600,
    19200,
    38400,
    57600,
    115200,
)
DEFAULT_TCP_PORT = 4001
DEFAULT_TIMEOUT = 3.0
DEFAULT_INTER_COMMAND_DELAY = 0.05

DEFAULT_SCAN_INTERVAL = timedelta(seconds=60)

MIN_SERIAL_ID = 1
MAX_SERIAL_ID = 99_999_999

# PulsarM protocol function codes
ERROR_RESPONSE_FUNC_CODE = 0x00
FUNCTION_READ_CHANNELS = 0x01
FUNCTION_READ_SYSTEM_TIME = 0x04
FUNCTION_READ_PARAMETERS = 0x0A

# Well-known PulsarM parameter indices
PARAM_DEVICE_ID = 0x0000
PARAM_FIRMWARE_MODERN = 0x0002
PARAM_FIRMWARE_LEGACY = 0x0005

# Special float values indicating unavailable sensor readings
EPSILON = 1e-3
UNAVAILABLE_FLOAT_MARKER = 999.0

# PulsarM protocol error codes
ERR_FUNC_NOT_SUPPORTED = 0x01
ERR_INVALID_CHANNEL_MASK = 0x02
ERR_INVALID_LENGTH = 0x03
ERR_PARAMETER_MISSING = 0x04
ERR_WRITE_LOCKED = 0x05
ERR_VALUE_OUT_OF_RANGE = 0x06
ERR_ARCHIVE_TYPE_NOT_SUPPORTED = 0x07
ERR_MAX_ARCHIVE_ENTRIES_EXCEEDED = 0x08

# Error codes indicating a channel or parameter is permanently unsupported
UNSUPPORTED_ERROR_CODES: frozenset[int] = frozenset(
    {
        ERR_FUNC_NOT_SUPPORTED,
        ERR_INVALID_CHANNEL_MASK,
        ERR_PARAMETER_MISSING,
    }
)

ERROR_MESSAGES: dict[int, str] = {
    ERR_FUNC_NOT_SUPPORTED: "Function code not supported",
    ERR_INVALID_CHANNEL_MASK: "Invalid channel mask",
    ERR_INVALID_LENGTH: "Invalid length",
    ERR_PARAMETER_MISSING: "Parameter missing",
    ERR_WRITE_LOCKED: "Write locked / Auth required",
    ERR_VALUE_OUT_OF_RANGE: "Value out of range",
    ERR_ARCHIVE_TYPE_NOT_SUPPORTED: "Archive type not supported",
    ERR_MAX_ARCHIVE_ENTRIES_EXCEEDED: "Max archive entries exceeded",
}

PLATFORMS: list[Platform] = [Platform.SENSOR]
