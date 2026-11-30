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
CONF_SCAN_INTERVAL = "scan_interval"
CONF_SERIAL_ID = "serial_id"
CONF_TYPE = "type"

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

DEFAULT_SCAN_INTERVAL_SECONDS = 60
DEFAULT_SCAN_INTERVAL = timedelta(seconds=DEFAULT_SCAN_INTERVAL_SECONDS)
MIN_SCAN_INTERVAL_SECONDS = 5
MAX_SCAN_INTERVAL_SECONDS = 3600

MIN_SERIAL_ID = 1
MAX_SERIAL_ID = 99_999_999

# PulsarM protocol function codes
ERROR_RESPONSE_FUNC_CODE = 0x00
FUNCTION_READ_CHANNELS = 0x01
FUNCTION_READ_SYSTEM_TIME = 0x04
FUNCTION_READ_PARAMETERS = 0x0A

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
