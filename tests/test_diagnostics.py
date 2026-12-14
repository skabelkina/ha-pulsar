"""Tests for Pulsar Meters diagnostics and redaction."""

from __future__ import annotations

from unittest.mock import AsyncMock

from homeassistant.components.diagnostics import REDACTED
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr

from custom_components.pulsar.const import DOMAIN
from custom_components.pulsar.diagnostics import (
    async_get_config_entry_diagnostics,
    async_get_device_diagnostics,
)
from tests.conftest import make_tcp_entry


async def test_config_entry_and_device_diagnostics_redaction(
    hass: HomeAssistant,
    mock_pulsar_io: dict[str, AsyncMock],
) -> None:
    del mock_pulsar_io
    entry = make_tcp_entry(host="192.168.1.99", port=4001)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    subentry_id = next(iter(entry.subentries))
    coordinator = entry.runtime_data.coordinators[subentry_id]
    coordinator.client._unsupported.add("volume_reverse")

    entry_diag = await async_get_config_entry_diagnostics(hass, entry)
    assert entry_diag["entry"]["title"] == REDACTED
    assert entry_diag["entry"]["unique_id"] == REDACTED
    assert entry_diag["entry"]["data"]["host"] == REDACTED

    meter_diag = entry_diag["meters"][subentry_id]
    assert meter_diag["serial_number"] == REDACTED
    assert meter_diag["model"] == "water_module"
    assert meter_diag["device_id"] == 319
    assert meter_diag["sw_version"] == "100-10.200-01.00"
    assert meter_diag["hw_version"] == "10"
    assert meter_diag["unsupported_keys"] == ["volume_reverse"]
    assert meter_diag["data"]["volume"] == 123456

    dev_reg = dr.async_get(hass)
    device = dev_reg.async_get_device_by_identifier(
        (DOMAIN, "12345678"), entry.entry_id
    )
    assert device is not None
    dev_diag = await async_get_device_diagnostics(hass, entry, device)
    assert dev_diag["serial_number"] == REDACTED
    assert dev_diag["data"]["volume"] == 123456

    other_device = dev_reg.async_get_or_create(
        config_entry_id=entry.entry_id,
        identifiers={(DOMAIN, "unknown-device")},
        name="Other",
    )
    assert await async_get_device_diagnostics(hass, entry, other_device) == {}
