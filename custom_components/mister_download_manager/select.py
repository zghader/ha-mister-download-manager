"""Select entity for choosing a single Mister Download Manager download."""

from __future__ import annotations

import re
from typing import Any

from homeassistant.components.select import SelectEntity, SelectEntityDescription
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .api import MdmApiError
from .const import STATUS_STOPPED
from .coordinator import MdmDataUpdateCoordinator, _safe_int
from .entity import MdmEntity
from .sensor import _sorted_downloads, _truncate

NONE_OPTION = "None"
_ID_PREFIX_RE = re.compile(r"^#(\d+)\b")

SELECTED_DOWNLOAD_DESCRIPTION = SelectEntityDescription(
    key="selected_download",
    translation_key="selected_download",
    icon="mdi:cursor-default-click-outline",
)


def _display_status(raw_status: Any) -> str:
    """Return a concise user-facing status label for the selector dropdown."""
    status = str(raw_status or "").strip()
    if status == STATUS_STOPPED:
        return "Paused"
    return status or "Unknown"


def format_download_option(item: dict[str, Any]) -> str | None:
    """Format a download item into a concise '#<id> · <file> (<status>)' option."""
    dl_id = _safe_int(item.get("id"), None)
    if dl_id is None:
        return None
    filename = _truncate(item.get("file") or "Unnamed download", 50)
    status = _display_status(item.get("status"))
    return f"#{dl_id} · {filename} ({status})"


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up Mister Download Manager select entities from a config entry."""
    coordinator: MdmDataUpdateCoordinator = entry.runtime_data
    async_add_entities([MdmSelectedDownloadSelect(coordinator, entry)])


class MdmSelectedDownloadSelect(MdmEntity, SelectEntity):
    """Select entity tracking a single download ID for scoped Pause/Resume/Remove buttons."""

    entity_description = SELECTED_DOWNLOAD_DESCRIPTION
    _unrecorded_attributes = frozenset({"file"})

    def __init__(
        self,
        coordinator: MdmDataUpdateCoordinator,
        entry: ConfigEntry,
    ) -> None:
        super().__init__(coordinator, entry, SELECTED_DOWNLOAD_DESCRIPTION.key)

    def _option_map(self) -> dict[str, int]:
        """Build ordered mapping of dropdown option label -> download ID."""
        if not self.coordinator.data:
            return {}
        mapping: dict[str, int] = {}
        for item in _sorted_downloads(self.coordinator.data):
            dl_id = _safe_int(item.get("id"), None)
            label = format_download_option(item)
            if dl_id is not None and label is not None:
                mapping[label] = dl_id
        return mapping

    @property
    def options(self) -> list[str]:
        """Return available download choices plus 'None'."""
        return [NONE_OPTION, *self._option_map().keys()]

    @property
    def current_option(self) -> str:
        """Return the formatted label for the selected download, or 'None'."""
        selected = self.coordinator.get_selected_download()
        if selected is None:
            return NONE_OPTION
        return format_download_option(selected) or NONE_OPTION

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Expose selected download metadata for automations and cards."""
        selected = self.coordinator.get_selected_download()
        if selected is None:
            return {"selected_id": None}
        return {
            "selected_id": _safe_int(selected.get("id"), None),
            "file": _truncate(selected.get("file") or "Unnamed download", 120),
            "status": str(selected.get("status") or ""),
        }

    async def async_select_option(self, option: str) -> None:
        """Select a download option (or 'None' to clear selection)."""
        try:
            if option == NONE_OPTION:
                self.coordinator.set_selected_download(None)
                return

            option_map = self._option_map()
            dl_id = option_map.get(option)

            if dl_id is None:
                match = _ID_PREFIX_RE.match(option.strip())
                if match:
                    candidate_id = int(match.group(1))
                    if candidate_id in option_map.values():
                        dl_id = candidate_id

            if dl_id is None:
                raise ServiceValidationError(
                    f"Download option '{option}' is not available."
                )

            self.coordinator.set_selected_download(dl_id)
        except MdmApiError as err:
            raise HomeAssistantError(str(err)) from err
