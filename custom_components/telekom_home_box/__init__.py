"""Telekom Home Box Monitor integration."""

from datetime import timedelta

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_SCAN_INTERVAL
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import device_registry as dr

from .const import DEFAULT_INTERVAL, DOMAIN
from .coordinator import HomeBoxCoordinator

PLATFORMS = ["sensor", "binary_sensor"]
type HomeBoxConfigEntry = ConfigEntry[HomeBoxCoordinator]


async def async_setup_entry(hass: HomeAssistant, entry: HomeBoxConfigEntry) -> bool:
    """Set up a configured gateway."""
    coordinator = HomeBoxCoordinator(
        hass,
        entry,
        timedelta(seconds=entry.options.get(CONF_SCAN_INTERVAL, DEFAULT_INTERVAL)),
    )
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)

    @callback
    def update_firmware() -> None:
        """Show the new version after a gateway firmware update."""
        registry = dr.async_get(hass)
        firmware = coordinator.data.firmware
        for device in dr.async_entries_for_config_entry(registry, entry.entry_id):
            if (
                (DOMAIN, entry.unique_id) in device.identifiers
                and firmware
                and device.sw_version != firmware
            ):
                registry.async_update_device(device.id, sw_version=firmware)

    entry.async_on_unload(coordinator.async_add_listener(update_firmware))
    return True


async def async_unload_entry(hass: HomeAssistant, entry: HomeBoxConfigEntry) -> bool:
    """Unload the gateway platforms."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
