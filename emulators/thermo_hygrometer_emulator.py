"""PulsarM Thermo-Hygrometer V1 Emulator (Device ID 387, 2-byte uint16 channels)."""

from __future__ import annotations

from datetime import datetime

from base_emulator import BaseEmulator
from config_loader import get_device_config, load_config


class ThermoHygrometerEmulator(BaseEmulator):
    """Thermo-Hygrometer V1 emulator returning 2-byte UINT16 channel responses."""

    def __init__(self, port: int | None = None, config_path: str | None = None):
        """Initialize thermo-hygrometer emulator."""
        config = load_config(config_path)
        device_config = get_device_config(config, "thermo_hygrometer")

        self.device_id = device_config["device_id"]
        self.device_address = device_config["address"]
        self.port = port if port is not None else device_config["port"]

        channels = device_config["channels"]
        self.temperature_raw = int(channels["temperature"])
        self.humidity_raw = int(channels["humidity"])

        params = device_config["parameters"]
        self.error_flags = int(params["error_flags"])
        self.battery_voltage = int(params["battery_voltage"])

        fw = device_config["firmware"]
        self.fw_number = fw["fw_number"]
        self.hw_version = fw["hw_version"]
        self.sw_version = fw["sw_version"]
        self.revision = fw["revision"]
        self.modification = fw["modification"]

        super().__init__(
            device_address=self.device_address,
            device_id=self.device_id,
            port=self.port,
        )

    def get_channel_data(self, channel_mask: int) -> bytes | None:
        """Return 2-byte UINT16 temperature (Ch 1) and humidity (Ch 2) payloads."""
        if channel_mask == 0 or (channel_mask & ~0x03):
            return None

        data = bytearray()
        if channel_mask & 0x01:
            data.extend(self.encode_uint(self.temperature_raw, 2))
        if channel_mask & 0x02:
            data.extend(self.encode_uint(self.humidity_raw, 2))
        return bytes(data) if data else None

    def get_parameter(self, param_index: int) -> bytes | None:
        """Return 8-byte parameter value for thermo-hygrometer."""
        result = bytearray(8)
        if param_index == 0x0000:
            result[0:2] = self.encode_uint(self.device_id, 2)
        elif param_index == 0x0002:
            result[0:2] = self.encode_uint(self.fw_number, 2)
            result[2:4] = self.encode_uint(self.hw_version, 2)
            result[4:6] = self.encode_uint(self.sw_version, 2)
            result[6] = self.revision
            result[7] = self.modification
        elif param_index == 0x0010:
            result[0:2] = self.encode_uint(self.error_flags, 2)
        elif param_index == 0x0040:
            result[0:2] = self.encode_uint(self.battery_voltage, 2)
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
        """Archive reading is not used in thermo-hygrometer emulator tests."""
        return None
