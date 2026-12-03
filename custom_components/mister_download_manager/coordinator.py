"""DataUpdateCoordinator for Mister Download Manager."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from datetime import timedelta
import logging
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed, HomeAssistantError
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import MdmApiClient, MdmApiError, MdmAuthError
from .const import (
    CONF_ACTIVE_INTERVAL,
    CONF_IDLE_INTERVAL,
    CONF_LOW_DISK_THRESHOLD_GB,
    DEFAULT_ACTIVE_INTERVAL,
    DEFAULT_IDLE_INTERVAL,
    DEFAULT_LOW_DISK_THRESHOLD_GB,
    DOMAIN,
    EVENT_DOWNLOAD_COMPLETED,
    EVENT_DOWNLOAD_FAILED,
    STATUS_COMPLETE,
    STATUS_DOWNLOADING,
    STATUS_ERROR,
    STATUS_QUEUED,
    STATUS_STOPPED,
)

_LOGGER = logging.getLogger(__name__)


def _safe_int(value: Any, default: int | None = None) -> int | None:
    """Safely coerce a value to int, returning default on None or invalid input."""
    if value is None or isinstance(value, bool):
        return default
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


@dataclass(slots=True)
class MdmSnapshot:
    """Normalized state snapshot returned by MDM /api/list."""

    downloads: list[dict[str, Any]] = field(default_factory=list)
    speed: int = 0
    free_space: int | None = None
    categories: list[dict[str, str]] = field(default_factory=list)
    queues: list[dict[str, Any]] = field(default_factory=list)
    active_count: int = 0
    queued_count: int = 0
    stopped_count: int = 0
    complete_count: int = 0
    error_count: int = 0
    total_count: int = 0


class MdmDataUpdateCoordinator(DataUpdateCoordinator[MdmSnapshot]):
    """Coordinate polling and commands for a single MDM server."""

    config_entry: ConfigEntry

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        client: MdmApiClient,
    ) -> None:
        self.client = client
        self.active_interval = int(
            entry.options.get(CONF_ACTIVE_INTERVAL, DEFAULT_ACTIVE_INTERVAL)
        )
        self.idle_interval = int(
            entry.options.get(CONF_IDLE_INTERVAL, DEFAULT_IDLE_INTERVAL)
        )
        self.low_disk_threshold_gb = int(
            entry.options.get(CONF_LOW_DISK_THRESHOLD_GB, DEFAULT_LOW_DISK_THRESHOLD_GB)
        )
        self.low_disk_threshold_bytes = self.low_disk_threshold_gb * 1_000_000_000
        self.selected_download_id: int | None = None
        self.selected_category_key: str = ""
        self._known_statuses: dict[int, str] = {}
        self._initialized = False

        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=f"{DOMAIN}_{entry.entry_id}",
            update_interval=timedelta(seconds=self.idle_interval),
        )

    async def _async_update_data(self) -> MdmSnapshot:
        """Fetch latest state from MDM and adapt polling interval."""
        try:
            raw = await self.client.get_list()
        except MdmAuthError as err:
            raise ConfigEntryAuthFailed(str(err)) from err
        except MdmApiError as err:
            raise UpdateFailed(str(err)) from err

        downloads: list[dict[str, Any]] = list(raw.get("downloads") or [])
        speed = _safe_int(raw.get("speed"), 0) or 0
        free_space = _safe_int(raw.get("free"), None)
        categories = list(raw.get("categories") or [])
        queues = list(raw.get("queues") or [])

        active_count = 0
        queued_count = 0
        stopped_count = 0
        complete_count = 0
        error_count = 0

        current_statuses: dict[int, str] = {}

        for item in downloads:
            dl_id = _safe_int(item.get("id"), None)
            status = str(item.get("status") or "")

            if status == STATUS_DOWNLOADING:
                active_count += 1
            elif status == STATUS_QUEUED:
                queued_count += 1
            elif status == STATUS_STOPPED:
                stopped_count += 1
            elif status == STATUS_COMPLETE:
                complete_count += 1
            elif status == STATUS_ERROR:
                error_count += 1

            if dl_id is None:
                continue

            current_statuses[dl_id] = status

            if self._initialized:
                prev_status = self._known_statuses.get(dl_id)
                if status == STATUS_COMPLETE and prev_status != STATUS_COMPLETE:
                    self.hass.bus.async_fire(
                        EVENT_DOWNLOAD_COMPLETED,
                        {
                            "entry_id": self.config_entry.entry_id,
                            "id": dl_id,
                            "file": item.get("file", ""),
                            "size": item.get("size"),
                            "category": item.get("category", ""),
                            "kind": item.get("kind"),
                        },
                    )
                elif status == STATUS_ERROR and prev_status != STATUS_ERROR:
                    self.hass.bus.async_fire(
                        EVENT_DOWNLOAD_FAILED,
                        {
                            "entry_id": self.config_entry.entry_id,
                            "id": dl_id,
                            "file": item.get("file", ""),
                            "error": item.get("error", ""),
                            "category": item.get("category", ""),
                            "kind": item.get("kind"),
                        },
                    )

        self._known_statuses = current_statuses
        self._initialized = True

        if (
            self.selected_download_id is not None
            and self.selected_download_id not in current_statuses
        ):
            self.selected_download_id = None

        live_category_keys = {
            str(cat.get("key") or "").strip()
            for cat in categories
            if str(cat.get("key") or "").strip()
        }
        if self.selected_category_key and self.selected_category_key not in live_category_keys:
            self.selected_category_key = ""

        target_seconds = (
            self.active_interval
            if (active_count > 0 or queued_count > 0)
            else self.idle_interval
        )
        desired_interval = timedelta(seconds=target_seconds)
        if self.update_interval != desired_interval:
            self.update_interval = desired_interval

        return MdmSnapshot(
            downloads=downloads,
            speed=speed,
            free_space=free_space,
            categories=categories,
            queues=queues,
            active_count=active_count,
            queued_count=queued_count,
            stopped_count=stopped_count,
            complete_count=complete_count,
            error_count=error_count,
            total_count=len(downloads),
        )

    def set_selected_download(self, dl_id: int | None) -> None:
        """Select a download ID for scoped single-item controls."""
        self.selected_download_id = dl_id
        self.async_update_listeners()

    def get_selected_download(self) -> dict[str, Any] | None:
        """Return the currently selected download item, resetting if absent."""
        if self.selected_download_id is None or not self.data:
            return None
        for item in self.data.downloads:
            if _safe_int(item.get("id"), None) == self.selected_download_id:
                return item
        self.selected_download_id = None
        return None

    def _ids_by_statuses(self, statuses: tuple[str, ...]) -> list[int]:
        """Collect valid numeric download IDs matching any of the given statuses."""
        if not self.data:
            return []
        ids: list[int] = []
        for item in self.data.downloads:
            if item.get("status") in statuses:
                dl_id = _safe_int(item.get("id"), None)
                if dl_id is not None:
                    ids.append(dl_id)
        return ids

    async def async_pause_all(self) -> dict[str, Any]:
        """Pause all currently downloading items."""
        if not self.data:
            await self.async_refresh()
        ids = self._ids_by_statuses((STATUS_DOWNLOADING,))
        if not ids:
            return {"done": [], "skipped": []}
        result = await self.client.act("pause", ids)
        await self.async_request_refresh()
        return result

    async def async_resume_all(self) -> dict[str, Any]:
        """Start/resume all paused or queued items (excludes failed items)."""
        if not self.data:
            await self.async_refresh()
        ids = self._ids_by_statuses((STATUS_STOPPED, STATUS_QUEUED))
        if not ids:
            return {"done": [], "skipped": []}
        result = await self.client.act("start", ids)
        await self.async_request_refresh()
        return result

    async def async_retry_failed(self) -> dict[str, Any]:
        """Retry all failed (Error) downloads."""
        if not self.data:
            await self.async_refresh()
        ids = self._ids_by_statuses((STATUS_ERROR,))
        if not ids:
            return {"done": [], "skipped": []}
        result = await self.client.act("start", ids)
        await self.async_request_refresh()
        return result

    async def async_remove_downloads(
        self, ids: list[int], *, delete_file: bool = False
    ) -> dict[str, Any]:
        """Remove (or delete with files) downloads, pausing active ones first."""
        if not ids:
            return {"done": [], "skipped": []}

        active_ids: list[int] = []
        if self.data:
            status_map: dict[int, Any] = {}
            for item in self.data.downloads:
                dl_id = _safe_int(item.get("id"), None)
                if dl_id is not None:
                    status_map[dl_id] = item.get("status")
            active_ids = [i for i in ids if status_map.get(i) == STATUS_DOWNLOADING]

        if active_ids:
            await self.client.act("pause", active_ids)

        action = "delete" if delete_file else "remove"
        result = await self.client.act(action, ids)

        done_ids = list(result.get("done") or [])
        skipped_ids = list(result.get("skipped") or [])
        retry_ids = [i for i in skipped_ids if i in active_ids]
        if retry_ids:
            await asyncio.sleep(0.25)
            retry_res = await self.client.act(action, retry_ids)
            retry_done = list(retry_res.get("done") or [])
            retry_skipped = list(retry_res.get("skipped") or [])
            done_ids.extend(retry_done)
            skipped_ids = [i for i in skipped_ids if i not in retry_ids] + retry_skipped
            result = {"done": done_ids, "skipped": skipped_ids}

        if self.selected_download_id is not None and self.selected_download_id in done_ids:
            self.selected_download_id = None

        await self.async_request_refresh()
        return result

    async def async_clear_completed(self) -> dict[str, Any]:
        """Remove all completed entries from the MDM list (keeps files on disk)."""
        if not self.data:
            await self.async_refresh()
        ids = self._ids_by_statuses((STATUS_COMPLETE,))
        if not ids:
            return {"done": [], "skipped": []}
        result = await self.client.act("remove", ids)
        done_ids = list(result.get("done") or [])
        if self.selected_download_id is not None and self.selected_download_id in done_ids:
            self.selected_download_id = None
        await self.async_request_refresh()
        return result

    async def async_pause_selected(self) -> dict[str, Any]:
        """Pause the currently selected download."""
        item = self.get_selected_download()
        if item is None:
            raise HomeAssistantError("No download selected.")
        dl_id = _safe_int(item.get("id"), None)
        if dl_id is None:
            raise HomeAssistantError("Selected download has no valid ID.")
        if item.get("status") != STATUS_DOWNLOADING:
            raise HomeAssistantError(
                f"Download #{dl_id} is not currently downloading."
            )
        result = await self.client.act("pause", [dl_id])
        await self.async_request_refresh()
        return result

    async def async_resume_selected(self) -> dict[str, Any]:
        """Start, resume, or retry the currently selected download."""
        item = self.get_selected_download()
        if item is None:
            raise HomeAssistantError("No download selected.")
        dl_id = _safe_int(item.get("id"), None)
        if dl_id is None:
            raise HomeAssistantError("Selected download has no valid ID.")
        status = str(item.get("status") or "")
        if status not in (STATUS_STOPPED, STATUS_QUEUED, STATUS_ERROR):
            raise HomeAssistantError(
                f"Download #{dl_id} cannot be resumed (status: {status or 'unknown'})."
            )
        result = await self.client.act("start", [dl_id])
        await self.async_request_refresh()
        return result

    async def async_remove_selected(self) -> dict[str, Any]:
        """Remove the currently selected download from the MDM list (keeps file on disk)."""
        item = self.get_selected_download()
        if item is None:
            raise HomeAssistantError("No download selected.")
        dl_id = _safe_int(item.get("id"), None)
        if dl_id is None:
            raise HomeAssistantError("Selected download has no valid ID.")
        result = await self.async_remove_downloads([dl_id], delete_file=False)
        self.selected_download_id = None
        self.async_update_listeners()
        return result
