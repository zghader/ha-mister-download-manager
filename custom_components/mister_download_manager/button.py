"""Button entities for Mister Download Manager."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

from homeassistant.components.button import ButtonEntity, ButtonEntityDescription
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import MdmDataUpdateCoordinator


@dataclass(frozen=True, kw_only=True)
class MdmButtonDescription(ButtonEntityDescription):
    """Describes an MDM button entity."""

    press_fn: Callable[[MdmDataUpdateCoordinator], Awaitable[Any]]


BUTTON_DESCRIPTIONS: tuple[MdmButtonDescription, ...] = (
    MdmButtonDescription(
        key="pause_all",
        translation_key="pause_all",
        name="Pause all downloads",
        icon="mdi:pause-circle",
        press_fn=lambda coord: coord.async_pause_all(),
    ),
    MdmButtonDescription(
        key="resume_all",
        translation_key="resume_all",
        name="Resume all downloads",
        icon="mdi:play-circle",
        press_fn=lambda coord: coord.async_resume_all(),
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up Mister Download Manager buttons from a config entry."""
    coordinator: MdmDataUpdateCoordinator = entry.runtime_data
    async_add_entities(
        MdmButtonEntity(coordinator, entry, description)
        for description in BUTTON_DESCRIPTIONS
    )


class MdmButtonEntity(CoordinatorEntity[MdmDataUpdateCoordinator], ButtonEntity):
    """Representation of a Mister Download Manager action button."""

    entity_description: MdmButtonDescription
    _attr_has_entity_name = True

    def __init__(
        self,
        coordinator: MdmDataUpdateCoordinator,
        entry: ConfigEntry,
        description: MdmButtonDescription,
    ) -> None:
        super().__init__(coordinator)
        self.entity_description = description
        self._attr_unique_id = f"{entry.entry_id}_{description.key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            name=entry.title,
            manufacturer="Mister Download Manager",
            model="MDM Remote Control",
            configuration_url=coordinator.client.base_url,
        )

    async def async_press(self) -> None:
        """Handle the button press."""
        await self.entity_description.press_fn(self.coordinator)
