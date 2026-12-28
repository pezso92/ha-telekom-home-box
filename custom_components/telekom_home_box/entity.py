"""Shared entity helpers."""

from collections.abc import Callable

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity import Entity
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import HomeBoxCoordinator
from .metrics import Reading


class HomeBoxEntity(CoordinatorEntity[HomeBoxCoordinator]):
    """Represent a gateway reading."""

    _attr_has_entity_name = True

    def __init__(self, entry: ConfigEntry, coordinator: HomeBoxCoordinator, reading: Reading):
        """Initialize an entity with a stable identifier."""
        super().__init__(coordinator)
        self._key = reading.key
        self._attr_unique_id = f"{entry.unique_id}_{reading.key}"
        self._attr_translation_key = reading.translation_key
        if reading.label:
            self._attr_translation_placeholders = {"interface": reading.label}
        self._attr_entity_registry_enabled_default = reading.enabled

    @property
    def device_info(self) -> DeviceInfo:
        """Attach readings to the gateway device."""
        data = self.coordinator.data
        return DeviceInfo(
            identifiers={(DOMAIN, self._gateway_id)},
            name=data.model,
            manufacturer=data.manufacturer,
            model=data.model,
            sw_version=data.firmware,
        )

    @property
    def available(self) -> bool:
        """Mark missing readings unavailable."""
        return (
            super().available
            and self.coordinator.readings_available
            and self._key in self.coordinator.data.readings
            and self.coordinator.data.readings[self._key].value is not None
        )

    @property
    def reading(self) -> Reading | None:
        """Return the current reading."""
        return self.coordinator.data.readings.get(self._key)

    @property
    def _gateway_id(self) -> str:
        """Return the gateway identifier."""
        return self._attr_unique_id.removesuffix("_" + self._key)


def add_readings(
    entry: ConfigEntry,
    coordinator: HomeBoxCoordinator,
    binary: bool,
    factory: Callable[[ConfigEntry, HomeBoxCoordinator, Reading], Entity],
    async_add_entities: Callable,
) -> None:
    """Add new supported readings when the gateway exposes them."""
    known: set[str] = set()

    @callback
    def discover() -> None:
        entities = []
        for key, reading in coordinator.data.readings.items():
            if reading.binary == binary and key not in known:
                known.add(key)
                entities.append(factory(entry, coordinator, reading))
        if entities:
            async_add_entities(entities)

    discover()
    entry.async_on_unload(coordinator.async_add_listener(discover))
