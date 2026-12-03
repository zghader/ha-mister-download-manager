"""Button entities for Mister Download Manager."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

from homeassistant.components.button import ButtonEntity, ButtonEntityDescription
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .api import MdmApiError
from .coordinator import MdmDataUpdateCoordinator
from .entity import MdmEntity


@dataclass(frozen=True, kw_only=True)
class MdmButtonDescription(ButtonEntityDescription):
    """Describes an MDM button entity."""

    press_fn: Callable[[MdmDataUpdateCoordinator], Awaitable[Any]]
    always_available: bool = False


BUTTON_DESCRIPTIONS: tuple[MdmButtonDescription, ...] = (
    MdmButtonDescription(
        key="pause_all",
        translation_key="pause_all",
        icon="mdi:pause-circle",
        press_fn=lambda coord: coord.async_pause_all(),
    ),
    MdmButtonDescription(
        key="resume_all",
        translation_key="resume_all",
        icon="mdi:play-circle",
        press_fn=lambda coord: coord.async_resume_all(),
    ),
    MdmButtonDescription(
        key="retry_failed",
        translation_key="retry_failed",
        icon="mdi:reload-alert",
        press_fn=lambda coord: coord.async_retry_failed(),
    ),
    MdmButtonDescription(
        key="clear_completed",
        translation_key="clear_completed",
        icon="mdi:broom",
        press_fn=lambda coord: coord.async_clear_completed(),
    ),
    MdmButtonDescription(
        key="refresh",
        translation_key="refresh",
        icon="mdi:refresh",
        always_available=True,
        press_fn=lambda coord: coord.async_refresh(),
    ),
    MdmButtonDescription(
        key="pause_selected",
        translation_key="pause_selected",
        icon="mdi:pause",
        press_fn=lambda coord: coord.async_pause_selected(),
    ),
    MdmButtonDescription(
        key="resume_selected",
        translation_key="resume_selected",
        icon="mdi:play",
        press_fn=lambda coord: coord.async_resume_selected(),
    ),
    MdmButtonDescription(
        key="remove_selected",
        translation_key="remove_selected",
        icon="mdi:playlist-remove",
        press_fn=lambda coord: coord.async_remove_selected(),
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


class MdmButtonEntity(MdmEntity, ButtonEntity):
    """Representation of a Mister Download Manager action button."""

    entity_description: MdmButtonDescription

    def __init__(
        self,
        coordinator: MdmDataUpdateCoordinator,
        entry: ConfigEntry,
        description: MdmButtonDescription,
    ) -> None:
        super().__init__(coordinator, entry, description.key)
        self.entity_description = description

    @property
    def available(self) -> bool:
        """Return availability (refresh stays available even when MDM is unreachable)."""
        if self.entity_description.always_available:
            return True
        return super().available

    async def async_press(self) -> None:
        """Handle the button press."""
        try:
            await self.entity_description.press_fn(self.coordinator)
        except MdmApiError as err:
            raise HomeAssistantError(str(err)) from err
