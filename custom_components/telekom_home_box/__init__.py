"""Telekom Home Box Monitor integration."""

from datetime import timedelta

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_SCAN_INTERVAL
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.storage import Store

from .const import DEFAULT_INTERVAL, DOMAIN
from .coordinator import HomeBoxCoordinator, clear_access_issues

PLATFORMS = ["sensor", "binary_sensor", "switch", "event"]
type HomeBoxConfigEntry = ConfigEntry[HomeBoxCoordinator]


async def async_setup_entry(hass: HomeAssistant, entry: HomeBoxConfigEntry) -> bool:
    """Set up a configured gateway."""
    coordinator = HomeBoxCoordinator(
        hass,
        entry,
        timedelta(seconds=entry.options.get(CONF_SCAN_INTERVAL, DEFAULT_INTERVAL)),
    )
    await coordinator.async_load_pause()
    if not coordinator.paused:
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


async def async_remove_entry(hass: HomeAssistant, entry: HomeBoxConfigEntry) -> None:
    """Remove the saved access-pause setting when the entry is removed."""
    await Store(hass, 1, f"{DOMAIN}.{entry.entry_id}.access").async_remove()
    clear_access_issues(hass, entry.entry_id)
