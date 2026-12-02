"""WebSocket API endpoints for the Mister Download Manager dashboard card."""

from __future__ import annotations

import base64
import binascii
from typing import Any

import voluptuous as vol

from homeassistant.components import websocket_api
from homeassistant.config_entries import ConfigEntry, ConfigEntryState
from homeassistant.core import HomeAssistant

from .api import MdmApiError
from .const import DOMAIN
from .coordinator import MdmDataUpdateCoordinator


def _get_loaded_entries(hass: HomeAssistant) -> list[ConfigEntry]:
    """Return all currently loaded MDM config entries."""
    return [
        entry
        for entry in hass.config_entries.async_entries(DOMAIN)
        if entry.state is ConfigEntryState.LOADED
    ]


def _resolve_entry(
    hass: HomeAssistant, entry_id: str | None
) -> tuple[ConfigEntry | None, list[ConfigEntry]]:
    """Resolve the target MDM entry (or first loaded entry if unspecified)."""
    entries = _get_loaded_entries(hass)
    if not entries:
        return None, entries
    if entry_id:
        for entry in entries:
            if entry.entry_id == entry_id:
                return entry, entries
        return None, entries
    return entries[0], entries


def _entry_list_payload(entries: list[ConfigEntry]) -> list[dict[str, str]]:
    return [
        {
            "entry_id": e.entry_id,
            "title": e.title,
            "url": e.runtime_data.client.base_url,
        }
        for e in entries
    ]


def async_register_websocket_commands(hass: HomeAssistant) -> None:
    """Register all MDM WebSocket commands."""
    websocket_api.async_register_command(hass, ws_list_downloads)
    websocket_api.async_register_command(hass, ws_add_download)
    websocket_api.async_register_command(hass, ws_add_torrent)
    websocket_api.async_register_command(hass, ws_act_downloads)
    websocket_api.async_register_command(hass, ws_set_queue)


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/list",
        vol.Optional("entry_id"): str,
        vol.Optional("refresh", default=False): bool,
    }
)
@websocket_api.async_response
async def ws_list_downloads(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Return current download list, queues, categories, and server summary."""
    entry, entries = _resolve_entry(hass, msg.get("entry_id"))
    if entry is None:
        connection.send_error(
            msg["id"],
            "not_found",
            "No loaded Mister Download Manager integration found.",
        )
        return

    coordinator: MdmDataUpdateCoordinator = entry.runtime_data
    if msg.get("refresh") or coordinator.data is None:
        await coordinator.async_refresh()

    data = coordinator.data.as_ws_dict() if coordinator.data else None
    connection.send_result(
        msg["id"],
        {
            "entry_id": entry.entry_id,
            "title": entry.title,
            "url": coordinator.client.base_url,
            "connected": coordinator.last_update_success,
            "entries": _entry_list_payload(entries),
            "data": data,
        },
    )


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/add",
        vol.Required("url"): str,
        vol.Optional("category", default=""): str,
        vol.Optional("queue", default=""): str,
        vol.Optional("start", default=True): bool,
        vol.Optional("entry_id"): str,
    }
)
@websocket_api.async_response
async def ws_add_download(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Add an HTTP(S)/FTP link, video page URL, or magnet link."""
    entry, _ = _resolve_entry(hass, msg.get("entry_id"))
    if entry is None:
        connection.send_error(msg["id"], "not_found", "MDM integration not loaded.")
        return

    coordinator: MdmDataUpdateCoordinator = entry.runtime_data
    try:
        result = await coordinator.client.add_download(
            msg["url"],
            category=msg.get("category", ""),
            queue=msg.get("queue", ""),
            start=bool(msg.get("start", True)),
        )
        await coordinator.async_refresh()
    except MdmApiError as err:
        connection.send_error(msg["id"], err.code or "api_error", str(err))
        return

    connection.send_result(
        msg["id"],
        {
            "result": result,
            "data": coordinator.data.as_ws_dict() if coordinator.data else None,
        },
    )


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/torrent",
        vol.Required("torrent_base64"): str,
        vol.Optional("category", default=""): str,
        vol.Optional("queue", default=""): str,
        vol.Optional("start", default=True): bool,
        vol.Optional("entry_id"): str,
    }
)
@websocket_api.async_response
async def ws_add_torrent(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Upload a base64-encoded .torrent file to MDM."""
    entry, _ = _resolve_entry(hass, msg.get("entry_id"))
    if entry is None:
        connection.send_error(msg["id"], "not_found", "MDM integration not loaded.")
        return

    try:
        raw_bytes = base64.b64decode(msg["torrent_base64"], validate=True)
    except (binascii.Error, ValueError) as err:
        connection.send_error(msg["id"], "invalid_torrent", f"Invalid base64 payload: {err}")
        return

    coordinator: MdmDataUpdateCoordinator = entry.runtime_data
    try:
        result = await coordinator.client.add_torrent(
            raw_bytes,
            category=msg.get("category", ""),
            queue=msg.get("queue", ""),
            start=bool(msg.get("start", True)),
        )
        await coordinator.async_refresh()
    except MdmApiError as err:
        connection.send_error(msg["id"], err.code or "api_error", str(err))
        return

    connection.send_result(
        msg["id"],
        {
            "result": result,
            "data": coordinator.data.as_ws_dict() if coordinator.data else None,
        },
    )


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/act",
        vol.Required("action"): vol.In(
            ["pause", "start", "remove", "delete", "pause_all", "resume_all"]
        ),
        vol.Optional("ids", default=[]): [vol.Coerce(int)],
        vol.Optional("entry_id"): str,
    }
)
@websocket_api.async_response
async def ws_act_downloads(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Pause, start/resume, remove, or delete downloads."""
    entry, _ = _resolve_entry(hass, msg.get("entry_id"))
    if entry is None:
        connection.send_error(msg["id"], "not_found", "MDM integration not loaded.")
        return

    coordinator: MdmDataUpdateCoordinator = entry.runtime_data
    action = msg["action"]
    ids: list[int] = msg.get("ids") or []

    try:
        if action == "pause_all":
            result = await coordinator.async_pause_all()
        elif action == "resume_all":
            result = await coordinator.async_resume_all()
        elif action in ("remove", "delete"):
            result = await coordinator.async_remove_downloads(
                ids, delete_file=(action == "delete")
            )
        else:
            result = await coordinator.client.act(action, ids)
            await coordinator.async_refresh()
    except MdmApiError as err:
        connection.send_error(msg["id"], err.code or "api_error", str(err))
        return

    connection.send_result(
        msg["id"],
        {
            "result": result,
            "data": coordinator.data.as_ws_dict() if coordinator.data else None,
        },
    )


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/queue",
        vol.Required("name"): str,
        vol.Required("start"): bool,
        vol.Optional("entry_id"): str,
    }
)
@websocket_api.async_response
async def ws_set_queue(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Start or stop a named MDM queue."""
    entry, _ = _resolve_entry(hass, msg.get("entry_id"))
    if entry is None:
        connection.send_error(msg["id"], "not_found", "MDM integration not loaded.")
        return

    coordinator: MdmDataUpdateCoordinator = entry.runtime_data
    try:
        result = await coordinator.client.set_queue(msg["name"], bool(msg["start"]))
        await coordinator.async_refresh()
    except MdmApiError as err:
        connection.send_error(msg["id"], err.code or "api_error", str(err))
        return

    connection.send_result(
        msg["id"],
        {
            "result": result,
            "data": coordinator.data.as_ws_dict() if coordinator.data else None,
        },
    )
