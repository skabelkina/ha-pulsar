"""Config flow, reconfigure, and meter subentry flow for Pulsar Meters."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from homeassistant.config_entries import (
    SOURCE_RECONFIGURE,
    ConfigEntry,
    ConfigEntryState,
    ConfigFlow,
    ConfigFlowResult,
    ConfigSubentry,
    ConfigSubentryData,
    ConfigSubentryFlow,
    SubentryFlowResult,
)
from homeassistant.const import CONF_HOST, CONF_NAME, CONF_PORT
from homeassistant.core import callback
from homeassistant.helpers import config_validation as cv, selector
import serialx
import voluptuous as vol

from .const import (
    CONF_BAUDRATE,
    CONF_CONNECTION_TYPE,
    CONF_SCAN_INTERVAL,
    CONF_SERIAL_ID,
    CONF_SERIAL_PORT,
    CONF_TYPE,
    CONNECTION_TYPE_SERIAL,
    CONNECTION_TYPE_TCP,
    DEFAULT_BAUDRATE,
    DEFAULT_SCAN_INTERVAL_SECONDS,
    DEFAULT_TCP_PORT,
    DOMAIN,
    MAX_SCAN_INTERVAL_SECONDS,
    MAX_SERIAL_ID,
    MIN_SCAN_INTERVAL_SECONDS,
    MIN_SERIAL_ID,
    SUBENTRY_TYPE_METER,
    SUPPORTED_BAUDRATES,
)
from .device_specs import DeviceType, get_device_metadata
from .exceptions import PulsarConnectionError, PulsarError
from .pulsardevice import PulsarDevice
from .transport import PulsarTransport


async def _async_list_serial_ports() -> list[tuple[str, str]]:
    """List local serial ports via serialx (preferring persistent by-id paths)."""
    try:
        discovered = await serialx.async_list_serial_ports()
    except OSError:
        return []

    ports: list[tuple[str, str]] = []
    for port in discovered:
        device = str(port.device)
        details = port.manufacturer or port.product or "serial"
        label = (
            f"{device} ({details}, s/n: {port.serial_number})"
            if port.serial_number
            else f"{device} ({details})"
        )
        ports.append((device, label))
    return ports


def _serial_schema(
    ports: list[tuple[str, str]],
    *,
    default_port: str | None = None,
    default_baudrate: int = DEFAULT_BAUDRATE,
    default_scan_interval: int = DEFAULT_SCAN_INTERVAL_SECONDS,
) -> vol.Schema:
    """Build schema for serial port configuration."""
    port_field: Any = (
        selector.SelectSelector(
            selector.SelectSelectorConfig(
                options=[
                    selector.SelectOptionDict(value=dev, label=label)
                    for dev, label in ports
                ],
                custom_value=True,
                mode=selector.SelectSelectorMode.DROPDOWN,
            )
        )
        if ports
        else cv.string
    )
    baud_selector = selector.SelectSelector(
        selector.SelectSelectorConfig(
            options=[str(rate) for rate in SUPPORTED_BAUDRATES],
            mode=selector.SelectSelectorMode.DROPDOWN,
        )
    )
    port_key = (
        vol.Required(CONF_SERIAL_PORT, default=default_port)
        if default_port
        else vol.Required(CONF_SERIAL_PORT)
    )
    return vol.Schema(
        {
            port_key: port_field,
            vol.Required(CONF_BAUDRATE, default=str(default_baudrate)): baud_selector,
            vol.Required(CONF_SCAN_INTERVAL, default=default_scan_interval): vol.All(
                vol.Coerce(int),
                vol.Range(min=MIN_SCAN_INTERVAL_SECONDS, max=MAX_SCAN_INTERVAL_SECONDS),
            ),
        }
    )


def _tcp_schema(
    *,
    default_host: str | None = None,
    default_port: int = DEFAULT_TCP_PORT,
    default_scan_interval: int = DEFAULT_SCAN_INTERVAL_SECONDS,
) -> vol.Schema:
    """Build schema for TCP-to-RS485 gateway configuration."""
    host_key = (
        vol.Required(CONF_HOST, default=default_host)
        if default_host
        else vol.Required(CONF_HOST)
    )
    return vol.Schema(
        {
            host_key: cv.string,
            vol.Required(CONF_PORT, default=default_port): vol.All(
                vol.Coerce(int), vol.Range(min=1, max=65535)
            ),
            vol.Required(CONF_SCAN_INTERVAL, default=default_scan_interval): vol.All(
                vol.Coerce(int),
                vol.Range(min=MIN_SCAN_INTERVAL_SECONDS, max=MAX_SCAN_INTERVAL_SECONDS),
            ),
        }
    )


def _meter_schema(
    *,
    default_name: str | None = None,
    default_type: str = DeviceType.WATER_TYPE_A.value,
    default_serial_id: int | None = None,
) -> vol.Schema:
    """Build schema for adding or reconfiguring a Pulsar meter."""
    name_key = (
        vol.Required(CONF_NAME, default=default_name)
        if default_name is not None
        else vol.Required(CONF_NAME)
    )
    serial_key = (
        vol.Required(CONF_SERIAL_ID, default=default_serial_id)
        if default_serial_id is not None
        else vol.Required(CONF_SERIAL_ID)
    )
    return vol.Schema(
        {
            name_key: cv.string,
            vol.Required(CONF_TYPE, default=default_type): selector.SelectSelector(
                selector.SelectSelectorConfig(
                    options=[device_type.value for device_type in DeviceType],
                    mode=selector.SelectSelectorMode.DROPDOWN,
                    translation_key="device_type",
                )
            ),
            serial_key: selector.NumberSelector(
                selector.NumberSelectorConfig(
                    min=MIN_SERIAL_ID,
                    max=MAX_SERIAL_ID,
                    step=1,
                    mode=selector.NumberSelectorMode.BOX,
                )
            ),
        }
    )


def _validate_meter_fields(
    user_input: Mapping[str, Any],
) -> tuple[str, DeviceType, int, dict[str, str]]:
    """Validate meter form input and return ``(name, device_type, serial_id, errors)``."""
    errors: dict[str, str] = {}
    name = str(user_input.get(CONF_NAME, "")).strip()
    if not name:
        errors[CONF_NAME] = "invalid_name"

    device_type = DeviceType(user_input[CONF_TYPE])

    raw_serial = user_input.get(CONF_SERIAL_ID)
    try:
        serial_id = int(raw_serial)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        serial_id = 0
        errors[CONF_SERIAL_ID] = "invalid_serial_id"
    else:
        if not (MIN_SERIAL_ID <= serial_id <= MAX_SERIAL_ID):
            errors[CONF_SERIAL_ID] = "invalid_serial_id"

    return name, device_type, serial_id, errors


class PulsarConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle config flow and reconfigure flow for Pulsar Meters."""

    VERSION = 2

    def __init__(self) -> None:
        """Initialize config flow state."""
        self._bus_data: dict[str, Any] = {}
        self._bus_title: str = ""
        self._bus_unique_id: str = ""

    @classmethod
    @callback
    def async_get_supported_subentry_types(
        cls, config_entry: ConfigEntry
    ) -> dict[str, type[ConfigSubentryFlow]]:
        """Return subentry flows supported by Pulsar Meters."""
        del config_entry
        return {SUBENTRY_TYPE_METER: MeterSubentryFlowHandler}

    def _is_unique_id_taken_by_other(
        self, unique_id: str, exclude_entry_id: str | None = None
    ) -> bool:
        """Return True if another config entry already uses ``unique_id``."""
        return any(
            entry.unique_id == unique_id and entry.entry_id != exclude_entry_id
            for entry in self._async_current_entries()
        )

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Choose serial port or TCP gateway connection."""
        del user_input
        return self.async_show_menu(
            step_id="user",
            menu_options=[CONNECTION_TYPE_SERIAL, CONNECTION_TYPE_TCP],
        )

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Reconfigure an existing bus connection."""
        del user_input
        return self.async_show_menu(
            step_id="user",
            menu_options=[CONNECTION_TYPE_SERIAL, CONNECTION_TYPE_TCP],
        )

    async def async_step_serial(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Configure a local or proxy serial port connection."""
        errors: dict[str, str] = {}
        is_reconfigure = self.source == SOURCE_RECONFIGURE
        reconfigure_entry = self._get_reconfigure_entry() if is_reconfigure else None

        if user_input is not None:
            serial_port = str(user_input[CONF_SERIAL_PORT]).strip()
            baudrate = int(user_input[CONF_BAUDRATE])
            scan_interval = int(user_input[CONF_SCAN_INTERVAL])

            if not serial_port:
                errors[CONF_SERIAL_PORT] = "invalid_serial_port"
            else:
                bus_data: dict[str, Any] = {
                    CONF_CONNECTION_TYPE: CONNECTION_TYPE_SERIAL,
                    CONF_SERIAL_PORT: serial_port,
                    CONF_BAUDRATE: baudrate,
                    CONF_SCAN_INTERVAL: scan_interval,
                }
                unique_id = f"serial:{serial_port}"

                if is_reconfigure and reconfigure_entry is not None:
                    if self._is_unique_id_taken_by_other(
                        unique_id, exclude_entry_id=reconfigure_entry.entry_id
                    ):
                        return self.async_abort(reason="already_configured")
                else:
                    await self.async_set_unique_id(unique_id)
                    self._abort_if_unique_id_configured()

                transport = PulsarTransport.from_config(bus_data)
                try:
                    await transport.async_test_connection()
                except PulsarConnectionError:
                    errors["base"] = "cannot_connect"
                finally:
                    await transport.async_close()

                if not errors:
                    title = f"Pulsar ({serial_port})"
                    if is_reconfigure and reconfigure_entry is not None:
                        return self.async_update_reload_and_abort(
                            reconfigure_entry,
                            unique_id=unique_id,
                            title=title,
                            data=bus_data,
                        )
                    self._bus_data = bus_data
                    self._bus_title = title
                    self._bus_unique_id = unique_id
                    return await self.async_step_meter()

        ports = await _async_list_serial_ports()
        defaults = reconfigure_entry.data if reconfigure_entry is not None else {}
        return self.async_show_form(
            step_id="serial",
            data_schema=_serial_schema(
                ports,
                default_port=defaults.get(CONF_SERIAL_PORT),
                default_baudrate=int(defaults.get(CONF_BAUDRATE, DEFAULT_BAUDRATE)),
                default_scan_interval=int(
                    defaults.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL_SECONDS)
                ),
            ),
            errors=errors,
        )

    async def async_step_tcp(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Configure a TCP-to-RS485 gateway connection."""
        errors: dict[str, str] = {}
        is_reconfigure = self.source == SOURCE_RECONFIGURE
        reconfigure_entry = self._get_reconfigure_entry() if is_reconfigure else None

        if user_input is not None:
            host = str(user_input[CONF_HOST]).strip()
            port = int(user_input[CONF_PORT])
            scan_interval = int(user_input[CONF_SCAN_INTERVAL])

            if not host:
                errors[CONF_HOST] = "invalid_host"
            else:
                bus_data: dict[str, Any] = {
                    CONF_CONNECTION_TYPE: CONNECTION_TYPE_TCP,
                    CONF_HOST: host,
                    CONF_PORT: port,
                    CONF_SCAN_INTERVAL: scan_interval,
                }
                unique_id = f"tcp:{host.lower()}:{port}"

                if is_reconfigure and reconfigure_entry is not None:
                    if self._is_unique_id_taken_by_other(
                        unique_id, exclude_entry_id=reconfigure_entry.entry_id
                    ):
                        return self.async_abort(reason="already_configured")
                else:
                    await self.async_set_unique_id(unique_id)
                    self._abort_if_unique_id_configured()

                transport = PulsarTransport.from_config(bus_data)
                try:
                    await transport.async_test_connection()
                except PulsarConnectionError:
                    errors["base"] = "cannot_connect"
                finally:
                    await transport.async_close()

                if not errors:
                    title = f"Pulsar ({host}:{port})"
                    if is_reconfigure and reconfigure_entry is not None:
                        return self.async_update_reload_and_abort(
                            reconfigure_entry,
                            unique_id=unique_id,
                            title=title,
                            data=bus_data,
                        )
                    self._bus_data = bus_data
                    self._bus_title = title
                    self._bus_unique_id = unique_id
                    return await self.async_step_meter()

        defaults = reconfigure_entry.data if reconfigure_entry is not None else {}
        return self.async_show_form(
            step_id="tcp",
            data_schema=_tcp_schema(
                default_host=defaults.get(CONF_HOST),
                default_port=int(defaults.get(CONF_PORT, DEFAULT_TCP_PORT)),
                default_scan_interval=int(
                    defaults.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL_SECONDS)
                ),
            ),
            errors=errors,
        )

    async def async_step_meter(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Configure the initial Pulsar meter on this RS-485 bus."""
        errors: dict[str, str] = {}

        if user_input is not None:
            name, device_type, serial_id, errors = _validate_meter_fields(user_input)
            if not errors:
                metadata = get_device_metadata(device_type)
                transport = PulsarTransport.from_config(self._bus_data)
                device = PulsarDevice(
                    transport=transport,
                    metadata=metadata,
                    name=name,
                    serial_number=serial_id,
                )
                try:
                    await device.async_probe()
                except PulsarError:
                    errors["base"] = "cannot_connect"
                finally:
                    await transport.async_close()

            if not errors:
                subentry = ConfigSubentryData(
                    data={
                        CONF_TYPE: device_type.value,
                        CONF_SERIAL_ID: serial_id,
                    },
                    subentry_type=SUBENTRY_TYPE_METER,
                    title=name,
                    unique_id=str(serial_id),
                )
                return self.async_create_entry(
                    title=self._bus_title,
                    data=self._bus_data,
                    subentries=[subentry],
                )

        return self.async_show_form(
            step_id="meter",
            data_schema=_meter_schema(
                default_name=user_input.get(CONF_NAME) if user_input else None,
                default_type=(
                    user_input[CONF_TYPE]
                    if user_input and CONF_TYPE in user_input
                    else DeviceType.WATER_TYPE_A.value
                ),
                default_serial_id=(
                    int(user_input[CONF_SERIAL_ID])
                    if user_input and user_input.get(CONF_SERIAL_ID)
                    else None
                ),
            ),
            errors=errors,
        )


class MeterSubentryFlowHandler(ConfigSubentryFlow):
    """Handle adding and reconfiguring Pulsar meters on an existing bus."""

    def _check_duplicates(
        self,
        entry: ConfigEntry,
        *,
        name: str,
        serial_id: int,
        exclude_subentry_id: str | None = None,
    ) -> dict[str, str]:
        """Check for duplicate meter names or serial numbers on the same bus."""
        for sub_id, sub in entry.subentries.items():
            if sub.subentry_type != SUBENTRY_TYPE_METER:
                continue
            if exclude_subentry_id and sub_id == exclude_subentry_id:
                continue
            if int(sub.data[CONF_SERIAL_ID]) == serial_id:
                return {"base": "address_already_configured"}
            if sub.title == name:
                return {"base": "name_already_exists"}
        return {}

    async def _async_validate_and_probe(
        self,
        entry: ConfigEntry,
        user_input: Mapping[str, Any],
        *,
        exclude_subentry_id: str | None = None,
    ) -> tuple[str, DeviceType, int, dict[str, str]]:
        """Validate form input, check bus duplicates, and probe the meter."""
        name, device_type, serial_id, errors = _validate_meter_fields(user_input)
        if errors:
            return name, device_type, serial_id, errors

        dup_errors = self._check_duplicates(
            entry,
            name=name,
            serial_id=serial_id,
            exclude_subentry_id=exclude_subentry_id,
        )
        if dup_errors:
            return name, device_type, serial_id, dup_errors

        metadata = get_device_metadata(device_type)
        device = PulsarDevice(
            transport=entry.runtime_data.transport,
            metadata=metadata,
            name=name,
            serial_number=serial_id,
        )
        try:
            await device.async_probe()
        except PulsarError:
            return name, device_type, serial_id, {"base": "cannot_connect"}

        return name, device_type, serial_id, {}

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        """Add a new Pulsar meter subentry to the RS-485 bus."""
        entry = self._get_entry()
        if entry.state is not ConfigEntryState.LOADED:
            return self.async_abort(reason="entry_not_loaded")

        errors: dict[str, str] = {}
        if user_input is not None:
            name, device_type, serial_id, errors = await self._async_validate_and_probe(
                entry, user_input
            )
            if not errors:
                return self.async_create_entry(
                    title=name,
                    data={
                        CONF_TYPE: device_type.value,
                        CONF_SERIAL_ID: serial_id,
                    },
                    unique_id=str(serial_id),
                )

        return self.async_show_form(
            step_id="user",
            data_schema=_meter_schema(
                default_name=user_input.get(CONF_NAME) if user_input else None,
                default_type=(
                    user_input[CONF_TYPE]
                    if user_input and CONF_TYPE in user_input
                    else DeviceType.WATER_TYPE_A.value
                ),
                default_serial_id=(
                    int(user_input[CONF_SERIAL_ID])
                    if user_input and user_input.get(CONF_SERIAL_ID)
                    else None
                ),
            ),
            errors=errors,
        )

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        """Reconfigure an existing Pulsar meter subentry."""
        entry = self._get_entry()
        if entry.state is not ConfigEntryState.LOADED:
            return self.async_abort(reason="entry_not_loaded")

        subentry: ConfigSubentry = self._get_reconfigure_subentry()
        errors: dict[str, str] = {}

        if user_input is not None:
            name, device_type, serial_id, errors = await self._async_validate_and_probe(
                entry, user_input, exclude_subentry_id=subentry.subentry_id
            )
            if not errors:
                return self.async_update_and_abort(
                    entry,
                    subentry,
                    unique_id=str(serial_id),
                    title=name,
                    data={
                        CONF_TYPE: device_type.value,
                        CONF_SERIAL_ID: serial_id,
                    },
                )

        return self.async_show_form(
            step_id="reconfigure",
            data_schema=_meter_schema(
                default_name=subentry.title,
                default_type=str(subentry.data[CONF_TYPE]),
                default_serial_id=int(subentry.data[CONF_SERIAL_ID]),
            ),
            errors=errors,
        )
