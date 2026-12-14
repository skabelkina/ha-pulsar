"""Config flow, reconfigure, and auto-detecting meter subentry flow for Pulsar Meters."""

from __future__ import annotations

from collections.abc import AsyncIterator, Mapping
from contextlib import asynccontextmanager
from typing import Any
from urllib.parse import parse_qs, urlparse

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
from homeassistant.data_entry_flow import section
from homeassistant.helpers import selector
import voluptuous as vol

from .client import DetectionResult, PulsarClient
from .const import (
    CONF_BAUDRATE,
    CONF_CONNECTION_TYPE,
    CONF_MODEL,
    CONF_SERIAL_ID,
    CONF_SERIAL_PORT,
    CONNECTION_TYPE_SERIAL,
    CONNECTION_TYPE_TCP,
    DEFAULT_BAUDRATE,
    DEFAULT_TCP_PORT,
    DOMAIN,
    MAX_SERIAL_ID,
    MIN_SERIAL_ID,
    MODEL_AUTO,
    SUBENTRY_TYPE_METER,
    SUPPORTED_BAUDRATES,
)
from .device_specs import MeterModel, async_get_model_name, get_meter_spec
from .exceptions import PulsarConnectionError, PulsarError
from .transport import PulsarTransport

SECTION_MORE_OPTIONS = "more_options"

_BAUDRATE_SELECTOR = selector.SelectSelector(
    selector.SelectSelectorConfig(
        options=[str(rate) for rate in SUPPORTED_BAUDRATES],
        mode=selector.SelectSelectorMode.DROPDOWN,
    )
)
_PORT_SELECTOR = vol.All(
    selector.NumberSelector(
        selector.NumberSelectorConfig(
            min=1, max=65535, step=1, mode=selector.NumberSelectorMode.BOX
        )
    ),
    vol.Coerce(int),
)
_SERIAL_ID_SELECTOR = vol.All(
    selector.NumberSelector(
        selector.NumberSelectorConfig(
            min=MIN_SERIAL_ID,
            max=MAX_SERIAL_ID,
            step=1,
            mode=selector.NumberSelectorMode.BOX,
        )
    ),
    vol.Coerce(int),
)
_MODEL_OPTIONS = [model.value for model in MeterModel]
_MODEL_PICKER_SELECTOR = selector.SelectSelector(
    selector.SelectSelectorConfig(
        options=_MODEL_OPTIONS,
        mode=selector.SelectSelectorMode.DROPDOWN,
        translation_key="meter_model",
    )
)
_MODEL_RECONFIGURE_SELECTOR = selector.SelectSelector(
    selector.SelectSelectorConfig(
        options=[MODEL_AUTO, *_MODEL_OPTIONS],
        mode=selector.SelectSelectorMode.DROPDOWN,
        translation_key="meter_model",
    )
)

_SERIAL_MORE_OPTIONS_SECTION = section(
    vol.Schema(
        {
            vol.Required(
                CONF_BAUDRATE, default=str(DEFAULT_BAUDRATE)
            ): _BAUDRATE_SELECTOR,
        }
    ),
    {"collapsed": True},
)

TCP_BUS_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_HOST): selector.TextSelector(),
        vol.Required(CONF_PORT, default=DEFAULT_TCP_PORT): _PORT_SELECTOR,
    }
)
SERIAL_BUS_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_SERIAL_PORT): selector.SerialPortSelector(),
        vol.Required(SECTION_MORE_OPTIONS): _SERIAL_MORE_OPTIONS_SECTION,
    }
)

TCP_SETUP_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_HOST): selector.TextSelector(),
        vol.Required(CONF_PORT, default=DEFAULT_TCP_PORT): _PORT_SELECTOR,
        vol.Required(CONF_SERIAL_ID): _SERIAL_ID_SELECTOR,
    }
)
SERIAL_SETUP_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_SERIAL_PORT): selector.SerialPortSelector(),
        vol.Required(CONF_SERIAL_ID): _SERIAL_ID_SELECTOR,
        vol.Required(SECTION_MORE_OPTIONS): _SERIAL_MORE_OPTIONS_SECTION,
    }
)

METER_SERIAL_SCHEMA = vol.Schema({vol.Required(CONF_SERIAL_ID): _SERIAL_ID_SELECTOR})

METER_MODEL_SCHEMA = vol.Schema(
    {
        vol.Required(
            CONF_MODEL, default=MeterModel.WATER_METER.value
        ): _MODEL_PICKER_SELECTOR,
    }
)

METER_RECONFIGURE_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_NAME): selector.TextSelector(),
        vol.Required(CONF_MODEL): _MODEL_RECONFIGURE_SELECTOR,
        vol.Required(CONF_SERIAL_ID): _SERIAL_ID_SELECTOR,
    }
)


def _format_serial_endpoint(serial_port: str) -> str:
    """Return a concise display label for a local serial path or ESPHome URI."""
    if serial_port.startswith(("esphome://", "esphome-hass://")):
        parsed = urlparse(serial_port)
        query = parse_qs(parsed.query)
        port_name = (query.get("port_name") or query.get("port") or [None])[
            0
        ] or parsed.path.lstrip("/")
        host = parsed.hostname or ""
        if host and port_name:
            return f"ESPHome {host} ({port_name})"
        if port_name:
            return f"ESPHome ({port_name})"
        if host:
            return f"ESPHome ({host})"
        return "ESPHome"
    return serial_port


def _bus_title(
    connection_type: str,
    *,
    serial_port: str | None = None,
    host: str | None = None,
    port: int | None = None,
) -> str:
    """Build a human-readable config entry title for an RS-485 bus."""
    if connection_type == CONNECTION_TYPE_SERIAL and serial_port:
        return f"Pulsar ({_format_serial_endpoint(serial_port)})"
    return f"Pulsar ({host}:{port})"


def _default_meter_name(serial_id: int, model_name: str | None) -> str:
    """Build a clean automatic meter name from a localized model name and serial."""
    if not model_name:
        return f"Pulsar {serial_id}"
    short_model = model_name.split(" (", 1)[0]
    return f"{short_model} {serial_id}"


def _validate_name(user_input: Mapping[str, Any]) -> tuple[str, dict[str, str]]:
    """Validate and strip meter name."""
    name = str(user_input.get(CONF_NAME, "")).strip()
    if not name:
        return "", {CONF_NAME: "invalid_name"}
    return name, {}


def _validate_serial_id(user_input: Mapping[str, Any]) -> tuple[int, dict[str, str]]:
    """Validate meter serial number (RS-485 BCD address)."""
    raw_serial = user_input.get(CONF_SERIAL_ID)
    try:
        serial_id = int(raw_serial)  # type: ignore[arg-type]
    except TypeError, ValueError:
        return 0, {CONF_SERIAL_ID: "invalid_serial_id"}
    if not (MIN_SERIAL_ID <= serial_id <= MAX_SERIAL_ID):
        return 0, {CONF_SERIAL_ID: "invalid_serial_id"}
    return serial_id, {}


def _parse_bus_input(
    connection_type: str, user_input: Mapping[str, Any]
) -> tuple[dict[str, Any], str, str, dict[str, str]]:
    """Parse connection form input into ``(bus_data, unique_id, title, errors)``."""
    if connection_type == CONNECTION_TYPE_SERIAL:
        serial_port = str(user_input[CONF_SERIAL_PORT]).strip()
        if not serial_port:
            return {}, "", "", {CONF_SERIAL_PORT: "invalid_serial_port"}
        more_options = user_input.get(SECTION_MORE_OPTIONS, {})
        baudrate = int(more_options.get(CONF_BAUDRATE, DEFAULT_BAUDRATE))
        bus_data: dict[str, Any] = {
            CONF_CONNECTION_TYPE: CONNECTION_TYPE_SERIAL,
            CONF_SERIAL_PORT: serial_port,
            CONF_BAUDRATE: baudrate,
        }
        return (
            bus_data,
            f"serial:{serial_port}",
            _bus_title(CONNECTION_TYPE_SERIAL, serial_port=serial_port),
            {},
        )

    host = str(user_input[CONF_HOST]).strip()
    if not host:
        return {}, "", "", {CONF_HOST: "invalid_host"}
    port = int(user_input[CONF_PORT])
    bus_data = {
        CONF_CONNECTION_TYPE: CONNECTION_TYPE_TCP,
        CONF_HOST: host,
        CONF_PORT: port,
    }
    return (
        bus_data,
        f"tcp:{host.lower()}:{port}",
        _bus_title(CONNECTION_TYPE_TCP, host=host, port=port),
        {},
    )


def _format_detection_info(result: DetectionResult) -> str:
    """Format a language-neutral detection summary for the manual model fallback step."""
    if result.device_id is None:
        return "—"
    if result.unsupported_reason:
        return f"ID {result.device_id} ({result.unsupported_reason})"
    return f"ID {result.device_id}"


@asynccontextmanager
async def _temporary_transport(
    bus_data: Mapping[str, Any],
) -> AsyncIterator[PulsarTransport]:
    """Create a temporary transport and guarantee it is closed on exit."""
    transport = PulsarTransport.from_config(bus_data)
    try:
        yield transport
    finally:
        await transport.async_close()


async def _async_test_transport(
    bus_data: Mapping[str, Any],
    *,
    reconfigure_entry: ConfigEntry | None = None,
) -> None:
    """Test bus connectivity, releasing an active transport on reconfigure first."""
    if (
        reconfigure_entry is not None
        and reconfigure_entry.state is ConfigEntryState.LOADED
        and hasattr(reconfigure_entry, "runtime_data")
        and reconfigure_entry.runtime_data is not None
    ):
        await reconfigure_entry.runtime_data.transport.async_close()

    async with _temporary_transport(bus_data) as transport:
        await transport.async_test_connection()


async def _async_detect_meter(
    transport: PulsarTransport,
    *,
    serial_id: int,
    name: str | None = None,
) -> tuple[DetectionResult | None, dict[str, str]]:
    """Query parameter 0x0000 on ``transport`` to auto-detect a meter model."""
    client = PulsarClient(transport=transport, serial_number=serial_id, name=name)
    try:
        return await client.async_detect_device(), {}
    except PulsarError:
        return None, {"base": "cannot_connect"}


async def _async_probe_meter(
    transport: PulsarTransport,
    *,
    name: str,
    serial_id: int,
    model: MeterModel,
) -> dict[str, str]:
    """Verify that a meter with explicit ``model`` responds on ``transport``."""
    client = PulsarClient(
        transport=transport,
        serial_number=serial_id,
        spec=get_meter_spec(model),
        name=name,
    )
    try:
        await client.async_probe()
    except PulsarError:
        return {"base": "cannot_connect"}
    return {}


class _ModelFallbackMixin:
    """Shared pending-detection state for the manual meter_model fallback step."""

    _pending_serial_id: int = 0
    _pending_detection: DetectionResult

    def _set_pending_detection(
        self, serial_id: int, detection: DetectionResult
    ) -> None:
        """Store serial number and detection result for the fallback picker."""
        self._pending_serial_id = serial_id
        self._pending_detection = detection

    def _model_picker_placeholders(self) -> dict[str, str]:
        """Build description placeholders for the manual meter_model step."""
        return {
            "serial_id": str(self._pending_serial_id),
            "detected_info": _format_detection_info(self._pending_detection),
        }

    def _initial_model_picker_errors(self) -> dict[str, str]:
        """Return initial warning error when an unsupported non-PulsarM ID was seen."""
        if self._pending_detection.unsupported_reason:
            return {"base": "unsupported_device"}
        return {}


class PulsarConfigFlow(_ModelFallbackMixin, ConfigFlow, domain=DOMAIN):
    """Handle 2-step config flow and direct bus reconfigure for Pulsar Meters."""

    VERSION = 3

    def __init__(self) -> None:
        """Initialize config flow state."""
        self._bus_data: dict[str, Any] = {}
        self._bus_title: str = ""
        self._pending_detection = DetectionResult()

    @classmethod
    @callback
    def async_get_supported_subentry_types(
        cls, config_entry: ConfigEntry
    ) -> dict[str, type[ConfigSubentryFlow]]:
        """Return subentry flows supported by Pulsar Meters."""
        del config_entry
        return {SUBENTRY_TYPE_METER: MeterSubentryFlowHandler}

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Step 1: Choose TCP gateway or serial port connection."""
        del user_input
        return self.async_show_menu(
            step_id="user",
            menu_options=[CONNECTION_TYPE_TCP, CONNECTION_TYPE_SERIAL],
        )

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Reconfigure an existing bus connection directly in its connection step."""
        connection_type = str(self._get_reconfigure_entry().data[CONF_CONNECTION_TYPE])
        return await self._async_step_connection(connection_type, user_input)

    async def async_step_tcp(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Step 2 (TCP): Configure TCP gateway params (+ first meter serial on setup)."""
        return await self._async_step_connection(CONNECTION_TYPE_TCP, user_input)

    async def async_step_serial(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Step 2 (Serial): Configure serial port params (+ first meter serial on setup)."""
        return await self._async_step_connection(CONNECTION_TYPE_SERIAL, user_input)

    async def _async_create_bus_with_meter(
        self, model: MeterModel, serial_id: int
    ) -> ConfigFlowResult:
        """Create the bus config entry along with its auto-named initial meter subentry."""
        model_name = await async_get_model_name(self.hass, model)
        subentry = ConfigSubentryData(
            data={
                CONF_MODEL: model.value,
                CONF_SERIAL_ID: serial_id,
            },
            subentry_type=SUBENTRY_TYPE_METER,
            title=_default_meter_name(serial_id, model_name),
            unique_id=str(serial_id),
        )
        return self.async_create_entry(
            title=self._bus_title,
            data=self._bus_data,
            subentries=[subentry],
        )

    async def _async_reconfigure_bus(
        self,
        reconfigure_entry: ConfigEntry,
        *,
        bus_data: dict[str, Any],
        unique_id: str,
        title: str,
    ) -> tuple[ConfigFlowResult | None, dict[str, str]]:
        """Validate uniqueness, test transport, and finish bus reconfigure."""
        existing = self.hass.config_entries.async_entry_for_domain_unique_id(
            DOMAIN, unique_id
        )
        if existing is not None and existing.entry_id != reconfigure_entry.entry_id:
            return self.async_abort(reason="already_configured"), {}
        try:
            await _async_test_transport(bus_data, reconfigure_entry=reconfigure_entry)
        except PulsarConnectionError:
            return None, {"base": "cannot_connect"}
        return (
            self.async_update_and_abort(
                reconfigure_entry,
                unique_id=unique_id,
                title=title,
                data=bus_data,
            ),
            {},
        )

    async def _async_setup_bus_and_detect(
        self,
        *,
        bus_data: dict[str, Any],
        unique_id: str,
        title: str,
        serial_id: int,
    ) -> tuple[ConfigFlowResult | None, dict[str, str]]:
        """Verify bus uniqueness, test transport, auto-detect first meter, and finish."""
        await self.async_set_unique_id(unique_id)
        self._abort_if_unique_id_configured()
        async with _temporary_transport(bus_data) as transport:
            try:
                await transport.async_test_connection()
            except PulsarConnectionError:
                return None, {"base": "cannot_connect"}
            detection, errors = await _async_detect_meter(
                transport, serial_id=serial_id
            )
        if errors or detection is None:
            return None, errors

        self._bus_data = bus_data
        self._bus_title = title
        if detection.model is not None:
            return (
                await self._async_create_bus_with_meter(detection.model, serial_id),
                {},
            )

        self._set_pending_detection(serial_id, detection)
        return await self.async_step_meter_model(), {}

    def _connection_form_schema(
        self,
        connection_type: str,
        reconfigure_entry: ConfigEntry | None,
        user_input: Mapping[str, Any] | None,
    ) -> vol.Schema:
        """Build connection step schema with suggested values."""
        if connection_type == CONNECTION_TYPE_SERIAL:
            schema = SERIAL_BUS_SCHEMA if reconfigure_entry else SERIAL_SETUP_SCHEMA
            defaults: Mapping[str, Any] = (
                {
                    CONF_SERIAL_PORT: reconfigure_entry.data.get(CONF_SERIAL_PORT),
                    SECTION_MORE_OPTIONS: {
                        CONF_BAUDRATE: str(
                            reconfigure_entry.data.get(CONF_BAUDRATE, DEFAULT_BAUDRATE)
                        ),
                    },
                }
                if reconfigure_entry is not None
                else {}
            )
        else:
            schema = TCP_BUS_SCHEMA if reconfigure_entry else TCP_SETUP_SCHEMA
            defaults = reconfigure_entry.data if reconfigure_entry is not None else {}
        return self.add_suggested_values_to_schema(schema, user_input or defaults)

    async def _async_step_connection(
        self,
        connection_type: str,
        user_input: dict[str, Any] | None,
    ) -> ConfigFlowResult:
        """Unified handler for TCP and Serial connection steps (setup & reconfigure)."""
        reconfigure_entry = (
            self._get_reconfigure_entry() if self.source == SOURCE_RECONFIGURE else None
        )
        errors: dict[str, str] = {}

        if user_input is not None:
            bus_data, unique_id, title, errors = _parse_bus_input(
                connection_type, user_input
            )
            serial_id = 0
            if not errors and reconfigure_entry is None:
                serial_id, errors = _validate_serial_id(user_input)

            if not errors:
                if reconfigure_entry is not None:
                    result, errors = await self._async_reconfigure_bus(
                        reconfigure_entry,
                        bus_data=bus_data,
                        unique_id=unique_id,
                        title=title,
                    )
                else:
                    result, errors = await self._async_setup_bus_and_detect(
                        bus_data=bus_data,
                        unique_id=unique_id,
                        title=title,
                        serial_id=serial_id,
                    )
                if result is not None:
                    return result

        return self.async_show_form(
            step_id=connection_type,
            data_schema=self._connection_form_schema(
                connection_type, reconfigure_entry, user_input
            ),
            errors=errors,
        )

    async def async_step_meter_model(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Fallback step: manually pick meter model when auto-detection fails."""
        errors: dict[str, str] = {}

        if user_input is not None:
            model = MeterModel(user_input[CONF_MODEL])
            model_name = await async_get_model_name(self.hass, model)
            name = _default_meter_name(self._pending_serial_id, model_name)
            async with _temporary_transport(self._bus_data) as transport:
                errors = await _async_probe_meter(
                    transport,
                    name=name,
                    serial_id=self._pending_serial_id,
                    model=model,
                )
            if not errors:
                return await self._async_create_bus_with_meter(
                    model, self._pending_serial_id
                )
        else:
            errors = self._initial_model_picker_errors()

        return self.async_show_form(
            step_id="meter_model",
            data_schema=self.add_suggested_values_to_schema(
                METER_MODEL_SCHEMA, user_input
            ),
            description_placeholders=self._model_picker_placeholders(),
            errors=errors,
        )


class MeterSubentryFlowHandler(_ModelFallbackMixin, ConfigSubentryFlow):
    """Handle 1-step Add Meter (auto-detect) and Reconfigure Meter subentry flows."""

    def __init__(self) -> None:
        """Initialize meter subentry flow state."""
        super().__init__()
        self._pending_detection = DetectionResult()

    def _check_duplicate_serial(
        self,
        entry: ConfigEntry,
        serial_id: int,
        *,
        exclude_subentry_id: str | None = None,
    ) -> dict[str, str]:
        """Return an error dict if ``serial_id`` is already configured on ``entry``."""
        for sub_id, sub in entry.subentries.items():
            if sub.subentry_type != SUBENTRY_TYPE_METER:
                continue
            if exclude_subentry_id and sub_id == exclude_subentry_id:
                continue
            if int(sub.data[CONF_SERIAL_ID]) == serial_id:
                return {"base": "address_already_configured"}
        return {}

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        """Add a new Pulsar meter by serial number with automatic model detection."""
        entry = self._get_entry()
        if entry.state is not ConfigEntryState.LOADED:
            return self.async_abort(reason="entry_not_loaded")

        errors: dict[str, str] = {}
        if user_input is not None:
            serial_id, errors = _validate_serial_id(user_input)
            if not errors:
                errors = self._check_duplicate_serial(entry, serial_id)
            if not errors:
                detection, errors = await _async_detect_meter(
                    entry.runtime_data.transport, serial_id=serial_id
                )
                if detection is not None:
                    if detection.model is not None:
                        model_name = await async_get_model_name(
                            self.hass, detection.model
                        )
                        return self.async_create_entry(
                            title=_default_meter_name(serial_id, model_name),
                            data={
                                CONF_MODEL: detection.model.value,
                                CONF_SERIAL_ID: serial_id,
                            },
                            unique_id=str(serial_id),
                        )
                    self._set_pending_detection(serial_id, detection)
                    return await self.async_step_meter_model()

        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(
                METER_SERIAL_SCHEMA, user_input
            ),
            errors=errors,
        )

    async def async_step_meter_model(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        """Fallback step: manually pick meter model for a new meter subentry."""
        entry = self._get_entry()
        if entry.state is not ConfigEntryState.LOADED:
            return self.async_abort(reason="entry_not_loaded")

        errors: dict[str, str] = {}
        if user_input is not None:
            model = MeterModel(user_input[CONF_MODEL])
            model_name = await async_get_model_name(self.hass, model)
            name = _default_meter_name(self._pending_serial_id, model_name)
            errors = await _async_probe_meter(
                entry.runtime_data.transport,
                name=name,
                serial_id=self._pending_serial_id,
                model=model,
            )
            if not errors:
                return self.async_create_entry(
                    title=name,
                    data={
                        CONF_MODEL: model.value,
                        CONF_SERIAL_ID: self._pending_serial_id,
                    },
                    unique_id=str(self._pending_serial_id),
                )
        else:
            errors = self._initial_model_picker_errors()

        return self.async_show_form(
            step_id="meter_model",
            data_schema=self.add_suggested_values_to_schema(
                METER_MODEL_SCHEMA, user_input
            ),
            description_placeholders=self._model_picker_placeholders(),
            errors=errors,
        )

    async def _async_resolve_reconfigure_model(
        self,
        entry: ConfigEntry,
        *,
        selected_model: str,
        name: str,
        serial_id: int,
    ) -> tuple[MeterModel | None, dict[str, str]]:
        """Resolve and verify the meter model during subentry reconfigure."""
        if selected_model == MODEL_AUTO:
            detection, errors = await _async_detect_meter(
                entry.runtime_data.transport, serial_id=serial_id, name=name
            )
            if detection is None:
                return None, errors
            if detection.model is not None:
                return detection.model, {}
            err_key = (
                "unsupported_device"
                if detection.unsupported_reason
                else "detection_failed"
            )
            return None, {"base": err_key}

        resolved_model = MeterModel(selected_model)
        errors = await _async_probe_meter(
            entry.runtime_data.transport,
            name=name,
            serial_id=serial_id,
            model=resolved_model,
        )
        return (None, errors) if errors else (resolved_model, {})

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        """Reconfigure an existing Pulsar meter subentry (name, model/auto, serial)."""
        entry = self._get_entry()
        if entry.state is not ConfigEntryState.LOADED:
            return self.async_abort(reason="entry_not_loaded")

        subentry: ConfigSubentry = self._get_reconfigure_subentry()
        errors: dict[str, str] = {}

        if user_input is not None:
            name, errors = _validate_name(user_input)
            serial_id, serial_errors = _validate_serial_id(user_input)
            errors.update(serial_errors)

            if not errors:
                errors = self._check_duplicate_serial(
                    entry, serial_id, exclude_subentry_id=subentry.subentry_id
                )

            resolved_model: MeterModel | None = None
            if not errors:
                resolved_model, errors = await self._async_resolve_reconfigure_model(
                    entry,
                    selected_model=str(user_input[CONF_MODEL]),
                    name=name,
                    serial_id=serial_id,
                )

            if not errors and resolved_model is not None:
                return self.async_update_and_abort(
                    entry,
                    subentry,
                    unique_id=str(serial_id),
                    title=name,
                    data={
                        CONF_MODEL: resolved_model.value,
                        CONF_SERIAL_ID: serial_id,
                    },
                )

        suggested: Mapping[str, Any] = user_input or {
            CONF_NAME: subentry.title,
            CONF_MODEL: str(subentry.data[CONF_MODEL]),
            CONF_SERIAL_ID: int(subentry.data[CONF_SERIAL_ID]),
        }
        return self.async_show_form(
            step_id="reconfigure",
            data_schema=self.add_suggested_values_to_schema(
                METER_RECONFIGURE_SCHEMA, suggested
            ),
            errors=errors,
        )
