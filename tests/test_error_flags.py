"""Tests for PulsarM error-flag bitmask profiles and decoders."""

from __future__ import annotations

import pytest

from custom_components.pulsar.device_specs import METER_SPECS, MeterModel
from custom_components.pulsar.error_flags import (
    ALL_ERROR_FLAG_KEYS,
    ALL_ERROR_PROFILES,
    PROFILE_ELECTRIC_1P4T_MF,
    PROFILE_ELECTRIC_3P4T,
    PROFILE_GAS_STANDARD,
    PROFILE_HEAT_COMPACT,
    PROFILE_HEAT_STANDARD,
    PROFILE_PULSE_16CH,
    PROFILE_PULSE_LEGACY,
    PROFILE_WATER_M,
    PROFILE_WATER_TWO_TARIFF,
    decode_error_flags,
    format_error_flags_attributes,
    format_reed_switch_attributes,
)
from custom_components.pulsar.protocol import DATA_TYPE_SIZES


def test_every_model_with_error_flags_has_matching_profile() -> None:
    """Every model exposing error_flags must bind a profile matching its register width."""
    for model, spec in METER_SPECS.items():
        error_sensor = next(
            (desc for desc in spec.sensors if desc.key == "error_flags"), None
        )
        if error_sensor is None:
            assert model is MeterModel.WATER_METER_DIGITAL
            assert spec.error_profile is None
        else:
            assert spec.error_profile is not None, f"{model} missing error_profile"
            assert spec.error_profile in ALL_ERROR_PROFILES
            expected_hex_width = DATA_TYPE_SIZES[error_sensor.data_type] * 2
            assert spec.error_profile.hex_width == expected_hex_width, (
                f"{model} hex_width mismatch"
            )
            max_bits = DATA_TYPE_SIZES[error_sensor.data_type] * 8
            for bit, key in spec.error_profile.bits.items():
                assert 0 <= bit < max_bits, f"{model} bit {bit} out of range"
                assert key in ALL_ERROR_FLAG_KEYS


def test_decode_zero_and_unknown_bits() -> None:
    """Zero decodes to empty list; undocumented bits fall back to unknown_bit_<N>."""
    assert decode_error_flags(0, PROFILE_HEAT_STANDARD) == []
    assert decode_error_flags(-1, PROFILE_HEAT_STANDARD) == []
    assert format_error_flags_attributes(0, PROFILE_HEAT_STANDARD) == {
        "active_errors": [],
        "hex_value": "0x00000000",
    }

    # Bit 3 (battery_low) + undocumented bit 28 on HEAT_STANDARD
    raw = (1 << 3) | (1 << 28)
    assert decode_error_flags(raw, PROFILE_HEAT_STANDARD) == [
        "battery_low",
        "unknown_bit_28",
    ]
    assert format_error_flags_attributes(raw, PROFILE_HEAT_STANDARD) == {
        "active_errors": ["battery_low", "unknown_bit_28"],
        "hex_value": "0x10000008",
    }


@pytest.mark.parametrize(
    ("profile", "raw", "expected_errors", "expected_hex"),
    [
        (
            PROFILE_HEAT_STANDARD,
            (1 << 3) | (1 << 6) | (1 << 16) | (1 << 21),
            [
                "battery_low",
                "magnetic_tamper",
                "supply_thermometer_error",
                "pressure_sensor_2_error",
            ],
            "0x00210048",
        ),
        (
            PROFILE_HEAT_COMPACT,
            (1 << 0) | (1 << 5) | (1 << 24),
            ["battery_low", "supply_thermometer_error", "no_water"],
            "0x01000021",
        ),
        (
            PROFILE_WATER_TWO_TARIFF,
            (1 << 0) | (1 << 11) | (1 << 15),
            ["battery_low", "magnetic_tamper", "metal_detector_wire_break"],
            "0x00008801",
        ),
        (
            PROFILE_GAS_STANDARD,
            (1 << 8) | (1 << 22) | (1 << 23),
            ["invalid_medium", "substitute_pressure", "substitute_temperature"],
            "0x00C00100",
        ),
        (
            PROFILE_ELECTRIC_1P4T_MF,
            (1 << 4) | (1 << 12) | (1 << 16),
            ["magnetic_tamper", "case_open", "terminal_cover_open"],
            "0x00011010",
        ),
        (
            PROFILE_ELECTRIC_3P4T,
            (1 << 1) | (1 << 15),
            ["battery_low", "phase_sequence_error"],
            "0x8002",
        ),
        (
            PROFILE_PULSE_16CH,
            (1 << 8) | (1 << 23),
            ["channel_1_filter_error", "channel_16_filter_error"],
            "0x00800100",
        ),
        (
            PROFILE_PULSE_LEGACY,
            0x0C,
            ["eeprom_error", "negative_channel_value"],
            "0x0C",
        ),
        (
            PROFILE_WATER_M,
            0xC1,
            ["battery_low", "reverse_flow", "magnetic_tamper"],
            "0xC1",
        ),
    ],
)
def test_family_bitmask_decoding(
    profile,
    raw: int,
    expected_errors: list[str],
    expected_hex: str,
) -> None:
    """Verify bitmask decoding across all major PulsarM firmware families."""
    assert format_error_flags_attributes(raw, profile) == {
        "active_errors": expected_errors,
        "hex_value": expected_hex,
    }


@pytest.mark.parametrize(
    ("raw", "expected_state", "expected_count"),
    [
        (0x00, "open", 0),
        (0x01, "closed", 0),
        (0x0B, "closed", 5),
        (0xFE, "open", 127),
    ],
)
def test_reed_switch_attribute_decoding(
    raw: int, expected_state: str, expected_count: int
) -> None:
    """Verify water_meter_digital 0x001C reed switch bitfield decoding."""
    assert format_reed_switch_attributes(raw) == {
        "reed_state": expected_state,
        "trigger_count": expected_count,
    }
