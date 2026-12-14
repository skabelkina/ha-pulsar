"""Declarative PulsarM meter registry and sensor entity descriptions."""

from __future__ import annotations

from dataclasses import dataclass
import enum
from typing import Literal

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import (
    DEGREE,
    PERCENTAGE,
    EntityCategory,
    UnitOfApparentPower,
    UnitOfElectricCurrent,
    UnitOfElectricPotential,
    UnitOfEnergy,
    UnitOfFrequency,
    UnitOfMass,
    UnitOfPower,
    UnitOfPressure,
    UnitOfReactiveEnergy,
    UnitOfReactivePower,
    UnitOfTemperature,
    UnitOfTime,
    UnitOfVolume,
    UnitOfVolumeFlowRate,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.translation import async_get_translations

from .const import (
    DEFAULT_BAUDRATE,
    DOMAIN,
    FUNCTION_READ_CHANNELS,
    FUNCTION_READ_PARAMETERS,
    FUNCTION_READ_SYSTEM_TIME,
)
from .error_flags import (
    PROFILE_ELECTRIC_1P1T,
    PROFILE_ELECTRIC_1P4T,
    PROFILE_ELECTRIC_1P4T_MF,
    PROFILE_ELECTRIC_3P4T,
    PROFILE_GAS_STANDARD,
    PROFILE_HEAT_COMPACT,
    PROFILE_HEAT_STANDARD,
    PROFILE_PULSE_2CH,
    PROFILE_PULSE_3CH,
    PROFILE_PULSE_6CH,
    PROFILE_PULSE_16CH,
    PROFILE_PULSE_LEGACY,
    PROFILE_THERMO_HYGROMETER,
    PROFILE_WATER_ELECTRONIC,
    PROFILE_WATER_M,
    PROFILE_WATER_MODULE,
    PROFILE_WATER_STANDARD,
    PROFILE_WATER_TWO_TARIFF,
    ErrorFlagProfile,
)
from .protocol import DATA_TYPE_SIZES

DataType = Literal[
    "uint8",
    "int8",
    "uint16",
    "int16",
    "uint32",
    "int32",
    "uint64",
    "float32",
    "float64",
    "string",
    "datetime",
]


class MeterModel(enum.StrEnum):
    """Supported RS-485 PulsarM meter models."""

    # 1. Water meters (6)
    WATER_METER = "water_meter"
    WATER_METER_ELECTRONIC = "water_meter_electronic"
    WATER_METER_TWO_TARIFF = "water_meter_two_tariff"
    WATER_MODULE = "water_module"
    WATER_METER_M = "water_meter_m"
    WATER_METER_DIGITAL = "water_meter_digital"

    # 2. Heat meters (3)
    HEAT_METER = "heat_meter"
    HEAT_METER_COMPACT = "heat_meter_compact"
    HEAT_METER_BUILDING = "heat_meter_building"

    # 3. Gas meter (1)
    GAS_METER = "gas_meter"

    # 4. Climate (1)
    THERMO_HYGROMETER = "thermo_hygrometer"

    # 5. Pulse counters & radio receivers (6)
    PULSE_COUNTER_2CH = "pulse_counter_2ch"
    PULSE_COUNTER_3CH = "pulse_counter_3ch"
    PULSE_COUNTER_6CH = "pulse_counter_6ch"
    PULSE_COUNTER_16CH = "pulse_counter_16ch"
    PULSE_COUNTER_LEGACY = "pulse_counter_legacy"
    RADIO_RECEIVER = "radio_receiver"

    # 6. Electricity meters (4)
    ELECTRIC_1P1T = "electric_1p1t"
    ELECTRIC_1P4T = "electric_1p4t"
    ELECTRIC_1P4T_MF = "electric_1p4t_mf"
    ELECTRIC_3P4T = "electric_3p4t"


class FirmwareFormat(enum.StrEnum):
    """Firmware version parameter format used by a meter model."""

    MODERN = "modern"  # Parameter 0x0002 (8-byte <HHHBB)
    LEGACY = "legacy"  # Parameter 0x0005 (uint16)


@dataclass(frozen=True, kw_only=True)
class PulsarSensorEntityDescription(SensorEntityDescription):
    """Sensor entity description carrying PulsarM wire-protocol metadata."""

    address: int
    function_code: int
    data_type: DataType
    scale_factor: float = 1.0

    @property
    def payload_size(self) -> int:
        """Return request payload size in bytes."""
        if self.function_code == FUNCTION_READ_CHANNELS:
            return 4
        if self.function_code == FUNCTION_READ_SYSTEM_TIME:
            return 0
        return 2

    @property
    def response_size(self) -> int:
        """Return expected response payload size in bytes."""
        if self.function_code == FUNCTION_READ_SYSTEM_TIME:
            return 6
        if self.function_code == FUNCTION_READ_PARAMETERS:
            return 8
        return DATA_TYPE_SIZES[self.data_type]


@dataclass(frozen=True)
class MeterSpec:
    """Complete declarative specification for a PulsarM meter model."""

    model: MeterModel
    name: str
    device_ids: tuple[int, ...]
    firmware_format: FirmwareFormat
    sensors: tuple[PulsarSensorEntityDescription, ...]
    error_profile: ErrorFlagProfile | None = None
    default_baudrate: int = DEFAULT_BAUDRATE


def _ch_mask(channel_number: int) -> int:
    """Return 1-based channel bitmask ``1 << (channel_number - 1)``."""
    return 1 << (channel_number - 1)


def _water_volume(
    address: int,
    key: str,
    data_type: Literal["int32", "float32"] = "float32",
    *,
    scale_factor: float = 1000.0,
    entity_category: EntityCategory | None = None,
    enabled_default: bool = True,
) -> PulsarSensorEntityDescription:
    """Build a water volume sensor description."""
    return PulsarSensorEntityDescription(
        key=key,
        translation_key=key,
        address=address,
        function_code=FUNCTION_READ_CHANNELS,
        data_type=data_type,
        scale_factor=scale_factor,
        native_unit_of_measurement=UnitOfVolume.LITERS,
        device_class=SensorDeviceClass.WATER,
        state_class=SensorStateClass.TOTAL_INCREASING,
        suggested_display_precision=1,
        entity_category=entity_category,
        entity_registry_enabled_default=enabled_default,
    )


def _pulse_input_volume(address: int, index: int) -> PulsarSensorEntityDescription:
    """Build a pulse-input water volume sensor (primary sensor, disabled by default)."""
    return _water_volume(
        address,
        f"pulse_input_{index}",
        "float32",
        scale_factor=1000.0,
        enabled_default=False,
    )


def _gas_volume(
    address: int,
    key: str,
    *,
    enabled_default: bool = True,
) -> PulsarSensorEntityDescription:
    """Build a gas volume sensor description (m³)."""
    return PulsarSensorEntityDescription(
        key=key,
        translation_key=key,
        address=address,
        function_code=FUNCTION_READ_CHANNELS,
        data_type="float32",
        scale_factor=1.0,
        native_unit_of_measurement=UnitOfVolume.CUBIC_METERS,
        device_class=SensorDeviceClass.GAS,
        state_class=SensorStateClass.TOTAL_INCREASING,
        suggested_display_precision=3,
        entity_registry_enabled_default=enabled_default,
    )


def _mass_sensor(
    address: int,
    key: str,
    *,
    enabled_default: bool = False,
) -> PulsarSensorEntityDescription:
    """Build a heat-carrier mass sensor description (tonnes -> kg)."""
    return PulsarSensorEntityDescription(
        key=key,
        translation_key=key,
        address=address,
        function_code=FUNCTION_READ_CHANNELS,
        data_type="float32",
        scale_factor=1000.0,
        native_unit_of_measurement=UnitOfMass.KILOGRAMS,
        device_class=SensorDeviceClass.WEIGHT,
        state_class=SensorStateClass.TOTAL_INCREASING,
        suggested_display_precision=1,
        entity_registry_enabled_default=enabled_default,
    )


def _temperature(
    address: int,
    key: str,
    data_type: Literal["int8", "uint8", "uint16", "float32"],
    function_code: int = FUNCTION_READ_PARAMETERS,
    *,
    scale_factor: float = 1.0,
    entity_category: EntityCategory | None = None,
    enabled_default: bool = True,
) -> PulsarSensorEntityDescription:
    """Build a temperature sensor description (°C)."""
    return PulsarSensorEntityDescription(
        key=key,
        translation_key=key,
        address=address,
        function_code=function_code,
        data_type=data_type,
        scale_factor=scale_factor,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        device_class=SensorDeviceClass.TEMPERATURE,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=1,
        entity_category=entity_category,
        entity_registry_enabled_default=enabled_default,
    )


def _device_temperature(
    address: int,
    data_type: Literal["int8", "uint8", "float32"],
) -> PulsarSensorEntityDescription:
    """Build an internal device/MCU temperature diagnostic sensor (disabled)."""
    return _temperature(
        address,
        "device_temperature",
        data_type,
        entity_category=EntityCategory.DIAGNOSTIC,
        enabled_default=False,
    )


def _flow_rate(
    address: int,
    key: str = "flow_rate",
    function_code: int = FUNCTION_READ_PARAMETERS,
    *,
    unit: str = UnitOfVolumeFlowRate.LITERS_PER_HOUR,
    scale_factor: float = 1000.0,
    display_precision: int = 1,
    entity_category: EntityCategory | None = None,
    state_class: SensorStateClass | None = SensorStateClass.MEASUREMENT,
    enabled_default: bool = True,
) -> PulsarSensorEntityDescription:
    """Build a volume flow rate sensor description."""
    return PulsarSensorEntityDescription(
        key=key,
        translation_key=key,
        address=address,
        function_code=function_code,
        data_type="float32",
        scale_factor=scale_factor,
        native_unit_of_measurement=unit,
        device_class=SensorDeviceClass.VOLUME_FLOW_RATE,
        state_class=state_class,
        suggested_display_precision=display_precision,
        entity_category=entity_category,
        entity_registry_enabled_default=enabled_default,
    )


def _thermal_energy(
    address: int,
    key: str,
    *,
    enabled_default: bool = True,
) -> PulsarSensorEntityDescription:
    """Build a thermal energy sensor description (Gcal)."""
    return PulsarSensorEntityDescription(
        key=key,
        translation_key=key,
        address=address,
        function_code=FUNCTION_READ_CHANNELS,
        data_type="float32",
        native_unit_of_measurement=UnitOfEnergy.GIGA_CALORIE,
        device_class=SensorDeviceClass.ENERGY,
        state_class=SensorStateClass.TOTAL_INCREASING,
        suggested_display_precision=3,
        entity_registry_enabled_default=enabled_default,
    )


def _thermal_power(
    address: int,
    key: str = "power_heat",
    function_code: int = FUNCTION_READ_PARAMETERS,
) -> PulsarSensorEntityDescription:
    """Build a thermal power sensor description (Gcal/h -> kW)."""
    return PulsarSensorEntityDescription(
        key=key,
        translation_key=key,
        address=address,
        function_code=function_code,
        data_type="float32",
        scale_factor=1163.0,
        native_unit_of_measurement=UnitOfPower.KILO_WATT,
        device_class=SensorDeviceClass.POWER,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=2,
    )


def _pressure(
    address: int,
    key: str,
    *,
    scale_factor: float = 1000.0,
    enabled_default: bool = False,
) -> PulsarSensorEntityDescription:
    """Build a pressure sensor description (kPa)."""
    return PulsarSensorEntityDescription(
        key=key,
        translation_key=key,
        address=address,
        function_code=FUNCTION_READ_CHANNELS,
        data_type="float32",
        scale_factor=scale_factor,
        native_unit_of_measurement=UnitOfPressure.KPA,
        device_class=SensorDeviceClass.PRESSURE,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=1,
        entity_registry_enabled_default=enabled_default,
    )


def _battery_voltage(
    address: int,
    *,
    data_type: Literal["uint16", "float32"] = "uint16",
    scale_factor: float = 0.001,
) -> PulsarSensorEntityDescription:
    """Build a diagnostic battery voltage sensor description (V)."""
    return PulsarSensorEntityDescription(
        key="battery_voltage",
        translation_key="battery_voltage",
        address=address,
        function_code=FUNCTION_READ_PARAMETERS,
        data_type=data_type,
        scale_factor=scale_factor,
        native_unit_of_measurement=UnitOfElectricPotential.VOLT,
        device_class=SensorDeviceClass.VOLTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=2,
        entity_category=EntityCategory.DIAGNOSTIC,
    )


def _duration(
    address: int,
    key: str,
    function_code: int = FUNCTION_READ_PARAMETERS,
    *,
    unit: str = UnitOfTime.HOURS,
    enabled_default: bool = False,
) -> PulsarSensorEntityDescription:
    """Build a diagnostic operating duration sensor description."""
    return PulsarSensorEntityDescription(
        key=key,
        translation_key=key,
        address=address,
        function_code=function_code,
        data_type="uint32",
        native_unit_of_measurement=unit,
        device_class=SensorDeviceClass.DURATION,
        state_class=SensorStateClass.TOTAL_INCREASING,
        suggested_display_precision=0,
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=enabled_default,
    )


def _diagnostic(
    address: int,
    key: str,
    data_type: DataType,
    function_code: int = FUNCTION_READ_PARAMETERS,
    *,
    unit: str | None = None,
    scale_factor: float = 1.0,
    device_class: SensorDeviceClass | None = None,
    state_class: SensorStateClass | None = None,
    display_precision: int | None = None,
    enabled_default: bool = True,
) -> PulsarSensorEntityDescription:
    """Build a generic diagnostic sensor description."""
    return PulsarSensorEntityDescription(
        key=key,
        translation_key=key,
        address=address,
        function_code=function_code,
        data_type=data_type,
        scale_factor=scale_factor,
        native_unit_of_measurement=unit,
        device_class=device_class,
        state_class=state_class,
        suggested_display_precision=display_precision,
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=enabled_default,
    )


def _device_clock() -> PulsarSensorEntityDescription:
    """Build the meter internal clock diagnostic sensor (disabled by default)."""
    return _diagnostic(
        0x0000,
        "device_date_time",
        "datetime",
        FUNCTION_READ_SYSTEM_TIME,
        device_class=SensorDeviceClass.TIMESTAMP,
        enabled_default=False,
    )


def _pulse_channel(
    channel_number: int,
    *,
    data_type: Literal["float32", "float64"] = "float32",
    enabled_default: bool = True,
) -> PulsarSensorEntityDescription:
    """Build a generic pulse counter channel description."""
    key = f"channel_{channel_number}"
    return PulsarSensorEntityDescription(
        key=key,
        translation_key=key,
        address=_ch_mask(channel_number),
        function_code=FUNCTION_READ_CHANNELS,
        data_type=data_type,
        state_class=SensorStateClass.TOTAL_INCREASING,
        suggested_display_precision=2,
        entity_registry_enabled_default=enabled_default,
    )


def _active_energy(
    channel_number: int,
    key: str,
    *,
    enabled_default: bool = True,
) -> PulsarSensorEntityDescription:
    """Build an active electric energy channel sensor (uint32 × 0.01 -> kWh)."""
    return PulsarSensorEntityDescription(
        key=key,
        translation_key=key,
        address=_ch_mask(channel_number),
        function_code=FUNCTION_READ_CHANNELS,
        data_type="uint32",
        scale_factor=0.01,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        device_class=SensorDeviceClass.ENERGY,
        state_class=SensorStateClass.TOTAL_INCREASING,
        suggested_display_precision=2,
        entity_registry_enabled_default=enabled_default,
    )


def _reactive_energy(
    channel_number: int,
    key: str,
    *,
    enabled_default: bool = False,
) -> PulsarSensorEntityDescription:
    """Build a reactive electric energy channel sensor (uint32 × 0.01 -> kvarh)."""
    return PulsarSensorEntityDescription(
        key=key,
        translation_key=key,
        address=_ch_mask(channel_number),
        function_code=FUNCTION_READ_CHANNELS,
        data_type="uint32",
        scale_factor=0.01,
        native_unit_of_measurement=UnitOfReactiveEnergy.KILO_VOLT_AMPERE_REACTIVE_HOUR,
        device_class=SensorDeviceClass.REACTIVE_ENERGY,
        state_class=SensorStateClass.TOTAL_INCREASING,
        suggested_display_precision=2,
        entity_registry_enabled_default=enabled_default,
    )


def _frequency(address: int) -> PulsarSensorEntityDescription:
    """Build a grid frequency parameter sensor (uint16 × 0.01 -> Hz, disabled)."""
    return PulsarSensorEntityDescription(
        key="frequency",
        translation_key="frequency",
        address=address,
        function_code=FUNCTION_READ_PARAMETERS,
        data_type="uint16",
        scale_factor=0.01,
        native_unit_of_measurement=UnitOfFrequency.HERTZ,
        device_class=SensorDeviceClass.FREQUENCY,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=2,
        entity_registry_enabled_default=False,
    )


def _voltage(address: int, key: str = "voltage") -> PulsarSensorEntityDescription:
    """Build a mains voltage parameter sensor (uint16 × 0.01 -> V)."""
    return PulsarSensorEntityDescription(
        key=key,
        translation_key=key,
        address=address,
        function_code=FUNCTION_READ_PARAMETERS,
        data_type="uint16",
        scale_factor=0.01,
        native_unit_of_measurement=UnitOfElectricPotential.VOLT,
        device_class=SensorDeviceClass.VOLTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=1,
    )


def _current(
    address: int,
    key: str = "current",
    *,
    data_type: Literal["int32", "uint32"] = "uint32",
    scale_factor: float = 0.001,
    entity_category: EntityCategory | None = None,
    enabled_default: bool = True,
) -> PulsarSensorEntityDescription:
    """Build an electric current parameter sensor (A)."""
    return PulsarSensorEntityDescription(
        key=key,
        translation_key=key,
        address=address,
        function_code=FUNCTION_READ_PARAMETERS,
        data_type=data_type,
        scale_factor=scale_factor,
        native_unit_of_measurement=UnitOfElectricCurrent.AMPERE,
        device_class=SensorDeviceClass.CURRENT,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=3,
        entity_category=entity_category,
        entity_registry_enabled_default=enabled_default,
    )


def _active_power(
    address: int,
    key: str = "active_power",
    *,
    data_type: Literal["int16", "int32"] = "int16",
    scale_factor: float = 1.0,
) -> PulsarSensorEntityDescription:
    """Build an active electric power parameter sensor (W)."""
    return PulsarSensorEntityDescription(
        key=key,
        translation_key=key,
        address=address,
        function_code=FUNCTION_READ_PARAMETERS,
        data_type=data_type,
        scale_factor=scale_factor,
        native_unit_of_measurement=UnitOfPower.WATT,
        device_class=SensorDeviceClass.POWER,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=1 if scale_factor != 1.0 else 0,
    )


def _reactive_power(
    address: int,
    key: str = "reactive_power",
    *,
    data_type: Literal["int16", "int32"] = "int16",
    scale_factor: float = 1.0,
    enabled_default: bool = False,
) -> PulsarSensorEntityDescription:
    """Build a reactive electric power parameter sensor (var)."""
    return PulsarSensorEntityDescription(
        key=key,
        translation_key=key,
        address=address,
        function_code=FUNCTION_READ_PARAMETERS,
        data_type=data_type,
        scale_factor=scale_factor,
        native_unit_of_measurement=UnitOfReactivePower.VOLT_AMPERE_REACTIVE,
        device_class=SensorDeviceClass.REACTIVE_POWER,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=1 if scale_factor != 1.0 else 0,
        entity_registry_enabled_default=enabled_default,
    )


def _apparent_power(
    address: int,
    key: str = "apparent_power",
    *,
    data_type: Literal["int16", "int32"] = "int16",
    scale_factor: float = 1.0,
    enabled_default: bool = False,
) -> PulsarSensorEntityDescription:
    """Build an apparent electric power parameter sensor (VA)."""
    return PulsarSensorEntityDescription(
        key=key,
        translation_key=key,
        address=address,
        function_code=FUNCTION_READ_PARAMETERS,
        data_type=data_type,
        scale_factor=scale_factor,
        native_unit_of_measurement=UnitOfApparentPower.VOLT_AMPERE,
        device_class=SensorDeviceClass.APPARENT_POWER,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=1 if scale_factor != 1.0 else 0,
        entity_registry_enabled_default=enabled_default,
    )


def _power_factor(
    address: int,
    key: str = "power_factor",
) -> PulsarSensorEntityDescription:
    """Build a power factor parameter sensor (int16 × 0.001, unitless, disabled)."""
    return PulsarSensorEntityDescription(
        key=key,
        translation_key=key,
        address=address,
        function_code=FUNCTION_READ_PARAMETERS,
        data_type="int16",
        scale_factor=0.001,
        native_unit_of_measurement=None,
        device_class=SensorDeviceClass.POWER_FACTOR,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=3,
        entity_registry_enabled_default=False,
    )


def _phase_angle(
    address: int,
    key: str = "phase_angle",
) -> PulsarSensorEntityDescription:
    """Build a diagnostic phase angle sensor (int16 × 0.1 -> °, disabled)."""
    return _diagnostic(
        address,
        key,
        "int16",
        unit=DEGREE,
        scale_factor=0.1,
        state_class=SensorStateClass.MEASUREMENT,
        display_precision=1,
        enabled_default=False,
    )


# Shared channel group for Compact Heat Meter V3/V4/Ultrasonic v2 and Building V46
_COMPACT_HEAT_CHANNELS: tuple[PulsarSensorEntityDescription, ...] = (
    _temperature(_ch_mask(3), "temp_supply", "float32", FUNCTION_READ_CHANNELS),
    _temperature(_ch_mask(4), "temp_return", "float32", FUNCTION_READ_CHANNELS),
    _temperature(_ch_mask(5), "temp_diff", "float32", FUNCTION_READ_CHANNELS),
    _thermal_power(_ch_mask(6), "power_heat", FUNCTION_READ_CHANNELS),
    _thermal_energy(_ch_mask(7), "energy_heat"),
    _water_volume(_ch_mask(8), "volume"),
    _flow_rate(_ch_mask(9), function_code=FUNCTION_READ_CHANNELS),
    _pulse_input_volume(_ch_mask(10), 1),
    _pulse_input_volume(_ch_mask(11), 2),
    _pulse_input_volume(_ch_mask(12), 3),
    _pulse_input_volume(_ch_mask(13), 4),
    _duration(
        _ch_mask(20),
        "normal_operating_time",
        FUNCTION_READ_CHANNELS,
        enabled_default=False,
    ),
    _thermal_energy(_ch_mask(21), "energy_cooling", enabled_default=False),
    _pressure(_ch_mask(22), "pressure_supply", enabled_default=False),
    _pressure(_ch_mask(23), "pressure_return", enabled_default=False),
    _mass_sensor(_ch_mask(24), "mass_supply", enabled_default=False),
    _mass_sensor(_ch_mask(25), "mass_return", enabled_default=False),
    _mass_sensor(_ch_mask(26), "mass_lost", enabled_default=False),
    _water_volume(_ch_mask(27), "volume_return", enabled_default=False),
    _thermal_energy(_ch_mask(28), "energy_consumed_water", enabled_default=False),
    _diagnostic(_ch_mask(29), "error_flags", "uint32", FUNCTION_READ_CHANNELS),
)

# Shared 4-tariff electricity channels (Ch 1..15)
_ELECTRIC_4T_CHANNELS: tuple[PulsarSensorEntityDescription, ...] = (
    _active_energy(1, "energy_tariff_1"),
    _reactive_energy(2, "reactive_energy_q1_tariff_1"),
    _reactive_energy(3, "reactive_energy_q4_tariff_1"),
    _active_energy(4, "energy_tariff_2"),
    _reactive_energy(5, "reactive_energy_q1_tariff_2"),
    _reactive_energy(6, "reactive_energy_q4_tariff_2"),
    _active_energy(7, "energy_tariff_3"),
    _reactive_energy(8, "reactive_energy_q1_tariff_3"),
    _reactive_energy(9, "reactive_energy_q4_tariff_3"),
    _active_energy(10, "energy_tariff_4"),
    _reactive_energy(11, "reactive_energy_q1_tariff_4"),
    _reactive_energy(12, "reactive_energy_q4_tariff_4"),
    _active_energy(13, "energy_total"),
    _reactive_energy(14, "reactive_energy_q1_total"),
    _reactive_energy(15, "reactive_energy_q4_total"),
)

# Shared 1-phase 4-tariff electricity instantaneous parameters
_ELECTRIC_1P4T_COMMON_PARAMS: tuple[PulsarSensorEntityDescription, ...] = (
    _frequency(0x0100),
    _voltage(0x010A),
    _current(0x010B, data_type="uint32"),
    _active_power(0x010C),
    _reactive_power(0x010D),
    _apparent_power(0x010E),
    _power_factor(0x010F),
    _phase_angle(0x0110),
    _current(
        0x012C,
        "current_neutral",
        data_type="uint32",
        entity_category=EntityCategory.DIAGNOSTIC,
        enabled_default=False,
    ),
    _duration(0x0172, "operating_time"),
    _duration(0x0173, "battery_operating_time"),
    _device_temperature(0x01CE, "int8"),
    _battery_voltage(0x01D4),
)


def _electric_3p_phase_sensors(
    base_addr: int, phase: str
) -> tuple[PulsarSensorEntityDescription, ...]:
    """Build the 7 per-phase parameters for a 3-phase electricity meter."""
    return (
        _voltage(base_addr, f"voltage_{phase}"),
        _current(
            base_addr + 1,
            f"current_{phase}",
            data_type="uint32",
            scale_factor=0.0001,
        ),
        _active_power(
            base_addr + 2,
            f"active_power_{phase}",
            data_type="int32",
            scale_factor=0.001,
        ),
        _reactive_power(
            base_addr + 3,
            f"reactive_power_{phase}",
            data_type="int32",
            scale_factor=0.001,
        ),
        _apparent_power(
            base_addr + 4,
            f"apparent_power_{phase}",
            data_type="int32",
            scale_factor=0.001,
        ),
        _power_factor(base_addr + 5, f"power_factor_{phase}"),
        _phase_angle(base_addr + 6, f"phase_angle_{phase}"),
    )


METER_SPECS: dict[MeterModel, MeterSpec] = {
    # ------------------------------------------------------------------
    # 1. Water Meters (6 models)
    # ------------------------------------------------------------------
    MeterModel.WATER_METER: MeterSpec(
        model=MeterModel.WATER_METER,
        name="Water Meter (Standard / Ultrasonic)",
        device_ids=(439,),
        firmware_format=FirmwareFormat.MODERN,
        error_profile=PROFILE_WATER_STANDARD,
        sensors=(
            _water_volume(_ch_mask(1), "volume"),
            _water_volume(_ch_mask(2), "volume_reverse", enabled_default=False),
            _duration(
                _ch_mask(7),
                "normal_operating_time",
                FUNCTION_READ_CHANNELS,
                enabled_default=False,
            ),
            _diagnostic(_ch_mask(8), "error_flags", "uint32", FUNCTION_READ_CHANNELS),
            _pulse_input_volume(_ch_mask(9), 1),
            _pulse_input_volume(_ch_mask(10), 2),
            _pulse_input_volume(_ch_mask(11), 3),
            _pulse_input_volume(_ch_mask(12), 4),
            _flow_rate(0x0100),
            _battery_voltage(0x0040),
            _duration(0x000A, "operating_time"),
            _duration(0x0007, "error_operating_time", enabled_default=False),
            _device_clock(),
        ),
    ),
    MeterModel.WATER_METER_ELECTRONIC: MeterSpec(
        model=MeterModel.WATER_METER_ELECTRONIC,
        name="Water Meter (Electronic V2/V24)",
        device_ids=(371,),
        firmware_format=FirmwareFormat.MODERN,
        error_profile=PROFILE_WATER_ELECTRONIC,
        sensors=(
            _water_volume(_ch_mask(1), "volume"),
            _flow_rate(_ch_mask(2), function_code=FUNCTION_READ_CHANNELS),
            _battery_voltage(0x0040),
            _diagnostic(0x0010, "error_flags", "uint16"),
            _flow_rate(
                0x0125,
                "flow_threshold_min",
                entity_category=EntityCategory.DIAGNOSTIC,
                state_class=None,
                enabled_default=False,
            ),
            _flow_rate(
                0x0126,
                "flow_threshold_max",
                entity_category=EntityCategory.DIAGNOSTIC,
                state_class=None,
                enabled_default=False,
            ),
            _device_clock(),
        ),
    ),
    MeterModel.WATER_METER_TWO_TARIFF: MeterSpec(
        model=MeterModel.WATER_METER_TWO_TARIFF,
        name="Water Meter (Two-Tariff)",
        device_ids=(370,),
        firmware_format=FirmwareFormat.MODERN,
        error_profile=PROFILE_WATER_TWO_TARIFF,
        sensors=(
            _temperature(_ch_mask(3), "temperature", "float32", FUNCTION_READ_CHANNELS),
            _water_volume(_ch_mask(6), "volume_total"),
            _water_volume(_ch_mask(7), "volume_cold"),
            _water_volume(_ch_mask(8), "volume_hot"),
            _flow_rate(_ch_mask(9), function_code=FUNCTION_READ_CHANNELS),
            PulsarSensorEntityDescription(
                key="pulse_input_1_count",
                translation_key="pulse_input_1_count",
                address=_ch_mask(10),
                function_code=FUNCTION_READ_CHANNELS,
                data_type="float32",
                state_class=SensorStateClass.TOTAL_INCREASING,
                suggested_display_precision=0,
                entity_registry_enabled_default=False,
            ),
            _duration(_ch_mask(20), "normal_operating_time", FUNCTION_READ_CHANNELS),
            _battery_voltage(0x000A),
            _device_temperature(0x000B, "uint8"),
            _diagnostic(0x0008, "device_status", "uint8", enabled_default=False),
            _duration(0x000C, "operating_time"),
            _duration(0x000D, "error_operating_time", enabled_default=False),
            _diagnostic(0x0006, "error_flags", "uint32"),
            _device_clock(),
        ),
    ),
    MeterModel.WATER_MODULE: MeterSpec(
        model=MeterModel.WATER_MODULE,
        name="Water Meter Module (V1 / Mini)",
        device_ids=(319, 338, 385, 454),
        firmware_format=FirmwareFormat.MODERN,
        error_profile=PROFILE_WATER_MODULE,
        sensors=(
            _water_volume(_ch_mask(1), "volume", "int32", scale_factor=1.0),
            _battery_voltage(0x0041),
            _device_temperature(0x0040, "int8"),
            _diagnostic(0x0007, "error_flags", "uint16"),
            _device_clock(),
        ),
    ),
    MeterModel.WATER_METER_M: MeterSpec(
        model=MeterModel.WATER_METER_M,
        name="Water Meter Pulsar-M (Multi-Jet / v6)",
        device_ids=(260, 297),
        firmware_format=FirmwareFormat.LEGACY,
        error_profile=PROFILE_WATER_M,
        sensors=(
            _water_volume(_ch_mask(1), "volume", "int32", scale_factor=1.0),
            _battery_voltage(0x000A, data_type="float32", scale_factor=1.0),
            _device_temperature(0x000B, "float32"),
            _diagnostic(0x0006, "error_flags", "uint8"),
            _device_clock(),
        ),
    ),
    MeterModel.WATER_METER_DIGITAL: MeterSpec(
        model=MeterModel.WATER_METER_DIGITAL,
        name="Water Meter RS-485 (Digital Output)",
        device_ids=(98,),
        firmware_format=FirmwareFormat.LEGACY,
        sensors=(
            _water_volume(_ch_mask(1), "volume"),
            _diagnostic(0x001C, "reed_switch", "uint8"),
            _device_clock(),
        ),
    ),
    # ------------------------------------------------------------------
    # 2. Heat Meters (3 models)
    # ------------------------------------------------------------------
    MeterModel.HEAT_METER: MeterSpec(
        model=MeterModel.HEAT_METER,
        name="Heat Meter (Apartment, Standard)",
        device_ids=(420,),
        firmware_format=FirmwareFormat.MODERN,
        error_profile=PROFILE_HEAT_STANDARD,
        sensors=(
            _water_volume(_ch_mask(1), "volume"),
            _water_volume(_ch_mask(2), "volume_reverse", enabled_default=False),
            _temperature(_ch_mask(3), "temp_supply", "float32", FUNCTION_READ_CHANNELS),
            _temperature(_ch_mask(4), "temp_return", "float32", FUNCTION_READ_CHANNELS),
            _thermal_energy(_ch_mask(5), "energy_heat"),
            _thermal_energy(_ch_mask(6), "energy_cooling", enabled_default=False),
            _duration(_ch_mask(7), "operating_time", FUNCTION_READ_CHANNELS),
            _diagnostic(_ch_mask(8), "error_flags", "uint32", FUNCTION_READ_CHANNELS),
            _pulse_input_volume(_ch_mask(9), 1),
            _pulse_input_volume(_ch_mask(10), 2),
            _pulse_input_volume(_ch_mask(11), 3),
            _pulse_input_volume(_ch_mask(12), 4),
            _pressure(_ch_mask(13), "pressure_supply", enabled_default=False),
            _pressure(_ch_mask(14), "pressure_return", enabled_default=False),
            _duration(0x0007, "error_operating_time", enabled_default=False),
            _battery_voltage(0x0040),
            _flow_rate(0x0100),
            _temperature(0x0130, "temp_diff", "float32"),
            _device_temperature(0x0131, "int8"),
            _thermal_power(0x0170),
            _device_clock(),
        ),
    ),
    MeterModel.HEAT_METER_COMPACT: MeterSpec(
        model=MeterModel.HEAT_METER_COMPACT,
        name="Heat Meter (Compact V3/V4 & Ultrasonic v2)",
        device_ids=(192, 271, 280, 289, 308, 318, 320, 341, 342, 350, 351, 378),
        firmware_format=FirmwareFormat.LEGACY,
        error_profile=PROFILE_HEAT_COMPACT,
        sensors=(
            *_COMPACT_HEAT_CHANNELS,
            _duration(0x000C, "operating_time"),
            _device_clock(),
        ),
    ),
    MeterModel.HEAT_METER_BUILDING: MeterSpec(
        model=MeterModel.HEAT_METER_BUILDING,
        name="Heat Meter (Building Ultrasonic V46)",
        device_ids=(405,),
        firmware_format=FirmwareFormat.MODERN,
        error_profile=PROFILE_HEAT_COMPACT,
        sensors=(
            *_COMPACT_HEAT_CHANNELS,
            _water_volume(_ch_mask(14), "volume_lost", enabled_default=False),
            _water_volume(_ch_mask(30), "volume_reverse", enabled_default=False),
            _mass_sensor(_ch_mask(31), "mass_reverse", enabled_default=False),
            _diagnostic(0x0008, "device_status", "uint8", enabled_default=False),
            _battery_voltage(0x000A),
            _device_temperature(0x000B, "uint8"),
            _duration(0x000C, "operating_time"),
            _duration(0x000D, "error_operating_time", enabled_default=False),
            _device_clock(),
        ),
    ),
    # ------------------------------------------------------------------
    # 3. Gas Meter (1 model)
    # ------------------------------------------------------------------
    MeterModel.GAS_METER: MeterSpec(
        model=MeterModel.GAS_METER,
        name="Gas Meter (Standard)",
        device_ids=(435,),
        firmware_format=FirmwareFormat.MODERN,
        error_profile=PROFILE_GAS_STANDARD,
        sensors=(
            _gas_volume(_ch_mask(1), "gas_volume"),
            _gas_volume(_ch_mask(2), "gas_volume_reverse", enabled_default=False),
            _temperature(_ch_mask(3), "temperature", "float32", FUNCTION_READ_CHANNELS),
            _temperature(
                _ch_mask(4),
                "temperature_2",
                "float32",
                FUNCTION_READ_CHANNELS,
                enabled_default=False,
            ),
            _gas_volume(_ch_mask(5), "gas_volume_uncorrected", enabled_default=False),
            _gas_volume(
                _ch_mask(6), "gas_volume_reverse_uncorrected", enabled_default=False
            ),
            _duration(
                _ch_mask(7),
                "normal_operating_time",
                FUNCTION_READ_CHANNELS,
                enabled_default=False,
            ),
            _diagnostic(_ch_mask(8), "error_flags", "uint32", FUNCTION_READ_CHANNELS),
            _pulse_input_volume(_ch_mask(9), 1),
            _pulse_input_volume(_ch_mask(10), 2),
            _pulse_input_volume(_ch_mask(11), 3),
            _pulse_input_volume(_ch_mask(12), 4),
            _pressure(
                _ch_mask(13), "gas_pressure", scale_factor=1.0, enabled_default=True
            ),
            _pressure(
                _ch_mask(14), "gas_pressure_2", scale_factor=1.0, enabled_default=False
            ),
            _diagnostic(
                _ch_mask(15),
                "compressibility_factor",
                "float32",
                FUNCTION_READ_CHANNELS,
                state_class=SensorStateClass.MEASUREMENT,
                display_precision=4,
                enabled_default=False,
            ),
            _duration(0x0007, "error_operating_time", enabled_default=False),
            _duration(0x000A, "operating_time"),
            _battery_voltage(0x0040),
            _flow_rate(
                0x0100,
                "gas_flow_rate",
                unit=UnitOfVolumeFlowRate.CUBIC_METERS_PER_HOUR,
                scale_factor=1.0,
                display_precision=3,
            ),
            _flow_rate(
                0x012F,
                "gas_flow_rate_uncorrected",
                unit=UnitOfVolumeFlowRate.CUBIC_METERS_PER_HOUR,
                scale_factor=1.0,
                display_precision=3,
                enabled_default=False,
            ),
            _device_temperature(0x0131, "int8"),
            _device_clock(),
        ),
    ),
    # ------------------------------------------------------------------
    # 4. Climate (1 model)
    # ------------------------------------------------------------------
    MeterModel.THERMO_HYGROMETER: MeterSpec(
        model=MeterModel.THERMO_HYGROMETER,
        name="Thermo-Hygrometer (V1)",
        device_ids=(387,),
        firmware_format=FirmwareFormat.MODERN,
        error_profile=PROFILE_THERMO_HYGROMETER,
        sensors=(
            _temperature(
                _ch_mask(1),
                "temperature",
                "uint16",
                FUNCTION_READ_CHANNELS,
                scale_factor=0.01,
            ),
            PulsarSensorEntityDescription(
                key="humidity",
                translation_key="humidity",
                address=_ch_mask(2),
                function_code=FUNCTION_READ_CHANNELS,
                data_type="uint16",
                scale_factor=0.01,
                native_unit_of_measurement=PERCENTAGE,
                device_class=SensorDeviceClass.HUMIDITY,
                state_class=SensorStateClass.MEASUREMENT,
                suggested_display_precision=1,
            ),
            _diagnostic(0x0010, "error_flags", "uint16"),
            _battery_voltage(0x0040),
            _device_clock(),
        ),
    ),
    # ------------------------------------------------------------------
    # 5. Pulse Counters & Radio Receivers (6 models)
    # ------------------------------------------------------------------
    MeterModel.PULSE_COUNTER_2CH: MeterSpec(
        model=MeterModel.PULSE_COUNTER_2CH,
        name="Pulse Counter 2-Channel (V1/V7)",
        device_ids=(326, 339),
        firmware_format=FirmwareFormat.MODERN,
        error_profile=PROFILE_PULSE_2CH,
        sensors=(
            *(_pulse_channel(i) for i in range(1, 3)),
            _diagnostic(0x0007, "error_flags", "uint16"),
            _device_clock(),
        ),
    ),
    MeterModel.PULSE_COUNTER_3CH: MeterSpec(
        model=MeterModel.PULSE_COUNTER_3CH,
        name="Pulse Counter 3-Channel (V1)",
        device_ids=(354, 415),
        firmware_format=FirmwareFormat.MODERN,
        error_profile=PROFILE_PULSE_3CH,
        sensors=(
            *(_pulse_channel(i) for i in range(1, 4)),
            _diagnostic(0x000D, "error_flags", "uint16"),
            _device_temperature(0x0012, "int8"),
            _battery_voltage(0x0013),
            _device_clock(),
        ),
    ),
    MeterModel.PULSE_COUNTER_6CH: MeterSpec(
        model=MeterModel.PULSE_COUNTER_6CH,
        name="Pulse Counter 6-Channel (V1)",
        device_ids=(427,),
        firmware_format=FirmwareFormat.MODERN,
        error_profile=PROFILE_PULSE_6CH,
        sensors=(
            *(_pulse_channel(i) for i in range(1, 7)),
            *(
                PulsarSensorEntityDescription(
                    key=f"channel_{i}_flow_rate",
                    translation_key=f"channel_{i}_flow_rate",
                    address=0x0040 + (i - 1),
                    function_code=FUNCTION_READ_PARAMETERS,
                    data_type="float32",
                    state_class=SensorStateClass.MEASUREMENT,
                    suggested_display_precision=3,
                    entity_registry_enabled_default=False,
                )
                for i in range(1, 7)
            ),
            _diagnostic(0x00A0, "error_flags", "uint32"),
            _duration(0x00A3, "operating_time"),
            _battery_voltage(0x00B0),
            _device_clock(),
        ),
    ),
    MeterModel.PULSE_COUNTER_16CH: MeterSpec(
        model=MeterModel.PULSE_COUNTER_16CH,
        name="Pulse Counter 10/16-Channel (V1)",
        device_ids=(424,),
        firmware_format=FirmwareFormat.MODERN,
        error_profile=PROFILE_PULSE_16CH,
        sensors=(
            *(_pulse_channel(i) for i in range(1, 17)),
            _diagnostic(0x00A0, "error_flags", "uint32"),
            _device_temperature(0x00A3, "int8"),
            _battery_voltage(0x00B0),
            _device_clock(),
        ),
    ),
    MeterModel.PULSE_COUNTER_LEGACY: MeterSpec(
        model=MeterModel.PULSE_COUNTER_LEGACY,
        name="Pulse Counter Pulsar 2M–16M / GPRS",
        device_ids=(12, 101, 154, 172, 313),
        firmware_format=FirmwareFormat.LEGACY,
        error_profile=PROFILE_PULSE_LEGACY,
        sensors=(
            *(_pulse_channel(i, data_type="float64") for i in range(1, 17)),
            _diagnostic(0x0006, "error_flags", "uint8"),
            _device_clock(),
        ),
    ),
    MeterModel.RADIO_RECEIVER: MeterSpec(
        model=MeterModel.RADIO_RECEIVER,
        name="Radio Receiver Module (16РМ-М / 24РМ-М)",
        device_ids=(99, 120),
        firmware_format=FirmwareFormat.LEGACY,
        error_profile=PROFILE_PULSE_LEGACY,
        default_baudrate=19200,
        sensors=(
            *(_pulse_channel(i, enabled_default=i <= 16) for i in range(1, 25)),
            _diagnostic(0x0006, "error_flags", "uint8"),
            _duration(
                0x0012,
                "battery_operating_time",
                unit=UnitOfTime.SECONDS,
                enabled_default=False,
            ),
            _device_clock(),
        ),
    ),
    # ------------------------------------------------------------------
    # 6. Electricity Meters (4 models)
    # ------------------------------------------------------------------
    MeterModel.ELECTRIC_1P1T: MeterSpec(
        model=MeterModel.ELECTRIC_1P1T,
        name="Electricity Meter 1-Phase 1-Tariff (1Ф1Т)",
        device_ids=(365,),
        firmware_format=FirmwareFormat.MODERN,
        error_profile=PROFILE_ELECTRIC_1P1T,
        sensors=(
            _active_energy(1, "energy_tariff_1"),
            _reactive_energy(2, "reactive_energy_q1_tariff_1"),
            _reactive_energy(3, "reactive_energy_q4_tariff_1"),
            _frequency(0x0100),
            _voltage(0x010A),
            _current(0x010B, data_type="int32"),
            _active_power(0x010C),
            _reactive_power(0x010D),
            _apparent_power(0x010E),
            _power_factor(0x010F),
            _phase_angle(0x0110),
            _current(
                0x012C,
                "current_neutral",
                data_type="int32",
                entity_category=EntityCategory.DIAGNOSTIC,
                enabled_default=False,
            ),
            _diagnostic(0x016D, "error_flags", "uint16"),
            _device_clock(),
        ),
    ),
    MeterModel.ELECTRIC_1P4T: MeterSpec(
        model=MeterModel.ELECTRIC_1P4T,
        name="Electricity Meter 1-Phase 4-Tariff (1Ф4Т)",
        device_ids=(366,),
        firmware_format=FirmwareFormat.MODERN,
        error_profile=PROFILE_ELECTRIC_1P4T,
        sensors=(
            *_ELECTRIC_4T_CHANNELS,
            *_ELECTRIC_1P4T_COMMON_PARAMS,
            _diagnostic(0x016D, "error_flags", "uint16"),
            _device_clock(),
        ),
    ),
    MeterModel.ELECTRIC_1P4T_MF: MeterSpec(
        model=MeterModel.ELECTRIC_1P4T_MF,
        name="Electricity Meter 1-Phase 4-Tariff MF (1Ф4Т МФ)",
        device_ids=(421,),
        firmware_format=FirmwareFormat.MODERN,
        error_profile=PROFILE_ELECTRIC_1P4T_MF,
        sensors=(
            *_ELECTRIC_4T_CHANNELS,
            _active_energy(17, "energy_total_reverse", enabled_default=False),
            _reactive_energy(18, "reactive_energy_q2_reverse"),
            _reactive_energy(19, "reactive_energy_q3_reverse"),
            *_ELECTRIC_1P4T_COMMON_PARAMS,
            _current(
                0x0101,
                "current_imbalance",
                data_type="int32",
                entity_category=EntityCategory.DIAGNOSTIC,
                enabled_default=False,
            ),
            _diagnostic(0x016D, "error_flags", "uint32"),
            _device_clock(),
        ),
    ),
    MeterModel.ELECTRIC_3P4T: MeterSpec(
        model=MeterModel.ELECTRIC_3P4T,
        name="Electricity Meter 3-Phase 4-Tariff (3Ф4Т)",
        device_ids=(379, 367),
        firmware_format=FirmwareFormat.MODERN,
        error_profile=PROFILE_ELECTRIC_3P4T,
        sensors=(
            *_ELECTRIC_4T_CHANNELS,
            _frequency(0x0100),
            _current(
                0x0101,
                "current_neutral",
                data_type="uint32",
                scale_factor=0.0001,
                entity_category=EntityCategory.DIAGNOSTIC,
                enabled_default=False,
            ),
            _active_power(
                0x0102,
                "active_power_total",
                data_type="int32",
                scale_factor=0.001,
            ),
            _reactive_power(
                0x0103,
                "reactive_power_q1_total",
                data_type="int32",
                scale_factor=0.001,
            ),
            _reactive_power(
                0x0104,
                "reactive_power_q4_total",
                data_type="int32",
                scale_factor=0.001,
            ),
            _power_factor(0x0105, "power_factor_total"),
            *_electric_3p_phase_sensors(0x010A, "l1"),
            *_electric_3p_phase_sensors(0x012B, "l2"),
            *_electric_3p_phase_sensors(0x014B, "l3"),
            _diagnostic(0x016D, "error_flags", "uint16"),
            _device_temperature(0x01CE, "int8"),
            _battery_voltage(0x01D4),
            _device_clock(),
        ),
    ),
}

DEVICE_ID_TO_MODEL: dict[int, MeterModel] = {
    device_id: model
    for model, spec in METER_SPECS.items()
    for device_id in spec.device_ids
}

# Known non-PulsarM / gateway / undocumented Pulsar Device IDs
UNSUPPORTED_DEVICE_IDS: dict[int, str] = {
    213: "Pulsar-10 (Modbus)",
    224: "Pulsar-16 (Modbus)",
    284: "Compact Heat Meter RF V4 (M-Bus)",
    309: "Pulsar IoT Receiver",
    322: "Compact Heat Meter RF V8 (M-Bus)",
    352: "Mechanical Heat Meter V15 (undocumented protocol)",
    444: "Electricity Meter 1F4T (SPODES/DLMS)",
    446: "Electricity Meter 3F4T (SPODES/DLMS)",
}


def get_meter_spec(model: MeterModel | str) -> MeterSpec:
    """Return declarative specification for a PulsarM meter model."""
    return METER_SPECS[MeterModel(model)]


def resolve_device_id(device_id: int) -> MeterModel | None:
    """Resolve a PulsarM parameter 0x0000 Device ID to a supported MeterModel."""
    return DEVICE_ID_TO_MODEL.get(device_id)


async def async_get_model_name(hass: HomeAssistant, model: MeterModel) -> str:
    """Return the localized display name for ``model`` from selector translations."""
    translations = await async_get_translations(
        hass, hass.config.language, "selector", integrations=[DOMAIN]
    )
    key = f"component.{DOMAIN}.selector.meter_model.options.{model.value}"
    return translations.get(key) or get_meter_spec(model).name
