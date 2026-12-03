"""The Mister Download Manager integration."""

from __future__ import annotations

import base64
import binascii
import logging
from pathlib import Path
from typing import Any

import voluptuous as vol

from homeassistant.components.file_upload import process_uploaded_file
from homeassistant.config_entries import ConfigEntry, ConfigEntryState
from homeassistant.const import Platform
from homeassistant.core import (
    HomeAssistant,
    ServiceCall,
    ServiceResponse,
    SupportsResponse,
)
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.typing import ConfigType

from .api import MdmApiClient, MdmApiError, MdmAuthError
from .const import (
    CONF_TOKEN,
    CONF_URL,
    CONF_VERIFY_SSL,
    DEFAULT_VERIFY_SSL,
    DOMAIN,
    MAX_TORRENT_BYTES,
    SERVICE_ADD_DOWNLOAD,
    SERVICE_ADD_TORRENT,
    SERVICE_PAUSE_DOWNLOAD,
    SERVICE_REMOVE_DOWNLOAD,
    SERVICE_RESUME_DOWNLOAD,
    SERVICE_SET_QUEUE,
)
from .coordinator import MdmDataUpdateCoordinator

_LOGGER = logging.getLogger(__name__)

PLATFORMS: list[Platform] = [
    Platform.SENSOR,
    Platform.BINARY_SENSOR,
    Platform.BUTTON,
    Platform.SELECT,
    Platform.SWITCH,
]
CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

_MAX_TORRENT_B64_CHARS = ((MAX_TORRENT_BYTES + 2) // 3) * 4 + 16


def _get_entry_and_coordinator(
    hass: HomeAssistant, entry_id: str | None
) -> tuple[ConfigEntry, MdmDataUpdateCoordinator]:
    """Resolve a loaded config entry and coordinator for a service call."""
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
                return entry, entry.runtime_data
        raise ServiceValidationError(
            f"Mister Download Manager entry '{entry_id}' is not loaded."
        )
    return entries[0], entries[0].runtime_data


def _read_torrent_file(file_path: str) -> bytes:
    """Validate and read a .torrent file inside the executor."""
    path = Path(file_path)
    if not path.is_file():
        raise FileNotFoundError(f"Torrent file not found: {file_path}")
    file_size = path.stat().st_size
    if file_size > MAX_TORRENT_BYTES:
        raise ValueError("Torrent file exceeds the 10 MB limit.")
    return path.read_bytes()


def _read_uploaded_torrent(hass: HomeAssistant, file_id: str) -> bytes:
    """Validate and read a Home Assistant uploaded .torrent file inside the executor."""
    try:
        with process_uploaded_file(hass, file_id) as uploaded_path:
            if not uploaded_path.is_file():
                raise ServiceValidationError(
                    "Uploaded torrent file was not found or expired. Please pick the file again."
                )
            if uploaded_path.stat().st_size > MAX_TORRENT_BYTES:
                raise ServiceValidationError("Torrent file exceeds the 10 MB limit.")
            return uploaded_path.read_bytes()
    except ValueError as err:
        raise ServiceValidationError(
            "Uploaded torrent file was not found or expired. Please pick the file again."
        ) from err


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Register domain services."""
    _async_register_services(hass)
    return True


def _async_register_services(hass: HomeAssistant) -> None:
    """Register Home Assistant services for controlling MDM."""
    if hass.services.has_service(DOMAIN, SERVICE_ADD_DOWNLOAD):
        return

    async def handle_add_download(call: ServiceCall) -> ServiceResponse:
        entry, coordinator = _get_entry_and_coordinator(hass, call.data.get("entry_id"))
        try:
            result = await coordinator.client.add_download(
                call.data["url"],
                category=call.data.get("category", ""),
                queue=call.data.get("queue", ""),
                start=call.data.get("start", True),
            )
            await coordinator.async_request_refresh()
            return dict(result)
        except MdmAuthError as err:
            entry.async_start_reauth(hass)
            raise HomeAssistantError(str(err)) from err
        except MdmApiError as err:
            raise HomeAssistantError(str(err)) from err

    async def handle_add_torrent(call: ServiceCall) -> ServiceResponse:
        entry, coordinator = _get_entry_and_coordinator(hass, call.data.get("entry_id"))
        uploaded_file_id = str(call.data.get("uploaded_file_id") or "").strip()
        torrent_b64: str | None = call.data.get("torrent_base64")
        file_path: str | None = call.data.get("file_path")

        if not uploaded_file_id and not torrent_b64 and not file_path:
            raise ServiceValidationError(
                "Provide 'uploaded_file_id', 'torrent_base64', or 'file_path'."
            )

        if uploaded_file_id:
            raw_bytes = await hass.async_add_executor_job(
                _read_uploaded_torrent, hass, uploaded_file_id
            )
        elif torrent_b64:
            compact_b64 = "".join(torrent_b64.split())
            if len(compact_b64) > _MAX_TORRENT_B64_CHARS:
                raise ServiceValidationError("Torrent file exceeds the 10 MB limit.")
            try:
                raw_bytes = base64.b64decode(compact_b64, validate=True)
            except (binascii.Error, ValueError) as err:
                raise ServiceValidationError(
                    f"Invalid torrent_base64 data: {err}"
                ) from err
        else:
            assert file_path is not None
            if not hass.config.is_allowed_path(file_path):
                raise ServiceValidationError(
                    f"Path '{file_path}' is not in Home Assistant's allowlist_external_dirs."
                )
            try:
                raw_bytes = await hass.async_add_executor_job(
                    _read_torrent_file, file_path
                )
            except (FileNotFoundError, ValueError) as err:
                raise ServiceValidationError(str(err)) from err

        try:
            result = await coordinator.client.add_torrent(
                raw_bytes,
                category=call.data.get("category", ""),
                queue=call.data.get("queue", ""),
                start=call.data.get("start", True),
            )
            await coordinator.async_request_refresh()
            return dict(result)
        except MdmAuthError as err:
            entry.async_start_reauth(hass)
            raise HomeAssistantError(str(err)) from err
        except MdmApiError as err:
            raise HomeAssistantError(str(err)) from err

    async def handle_pause(call: ServiceCall) -> ServiceResponse:
        entry, coordinator = _get_entry_and_coordinator(hass, call.data.get("entry_id"))
        ids: list[int] = call.data.get("ids") or []
        try:
            if ids:
                result = await coordinator.client.act("pause", ids)
                await coordinator.async_request_refresh()
            else:
                result = await coordinator.async_pause_all()
            return dict(result)
        except MdmAuthError as err:
            entry.async_start_reauth(hass)
            raise HomeAssistantError(str(err)) from err
        except MdmApiError as err:
            raise HomeAssistantError(str(err)) from err

    async def handle_resume(call: ServiceCall) -> ServiceResponse:
        entry, coordinator = _get_entry_and_coordinator(hass, call.data.get("entry_id"))
        ids: list[int] = call.data.get("ids") or []
        try:
            if ids:
                result = await coordinator.client.act("start", ids)
                await coordinator.async_request_refresh()
            else:
                result = await coordinator.async_resume_all()
            return dict(result)
        except MdmAuthError as err:
            entry.async_start_reauth(hass)
            raise HomeAssistantError(str(err)) from err
        except MdmApiError as err:
            raise HomeAssistantError(str(err)) from err

    async def handle_remove(call: ServiceCall) -> ServiceResponse:
        entry, coordinator = _get_entry_and_coordinator(hass, call.data.get("entry_id"))
        ids: list[int] = call.data["ids"]
        delete_file: bool = bool(call.data.get("delete_file", False))
        try:
            result = await coordinator.async_remove_downloads(
                ids, delete_file=delete_file
            )
            return dict(result)
        except MdmAuthError as err:
            entry.async_start_reauth(hass)
            raise HomeAssistantError(str(err)) from err
        except MdmApiError as err:
            raise HomeAssistantError(str(err)) from err

    async def handle_set_queue(call: ServiceCall) -> ServiceResponse:
        entry, coordinator = _get_entry_and_coordinator(hass, call.data.get("entry_id"))
        try:
            result = await coordinator.client.set_queue(
                call.data["name"], bool(call.data["start"])
            )
            await coordinator.async_request_refresh()
            return dict(result)
        except MdmAuthError as err:
            entry.async_start_reauth(hass)
            raise HomeAssistantError(str(err)) from err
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
        supports_response=SupportsResponse.OPTIONAL,
    )

    hass.services.async_register(
        DOMAIN,
        SERVICE_ADD_TORRENT,
        handle_add_torrent,
        schema=vol.Schema(
            {
                vol.Optional("uploaded_file_id"): cv.string,
                vol.Optional("torrent_base64"): cv.string,
                vol.Optional("file_path"): cv.string,
                vol.Optional("category", default=""): cv.string,
                vol.Optional("queue", default=""): cv.string,
                vol.Optional("start", default=True): cv.boolean,
                vol.Optional("entry_id"): cv.string,
            }
        ),
        supports_response=SupportsResponse.OPTIONAL,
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
        supports_response=SupportsResponse.OPTIONAL,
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
        supports_response=SupportsResponse.OPTIONAL,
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
        supports_response=SupportsResponse.OPTIONAL,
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
        supports_response=SupportsResponse.OPTIONAL,
    )


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up Mister Download Manager from a config entry."""
    verify_ssl = bool(
        entry.options.get(
            CONF_VERIFY_SSL,
            entry.data.get(CONF_VERIFY_SSL, DEFAULT_VERIFY_SSL),
        )
    )
    session = async_get_clientsession(hass, verify_ssl=verify_ssl)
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


async def async_remove_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Best-effort unpair Home Assistant from MDM when the config entry is deleted."""
    url = entry.data.get(CONF_URL)
    token = entry.data.get(CONF_TOKEN)
    if not url or not token:
        return
    verify_ssl = bool(
        entry.options.get(
            CONF_VERIFY_SSL,
            entry.data.get(CONF_VERIFY_SSL, DEFAULT_VERIFY_SSL),
        )
    )
    session = async_get_clientsession(hass, verify_ssl=verify_ssl)
    client = MdmApiClient(session, url, token=token)
    try:
        await client.forget()
    except MdmApiError as err:
        _LOGGER.debug("Best-effort MDM unpair on entry removal failed: %s", err)
