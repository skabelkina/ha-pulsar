"""End-to-end integration tests running against live PulsarM TCP emulators."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
import socket
import sys
import threading
import time
from typing import Any
from unittest.mock import patch

from homeassistant.config_entries import (
    SOURCE_RECONFIGURE,
    SOURCE_USER,
    ConfigEntryState,
)
from homeassistant.const import CONF_HOST, CONF_NAME, CONF_PORT
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import device_registry as dr
import pytest

from custom_components.pulsar.const import (
    CONF_MODEL,
    CONF_SERIAL_ID,
    CONNECTION_TYPE_TCP,
    DOMAIN,
    MODEL_AUTO,
    SUBENTRY_TYPE_METER,
)
from custom_components.pulsar.device_specs import MeterModel
from custom_components.pulsar.diagnostics import async_get_config_entry_diagnostics
from custom_components.pulsar.transport import PulsarTransport
from tests.conftest import make_meter_subentry, make_serial_entry, make_tcp_entry

EMULATORS_DIR = str(Path(__file__).resolve().parent.parent / "emulators")
if EMULATORS_DIR not in sys.path:
    sys.path.insert(0, EMULATORS_DIR)

from electric_meter_emulator import ElectricMeter1P1TEmulator  # noqa: E402
from gas_meter_emulator import GasMeterEmulator  # noqa: E402
from heat_meter_emulator import HeatMeterEmulator  # noqa: E402
from pulse_counter_legacy_emulator import PulseCounterLegacyEmulator  # noqa: E402
from thermo_hygrometer_emulator import ThermoHygrometerEmulator  # noqa: E402
from water_meter_type_a_emulator import WaterMeterTypeAEmulator  # noqa: E402
from water_meter_type_d_emulator import WaterMeterTypeDEmulator  # noqa: E402
from water_meter_type_e_emulator import WaterMeterTypeEEmulator  # noqa: E402
from water_meter_type_f_emulator import WaterMeterTypeFEmulator  # noqa: E402


def _get_free_port() -> int:
    """Reserve and return an available localhost TCP port."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _wait_for_port(port: int, timeout: float = 3.0) -> None:
    """Wait until a TCP server accepts connections on localhost:port."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.2):
                return
        except OSError:
            time.sleep(0.05)
    raise TimeoutError(f"Emulator did not open port {port} within {timeout}s")


@contextmanager
def _running_emulator(emulator_cls: type[Any]) -> Iterator[tuple[Any, int]]:
    """Start an emulator in a thread and cleanly stop/join it on exit."""
    port = _get_free_port()
    emulator = emulator_cls(port=port)
    thread = threading.Thread(target=emulator.start, daemon=True)
    thread.start()
    try:
        _wait_for_port(port)
        yield emulator, port
    finally:
        emulator.stop()
        thread.join(timeout=3.0)


@pytest.mark.parametrize(
    ("emulator_cls", "model", "serial_id", "expected_states", "expected_sw"),
    [
        (
            WaterMeterTypeAEmulator,
            MeterModel.WATER_MODULE,
            12345671,
            {
                "volume": 1234567.0,
                "battery_voltage": 3.6,
                "error_flags": 0.0,
            },
            "100-10.200-01.00",
        ),
        (
            WaterMeterTypeEEmulator,
            MeterModel.WATER_METER,
            12345675,
            {
                "volume": 1234567.0,
                "flow_rate": 500.0,
                "battery_voltage": 3.6,
                "error_flags": 0.0,
            },
            "150-11.250-02.01",
        ),
        (
            WaterMeterTypeFEmulator,
            MeterModel.WATER_METER_ELECTRONIC,
            12345676,
            {
                "volume": 1234567.0,
                "flow_rate": 500.0,
                "battery_voltage": 3.6,
                "error_flags": 0.0,
            },
            "150-11.250-02.01",
        ),
        (
            WaterMeterTypeDEmulator,
            MeterModel.WATER_METER_TWO_TARIFF,
            12345674,
            {
                "temperature": 22.5,
                "volume_total": 567890.0,
                "volume_cold": 300120.0,
                "volume_hot": 267770.0,
                "flow_rate": 500.0,
                "battery_voltage": 3.6,
                "error_flags": 0.0,
            },
            "150-11.250-02.01",
        ),
        (
            HeatMeterEmulator,
            MeterModel.HEAT_METER,
            87654321,
            {
                "volume": 567890.0,
                "temp_supply": 75.5,
                "temp_return": 45.2,
                "temp_diff": 30.3,
                "energy_heat": 123.45,
                "power_heat": 581.5,
                "flow_rate": 500.0,
                "battery_voltage": 3.7,
                "error_flags": 0.0,
            },
            "060-03.008-01.11",
        ),
        (
            GasMeterEmulator,
            MeterModel.GAS_METER,
            12345678,
            {
                "gas_volume": 1234.567,
                "temperature": 18.5,
                "gas_pressure": 101.3,
                "gas_flow_rate": 2.345,
                "battery_voltage": 3.65,
                "error_flags": 264.0,
            },
            "070-02.014-00.03",
        ),
        (
            ThermoHygrometerEmulator,
            MeterModel.THERMO_HYGROMETER,
            12345679,
            {
                "temperature": 23.45,
                "humidity": 48.6,
                "battery_voltage": 3.58,
                "error_flags": 0.0,
            },
            "080-01.005-00.02",
        ),
        (
            PulseCounterLegacyEmulator,
            MeterModel.PULSE_COUNTER_LEGACY,
            12345680,
            {
                "channel_1": 12345.6789,
                "channel_2": 98765.4321,
                "error_flags": 0.0,
            },
            "402",
        ),
        (
            ElectricMeter1P1TEmulator,
            MeterModel.ELECTRIC_1P1T,
            12345681,
            {
                "energy_tariff_1": 4567.89,
                "voltage": 231.4,
                "current": 5.432,
                "active_power": 1240.0,
                "error_flags": 0.0,
            },
            "090-04.012-01.00",
        ),
    ],
    ids=[
        "water_module_id319",
        "water_meter_id439",
        "water_meter_electronic_id371",
        "water_meter_two_tariff_id370",
        "heat_meter_id420",
        "gas_meter_id435",
        "thermo_hygrometer_2byte_id387",
        "pulse_counter_legacy_8byte_id172",
        "electric_1p1t_int16_id365",
    ],
)
async def test_live_emulator_tcp_full_ha_setup(
    hass: HomeAssistant,
    socket_enabled: None,
    emulator_cls: type[Any],
    model: MeterModel,
    serial_id: int,
    expected_states: dict[str, float],
    expected_sw: str,
) -> None:
    """Verify full HA lifecycle and live polling over TCP against all 9 emulators."""
    del socket_enabled
    with _running_emulator(emulator_cls) as (_emulator, port):
        entry = make_tcp_entry(
            host="127.0.0.1",
            port=port,
            subentries=[
                make_meter_subentry(
                    model=model,
                    title="Test Meter",
                    serial_id=serial_id,
                )
            ],
        )
        entry.add_to_hass(hass)

        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
        assert entry.state is ConfigEntryState.LOADED

        subentry_id = next(iter(entry.subentries))
        coordinator = entry.runtime_data.coordinators[subentry_id]
        assert coordinator.last_update_success is True
        assert coordinator.sw_version == expected_sw

        for key, expected_val in expected_states.items():
            assert coordinator.data[key] == pytest.approx(expected_val, rel=1e-3)

        # Disabled-by-default specs must not be polled
        for desc in coordinator.spec.sensors:
            if not desc.entity_registry_enabled_default:
                assert desc.key not in coordinator.data

        # For 2-ch legacy pulse counter, Ch 3..16 should be cached unsupported!
        if model is MeterModel.PULSE_COUNTER_LEGACY:
            assert "channel_3" in coordinator.client.unsupported_keys
            assert "channel_16" in coordinator.client.unsupported_keys
            assert len(coordinator.client.unsupported_keys) == 14

        # Verify signed int16 power_factor (-0.988) when explicitly polled
        if model is MeterModel.ELECTRIC_1P1T:
            extra = await coordinator.client.async_poll(
                keys={"power_factor", "frequency"}
            )
            assert extra["power_factor"] == pytest.approx(-0.988, rel=1e-3)
            assert extra["frequency"] == pytest.approx(50.01, rel=1e-3)

        dev_reg = dr.async_get(hass)
        device = dev_reg.async_get_device_by_identifier(
            (DOMAIN, str(serial_id)), entry.entry_id
        )
        assert device is not None
        assert device.sw_version == expected_sw
        assert device.serial_number == str(serial_id)

        diag = await async_get_config_entry_diagnostics(hass, entry)
        assert diag["meters"][subentry_id]["last_update_success"] is True

        assert await hass.config_entries.async_unload(entry.entry_id)
        await hass.async_block_till_done()
        assert entry.state is ConfigEntryState.NOT_LOADED


async def test_live_emulator_via_serialx_socket_uri(
    hass: HomeAssistant,
    socket_enabled: None,
) -> None:
    """Verify serialx.open_serial_connection end-to-end via socket:// URI."""
    del socket_enabled
    with _running_emulator(WaterMeterTypeAEmulator) as (_emulator, port):
        entry = make_serial_entry(
            serial_port=f"socket://127.0.0.1:{port}",
            baudrate=9600,
            subentries=[
                make_meter_subentry(
                    model=MeterModel.WATER_MODULE,
                    title="Serialx Meter",
                    serial_id=12345671,
                )
            ],
        )
        entry.add_to_hass(hass)

        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
        assert entry.state is ConfigEntryState.LOADED

        vol_state = hass.states.get("sensor.serialx_meter_volume")
        assert vol_state is not None
        assert vol_state.state == "1234567"

        batt_state = hass.states.get("sensor.serialx_meter_battery_voltage")
        assert batt_state is not None
        assert batt_state.state == "3.6"

        assert await hass.config_entries.async_unload(entry.entry_id)
        await hass.async_block_till_done()
        assert entry.state is ConfigEntryState.NOT_LOADED


async def test_live_emulator_auto_detect_config_flow_and_reconfigure(
    hass: HomeAssistant,
    socket_enabled: None,
) -> None:
    """Exercise live auto-detection ConfigFlow, wrong serial rejection, and Reconfigure."""
    del socket_enabled
    with _running_emulator(ThermoHygrometerEmulator) as (_emu, emu_port):
        # Step 1: Choose TCP connection
        result = await hass.config_entries.flow.async_init(
            DOMAIN, context={"source": SOURCE_USER}
        )
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {"next_step_id": CONNECTION_TYPE_TCP}
        )
        assert result["type"] is FlowResultType.FORM
        assert result["step_id"] == "tcp"

        # Step 2: Wrong serial number times out cleanly on connection step
        orig_from_config = PulsarTransport.from_config

        def _fast_transport(data: Any) -> PulsarTransport:
            transport = orig_from_config(data)
            transport._timeout = 0.25
            return transport

        with patch.object(PulsarTransport, "from_config", side_effect=_fast_transport):
            result = await hass.config_entries.flow.async_configure(
                result["flow_id"],
                {
                    CONF_HOST: "127.0.0.1",
                    CONF_PORT: emu_port,
                    CONF_SERIAL_ID: 99999999,
                },
            )
        assert result["type"] is FlowResultType.FORM
        assert result["step_id"] == "tcp"
        assert result["errors"] == {"base": "cannot_connect"}

        # Correct serial auto-detects ID 387 -> creates entry directly with auto name!
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"],
            {
                CONF_HOST: "127.0.0.1",
                CONF_PORT: emu_port,
                CONF_SERIAL_ID: 12345679,
            },
        )
        assert result["type"] is FlowResultType.CREATE_ENTRY
        await hass.async_block_till_done()

        entry = hass.config_entries.async_entries(DOMAIN)[0]
        assert entry.state is ConfigEntryState.LOADED
        subentry_id = next(iter(entry.subentries))
        assert entry.subentries[subentry_id].title == "Thermo-Hygrometer 12345679"
        assert (
            entry.subentries[subentry_id].data[CONF_MODEL]
            == MeterModel.THERMO_HYGROMETER.value
        )
        assert (
            hass.states.get("sensor.thermo_hygrometer_12345679_temperature").state  # type: ignore[union-attr]
            == "23.45"
        )
        assert (
            hass.states.get("sensor.thermo_hygrometer_12345679_humidity").state  # type: ignore[union-attr]
            == "48.6"
        )

        # Direct TCP bus reconfigure (no menu step)
        rec = await hass.config_entries.flow.async_init(
            DOMAIN,
            context={"source": SOURCE_RECONFIGURE, "entry_id": entry.entry_id},
        )
        assert rec["type"] is FlowResultType.FORM
        assert rec["step_id"] == CONNECTION_TYPE_TCP
        rec = await hass.config_entries.flow.async_configure(
            rec["flow_id"],
            {CONF_HOST: "127.0.0.1", CONF_PORT: emu_port},
        )
        assert rec["type"] is FlowResultType.ABORT
        assert rec["reason"] == "reconfigure_successful"
        await hass.async_block_till_done()
        assert entry.state is ConfigEntryState.LOADED

        # Reconfigure meter subentry using MODEL_AUTO
        sub_res = await hass.config_entries.subentries.async_init(
            (entry.entry_id, SUBENTRY_TYPE_METER),
            context={"source": SOURCE_RECONFIGURE, "subentry_id": subentry_id},
        )
        sub_res = await hass.config_entries.subentries.async_configure(
            sub_res["flow_id"],
            {
                CONF_NAME: "Office Climate",
                CONF_MODEL: MODEL_AUTO,
                CONF_SERIAL_ID: 12345679,
            },
        )
        assert sub_res["type"] is FlowResultType.ABORT
        assert sub_res["reason"] == "reconfigure_successful"
        await hass.async_block_till_done()

        assert entry.subentries[subentry_id].title == "Office Climate"
        assert (
            entry.subentries[subentry_id].data[CONF_MODEL]
            == MeterModel.THERMO_HYGROMETER.value
        )
        assert await hass.config_entries.async_unload(entry.entry_id)
        await hass.async_block_till_done()
