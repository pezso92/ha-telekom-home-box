"""Interface link state sensors."""

from homeassistant.components.binary_sensor import BinarySensorEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .coordinator import HomeBoxCoordinator
from .entity import HomeBoxEntity, add_readings
from .metrics import Reading


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry[HomeBoxCoordinator],
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up interface link sensors."""
    add_readings(entry, entry.runtime_data, True, HomeBoxLinkSensor, async_add_entities)


class HomeBoxLinkSensor(HomeBoxEntity, BinarySensorEntity):
    """A reported interface link state."""

    def __init__(self, entry: ConfigEntry, coordinator: HomeBoxCoordinator, reading: Reading):
        """Initialize the link sensor."""
        super().__init__(entry, coordinator, reading)
        self._attr_device_class = reading.device_class

    @property
    def is_on(self) -> bool | None:
        """Return the reported link state."""
        return self.reading.value if self.reading is not None else None
