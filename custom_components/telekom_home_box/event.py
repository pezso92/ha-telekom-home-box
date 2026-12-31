"""Home Assistant events for changes in the gateway's reported WAN state."""

from homeassistant.components.event import EventEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .coordinator import HomeBoxCoordinator
from .entity import HomeBoxEntity
from .metrics import Reading

WAN_STATES = ("primary", "backup", "offline")


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry[HomeBoxCoordinator],
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Discover the WAN event entity when the gateway exposes WAN state."""
    coordinator = entry.runtime_data
    added = False

    @callback
    def discover() -> None:
        nonlocal added
        if not added and "internet_connection" in coordinator.data.readings:
            added = True
            reading = Reading("wan_transition", "wan_transition", None)
            async_add_entities([HomeBoxWanEvent(entry, coordinator, reading)])

    discover()
    entry.async_on_unload(coordinator.async_add_listener(discover))


class HomeBoxWanEvent(HomeBoxEntity, EventEntity):
    """Emit transitions between known WAN states after a valid baseline."""

    _attr_event_types = list(WAN_STATES)

    def __init__(self, entry: ConfigEntry, coordinator: HomeBoxCoordinator, reading: Reading):
        """Initialize the event entity."""
        super().__init__(entry, coordinator, reading)
        self._previous: str | None = None

    def _wan_state(self) -> str | None:
        """Return a known state only while polling is available."""
        if not self.coordinator.last_update_success or not self.coordinator.readings_available:
            return None
        reading = self.coordinator.data.readings.get("internet_connection")
        return reading.value if reading and reading.value in WAN_STATES else None

    @property
    def available(self) -> bool:
        """Mark the entity unavailable when the WAN state cannot be determined."""
        return self._wan_state() is not None

    async def async_added_to_hass(self) -> None:
        """Use the initial state as a baseline without emitting an event."""
        self._previous = self._wan_state()
        await super().async_added_to_hass()

    @callback
    def _handle_coordinator_update(self) -> None:
        """Preserve the last known state across short polling failures."""
        current = self._wan_state()
        previous = self._previous
        max_gap = 600 + 2 * self.coordinator._poll_interval.total_seconds()
        seen = self.coordinator.last_wan_seen
        prior_seen = self.coordinator.previous_wan_seen
        now = self.hass.loop.time()
        if current is not None:
            if prior_seen is None or now - prior_seen > max_gap:
                previous = None
            self._previous = current
        elif (
            self.coordinator.paused
            or (self.coordinator.last_update_success and self.coordinator.readings_available)
            or seen is None
            or now - seen > max_gap
        ):
            self._previous = None
        if previous is not None and current is not None and current != previous:
            self._trigger_event(current, {"previous_state": previous, "new_state": current})
        super()._handle_coordinator_update()
