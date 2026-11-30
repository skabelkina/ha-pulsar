"""Custom exceptions for the Pulsar Meters integration."""

from __future__ import annotations


class PulsarError(Exception):
    """Base exception for Pulsar integration."""


class PulsarConnectionError(PulsarError):
    """Exception raised when connection to the transport or meter fails."""


class PulsarProtocolError(PulsarError):
    """Exception raised when protocol errors occur."""


class PulsarFrameError(PulsarProtocolError):
    """Exception raised when frame validation fails."""


class PulsarCRCError(PulsarFrameError):
    """Exception raised when CRC check fails."""


class PulsarAddressError(PulsarFrameError):
    """Exception raised when address mismatch occurs."""


class PulsarRequestIdError(PulsarFrameError):
    """Exception raised when request ID mismatch occurs."""


class PulsarDataError(PulsarError):
    """Exception raised when data parsing fails."""
