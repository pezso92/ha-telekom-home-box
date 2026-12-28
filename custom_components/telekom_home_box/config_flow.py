"""Configure and reauthenticate a Telekom Home Box."""

from typing import Any

import voluptuous as vol
from aiohttp import ClientError
from homeassistant import config_entries
from homeassistant.const import (
    CONF_HOST,
    CONF_PASSWORD,
    CONF_SCAN_INTERVAL,
    CONF_SSL,
    CONF_USERNAME,
)
from homeassistant.core import callback
from homeassistant.helpers import selector
from sagemcom_api.exceptions import (
    AuthenticationException,
    BaseSagemcomException,
    LoginConnectionException,
    LoginRetryErrorException,
    LoginTimeoutException,
    MaximumSessionCountException,
    UnauthorizedException,
)

from .api import (
    GatewayLoginUnconfirmed,
    GatewayLogoutUnconfirmed,
    GatewaySessionInterrupted,
    normalize_host,
    validate_gateway,
)
from .const import DEFAULT_HOST, DEFAULT_INTERVAL, DOMAIN, MAX_INTERVAL, MIN_INTERVAL

PASSWORD_SELECTOR = selector.TextSelector(
    selector.TextSelectorConfig(type=selector.TextSelectorType.PASSWORD)
)


async def _validate(data: dict[str, Any]) -> tuple[dict[str, Any] | None, str | None]:
    """Validate a single login attempt using SHA-512."""
    try:
        identity = await validate_gateway(
            data[CONF_HOST], data[CONF_USERNAME], data[CONF_PASSWORD], data[CONF_SSL]
        )
    except (AuthenticationException, UnauthorizedException):
        return None, "invalid_auth"
    except LoginRetryErrorException:
        return None, "login_locked"
    except MaximumSessionCountException:
        return None, "session_busy"
    except LoginTimeoutException:
        return None, "login_timeout"
    except GatewayLoginUnconfirmed:
        return None, "login_timeout"
    except (GatewayLogoutUnconfirmed, GatewaySessionInterrupted):
        return None, "session_interrupted"
    except (LoginConnectionException, ClientError, TimeoutError, ConnectionError, OSError):
        return None, "cannot_connect"
    except (BaseSagemcomException, ValueError):
        return None, "unsupported"
    except Exception:
        # A malformed response must not expose router data in the UI or logs.
        return None, "unsupported"
    return identity, None


class TelekomHomeBoxFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Handle the gateway configuration flow."""

    VERSION = 1

    async def async_step_user(self, user_input: dict[str, Any] | None = None):
        """Set up a gateway on the local network."""
        errors: dict[str, str] = {}
        if user_input is not None:
            data = dict(user_input)
            try:
                data[CONF_HOST] = normalize_host(data[CONF_HOST])
            except ValueError:
                errors[CONF_HOST] = "invalid_host"
            else:
                self._async_abort_entries_match({CONF_HOST: data[CONF_HOST]})
                identity, error = await _validate(data)
                if error:
                    errors["base"] = error
                elif identity is not None:
                    await self.async_set_unique_id(identity["id"])
                    # The gateway may have moved to a new address since it was added.
                    self._abort_if_unique_id_configured(updates=data)
                    return self.async_create_entry(title=str(identity["model"]), data=data)

        defaults = user_input or {}
        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_HOST, default=defaults.get(CONF_HOST, DEFAULT_HOST)): str,
                    vol.Required(CONF_USERNAME, default=defaults.get(CONF_USERNAME, "admin")): str,
                    vol.Required(CONF_PASSWORD): PASSWORD_SELECTOR,
                    vol.Required(CONF_SSL, default=defaults.get(CONF_SSL, False)): bool,
                }
            ),
            errors=errors,
        )

    async def async_step_reauth(self, entry_data: dict[str, Any]):
        """Start reauthentication."""
        return await self.async_step_reauth_confirm()

    async def async_step_reconfigure(self, user_input: dict[str, Any] | None = None):
        """Update the connection settings for the same gateway."""
        entry = self._get_reconfigure_entry()
        errors: dict[str, str] = {}
        if user_input is not None:
            data = {**entry.data, **user_input}
            # An empty password keeps the existing credential without exposing it in the form.
            data[CONF_PASSWORD] = user_input.get(CONF_PASSWORD) or entry.data[CONF_PASSWORD]
            try:
                data[CONF_HOST] = normalize_host(data[CONF_HOST])
            except ValueError:
                errors[CONF_HOST] = "invalid_host"
            else:
                identity, error = await _validate(data)
                if error:
                    errors["base"] = error
                elif identity is not None:
                    await self.async_set_unique_id(identity["id"])
                    self._abort_if_unique_id_mismatch()
                    return self.async_update_reload_and_abort(entry, data=data)

        defaults = {**entry.data, **(user_input or {})}
        return self.async_show_form(
            step_id="reconfigure",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_HOST, default=defaults[CONF_HOST]): str,
                    vol.Required(CONF_USERNAME, default=defaults[CONF_USERNAME]): str,
                    vol.Optional(CONF_PASSWORD): PASSWORD_SELECTOR,
                    vol.Required(CONF_SSL, default=defaults[CONF_SSL]): bool,
                }
            ),
            errors=errors,
        )

    async def async_step_reauth_confirm(self, user_input: dict[str, Any] | None = None):
        """Update credentials for the same gateway."""
        entry = self._get_reauth_entry()
        errors: dict[str, str] = {}
        if user_input is not None:
            data = {**entry.data, **user_input}
            identity, error = await _validate(data)
            if error:
                errors["base"] = error
            elif identity is not None:
                if identity["id"] != entry.unique_id:
                    errors["base"] = "wrong_device"
                else:
                    return self.async_update_reload_and_abort(entry, data=data)
        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_USERNAME, default=entry.data[CONF_USERNAME]): str,
                    vol.Required(CONF_PASSWORD): PASSWORD_SELECTOR,
                }
            ),
            errors=errors,
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: config_entries.ConfigEntry):
        """Return the polling options flow."""
        return TelekomHomeBoxOptionsFlow()


class TelekomHomeBoxOptionsFlow(config_entries.OptionsFlowWithReload):
    """Configure the update interval and reload the entry when it changes."""

    async def async_step_init(self, user_input: dict[str, Any] | None = None):
        """Set a safe polling interval in seconds."""
        if user_input is not None:
            return self.async_create_entry(title="", data=user_input)
        return self.async_show_form(
            step_id="init",
            data_schema=vol.Schema(
                {
                    vol.Required(
                        CONF_SCAN_INTERVAL,
                        default=self.config_entry.options.get(CONF_SCAN_INTERVAL, DEFAULT_INTERVAL),
                    ): vol.All(vol.Coerce(int), vol.Range(min=MIN_INTERVAL, max=MAX_INTERVAL)),
                }
            ),
        )
