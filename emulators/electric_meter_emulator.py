"""PulsarM Electricity Meter 1F1T Emulator (Device ID 365, int16 power & PF)."""

from __future__ import annotations

from datetime import datetime

from base_emulator import BaseEmulator
from config_loader import get_device_config, load_config


class ElectricMeter1P1TEmulator(BaseEmulator):
    """1-Phase 1-Tariff electricity meter emulator covering int16 & int32 parameters."""

    def __init__(self, port: int | None = None, config_path: str | None = None):
        """Initialize 1F1T electricity meter emulator."""
        config = load_config(config_path)
        device_config = get_device_config(config, "electric_1p1t")

        self.device_id = device_config["device_id"]
        self.device_address = device_config["address"]
        self.port = port if port is not None else device_config["port"]

        channels = device_config["channels"]
        self.energy_tariff_1 = int(channels["energy_tariff_1"])
        self.reactive_q1 = int(channels["reactive_energy_q1_tariff_1"])
        self.reactive_q4 = int(channels["reactive_energy_q4_tariff_1"])

        params = device_config["parameters"]
        self.frequency = int(params["frequency"])
        self.voltage = int(params["voltage"])
        self.current = int(params["current"])
        self.active_power = int(params["active_power"])
        self.reactive_power = int(params["reactive_power"])
        self.apparent_power = int(params["apparent_power"])
        self.power_factor = int(params["power_factor"])
        self.phase_angle = int(params["phase_angle"])
        self.current_neutral = int(params["current_neutral"])
        self.error_flags = int(params["error_flags"])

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
        """Return UINT32 energy channels (Ch 1 active, Ch 2-3 reactive)."""
        if channel_mask == 0 or (channel_mask & ~0x07):
            return None

        data = bytearray()
        if channel_mask & 0x01:
            data.extend(self.encode_uint(self.energy_tariff_1, 4))
        if channel_mask & 0x02:
            data.extend(self.encode_uint(self.reactive_q1, 4))
        if channel_mask & 0x04:
            data.extend(self.encode_uint(self.reactive_q4, 4))
        return bytes(data) if data else None

    def get_parameter(self, param_index: int) -> bytes | None:
        """Return 8-byte parameter value for 1F1T electricity meter."""
        result = bytearray(8)
        if param_index == 0x0000:
            result[0:2] = self.encode_uint(self.device_id, 2)
        elif param_index == 0x0002:
            result[0:2] = self.encode_uint(self.fw_number, 2)
            result[2:4] = self.encode_uint(self.hw_version, 2)
            result[4:6] = self.encode_uint(self.sw_version, 2)
            result[6] = self.revision
            result[7] = self.modification
        elif param_index == 0x0100:
            result[0:2] = self.encode_uint(self.frequency, 2)
        elif param_index == 0x010A:
            result[0:2] = self.encode_uint(self.voltage, 2)
        elif param_index == 0x010B:
            result[0:4] = self.encode_int32(self.current)
        elif param_index == 0x010C:
            result[0:2] = self.encode_int16(self.active_power)
        elif param_index == 0x010D:
            result[0:2] = self.encode_int16(self.reactive_power)
        elif param_index == 0x010E:
            result[0:2] = self.encode_int16(self.apparent_power)
        elif param_index == 0x010F:
            result[0:2] = self.encode_int16(self.power_factor)
        elif param_index == 0x0110:
            result[0:2] = self.encode_int16(self.phase_angle)
        elif param_index == 0x012C:
            result[0:4] = self.encode_int32(self.current_neutral)
        elif param_index == 0x016D:
            result[0:2] = self.encode_uint(self.error_flags, 2)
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
        """Archive reading is not used in electricity meter emulator tests."""
        return None
