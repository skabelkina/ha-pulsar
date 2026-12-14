"""Pulsar Meters integration for Home Assistant."""

from __future__ import annotations

from dataclasses import dataclass
import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EVENT_HOMEASSISTANT_STOP
from homeassistant.core import Event, HomeAssistant
from homeassistant.exceptions import ConfigEntryNotReady
from homeassistant.helpers import config_validation as cv, device_registry as dr

from .client import PulsarClient
from .const import CONF_MODEL, CONF_SERIAL_ID, DOMAIN, PLATFORMS, SUBENTRY_TYPE_METER
from .coordinator import PulsarCoordinator
from .device_specs import async_get_model_name, get_meter_spec
from .transport import PulsarTransport

_LOGGER = logging.getLogger(__name__)

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


@dataclass
class PulsarRuntimeData:
    """Runtime data stored on a Pulsar config entry."""

    transport: PulsarTransport
    coordinators: dict[str, PulsarCoordinator]


type PulsarConfigEntry = ConfigEntry[PulsarRuntimeData]


async def async_setup_entry(hass: HomeAssistant, entry: PulsarConfigEntry) -> bool:
    """Set up Pulsar Meters from a config entry and its meter subentries."""
    transport = PulsarTransport.from_config(entry.data)
    coordinators: dict[str, PulsarCoordinator] = {}

    meter_subentries = [
        sub
        for sub in entry.subentries.values()
        if sub.subentry_type == SUBENTRY_TYPE_METER
    ]

    succeeded = 0
    last_not_ready: ConfigEntryNotReady | None = None

    try:
        for subentry in meter_subentries:
            spec = get_meter_spec(subentry.data[CONF_MODEL])
            model_name = await async_get_model_name(hass, spec.model)
            client = PulsarClient(
                transport=transport,
                serial_number=int(subentry.data[CONF_SERIAL_ID]),
                spec=spec,
                name=subentry.title,
            )
            coordinator = PulsarCoordinator(
                hass=hass,
                config_entry=entry,
                subentry=subentry,
                client=client,
                model_name=model_name,
            )
            try:
                await coordinator.async_config_entry_first_refresh()
            except ConfigEntryNotReady as err:
                last_not_ready = err
                _LOGGER.warning(
                    "%s meter '%s' (serial %d) is currently unreachable: %s",
                    spec.name,
                    subentry.title,
                    client.serial_number,
                    err,
                )
            else:
                succeeded += 1
            coordinators[subentry.subentry_id] = coordinator
    except Exception:
        for coordinator in coordinators.values():
            await coordinator.async_shutdown()
        await transport.async_close()
        raise

    if meter_subentries and succeeded == 0 and last_not_ready is not None:
        for coordinator in coordinators.values():
            await coordinator.async_shutdown()
        await transport.async_close()
        raise last_not_ready

    entry.runtime_data = PulsarRuntimeData(
        transport=transport,
        coordinators=coordinators,
    )

    async def _async_stop(event: Event) -> None:
        """Close the RS-485 transport cleanly on Home Assistant shutdown."""
        del event
        await transport.async_close()

    entry.async_on_unload(
        hass.bus.async_listen_once(EVENT_HOMEASSISTANT_STOP, _async_stop)
    )
    entry.async_on_unload(entry.add_update_listener(async_update_listener))

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)

    return True


async def async_update_listener(hass: HomeAssistant, entry: PulsarConfigEntry) -> None:
    """Reload config entry when bus or meter subentry settings change."""
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: PulsarConfigEntry) -> bool:
    """Unload a Pulsar Meters config entry."""
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unload_ok:
        await entry.runtime_data.transport.async_close()
    return unload_ok


async def async_remove_config_entry_device(
    hass: HomeAssistant,
    config_entry: PulsarConfigEntry,
    device_entry: dr.DeviceEntry,
) -> bool:
    """Allow removing a device only when no active meter subentry owns it."""
    del hass
    active_identifiers = {
        (DOMAIN, str(subentry.data[CONF_SERIAL_ID]))
        for subentry in config_entry.subentries.values()
        if subentry.subentry_type == SUBENTRY_TYPE_METER
    }
    return not any(
        identifier in active_identifiers for identifier in device_entry.identifiers
    )
