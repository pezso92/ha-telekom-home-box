"""Control access to the gateway while using its web interface."""

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN
from .coordinator import HomeBoxCoordinator


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry[HomeBoxCoordinator],
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Add the access pause switch."""
    async_add_entities([GatewayAccessPause(entry, entry.runtime_data)])


class GatewayAccessPause(SwitchEntity):
    """Pause all polling, even when the gateway is unavailable."""

    _attr_has_entity_name = True
    _attr_translation_key = "access_pause"
    _attr_icon = "mdi:pause-circle-outline"

    def __init__(self, entry: ConfigEntry[HomeBoxCoordinator], coordinator: HomeBoxCoordinator):
        """Attach the switch to the existing gateway."""
        self.coordinator = coordinator
        self._attr_unique_id = f"{entry.unique_id}_access_pause"
        self._attr_device_info = DeviceInfo(identifiers={(DOMAIN, entry.unique_id)})

    async def async_added_to_hass(self) -> None:
        """Listen for automatic pauses as well as manual changes."""
        await super().async_added_to_hass()
        self.async_on_remove(self.coordinator.async_add_listener(self.async_write_ha_state))

    @property
    def is_on(self) -> bool:
        """Return whether gateway access is paused."""
        return self.coordinator.paused

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Pause access and release any active session."""
        await self.coordinator.async_set_paused(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Resume polling after the web interface has been closed."""
        await self.coordinator.async_set_paused(False)
        if self.coordinator.paused or self.coordinator.cooldown_until is not None:
            raise HomeAssistantError(translation_domain=DOMAIN, translation_key="resume_failed")
