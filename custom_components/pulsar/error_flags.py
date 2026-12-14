"""Declarative PulsarM error-flag bitmask profiles and decoders."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType
from typing import Any


@dataclass(frozen=True)
class ErrorFlagProfile:
    """Bitmask layout for a PulsarM meter model's ``error_flags`` register."""

    bits: Mapping[int, str]
    hex_width: int = 8


def _profile(bits: dict[int, str], *, hex_width: int) -> ErrorFlagProfile:
    """Build an immutable ``ErrorFlagProfile``."""
    return ErrorFlagProfile(bits=MappingProxyType(bits), hex_width=hex_width)


def _pulse_filter_bits(channel_count: int) -> dict[int, str]:
    """Build channel 1..N pulse filter noise bits starting at bit 8."""
    return {8 + i: f"channel_{i + 1}_filter_error" for i in range(channel_count)}


# ---------------------------------------------------------------------------
# 1. Generalized Water / Heat / Gas family (Channel 8, uint32)
# ---------------------------------------------------------------------------
_GENERALIZED_SYSTEM_BITS: dict[int, str] = {
    0: "ram_reset",
    1: "flash_error",
    2: "eeprom_error",
    3: "battery_low",
    4: "rtc_crystal_error",
    5: "rf_transceiver_error",
    6: "magnetic_tamper",
}

_WATER_STANDARD_BITS: dict[int, str] = {
    **_GENERALIZED_SYSTEM_BITS,
    7: "reverse_flow",
    8: "no_water",
    9: "low_flow",
    10: "high_flow",
    11: "measurement_frontend_error",
    12: "measurement_controller_error",
    13: "flowmeter_error_1",
    14: "flowmeter_error_2",
    15: "flowmeter_error_3",
}

PROFILE_WATER_STANDARD = _profile(_WATER_STANDARD_BITS, hex_width=8)

PROFILE_HEAT_STANDARD = _profile(
    {
        **_WATER_STANDARD_BITS,
        16: "supply_thermometer_error",
        17: "return_thermometer_error",
        18: "temp_diff_direction_error",
        19: "temp_diff_low",
        20: "pressure_sensor_1_error",
        21: "pressure_sensor_2_error",
    },
    hex_width=8,
)

PROFILE_GAS_STANDARD = _profile(
    {
        **_GENERALIZED_SYSTEM_BITS,
        7: "reverse_flow",
        8: "invalid_medium",
        9: "low_flow",
        10: "high_flow",
        11: "low_pressure",
        12: "high_pressure",
        13: "high_acoustic_noise",
        14: "low_ultrasound_signal",
        16: "thermometer_error",
        17: "thermometer_2_error",
        18: "low_temperature",
        19: "high_temperature",
        20: "pressure_sensor_1_error",
        21: "pressure_sensor_2_error",
        22: "substitute_pressure",
        23: "substitute_temperature",
    },
    hex_width=8,
)

# ---------------------------------------------------------------------------
# 2. Compact / Building Heat Meters & Two-Tariff Water Meter (Ch 29 / 0x0006)
# ---------------------------------------------------------------------------
_LEGACY_COMPACT_SYSTEM_BITS: dict[int, str] = {
    0: "battery_low",
    1: "eeprom_error",
    2: "ram_reset",
    3: "rtc_crystal_error",
    4: "rf_transceiver_error",
}

PROFILE_HEAT_COMPACT = _profile(
    {
        **_LEGACY_COMPACT_SYSTEM_BITS,
        5: "supply_thermometer_error",
        6: "return_thermometer_error",
        7: "temp_diff_direction_error",
        8: "reverse_flow",
        9: "high_acoustic_noise",
        10: "low_ultrasound_signal",
        16: "low_flow",
        17: "high_flow",
        18: "temp_diff_low",
        19: "pressure_sensor_error",
        20: "mass_balance_error",
        21: "energy_balance_error",
        22: "flowmeter_2_low_flow",
        23: "flowmeter_2_high_flow",
        24: "no_water",
        25: "ultrasonic_ic_error",
        26: "flowmeter_3_low_flow",
        27: "flowmeter_3_high_flow",
    },
    hex_width=8,
)

PROFILE_WATER_TWO_TARIFF = _profile(
    {
        **_LEGACY_COMPACT_SYSTEM_BITS,
        5: "thermometer_error",
        8: "metal_detector_no_data",
        9: "metal_detector_crc_error",
        10: "metal_detector_write_error",
        11: "magnetic_tamper",
        12: "low_contrast",
        13: "low_q_factor",
        14: "high_q_factor",
        15: "metal_detector_wire_break",
        16: "low_flow",
        17: "high_flow",
    },
    hex_width=8,
)

# ---------------------------------------------------------------------------
# 3. Water Modules, Electronic Water Meter, Pulsar-M & Climate
# ---------------------------------------------------------------------------
PROFILE_WATER_MODULE = _profile(
    {
        0: "ram_reset",
        1: "battery_low",
        2: "eeprom_error",
        3: "reverse_flow",
        4: "magnetic_tamper",
        5: "rf_transceiver_error",
        6: "rtc_crystal_error",
    },
    hex_width=4,
)

# Note: Vendor PDFs for Electronic Water Meter V2/V24 (ID 371) and
# Thermo-Hygrometer V1 (ID 387) contain a typo listing both FLASH and EEPROM
# as "Bit 2" while omitting Bit 3. Following FW 014-022 conventions, Bit 1 is
# battery_low, Bit 2 is eeprom_error, and Bit 3 is flash_error.
PROFILE_WATER_ELECTRONIC = _profile(
    {
        0: "ram_reset",
        1: "battery_low",
        2: "eeprom_error",
        3: "flash_error",
        4: "magnetic_tamper",
        5: "rf_transceiver_error",
        6: "rtc_crystal_error",
        7: "choke_1_error",
        8: "choke_2_error",
        9: "reverse_flow",
        10: "low_flow",
        11: "high_flow",
    },
    hex_width=4,
)

PROFILE_WATER_M = _profile(
    {
        0: "battery_low",
        1: "eeprom_error",
        2: "ram_reset",
        3: "rtc_crystal_error",
        6: "reverse_flow",
        7: "magnetic_tamper",
    },
    hex_width=2,
)

PROFILE_THERMO_HYGROMETER = _profile(
    {
        0: "ram_reset",
        1: "battery_low",
        2: "eeprom_error",
        3: "flash_error",
        4: "clock_error",
        5: "interface_error",
        6: "hardware_error",
        7: "software_error",
        8: "measurement_error",
    },
    hex_width=4,
)

# ---------------------------------------------------------------------------
# 4. Pulse Counters & Radio Receivers
# ---------------------------------------------------------------------------
PROFILE_PULSE_2CH = _profile(
    {
        0: "ram_reset",
        1: "battery_low",
        2: "eeprom_error",
        5: "rf_transceiver_error",
        6: "rtc_crystal_error",
    },
    hex_width=4,
)

PROFILE_PULSE_3CH = _profile(
    {
        0: "ram_reset",
        1: "battery_low",
        2: "eeprom_error",
        3: "rf_transceiver_error",
        4: "rtc_crystal_error",
        **_pulse_filter_bits(3),
    },
    hex_width=4,
)

PROFILE_PULSE_6CH = _profile(
    {
        0: "ram_reset",
        1: "battery_low",
        2: "eeprom_error",
        3: "rtc_crystal_error",
        4: "flash_error",
        **_pulse_filter_bits(6),
    },
    hex_width=8,
)

PROFILE_PULSE_16CH = _profile(
    {
        0: "ram_reset",
        1: "battery_low",
        2: "eeprom_error",
        3: "rtc_crystal_error",
        **_pulse_filter_bits(16),
    },
    hex_width=8,
)

PROFILE_PULSE_LEGACY = _profile(
    {
        2: "eeprom_error",
        3: "negative_channel_value",
    },
    hex_width=2,
)

# ---------------------------------------------------------------------------
# 5. Electricity Meters (Parameter 0x016D)
# ---------------------------------------------------------------------------
_ELECTRIC_1P1T_BITS: dict[int, str] = {
    0: "ram_reset",
    1: "battery_low",
    2: "eeprom_error",
    3: "flash_error",
    4: "magnetic_tamper",
    5: "rtc_crystal_error",
    6: "hf_crystal_error",
    7: "afe_error",
    10: "tariff_block_error",
    11: "tariff_fatal_error",
    13: "energy_direction_error",
}

_ELECTRIC_1P4T_BITS: dict[int, str] = {
    **_ELECTRIC_1P1T_BITS,
    8: "invalid_time",
    9: "next_tariff_schedule_error",
    12: "case_open",
    14: "relay_error",
}

PROFILE_ELECTRIC_1P1T = _profile(_ELECTRIC_1P1T_BITS, hex_width=4)

PROFILE_ELECTRIC_1P4T = _profile(_ELECTRIC_1P4T_BITS, hex_width=4)

PROFILE_ELECTRIC_1P4T_MF = _profile(
    {
        **_ELECTRIC_1P4T_BITS,
        15: "rf_transceiver_error",
        16: "terminal_cover_open",
    },
    hex_width=8,
)

PROFILE_ELECTRIC_3P4T = _profile(
    {
        **_ELECTRIC_1P4T_BITS,
        15: "phase_sequence_error",
    },
    hex_width=4,
)

ALL_ERROR_PROFILES: tuple[ErrorFlagProfile, ...] = (
    PROFILE_WATER_STANDARD,
    PROFILE_HEAT_STANDARD,
    PROFILE_GAS_STANDARD,
    PROFILE_HEAT_COMPACT,
    PROFILE_WATER_TWO_TARIFF,
    PROFILE_WATER_MODULE,
    PROFILE_WATER_ELECTRONIC,
    PROFILE_WATER_M,
    PROFILE_THERMO_HYGROMETER,
    PROFILE_PULSE_2CH,
    PROFILE_PULSE_3CH,
    PROFILE_PULSE_6CH,
    PROFILE_PULSE_16CH,
    PROFILE_PULSE_LEGACY,
    PROFILE_ELECTRIC_1P1T,
    PROFILE_ELECTRIC_1P4T,
    PROFILE_ELECTRIC_1P4T_MF,
    PROFILE_ELECTRIC_3P4T,
)

ALL_ERROR_FLAG_KEYS: frozenset[str] = frozenset(
    key for profile in ALL_ERROR_PROFILES for key in profile.bits.values()
)


def decode_error_flags(raw_value: int, profile: ErrorFlagProfile) -> list[str]:
    """Decode an integer error-flags bitmask into ordered canonical flag keys.

    Any set bit not documented in ``profile.bits`` is preserved as
    ``unknown_bit_<N>`` so future firmware flags are never silently dropped.
    """
    if raw_value <= 0:
        return []
    return [
        profile.bits.get(bit, f"unknown_bit_{bit}")
        for bit in range(raw_value.bit_length())
        if raw_value & (1 << bit)
    ]


def format_error_flags_attributes(
    raw_value: int, profile: ErrorFlagProfile
) -> dict[str, Any]:
    """Return HA ``extra_state_attributes`` for a decoded ``error_flags`` value."""
    return {
        "active_errors": decode_error_flags(raw_value, profile),
        "hex_value": f"0x{raw_value:0{profile.hex_width}X}",
    }


def format_reed_switch_attributes(raw_value: int) -> dict[str, Any]:
    """Return HA ``extra_state_attributes`` for ``water_meter_digital`` 0x001C."""
    return {
        "reed_state": "closed" if (raw_value & 0x01) else "open",
        "trigger_count": (raw_value >> 1) & 0x7F,
    }
