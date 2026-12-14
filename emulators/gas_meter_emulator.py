"""PulsarM Gas Meter Emulator (gas_meter, Device ID 435)."""

from __future__ import annotations

from datetime import datetime
import struct

from base_emulator import BaseEmulator
from config_loader import get_device_config, load_config


class GasMeterEmulator(BaseEmulator):
    """Standard Gas Meter emulator (Device ID 435, Float32 channels & params)."""

    def __init__(self, port: int | None = None, config_path: str | None = None):
        """Initialize gas meter emulator."""
        config = load_config(config_path)
        device_config = get_device_config(config, "gas_meter")

        self.device_id = device_config["device_id"]
        self.device_address = device_config["address"]
        self.port = port if port is not None else device_config["port"]

        channels = device_config["channels"]
        self.gas_volume = float(channels["gas_volume"])
        self.gas_volume_reverse = float(channels["gas_volume_reverse"])
        self.temperature = float(channels["temperature"])
        self.gas_pressure = float(channels["gas_pressure"])
        self.error_flags = int(channels.get("error_flags", 0))

        params = device_config["parameters"]
        self.gas_flow_rate = float(params["gas_flow_rate"])
        self.environment_temp = int(params["environment_temp"])
        self.battery_voltage = int(params["battery_voltage"])
        self.operating_time = int(params["operating_time"])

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
        """Return Float32/UINT32 channel data for supported gas meter channels."""
        if channel_mask == 0:
            return None

        valid_mask = 0x01 | 0x02 | 0x04 | 0x80 | 0x1000
        if channel_mask & ~valid_mask:
            return None

        data = bytearray()
        for bit, encoded in (
            (0x01, self.encode_float32(self.gas_volume)),
            (0x02, self.encode_float32(self.gas_volume_reverse)),
            (0x04, self.encode_float32(self.temperature)),
            (0x80, self.encode_uint(self.error_flags, 4)),
            (0x1000, self.encode_float32(self.gas_pressure)),
        ):
            if channel_mask & bit:
                data.extend(encoded)
        return bytes(data) if data else None

    def get_parameter(self, param_index: int) -> bytes | None:
        """Return 8-byte parameter value for gas meter."""
        result = bytearray(8)
        if param_index == 0x0000:
            result[0:2] = self.encode_uint(self.device_id, 2)
        elif param_index == 0x0002:
            result[0:2] = self.encode_uint(self.fw_number, 2)
            result[2:4] = self.encode_uint(self.hw_version, 2)
            result[4:6] = self.encode_uint(self.sw_version, 2)
            result[6] = self.revision
            result[7] = self.modification
        elif param_index == 0x000A:
            result[0:4] = self.encode_uint(self.operating_time, 4)
        elif param_index == 0x0040:
            result[0:2] = self.encode_uint(self.battery_voltage, 2)
        elif param_index == 0x0100:
            result[0:4] = self.encode_float32(self.gas_flow_rate)
        elif param_index == 0x0131:
            result[0] = struct.pack("b", self.environment_temp)[0]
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
        """Archive reading is not used in gas meter emulator tests."""
        return None
