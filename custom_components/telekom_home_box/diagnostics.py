"""Privacy-preserving gateway diagnostics."""

from typing import Any

from homeassistant.core import HomeAssistant

from . import HomeBoxConfigEntry


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: HomeBoxConfigEntry
) -> dict[str, Any]:
    """Return capabilities without credentials or network identifiers."""
    coordinator = getattr(entry, "runtime_data", None)
    if coordinator is None:
        # The entry has never been set up successfully.
        return {"last_update_success": False}
    data = coordinator.data
    return {
        "last_update_success": coordinator.last_update_success,
        "model": data.model,
        "firmware": data.firmware,
        "system_capabilities": data.system_probe,
        "available_reading_types": sorted(
            {reading.translation_key for reading in data.readings.values()}
        ),
    }
