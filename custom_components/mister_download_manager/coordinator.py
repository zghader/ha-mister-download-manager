"""DataUpdateCoordinator for Mister Download Manager."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import timedelta
import logging
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import MdmApiClient, MdmApiError, MdmAuthError
from .const import (
    CONF_ACTIVE_INTERVAL,
    CONF_IDLE_INTERVAL,
    DEFAULT_ACTIVE_INTERVAL,
    DEFAULT_IDLE_INTERVAL,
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

    def as_ws_dict(self) -> dict[str, Any]:
        """Return JSON-serializable dict for the Lovelace dashboard card."""
        return {
            "downloads": self.downloads,
            "speed": self.speed,
            "free_space": self.free_space,
            "categories": self.categories,
            "queues": self.queues,
            "counts": {
                "active": self.active_count,
                "queued": self.queued_count,
                "stopped": self.stopped_count,
                "complete": self.complete_count,
                "error": self.error_count,
                "total": self.total_count,
            },
        }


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
        speed = int(raw.get("speed") or 0)
        free_raw = raw.get("free")
        free_space = int(free_raw) if free_raw is not None else None
        categories = list(raw.get("categories") or [])
        queues = list(raw.get("queues") or [])

        active_count = 0
        queued_count = 0
        stopped_count = 0
        complete_count = 0
        error_count = 0

        current_statuses: dict[int, str] = {}

        for item in downloads:
            dl_id = int(item.get("id", 0))
            status = str(item.get("status") or "")
            current_statuses[dl_id] = status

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

        target_seconds = self.active_interval if active_count > 0 else self.idle_interval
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

    async def async_pause_all(self) -> dict[str, Any]:
        """Pause all currently downloading items."""
        if not self.data:
            await self.async_refresh()
        ids = [
            int(d["id"])
            for d in (self.data.downloads if self.data else [])
            if d.get("status") == STATUS_DOWNLOADING
        ]
        result = await self.client.act("pause", ids)
        await self.async_request_refresh()
        return result

    async def async_resume_all(self) -> dict[str, Any]:
        """Start/resume all stopped or queued items."""
        if not self.data:
            await self.async_refresh()
        ids = [
            int(d["id"])
            for d in (self.data.downloads if self.data else [])
            if d.get("status") in (STATUS_STOPPED, STATUS_QUEUED, STATUS_ERROR)
        ]
        result = await self.client.act("start", ids)
        await self.async_request_refresh()
        return result

    async def async_remove_downloads(
        self, ids: list[int], *, delete_file: bool = False
    ) -> dict[str, Any]:
        """Remove (or delete with files) downloads, pausing active ones first."""
        active_ids: list[int] = []
        if self.data:
            status_map = {int(d["id"]): d.get("status") for d in self.data.downloads}
            active_ids = [i for i in ids if status_map.get(i) == STATUS_DOWNLOADING]
        if active_ids:
            await self.client.act("pause", active_ids)
        action = "delete" if delete_file else "remove"
        result = await self.client.act(action, ids)
        await self.async_request_refresh()
        return result
