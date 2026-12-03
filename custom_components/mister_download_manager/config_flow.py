"""Config flow and options flow for Mister Download Manager."""

from __future__ import annotations

import logging
from typing import Any
from urllib.parse import urlparse

import voluptuous as vol

from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlow,
)
from homeassistant.core import callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import (
    BooleanSelector,
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)

from .api import (
    MdmApiClient,
    MdmApiError,
    MdmAuthError,
    MdmConnectionError,
    MdmPairingError,
    normalize_base_url,
)
from .const import (
    CONF_ACTIVE_INTERVAL,
    CONF_DEVICE_ID,
    CONF_DEVICE_NAME,
    CONF_IDLE_INTERVAL,
    CONF_LOW_DISK_THRESHOLD_GB,
    CONF_PAIR_CODE,
    CONF_TOKEN,
    CONF_URL,
    CONF_VERIFY_SSL,
    DEFAULT_ACTIVE_INTERVAL,
    DEFAULT_DEVICE_NAME,
    DEFAULT_IDLE_INTERVAL,
    DEFAULT_LOW_DISK_THRESHOLD_GB,
    DEFAULT_URL,
    DEFAULT_VERIFY_SSL,
    DOMAIN,
)

_LOGGER = logging.getLogger(__name__)


def _map_api_error(err: Exception) -> str:
    """Map an MDM API exception to a config flow translation error key."""
    if isinstance(err, MdmPairingError):
        if err.code == "wrong-code":
            return "wrong_code"
        if err.code == "no-code":
            return "no_code"
        if err.code == "too-soon":
            return "too_soon"
        return "pairing_failed"
    if isinstance(err, MdmAuthError):
        return "invalid_auth"
    if isinstance(err, MdmConnectionError):
        if err.code == "unknown-host":
            return "unknown_host"
        return "cannot_connect"
    return "unknown"


def _build_title(url: str) -> str:
    """Create a readable entry title from the MDM server URL."""
    parsed = urlparse(url)
    host = parsed.hostname or url
    return f"MDM ({host})"


class MdmConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle a config flow for Mister Download Manager."""

    VERSION = 1

    async def _async_validate_and_pair(
        self,
        *,
        url: str,
        pair_code: str,
        token: str,
        device_name: str,
        verify_ssl: bool,
    ) -> tuple[str, str, str]:
        """Pair (if pair_code supplied) and verify /api/list access.

        Returns (normalized_url, token, device_id).
        """
        normalized_url = normalize_base_url(url)
        if not normalized_url:
            raise MdmConnectionError("URL is empty")

        session = async_get_clientsession(self.hass, verify_ssl=verify_ssl)
        client = MdmApiClient(session, normalized_url, token=token.strip() or None)

        device_id = ""
        if pair_code.strip():
            pair_resp = await client.pair(
                pair_code.strip(), device_name.strip() or DEFAULT_DEVICE_NAME
            )
            token = str(pair_resp["token"])
            device_id = str(pair_resp.get("id", ""))
        else:
            token = token.strip()

        await client.get_list()
        return normalized_url, token, device_id

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Handle the initial configuration step."""
        errors: dict[str, str] = {}

        if user_input is not None:
            url = str(user_input.get(CONF_URL, "")).strip()
            pair_code = str(user_input.get(CONF_PAIR_CODE, "")).strip()
            token = str(user_input.get(CONF_TOKEN, "")).strip()
            device_name = (
                str(user_input.get(CONF_DEVICE_NAME, DEFAULT_DEVICE_NAME)).strip()
                or DEFAULT_DEVICE_NAME
            )
            verify_ssl = bool(user_input.get(CONF_VERIFY_SSL, DEFAULT_VERIFY_SSL))

            if not pair_code and not token:
                errors["base"] = "missing_credentials"
            else:
                try:
                    normalized_url, resolved_token, device_id = (
                        await self._async_validate_and_pair(
                            url=url,
                            pair_code=pair_code,
                            token=token,
                            device_name=device_name,
                            verify_ssl=verify_ssl,
                        )
                    )
                except MdmApiError as err:
                    errors["base"] = _map_api_error(err)
                except Exception:
                    _LOGGER.exception("Unexpected error setting up Mister Download Manager")
                    errors["base"] = "unknown"
                else:
                    await self.async_set_unique_id(normalized_url.lower())
                    self._abort_if_unique_id_configured()
                    return self.async_create_entry(
                        title=_build_title(normalized_url),
                        data={
                            CONF_URL: normalized_url,
                            CONF_TOKEN: resolved_token,
                            CONF_DEVICE_NAME: device_name,
                            CONF_DEVICE_ID: device_id,
                            CONF_VERIFY_SSL: verify_ssl,
                        },
                        options={
                            CONF_ACTIVE_INTERVAL: DEFAULT_ACTIVE_INTERVAL,
                            CONF_IDLE_INTERVAL: DEFAULT_IDLE_INTERVAL,
                            CONF_LOW_DISK_THRESHOLD_GB: DEFAULT_LOW_DISK_THRESHOLD_GB,
                        },
                    )

        defaults = user_input or {}
        schema = vol.Schema(
            {
                vol.Required(CONF_URL, default=defaults.get(CONF_URL, DEFAULT_URL)): TextSelector(
                    TextSelectorConfig(type=TextSelectorType.URL)
                ),
                vol.Optional(CONF_PAIR_CODE, default=defaults.get(CONF_PAIR_CODE, "")): TextSelector(
                    TextSelectorConfig(type=TextSelectorType.TEXT)
                ),
                vol.Optional(CONF_TOKEN, default=defaults.get(CONF_TOKEN, "")): TextSelector(
                    TextSelectorConfig(type=TextSelectorType.PASSWORD)
                ),
                vol.Optional(
                    CONF_DEVICE_NAME,
                    default=defaults.get(CONF_DEVICE_NAME, DEFAULT_DEVICE_NAME),
                ): TextSelector(TextSelectorConfig(type=TextSelectorType.TEXT)),
                vol.Optional(
                    CONF_VERIFY_SSL,
                    default=defaults.get(CONF_VERIFY_SSL, DEFAULT_VERIFY_SSL),
                ): BooleanSelector(),
            }
        )
        return self.async_show_form(
            step_id="user",
            data_schema=schema,
            errors=errors,
        )

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Allow changing the MDM server URL, SSL setting, or credentials."""
        reconfigure_entry = self._get_reconfigure_entry()
        errors: dict[str, str] = {}

        current_url = str(reconfigure_entry.data.get(CONF_URL, DEFAULT_URL))
        current_token = str(reconfigure_entry.data.get(CONF_TOKEN, ""))
        current_device_name = str(
            reconfigure_entry.data.get(CONF_DEVICE_NAME, DEFAULT_DEVICE_NAME)
        )
        current_verify_ssl = bool(
            reconfigure_entry.options.get(
                CONF_VERIFY_SSL,
                reconfigure_entry.data.get(CONF_VERIFY_SSL, DEFAULT_VERIFY_SSL),
            )
        )

        if user_input is not None:
            url = str(user_input.get(CONF_URL, "")).strip()
            pair_code = str(user_input.get(CONF_PAIR_CODE, "")).strip()
            entered_token = str(user_input.get(CONF_TOKEN, "")).strip()
            device_name = (
                str(user_input.get(CONF_DEVICE_NAME, current_device_name)).strip()
                or DEFAULT_DEVICE_NAME
            )
            verify_ssl = bool(user_input.get(CONF_VERIFY_SSL, current_verify_ssl))
            effective_token = entered_token or current_token

            if not pair_code and not effective_token:
                errors["base"] = "missing_credentials"
            else:
                try:
                    normalized_url, resolved_token, device_id = (
                        await self._async_validate_and_pair(
                            url=url,
                            pair_code=pair_code,
                            token="" if pair_code else effective_token,
                            device_name=device_name,
                            verify_ssl=verify_ssl,
                        )
                    )
                except MdmApiError as err:
                    errors["base"] = _map_api_error(err)
                except Exception:
                    _LOGGER.exception("Unexpected error reconfiguring Mister Download Manager")
                    errors["base"] = "unknown"
                else:
                    new_unique_id = normalized_url.lower()
                    for existing in self._async_current_entries():
                        if (
                            existing.entry_id != reconfigure_entry.entry_id
                            and existing.unique_id == new_unique_id
                        ):
                            return self.async_abort(reason="already_configured")

                    updated_options = dict(reconfigure_entry.options)
                    if CONF_VERIFY_SSL in updated_options:
                        updated_options[CONF_VERIFY_SSL] = verify_ssl

                    return self.async_update_reload_and_abort(
                        reconfigure_entry,
                        unique_id=new_unique_id,
                        title=_build_title(normalized_url),
                        data_updates={
                            CONF_URL: normalized_url,
                            CONF_TOKEN: resolved_token,
                            CONF_DEVICE_NAME: device_name,
                            CONF_DEVICE_ID: device_id
                            or reconfigure_entry.data.get(CONF_DEVICE_ID, ""),
                            CONF_VERIFY_SSL: verify_ssl,
                        },
                        options=updated_options,
                    )

        defaults = user_input or {}
        schema = vol.Schema(
            {
                vol.Required(CONF_URL, default=defaults.get(CONF_URL, current_url)): TextSelector(
                    TextSelectorConfig(type=TextSelectorType.URL)
                ),
                vol.Optional(CONF_PAIR_CODE, default=defaults.get(CONF_PAIR_CODE, "")): TextSelector(
                    TextSelectorConfig(type=TextSelectorType.TEXT)
                ),
                vol.Optional(CONF_TOKEN, default=defaults.get(CONF_TOKEN, "")): TextSelector(
                    TextSelectorConfig(type=TextSelectorType.PASSWORD)
                ),
                vol.Optional(
                    CONF_DEVICE_NAME,
                    default=defaults.get(CONF_DEVICE_NAME, current_device_name),
                ): TextSelector(TextSelectorConfig(type=TextSelectorType.TEXT)),
                vol.Optional(
                    CONF_VERIFY_SSL,
                    default=defaults.get(CONF_VERIFY_SSL, current_verify_ssl),
                ): BooleanSelector(),
            }
        )
        return self.async_show_form(
            step_id="reconfigure",
            data_schema=schema,
            errors=errors,
            description_placeholders={"url": current_url},
        )

    async def async_step_reauth(
        self, entry_data: dict[str, Any]
    ) -> ConfigFlowResult:
        """Start re-authentication when MDM rejects or unpairs the token."""
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Confirm re-pairing with a new 8-digit code or bearer token."""
        reauth_entry = self._get_reauth_entry()
        errors: dict[str, str] = {}

        if user_input is not None:
            pair_code = str(user_input.get(CONF_PAIR_CODE, "")).strip()
            token = str(user_input.get(CONF_TOKEN, "")).strip()
            if not pair_code and not token:
                errors["base"] = "missing_credentials"
            else:
                try:
                    normalized_url, resolved_token, device_id = (
                        await self._async_validate_and_pair(
                            url=reauth_entry.data[CONF_URL],
                            pair_code=pair_code,
                            token=token,
                            device_name=reauth_entry.data.get(
                                CONF_DEVICE_NAME, DEFAULT_DEVICE_NAME
                            ),
                            verify_ssl=bool(
                                reauth_entry.options.get(
                                    CONF_VERIFY_SSL,
                                    reauth_entry.data.get(
                                        CONF_VERIFY_SSL, DEFAULT_VERIFY_SSL
                                    ),
                                )
                            ),
                        )
                    )
                except MdmApiError as err:
                    errors["base"] = _map_api_error(err)
                except Exception:
                    _LOGGER.exception("Unexpected error during MDM reauthentication")
                    errors["base"] = "unknown"
                else:
                    return self.async_update_reload_and_abort(
                        reauth_entry,
                        data_updates={
                            CONF_URL: normalized_url,
                            CONF_TOKEN: resolved_token,
                            CONF_DEVICE_ID: device_id
                            or reauth_entry.data.get(CONF_DEVICE_ID, ""),
                        },
                    )

        schema = vol.Schema(
            {
                vol.Optional(CONF_PAIR_CODE, default=""): TextSelector(
                    TextSelectorConfig(type=TextSelectorType.TEXT)
                ),
                vol.Optional(CONF_TOKEN, default=""): TextSelector(
                    TextSelectorConfig(type=TextSelectorType.PASSWORD)
                ),
            }
        )
        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=schema,
            errors=errors,
            description_placeholders={"url": reauth_entry.data[CONF_URL]},
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        """Return the options flow handler."""
        return MdmOptionsFlow()


class MdmOptionsFlow(OptionsFlow):
    """Handle options for Mister Download Manager."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Manage polling, low-disk alert threshold, and SSL options."""
        errors: dict[str, str] = {}

        if user_input is not None:
            active_interval = int(user_input[CONF_ACTIVE_INTERVAL])
            idle_interval = int(user_input[CONF_IDLE_INTERVAL])
            low_disk_threshold_gb = int(user_input[CONF_LOW_DISK_THRESHOLD_GB])
            verify_ssl = bool(user_input[CONF_VERIFY_SSL])

            if active_interval > idle_interval:
                errors["base"] = "invalid_intervals"
            else:
                return self.async_create_entry(
                    title="",
                    data={
                        CONF_ACTIVE_INTERVAL: active_interval,
                        CONF_IDLE_INTERVAL: idle_interval,
                        CONF_LOW_DISK_THRESHOLD_GB: low_disk_threshold_gb,
                        CONF_VERIFY_SSL: verify_ssl,
                    },
                )

        defaults = user_input or {}
        current_active = defaults.get(
            CONF_ACTIVE_INTERVAL,
            self.config_entry.options.get(CONF_ACTIVE_INTERVAL, DEFAULT_ACTIVE_INTERVAL),
        )
        current_idle = defaults.get(
            CONF_IDLE_INTERVAL,
            self.config_entry.options.get(CONF_IDLE_INTERVAL, DEFAULT_IDLE_INTERVAL),
        )
        current_low_disk = defaults.get(
            CONF_LOW_DISK_THRESHOLD_GB,
            self.config_entry.options.get(
                CONF_LOW_DISK_THRESHOLD_GB, DEFAULT_LOW_DISK_THRESHOLD_GB
            ),
        )
        current_ssl = defaults.get(
            CONF_VERIFY_SSL,
            self.config_entry.options.get(
                CONF_VERIFY_SSL,
                self.config_entry.data.get(CONF_VERIFY_SSL, DEFAULT_VERIFY_SSL),
            ),
        )

        schema = vol.Schema(
            {
                vol.Required(CONF_ACTIVE_INTERVAL, default=current_active): NumberSelector(
                    NumberSelectorConfig(
                        min=1,
                        max=60,
                        step=1,
                        unit_of_measurement="s",
                        mode=NumberSelectorMode.BOX,
                    )
                ),
                vol.Required(CONF_IDLE_INTERVAL, default=current_idle): NumberSelector(
                    NumberSelectorConfig(
                        min=5,
                        max=300,
                        step=1,
                        unit_of_measurement="s",
                        mode=NumberSelectorMode.BOX,
                    )
                ),
                vol.Required(
                    CONF_LOW_DISK_THRESHOLD_GB, default=current_low_disk
                ): NumberSelector(
                    NumberSelectorConfig(
                        min=1,
                        max=500,
                        step=1,
                        unit_of_measurement="GB",
                        mode=NumberSelectorMode.BOX,
                    )
                ),
                vol.Required(CONF_VERIFY_SSL, default=current_ssl): BooleanSelector(),
            }
        )
        return self.async_show_form(step_id="init", data_schema=schema, errors=errors)
