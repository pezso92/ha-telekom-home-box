"""Privacy-preserving gateway diagnostics."""

from typing import Any

from homeassistant.core import HomeAssistant

from . import HomeBoxConfigEntry


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: HomeBoxConfigEntry
) -> dict[str, Any]:
    """Return capabilities without credentials or network identifiers."""
    coordinator = entry.runtime_data
    data = coordinator.data
    return {
        "last_update_success": coordinator.last_update_success,
        "model": data.model,
        "firmware": data.firmware,
        "available_reading_types": sorted(
            {reading.translation_key for reading in data.readings.values()}
        ),
    }
