"""PulsarM Legacy Pulse Counter Emulator (Device ID 172, 8-byte float64 channels)."""

from __future__ import annotations

from datetime import datetime

from base_emulator import BaseEmulator
from config_loader import get_device_config, load_config


class PulseCounterLegacyEmulator(BaseEmulator):
    """Legacy Pulsar 2M–16M emulator returning 8-byte Float64 channels & 0x0005 FW."""

    def __init__(self, port: int | None = None, config_path: str | None = None):
        """Initialize legacy pulse counter emulator (2 active channels)."""
        config = load_config(config_path)
        device_config = get_device_config(config, "pulse_counter_legacy")

        self.device_id = device_config["device_id"]
        self.device_address = device_config["address"]
        self.port = port if port is not None else device_config["port"]

        channels = device_config["channels"]
        self.channel_1 = float(channels["channel_1"])
        self.channel_2 = float(channels["channel_2"])

        params = device_config["parameters"]
        self.error_flags = int(params["error_flags"])
        self.legacy_firmware = int(params["legacy_firmware"])

        super().__init__(
            device_address=self.device_address,
            device_id=self.device_id,
            port=self.port,
        )

    def get_channel_data(self, channel_mask: int) -> bytes | None:
        """Return 8-byte Float64 values for Ch 1–2; reject Ch 3–16 (simulating 2M unit)."""
        if channel_mask == 0 or (channel_mask & ~0x03):
            return None

        data = bytearray()
        if channel_mask & 0x01:
            data.extend(self.encode_float64(self.channel_1))
        if channel_mask & 0x02:
            data.extend(self.encode_float64(self.channel_2))
        return bytes(data) if data else None

    def get_parameter(self, param_index: int) -> bytes | None:
        """Return 8-byte parameter value (device ID, legacy 0x0005 FW, 0x0006 errors)."""
        result = bytearray(8)
        if param_index == 0x0000:
            result[0:2] = self.encode_uint(self.device_id, 2)
        elif param_index == 0x0005:
            result[0:2] = self.encode_uint(self.legacy_firmware, 2)
        elif param_index == 0x0006:
            result[0] = self.error_flags & 0xFF
        else:
            return None
        return bytes(result)

    def get_archive_data(
        self,
        channel_mask: int,
        archive_type: int,
        date_start: datetime,
        date_end: datetime,
    ) -> bytes | None:
        """Archive reading is not used in legacy pulse counter emulator tests."""
        return None
