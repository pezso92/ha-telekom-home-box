"""Telekom Home Box Monitor integration."""

from datetime import timedelta

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_SCAN_INTERVAL
from homeassistant.core import HomeAssistant

from .const import DEFAULT_INTERVAL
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
    return True


async def async_unload_entry(hass: HomeAssistant, entry: HomeBoxConfigEntry) -> bool:
    """Unload the gateway platforms."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
