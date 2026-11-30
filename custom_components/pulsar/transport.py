"""Shared async RS-485 bus transport over serialx or TCP gateway."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Mapping
from contextlib import asynccontextmanager, suppress
import logging
from typing import Any, Self

from homeassistant.const import CONF_HOST, CONF_PORT
import serialx

from .const import (
    CONF_BAUDRATE,
    CONF_CONNECTION_TYPE,
    CONF_SERIAL_PORT,
    CONNECTION_TYPE_SERIAL,
    CONNECTION_TYPE_TCP,
    DEFAULT_BAUDRATE,
    DEFAULT_INTER_COMMAND_DELAY,
    DEFAULT_TCP_PORT,
    DEFAULT_TIMEOUT,
    ERROR_RESPONSE_FUNC_CODE,
    SERVICE_SIZE,
)
from .exceptions import PulsarConnectionError

_LOGGER = logging.getLogger(__name__)


class PulsarTransport:
    """Shared async RS-485 bus transport over local/proxy serial or TCP bridge."""

    def __init__(
        self,
        *,
        connection_type: str,
        serial_port: str | None = None,
        baudrate: int = DEFAULT_BAUDRATE,
        host: str | None = None,
        port: int = DEFAULT_TCP_PORT,
        timeout: float = DEFAULT_TIMEOUT,
        inter_command_delay: float = DEFAULT_INTER_COMMAND_DELAY,
    ) -> None:
        """Initialize transport parameters without opening I/O yet."""
        self.connection_type = connection_type
        self.serial_port = serial_port
        self.baudrate = baudrate
        self.host = host
        self.port = port
        self._timeout = timeout
        self._inter_command_delay = inter_command_delay
        self._lock = asyncio.Lock()
        self._reader: asyncio.StreamReader | None = None
        self._writer: asyncio.StreamWriter | None = None

    @classmethod
    def from_config(cls, data: Mapping[str, Any]) -> Self:
        """Build a transport from a config entry's data mapping."""
        conn_type = str(data[CONF_CONNECTION_TYPE])
        if conn_type == CONNECTION_TYPE_SERIAL:
            return cls(
                connection_type=CONNECTION_TYPE_SERIAL,
                serial_port=str(data[CONF_SERIAL_PORT]),
                baudrate=int(data.get(CONF_BAUDRATE, DEFAULT_BAUDRATE)),
            )
        return cls(
            connection_type=CONNECTION_TYPE_TCP,
            host=str(data[CONF_HOST]),
            port=int(data.get(CONF_PORT, DEFAULT_TCP_PORT)),
        )

    @property
    def endpoint(self) -> str:
        """Return a human-readable connection endpoint."""
        if self.connection_type == CONNECTION_TYPE_SERIAL:
            return self.serial_port or ""
        return f"{self.host}:{self.port}"

    def _is_connected(self) -> bool:
        """Return True if the stream is open and not at EOF."""
        return (
            self._reader is not None
            and self._writer is not None
            and not self._writer.is_closing()
            and not self._reader.at_eof()
        )

    async def _async_open(self) -> None:
        """Open the serial port or TCP socket (caller must hold ``_lock``)."""
        await self._async_close_locked()

        try:
            async with asyncio.timeout(self._timeout):
                if self.connection_type == CONNECTION_TYPE_SERIAL:
                    if not self.serial_port:
                        raise PulsarConnectionError("Serial port path is not set")
                    (
                        self._reader,
                        self._writer,
                    ) = await serialx.open_serial_connection(
                        url=self.serial_port,
                        baudrate=self.baudrate,
                        byte_size=8,
                        parity=serialx.Parity.NONE,
                        stopbits=serialx.StopBits.ONE,
                    )
                    _LOGGER.debug(
                        "Opened serial port %s at %d baud",
                        self.serial_port,
                        self.baudrate,
                    )
                else:
                    if not self.host:
                        raise PulsarConnectionError("TCP gateway host is not set")
                    self._reader, self._writer = await asyncio.open_connection(
                        self.host, self.port
                    )
                    _LOGGER.debug("Connected to TCP bridge %s:%d", self.host, self.port)
        except (OSError, TimeoutError, serialx.SerialException) as err:
            await self._async_close_locked()
            raise PulsarConnectionError(
                f"Unable to connect to {self.endpoint}: {err}"
            ) from err

    async def _async_close_locked(self) -> None:
        """Close the active stream (caller must hold ``_lock``)."""
        writer = self._writer
        self._reader = None
        self._writer = None
        if writer is not None:
            writer.close()
            with suppress(OSError, serialx.SerialException):
                await writer.wait_closed()

    async def async_test_connection(self) -> None:
        """Open the transport to verify connectivity."""
        async with self._lock:
            if not self._is_connected():
                await self._async_open()

    async def async_close(self) -> None:
        """Close the underlying transport safely."""
        async with self._lock:
            await self._async_close_locked()

    @asynccontextmanager
    async def session(self) -> AsyncIterator[Self]:
        """Acquire exclusive RS-485 bus access for a multi-command session."""
        async with self._lock:
            yield self

    def _require_streams(
        self,
    ) -> tuple[asyncio.StreamReader, asyncio.StreamWriter]:
        """Return active reader/writer pair or raise PulsarConnectionError."""
        if self._reader is None or self._writer is None:
            raise PulsarConnectionError(f"Transport not connected: {self.endpoint}")
        return self._reader, self._writer

    async def _async_drain_stale_input(self) -> None:
        """Discard stale buffered bytes, reconnecting if the remote closed EOF."""
        reader, _writer = self._require_streams()

        while True:
            try:
                async with asyncio.timeout(0):
                    chunk = await reader.read(1024)
            except TimeoutError:
                return
            if not chunk:
                await self._async_open()
                return

    async def async_send(self, frame: bytes, response_size: int) -> bytes:
        """Send a request frame and read up to ``response_size`` bytes.

        Caller should hold ``session()`` for multi-command atomicity.
        """
        if not self._is_connected():
            await self._async_open()

        _LOGGER.debug(
            "TX [%s] (%d bytes): %s",
            self.endpoint,
            len(frame),
            frame.hex(" ").upper(),
        )

        try:
            await self._async_drain_stale_input()
            reader, writer = self._require_streams()

            writer.write(frame)
            await writer.drain()

            if self._inter_command_delay > 0:
                await asyncio.sleep(self._inter_command_delay)

            buf = bytearray()
            target_size = response_size
            with suppress(TimeoutError):
                async with asyncio.timeout(self._timeout):
                    while len(buf) < target_size:
                        chunk = await reader.read(target_size - len(buf))
                        if not chunk:
                            await self._async_close_locked()
                            break
                        buf.extend(chunk)
                        # Error frames (func 0x00) can be shorter than normal responses.
                        if (
                            len(buf) >= 6
                            and buf[4] == ERROR_RESPONSE_FUNC_CODE
                            and SERVICE_SIZE <= buf[5] < target_size
                        ):
                            target_size = buf[5]
        except (OSError, serialx.SerialException) as err:
            await self._async_close_locked()
            raise PulsarConnectionError(
                f"Communication error on {self.endpoint}: {err}"
            ) from err

        response = bytes(buf)
        _LOGGER.debug(
            "RX [%s] (%d bytes): %s",
            self.endpoint,
            len(response),
            response.hex(" ").upper() if response else "<empty>",
        )
        return response
