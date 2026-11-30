"""Pulsar Meters integration for Home Assistant."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta
import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryNotReady
from homeassistant.helpers import config_validation as cv

from .const import (
    CONF_SCAN_INTERVAL,
    CONF_SERIAL_ID,
    CONF_TYPE,
    DEFAULT_SCAN_INTERVAL_SECONDS,
    DOMAIN,
    PLATFORMS,
    SUBENTRY_TYPE_METER,
)
from .coordinator import PulsarDataUpdateCoordinator
from .device_specs import get_device_metadata
from .pulsardevice import PulsarDevice
from .transport import PulsarTransport

_LOGGER = logging.getLogger(__name__)

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


@dataclass
class PulsarRuntimeData:
    """Runtime data stored on a Pulsar config entry."""

    transport: PulsarTransport
    coordinators: dict[str, PulsarDataUpdateCoordinator]


type PulsarConfigEntry = ConfigEntry[PulsarRuntimeData]


async def async_setup_entry(hass: HomeAssistant, entry: PulsarConfigEntry) -> bool:
    """Set up Pulsar Meters from a config entry and its meter subentries."""
    transport = PulsarTransport.from_config(entry.data)
    coordinators: dict[str, PulsarDataUpdateCoordinator] = {}

    scan_interval = timedelta(
        seconds=int(entry.data.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL_SECONDS))
    )

    meter_subentries = [
        sub
        for sub in entry.subentries.values()
        if sub.subentry_type == SUBENTRY_TYPE_METER
    ]

    succeeded = 0
    last_not_ready: ConfigEntryNotReady | None = None

    try:
        for subentry in meter_subentries:
            metadata = get_device_metadata(subentry.data[CONF_TYPE])
            device = PulsarDevice(
                transport=transport,
                metadata=metadata,
                name=subentry.title,
                serial_number=int(subentry.data[CONF_SERIAL_ID]),
            )
            coordinator = PulsarDataUpdateCoordinator(
                hass=hass,
                config_entry=entry,
                subentry=subentry,
                device=device,
                scan_interval=scan_interval,
            )
            try:
                await coordinator.async_config_entry_first_refresh()
            except ConfigEntryNotReady as err:
                last_not_ready = err
                _LOGGER.warning(
                    "%s meter '%s' (serial %d) is currently unreachable: %s",
                    metadata.model_name,
                    subentry.title,
                    device.serial_number,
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
