"""Periodic updates for the gateway."""

import asyncio
import logging
from datetime import timedelta

from aiohttp import ClientError
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_HOST, CONF_PASSWORD, CONF_SSL, CONF_USERNAME
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from sagemcom_api.exceptions import (
    AuthenticationException,
    BaseSagemcomException,
    LoginRetryErrorException,
    MaximumSessionCountException,
    UnauthorizedException,
)

from .api import GatewayLoginUnconfirmed, GatewaySessionInterrupted, fetch_readings
from .const import DOMAIN
from .metrics import GatewayData
from .optical_trend import OpticalTrendTracker
from .traffic import TrafficRateTracker

_LOGGER = logging.getLogger(__name__)
COOLDOWN = timedelta(minutes=10)


def clear_access_issues(hass: HomeAssistant, entry_id: str) -> None:
    """Remove access warnings for this entry."""
    for kind in ("paused", "cooldown"):
        ir.async_delete_issue(hass, DOMAIN, f"{entry_id}_access_{kind}")


class HomeBoxCoordinator(DataUpdateCoordinator[GatewayData]):
    """Share one polling session across all entities."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry, interval: timedelta) -> None:
        """Initialize the coordinator."""
        super().__init__(
            hass,
            _LOGGER,
            name=DOMAIN,
            config_entry=entry,
            update_interval=interval,
            always_update=False,
        )
        self.entry = entry
        self._poll_interval = interval
        self._access_lock = asyncio.Lock()
        self._pause_lock = asyncio.Lock()
        self._pause_store = Store(hass, 1, f"{DOMAIN}.{entry.entry_id}.access")
        self.paused = False
        self._pause_reason: str | None = None
        self.cooldown_until: float | None = None
        self._cooldown_has_data = False
        self._traffic = TrafficRateTracker()
        self._optical_trend = OpticalTrendTracker(
            3 * interval.total_seconds() + COOLDOWN.total_seconds() + 120
        )
        self.last_wan_seen: float | None = None
        self.previous_wan_seen: float | None = None

    @property
    def readings_available(self) -> bool:
        """Keep fresh readings after an uncertain logout, but hide stale ones."""
        return not self.paused and (
            self.cooldown_until is None or self._cooldown_has_data
        )

    def _issue(self, kind: str) -> None:
        """Tell the user why polling stopped."""
        clear_access_issues(self.hass, self.entry.entry_id)
        ir.async_create_issue(
            self.hass,
            DOMAIN,
            f"{self.entry.entry_id}_access_{kind}",
            is_fixable=False,
            is_persistent=kind == "paused",
            severity=ir.IssueSeverity.WARNING,
            translation_key=f"access_{kind}",
            translation_placeholders={"name": self.entry.title},
        )

    async def async_load_pause(self) -> None:
        """Restore the pause before making any gateway requests."""
        stored = await self._pause_store.async_load()
        if isinstance(stored, dict) and stored.get("paused") is True:
            self.paused = True
            self._pause_reason = stored.get("reason")
            self.update_interval = None
            self.data = self._empty_data()
            if self._pause_reason == "interrupted":
                self._issue("paused")

    def _empty_data(self) -> GatewayData:
        """Allow the pause switch to load without contacting the gateway."""
        return GatewayData({}, self.entry.title, "Sagemcom", None)

    async def async_set_paused(self, paused: bool, *, reason: str | None = None) -> None:
        """Pause access and wait for any active session to finish, or resume."""
        async with self._pause_lock:
            if self.paused == paused:
                return
            self.paused = paused
            self._traffic.reset()
            self._optical_trend.reset()
            self.last_wan_seen = self.previous_wan_seen = None
            self._pause_reason = reason if paused else None
            self.cooldown_until = None
            self._cooldown_has_data = False
            self.update_interval = None if paused else self._poll_interval
            # Save before waiting for a poll, so a restart cannot lose the pause.
            await self._pause_store.async_save({"paused": paused, "reason": self._pause_reason})
            if paused:
                async with self._access_lock:
                    pass
                if reason == "interrupted":
                    self._issue("paused")
                else:
                    clear_access_issues(self.hass, self.entry.entry_id)
                self.async_update_listeners()
            else:
                clear_access_issues(self.hass, self.entry.entry_id)
        if not paused:
            # Notify only after the new reading, including if refresh fails.
            await self.async_refresh()
            self.async_update_listeners()

    async def _cooldown(self, *, fresh_data: bool) -> None:
        """Delay retries after a busy gateway or uncertain logout."""
        async with self._pause_lock:
            if self.paused:
                return
            self._traffic.reset()
            self.cooldown_until = self.hass.loop.time() + COOLDOWN.total_seconds()
            self._cooldown_has_data = fresh_data
            self.update_interval = COOLDOWN
            self._issue("cooldown")
            self.hass.loop.call_soon(self.async_update_listeners)

    async def _async_update_data(self) -> GatewayData:
        """Fetch current readings."""
        data = self.entry.data
        if self.paused:
            return self.data or self._empty_data()
        was_cooling_down = self.cooldown_until is not None
        if self.cooldown_until is not None:
            remaining = self.cooldown_until - self.hass.loop.time()
            if remaining > 0:
                self.update_interval = timedelta(seconds=max(1, remaining))
                return self.data or self._empty_data()
            self.cooldown_until = None
            self._cooldown_has_data = False
            self.update_interval = self._poll_interval
            clear_access_issues(self.hass, self.entry.entry_id)
        try:
            async with self._access_lock:
                if self.paused:
                    return self.data or self._empty_data()
                completed = False
                try:
                    result = await fetch_readings(
                        data[CONF_HOST], data[CONF_USERNAME], data[CONF_PASSWORD], data[CONF_SSL]
                    )
                    completed = True
                finally:
                    if not completed:
                        self._traffic.reset()
                if not self.paused:
                    now = self.hass.loop.time()
                    wan = result.readings.get("internet_connection")
                    self.previous_wan_seen = self.last_wan_seen
                    self.last_wan_seen = now if wan and wan.value in (
                        "primary", "backup", "offline"
                    ) else None
                    if self.last_wan_seen is None:
                        self.previous_wan_seen = None
                    result = self._traffic.update(result, now)
                    result = self._optical_trend.update(result, now)
        except GatewaySessionInterrupted:
            # A displaced session may belong to a person using the web interface.
            await self.async_set_paused(True, reason="interrupted")
            _LOGGER.warning("Gateway session interrupted; router access paused until resumed")
            return self.data or self._empty_data()
        except (MaximumSessionCountException, LoginRetryErrorException, GatewayLoginUnconfirmed):
            await self._cooldown(fresh_data=False)
            return self.data or self._empty_data()
        except (AuthenticationException, UnauthorizedException) as exc:
            raise ConfigEntryAuthFailed("Gateway rejected login") from exc
        except (
            BaseSagemcomException,
            ClientError,
            TimeoutError,
            ConnectionError,
            OSError,
            ValueError,
        ) as exc:
            raise UpdateFailed(f"Gateway update failed ({type(exc).__name__})") from None
        except Exception as exc:
            raise UpdateFailed(f"Unexpected gateway response ({type(exc).__name__})") from None

        if not result.logout_confirmed:
            await self._cooldown(fresh_data=True)
        elif not self.paused:
            clear_access_issues(self.hass, self.entry.entry_id)
            if was_cooling_down:
                self.hass.loop.call_soon(self.async_update_listeners)
        return result
