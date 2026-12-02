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
    CONF_BAUDRATE,
    CONF_SCAN_INTERVAL,
    CONF_SERIAL_ID,
    CONF_SERIAL_PORT,
    CONF_TYPE,
    CONNECTION_TYPE_SERIAL,
    CONNECTION_TYPE_TCP,
    DOMAIN,
    SUBENTRY_TYPE_METER,
)
from custom_components.pulsar.device_specs import DeviceType
from custom_components.pulsar.diagnostics import async_get_config_entry_diagnostics
from custom_components.pulsar.transport import PulsarTransport
from tests.conftest import make_meter_subentry, make_serial_entry, make_tcp_entry

EMULATORS_DIR = str(Path(__file__).resolve().parent.parent / "emulators")
if EMULATORS_DIR not in sys.path:
    sys.path.insert(0, EMULATORS_DIR)

from heat_meter_emulator import HeatMeterEmulator  # noqa: E402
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
    ("emulator_cls", "device_type", "serial_id", "expected_states", "expected_sw"),
    [
        (
            WaterMeterTypeAEmulator,
            DeviceType.WATER_TYPE_A,
            12345671,
            {
                "volume": 1234567.0,
                "battery_voltage": 3.6,
                "temperature": 22.0,
                "error_flags": 0.0,
            },
            "200",
        ),
        (
            WaterMeterTypeEEmulator,
            DeviceType.WATER_TYPE_B,
            12345675,
            {
                "volume": 1234567.0,
                "flow_rate": 500.0,
                "battery_voltage": 3.6,
                "operating_time": 8760.0,
                "error_flags": 0.0,
            },
            "250",
        ),
        (
            WaterMeterTypeFEmulator,
            DeviceType.WATER_TYPE_C,
            12345676,
            {
                "volume": 1234567.0,
                "flow_rate": 500.0,
                "battery_voltage": 3.6,
                "error_flags": 0.0,
            },
            "250",
        ),
        (
            WaterMeterTypeDEmulator,
            DeviceType.WATER_TYPE_E,
            12345674,
            {
                "temperature": 22.5,
                "volume_total": 567890.0,
                "volume_cold": 300120.0,
                "volume_hot": 267770.0,
                "flow_rate": 500.0,
                "battery_voltage": 3.6,
                "operating_time": 8760.0,
                "error_flags": 0.0,
            },
            "250",
        ),
        (
            HeatMeterEmulator,
            DeviceType.HEAT_TYPE_A,
            87654321,
            {
                "volume_supply": 567890.0,
                "volume_return": 565120.0,
                "temp_supply": 75.5,
                "temp_return": 45.2,
                "temp_diff": 30.3,
                "environment_temp": 20.0,
                "energy_heat": 123.45,
                "power_heat": 581.5,
                "flow_rate": 500.0,
                "pressure_supply": 500.0,
                "pressure_return": 400.0,
                "battery_voltage": 3.7,
                "operating_time": 8760.0,
                "error_flags": 0.0,
            },
            "250",
        ),
    ],
    ids=[
        "water_type_a_pulse_module",
        "water_type_b_ultrasonic",
        "water_type_c_electronic_type1",
        "water_type_e_two_tariff",
        "heat_type_a_apartment",
    ],
)
async def test_live_emulator_tcp_full_ha_setup(
    hass: HomeAssistant,
    socket_enabled: None,
    emulator_cls: type[Any],
    device_type: DeviceType,
    serial_id: int,
    expected_states: dict[str, float],
    expected_sw: str,
) -> None:
    """Verify full HA lifecycle and live polling over TCP against each emulator."""
    del socket_enabled
    with _running_emulator(emulator_cls) as (_emulator, port):
        entry = make_tcp_entry(
            host="127.0.0.1",
            port=port,
            subentries=[
                make_meter_subentry(
                    device_type=device_type,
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

        # Check all expected polled readings and HA entity states
        for key, expected_val in expected_states.items():
            assert coordinator.data[key] == pytest.approx(expected_val, rel=1e-3)

        # Disabled-by-default specs must not be polled
        for spec in coordinator.device.metadata.data_specs:
            if not spec.enabled_default:
                assert spec.key not in coordinator.data

        # Verify device registry metadata
        dev_reg = dr.async_get(hass)
        device = dev_reg.async_get_device_by_identifier(
            (DOMAIN, str(serial_id)), entry.entry_id
        )
        assert device is not None
        assert device.sw_version == expected_sw
        assert device.serial_number == str(serial_id)

        # Verify diagnostics works cleanly on real data (including real datetime)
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
                    device_type=DeviceType.WATER_TYPE_A,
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

        temp_state = hass.states.get("sensor.serialx_meter_temperature")
        assert temp_state is not None
        assert temp_state.state == "22"

        assert await hass.config_entries.async_unload(entry.entry_id)
        await hass.async_block_till_done()
        assert entry.state is ConfigEntryState.NOT_LOADED


async def test_live_emulator_config_flow_reconfigure_and_wrong_address(
    hass: HomeAssistant,
    socket_enabled: None,
) -> None:
    """Exercise real ConfigFlow, wrong serial probe rejection, and Reconfigure."""
    del socket_enabled
    with _running_emulator(WaterMeterTypeAEmulator) as (_w_emu, water_port):
        # Step 1: Start user config flow -> TCP
        result = await hass.config_entries.flow.async_init(
            DOMAIN, context={"source": SOURCE_USER}
        )
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {"next_step_id": CONNECTION_TYPE_TCP}
        )
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"],
            {CONF_HOST: "127.0.0.1", CONF_PORT: water_port, CONF_SCAN_INTERVAL: 60},
        )
        assert result["type"] is FlowResultType.FORM
        assert result["step_id"] == "meter"

        # Step 2: Wrong serial number should fail live probe cleanly
        orig_from_config = PulsarTransport.from_config

        def _fast_transport(data: Any) -> PulsarTransport:
            transport = orig_from_config(data)
            transport._timeout = 0.25
            return transport

        with patch.object(PulsarTransport, "from_config", side_effect=_fast_transport):
            result = await hass.config_entries.flow.async_configure(
                result["flow_id"],
                {
                    CONF_NAME: "Wrong Serial",
                    CONF_TYPE: DeviceType.WATER_TYPE_A.value,
                    CONF_SERIAL_ID: 99999999,
                },
            )
        assert result["type"] is FlowResultType.FORM
        assert result["errors"] == {"base": "cannot_connect"}

        # Step 3: Correct serial number succeeds and sets up entry
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"],
            {
                CONF_NAME: "Live Water",
                CONF_TYPE: DeviceType.WATER_TYPE_A.value,
                CONF_SERIAL_ID: 12345671,
            },
        )
        assert result["type"] is FlowResultType.CREATE_ENTRY
        await hass.async_block_till_done()

        entry = hass.config_entries.async_entries(DOMAIN)[0]
        assert entry.state is ConfigEntryState.LOADED
        assert hass.states.get("sensor.live_water_volume").state == "1234567"  # type: ignore[union-attr]

        # Step 4: Reconfigure bus from TCP to serialx socket:// URI on the same water emulator
        rec = await hass.config_entries.flow.async_init(
            DOMAIN,
            context={"source": SOURCE_RECONFIGURE, "entry_id": entry.entry_id},
        )
        rec = await hass.config_entries.flow.async_configure(
            rec["flow_id"], {"next_step_id": CONNECTION_TYPE_SERIAL}
        )
        rec = await hass.config_entries.flow.async_configure(
            rec["flow_id"],
            {
                CONF_SERIAL_PORT: f"socket://127.0.0.1:{water_port}",
                CONF_BAUDRATE: "9600",
                CONF_SCAN_INTERVAL: 30,
            },
        )
        assert rec["type"] is FlowResultType.ABORT
        assert rec["reason"] == "reconfigure_successful"
        await hass.async_block_till_done()
        assert entry.state is ConfigEntryState.LOADED
        assert hass.states.get("sensor.live_water_volume").state == "1234567"  # type: ignore[union-attr]

        # Step 5: Reconfigure meter subentry name live on the loaded entry
        subentry_id = next(iter(entry.subentries))
        sub_res = await hass.config_entries.subentries.async_init(
            (entry.entry_id, SUBENTRY_TYPE_METER),
            context={"source": SOURCE_RECONFIGURE, "subentry_id": subentry_id},
        )
        sub_res = await hass.config_entries.subentries.async_configure(
            sub_res["flow_id"],
            {
                CONF_NAME: "Live Water Renamed",
                CONF_TYPE: DeviceType.WATER_TYPE_A.value,
                CONF_SERIAL_ID: 12345671,
            },
        )
        assert sub_res["type"] is FlowResultType.ABORT
        assert sub_res["reason"] == "reconfigure_successful"
        await hass.async_block_till_done()

        assert entry.subentries[subentry_id].title == "Live Water Renamed"
        assert await hass.config_entries.async_unload(entry.entry_id)
        await hass.async_block_till_done()
