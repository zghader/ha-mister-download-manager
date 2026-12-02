"""The Mister Download Manager integration."""

from __future__ import annotations

import base64
import binascii
import logging
from pathlib import Path
from typing import Any

import voluptuous as vol

from homeassistant.components.frontend import add_extra_js_url
from homeassistant.components.http import StaticPathConfig
from homeassistant.config_entries import ConfigEntry, ConfigEntryState
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.aiohttp_client import async_create_clientsession
from homeassistant.helpers.typing import ConfigType

from .api import MdmApiClient, MdmApiError
from .const import (
    CARD_FILENAME,
    CARD_URL,
    CONF_TOKEN,
    CONF_URL,
    CONF_VERIFY_SSL,
    DEFAULT_VERIFY_SSL,
    DOMAIN,
    SERVICE_ADD_DOWNLOAD,
    SERVICE_ADD_TORRENT,
    SERVICE_PAUSE_DOWNLOAD,
    SERVICE_REMOVE_DOWNLOAD,
    SERVICE_RESUME_DOWNLOAD,
    SERVICE_SET_QUEUE,
    VERSION,
)
from .coordinator import MdmDataUpdateCoordinator
from .websocket_api import async_register_websocket_commands

_LOGGER = logging.getLogger(__name__)

PLATFORMS: list[Platform] = [Platform.SENSOR, Platform.BUTTON, Platform.SWITCH]
CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


def _get_coordinator(hass: HomeAssistant, entry_id: str | None) -> MdmDataUpdateCoordinator:
    """Resolve a loaded coordinator for a service call."""
    entries = [
        entry
        for entry in hass.config_entries.async_entries(DOMAIN)
        if entry.state is ConfigEntryState.LOADED
    ]
    if not entries:
        raise HomeAssistantError("No loaded Mister Download Manager server configured.")
    if entry_id:
        for entry in entries:
            if entry.entry_id == entry_id:
                return entry.runtime_data
        raise HomeAssistantError(f"Mister Download Manager entry '{entry_id}' is not loaded.")
    return entries[0].runtime_data


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Register static frontend card, WebSocket API, and domain services."""
    card_path = Path(__file__).parent / "frontend" / CARD_FILENAME
    if await hass.async_add_executor_job(card_path.exists):
        await hass.http.async_register_static_paths(
            [StaticPathConfig(CARD_URL, str(card_path), cache_headers=False)]
        )
        add_extra_js_url(hass, f"{CARD_URL}?v={VERSION}")

    async_register_websocket_commands(hass)
    _async_register_services(hass)
    return True


def _async_register_services(hass: HomeAssistant) -> None:
    """Register Home Assistant services for controlling MDM."""
    if hass.services.has_service(DOMAIN, SERVICE_ADD_DOWNLOAD):
        return

    async def handle_add_download(call: ServiceCall) -> None:
        coordinator = _get_coordinator(hass, call.data.get("entry_id"))
        try:
            await coordinator.client.add_download(
                call.data["url"],
                category=call.data.get("category", ""),
                queue=call.data.get("queue", ""),
                start=call.data.get("start", True),
            )
            await coordinator.async_request_refresh()
        except MdmApiError as err:
            raise HomeAssistantError(str(err)) from err

    async def handle_add_torrent(call: ServiceCall) -> None:
        coordinator = _get_coordinator(hass, call.data.get("entry_id"))
        torrent_b64: str | None = call.data.get("torrent_base64")
        file_path: str | None = call.data.get("file_path")

        if not torrent_b64 and not file_path:
            raise HomeAssistantError("Provide either 'torrent_base64' or 'file_path'.")

        if torrent_b64:
            try:
                raw_bytes = base64.b64decode(torrent_b64, validate=True)
            except (binascii.Error, ValueError) as err:
                raise HomeAssistantError(f"Invalid torrent_base64 data: {err}") from err
        else:
            assert file_path is not None
            if not hass.config.is_allowed_path(file_path):
                raise HomeAssistantError(
                    f"Path '{file_path}' is not in Home Assistant's allowlist_external_dirs."
                )
            path = Path(file_path)
            if not path.is_file():
                raise HomeAssistantError(f"Torrent file not found: {file_path}")
            raw_bytes = await hass.async_add_executor_job(path.read_bytes)

        try:
            await coordinator.client.add_torrent(
                raw_bytes,
                category=call.data.get("category", ""),
                queue=call.data.get("queue", ""),
                start=call.data.get("start", True),
            )
            await coordinator.async_request_refresh()
        except MdmApiError as err:
            raise HomeAssistantError(str(err)) from err

    async def handle_pause(call: ServiceCall) -> None:
        coordinator = _get_coordinator(hass, call.data.get("entry_id"))
        ids: list[int] = call.data.get("ids") or []
        try:
            if ids:
                await coordinator.client.act("pause", ids)
                await coordinator.async_request_refresh()
            else:
                await coordinator.async_pause_all()
        except MdmApiError as err:
            raise HomeAssistantError(str(err)) from err

    async def handle_resume(call: ServiceCall) -> None:
        coordinator = _get_coordinator(hass, call.data.get("entry_id"))
        ids: list[int] = call.data.get("ids") or []
        try:
            if ids:
                await coordinator.client.act("start", ids)
                await coordinator.async_request_refresh()
            else:
                await coordinator.async_resume_all()
        except MdmApiError as err:
            raise HomeAssistantError(str(err)) from err

    async def handle_remove(call: ServiceCall) -> None:
        coordinator = _get_coordinator(hass, call.data.get("entry_id"))
        ids: list[int] = call.data["ids"]
        delete_file: bool = bool(call.data.get("delete_file", False))
        try:
            await coordinator.async_remove_downloads(ids, delete_file=delete_file)
        except MdmApiError as err:
            raise HomeAssistantError(str(err)) from err

    async def handle_set_queue(call: ServiceCall) -> None:
        coordinator = _get_coordinator(hass, call.data.get("entry_id"))
        try:
            await coordinator.client.set_queue(call.data["name"], bool(call.data["start"]))
            await coordinator.async_request_refresh()
        except MdmApiError as err:
            raise HomeAssistantError(str(err)) from err

    hass.services.async_register(
        DOMAIN,
        SERVICE_ADD_DOWNLOAD,
        handle_add_download,
        schema=vol.Schema(
            {
                vol.Required("url"): cv.string,
                vol.Optional("category", default=""): cv.string,
                vol.Optional("queue", default=""): cv.string,
                vol.Optional("start", default=True): cv.boolean,
                vol.Optional("entry_id"): cv.string,
            }
        ),
    )

    hass.services.async_register(
        DOMAIN,
        SERVICE_ADD_TORRENT,
        handle_add_torrent,
        schema=vol.Schema(
            {
                vol.Optional("torrent_base64"): cv.string,
                vol.Optional("file_path"): cv.string,
                vol.Optional("category", default=""): cv.string,
                vol.Optional("queue", default=""): cv.string,
                vol.Optional("start", default=True): cv.boolean,
                vol.Optional("entry_id"): cv.string,
            }
        ),
    )

    hass.services.async_register(
        DOMAIN,
        SERVICE_PAUSE_DOWNLOAD,
        handle_pause,
        schema=vol.Schema(
            {
                vol.Optional("ids", default=[]): vol.All(cv.ensure_list, [vol.Coerce(int)]),
                vol.Optional("entry_id"): cv.string,
            }
        ),
    )

    hass.services.async_register(
        DOMAIN,
        SERVICE_RESUME_DOWNLOAD,
        handle_resume,
        schema=vol.Schema(
            {
                vol.Optional("ids", default=[]): vol.All(cv.ensure_list, [vol.Coerce(int)]),
                vol.Optional("entry_id"): cv.string,
            }
        ),
    )

    hass.services.async_register(
        DOMAIN,
        SERVICE_REMOVE_DOWNLOAD,
        handle_remove,
        schema=vol.Schema(
            {
                vol.Required("ids"): vol.All(cv.ensure_list, [vol.Coerce(int)]),
                vol.Optional("delete_file", default=False): cv.boolean,
                vol.Optional("entry_id"): cv.string,
            }
        ),
    )

    hass.services.async_register(
        DOMAIN,
        SERVICE_SET_QUEUE,
        handle_set_queue,
        schema=vol.Schema(
            {
                vol.Required("name"): cv.string,
                vol.Required("start"): cv.boolean,
                vol.Optional("entry_id"): cv.string,
            }
        ),
    )


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up Mister Download Manager from a config entry."""
    verify_ssl = bool(
        entry.options.get(
            CONF_VERIFY_SSL,
            entry.data.get(CONF_VERIFY_SSL, DEFAULT_VERIFY_SSL),
        )
    )
    session = async_create_clientsession(hass, verify_ssl=verify_ssl)
    client = MdmApiClient(session, entry.data[CONF_URL], token=entry.data[CONF_TOKEN])
    coordinator = MdmDataUpdateCoordinator(hass, entry, client)

    await coordinator.async_config_entry_first_refresh()

    entry.runtime_data = coordinator
    entry.async_on_unload(entry.add_update_listener(_async_update_listener))

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def _async_update_listener(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Reload entry when options change."""
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload a Mister Download Manager config entry."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
