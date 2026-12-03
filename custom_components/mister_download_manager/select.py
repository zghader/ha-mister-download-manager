"""Select entities for Mister Download Manager."""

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
AUTO_CATEGORY_OPTION = "Automatic"
_ID_PREFIX_RE = re.compile(r"^#(\d+)\b")

SELECTED_DOWNLOAD_DESCRIPTION = SelectEntityDescription(
    key="selected_download",
    translation_key="selected_download",
    icon="mdi:cursor-default-click-outline",
)

SAVE_LOCATION_DESCRIPTION = SelectEntityDescription(
    key="save_location",
    translation_key="save_location",
    icon="mdi:folder-download-outline",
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
    async_add_entities(
        [
            MdmSelectedDownloadSelect(coordinator, entry),
            MdmSaveLocationSelect(coordinator, entry),
        ]
    )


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


class MdmSaveLocationSelect(MdmEntity, SelectEntity):
    """Select entity tracking the preferred live MDM category (save location)."""

    entity_description = SAVE_LOCATION_DESCRIPTION
    _unrecorded_attributes = frozenset({"categories", "category_keys"})

    def __init__(
        self,
        coordinator: MdmDataUpdateCoordinator,
        entry: ConfigEntry,
    ) -> None:
        super().__init__(coordinator, entry, SAVE_LOCATION_DESCRIPTION.key)

    def _category_entries(self) -> list[tuple[str, str]]:
        """Return deduplicated (display_label, key) pairs in MDM's live order."""
        if not self.coordinator.data:
            return []
        entries: list[tuple[str, str]] = []
        seen_keys: set[str] = set()
        seen_labels: set[str] = {AUTO_CATEGORY_OPTION}

        for cat in self.coordinator.data.categories:
            key = str(cat.get("key") or "").strip()
            if not key or key in seen_keys:
                continue
            raw_label = str(cat.get("name") or key).strip()
            if not raw_label:
                continue
            label = raw_label
            if label in seen_labels:
                label = f"{raw_label} ({key})"
                if label in seen_labels:
                    continue
            seen_keys.add(key)
            seen_labels.add(label)
            entries.append((label, key))

        return entries

    @property
    def options(self) -> list[str]:
        """Return 'Automatic' plus all live MDM categories."""
        return [AUTO_CATEGORY_OPTION, *(label for label, _ in self._category_entries())]

    @property
    def current_option(self) -> str:
        """Return the selected category label, or 'Automatic' if unset/removed."""
        selected_key = self.coordinator.selected_category_key
        if not selected_key:
            return AUTO_CATEGORY_OPTION
        for label, key in self._category_entries():
            if key == selected_key:
                return label
        self.coordinator.selected_category_key = ""
        return AUTO_CATEGORY_OPTION

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Expose selected category key and live MDM category metadata."""
        entries = self._category_entries()
        _ = self.current_option  # Ensure stale keys reset cleanly before reporting
        return {
            "selected_key": self.coordinator.selected_category_key,
            "category_keys": [key for _, key in entries],
            "categories": [{"key": key, "name": label} for label, key in entries],
        }

    async def async_select_option(self, option: str) -> None:
        """Select 'Automatic' or a live MDM save location (category)."""
        if option == AUTO_CATEGORY_OPTION:
            self.coordinator.selected_category_key = ""
            self.async_write_ha_state()
            return

        label_to_key = {label: key for label, key in self._category_entries()}
        if option not in label_to_key:
            raise ServiceValidationError(
                f"Save location '{option}' is not available."
            )

        self.coordinator.selected_category_key = label_to_key[option]
        self.async_write_ha_state()
