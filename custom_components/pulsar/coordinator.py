"""DataUpdateCoordinator for Pulsar Meters."""

from __future__ import annotations

from datetime import timedelta
import logging
from typing import TYPE_CHECKING, Any

from homeassistant.config_entries import ConfigSubentry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr, entity_registry as er
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .client import DeviceInfoData, PulsarClient
from .const import DEFAULT_SCAN_INTERVAL, DOMAIN
from .device_specs import MeterSpec
from .exceptions import PulsarError

if TYPE_CHECKING:
    from . import PulsarConfigEntry

_LOGGER = logging.getLogger(__name__)


class PulsarCoordinator(DataUpdateCoordinator[dict[str, Any]]):
    """Coordinator that polls a single Pulsar meter subentry."""

    config_entry: PulsarConfigEntry

    def __init__(
        self,
        hass: HomeAssistant,
        config_entry: PulsarConfigEntry,
        subentry: ConfigSubentry,
        client: PulsarClient,
        scan_interval: timedelta = DEFAULT_SCAN_INTERVAL,
        *,
        model_name: str | None = None,
    ) -> None:
        """Initialize Pulsar meter coordinator."""
        if client.spec is None:
            raise ValueError("PulsarClient must be initialized with a MeterSpec")
        self.spec: MeterSpec = client.spec
        self.model_name: str = model_name or self.spec.name
        super().__init__(
            hass,
            _LOGGER,
            config_entry=config_entry,
            name=f"{self.model_name} {subentry.title}",
            update_interval=scan_interval,
            always_update=False,
        )
        self.subentry = subentry
        self.client = client
        self.device_info_data = DeviceInfoData()
        self._device_info_loaded = False

    @property
    def device_identifier(self) -> str:
        """Return stable device identifier for the device registry."""
        return str(self.client.serial_number)

    @property
    def device_id(self) -> int | None:
        """Return detected PulsarM device ID from cached device info."""
        return self.device_info_data.device_id

    @property
    def model_id(self) -> str | None:
        """Return detected PulsarM device ID formatted for Device Registry."""
        return str(self.device_id) if self.device_id is not None else None

    @property
    def sw_version(self) -> str | None:
        """Return formatted software version from cached device info."""
        return self.device_info_data.sw_version

    @property
    def hw_version(self) -> str | None:
        """Return hardware version from cached device info."""
        return self.device_info_data.hw_version

    def _async_update_device_registry(self) -> None:
        """Sync updated firmware/hardware metadata into HA's device registry."""
        dev_reg = dr.async_get(self.hass)
        device = dev_reg.async_get_device_by_identifier(
            (DOMAIN, self.device_identifier), self.config_entry.entry_id
        )
        if device is None:
            return
        if (
            device.sw_version != self.sw_version
            or device.hw_version != self.hw_version
            or device.model_id != self.model_id
        ):
            dev_reg.async_update_device(
                device.id,
                sw_version=self.sw_version,
                hw_version=self.hw_version,
                model_id=self.model_id,
            )

    async def _async_setup(self) -> None:
        """Read static meter metadata once during initial coordinator setup."""
        try:
            self.device_info_data = await self.client.async_read_device_info()
            self._device_info_loaded = True
        except PulsarError as err:
            raise UpdateFailed(
                translation_domain=DOMAIN,
                translation_key="communication_error",
                translation_placeholders={
                    "name": self.subentry.title,
                    "error": str(err),
                },
            ) from err

    def _get_enabled_keys(self) -> set[str]:
        """Return sensor keys enabled in the entity registry (or enabled by default)."""
        ent_reg = er.async_get(self.hass)
        enabled_keys: set[str] = set()
        for desc in self.spec.sensors:
            unique_id = f"{self.device_identifier}_{desc.key}"
            entity_id = ent_reg.async_get_entity_id(Platform.SENSOR, DOMAIN, unique_id)
            if entity_id is None:
                if desc.entity_registry_enabled_default:
                    enabled_keys.add(desc.key)
            else:
                reg_entry = ent_reg.async_get(entity_id)
                if reg_entry is None or not reg_entry.disabled:
                    enabled_keys.add(desc.key)
        return enabled_keys

    async def _async_update_data(self) -> dict[str, Any]:
        """Fetch latest readings from the Pulsar meter."""
        try:
            data = await self.client.async_poll(keys=self._get_enabled_keys())
        except PulsarError as err:
            raise UpdateFailed(
                translation_domain=DOMAIN,
                translation_key="communication_error",
                translation_placeholders={
                    "name": self.subentry.title,
                    "error": str(err),
                },
            ) from err

        if not self._device_info_loaded:
            try:
                self.device_info_data = await self.client.async_read_device_info()
            except PulsarError as err:
                _LOGGER.debug(
                    "Deferred device info read failed for %s: %s",
                    self.subentry.title,
                    err,
                )
            else:
                self._device_info_loaded = True
                self._async_update_device_registry()

        return data
