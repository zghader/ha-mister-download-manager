"""Switch entities for Mister Download Manager queues."""

from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import MdmDataUpdateCoordinator


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up Mister Download Manager queue switches."""
    coordinator: MdmDataUpdateCoordinator = entry.runtime_data
    known_queues: set[str] = set()

    @callback
    def _async_discover_queues() -> None:
        if not coordinator.data:
            return
        new_entities: list[MdmQueueSwitch] = []
        for queue in coordinator.data.queues:
            name = str(queue.get("name") or "")
            if name and name not in known_queues:
                known_queues.add(name)
                new_entities.append(MdmQueueSwitch(coordinator, entry, name))
        if new_entities:
            async_add_entities(new_entities)

    _async_discover_queues()
    entry.async_on_unload(coordinator.async_add_listener(_async_discover_queues))


class MdmQueueSwitch(CoordinatorEntity[MdmDataUpdateCoordinator], SwitchEntity):
    """Switch representing an MDM download queue (start/stop)."""

    _attr_has_entity_name = True
    _attr_icon = "mdi:playlist-play"

    def __init__(
        self,
        coordinator: MdmDataUpdateCoordinator,
        entry: ConfigEntry,
        queue_name: str,
    ) -> None:
        super().__init__(coordinator)
        self._queue_name = queue_name
        slug = queue_name.lower().replace(" ", "_")
        self._attr_unique_id = f"{entry.entry_id}_queue_{slug}"
        self._attr_name = f"Queue: {queue_name}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            name=entry.title,
            manufacturer="Mister Download Manager",
            model="MDM Remote Control",
            configuration_url=coordinator.client.base_url,
        )

    def _get_queue(self) -> dict[str, Any] | None:
        if not self.coordinator.data:
            return None
        for queue in self.coordinator.data.queues:
            if queue.get("name") == self._queue_name:
                return queue
        return None

    @property
    def available(self) -> bool:
        """Return whether the queue exists and MDM is reachable."""
        return super().available and self._get_queue() is not None

    @property
    def is_on(self) -> bool | None:
        """Return True if the queue is running."""
        queue = self._get_queue()
        if queue is None:
            return None
        return bool(queue.get("running", False))

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        """Return queue membership metadata."""
        queue = self._get_queue()
        if queue is None:
            return None
        ids = queue.get("ids") or []
        return {
            "queue_name": self._queue_name,
            "download_count": len(ids),
            "download_ids": ids,
        }

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Start the MDM queue."""
        await self.coordinator.client.set_queue(self._queue_name, True)
        await self.coordinator.async_request_refresh()

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Stop the MDM queue."""
        await self.coordinator.client.set_queue(self._queue_name, False)
        await self.coordinator.async_request_refresh()
