"""DataUpdateCoordinator for Pulsar Meters."""

from __future__ import annotations

from datetime import timedelta
import logging
from typing import TYPE_CHECKING, Any

from homeassistant.config_entries import ConfigSubentry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .const import DEFAULT_SCAN_INTERVAL, DOMAIN
from .exceptions import PulsarError
from .pulsardevice import PulsarDevice

if TYPE_CHECKING:
    from . import PulsarConfigEntry

_LOGGER = logging.getLogger(__name__)


class PulsarDataUpdateCoordinator(DataUpdateCoordinator[dict[str, Any]]):
    """Coordinator that polls a single Pulsar meter subentry."""

    config_entry: PulsarConfigEntry

    def __init__(
        self,
        hass: HomeAssistant,
        config_entry: PulsarConfigEntry,
        subentry: ConfigSubentry,
        device: PulsarDevice,
        scan_interval: timedelta = DEFAULT_SCAN_INTERVAL,
    ) -> None:
        """Initialize Pulsar meter coordinator."""
        super().__init__(
            hass,
            _LOGGER,
            config_entry=config_entry,
            name=f"{device.metadata.model_name} {subentry.title}",
            update_interval=scan_interval,
        )
        self.subentry = subentry
        self.device = device
        self.properties: dict[str, Any] = {}

    @property
    def device_identifier(self) -> str:
        """Return stable device identifier for the device registry."""
        return str(self.device.serial_number)

    @property
    def sw_version(self) -> str | None:
        """Return software version from cached device properties."""
        val = self.properties.get("sw_version")
        return str(val) if val is not None else None

    @property
    def hw_version(self) -> str | None:
        """Return hardware version from cached device properties."""
        val = self.properties.get("hw_version")
        return str(val) if val is not None else None

    async def _async_setup(self) -> None:
        """Read static meter metadata once during initial coordinator setup."""
        try:
            self.properties = await self.device.async_read_properties()
        except PulsarError as err:
            raise UpdateFailed(
                translation_domain=DOMAIN,
                translation_key="communication_error",
                translation_placeholders={
                    "name": self.subentry.title,
                    "error": str(err),
                },
            ) from err

    async def _async_update_data(self) -> dict[str, Any]:
        """Fetch latest readings from the Pulsar meter."""
        try:
            return await self.device.async_poll()
        except PulsarError as err:
            raise UpdateFailed(
                translation_domain=DOMAIN,
                translation_key="communication_error",
                translation_placeholders={
                    "name": self.subentry.title,
                    "error": str(err),
                },
            ) from err
