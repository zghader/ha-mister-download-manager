"""Binary sensor entities for Mister Download Manager."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
    BinarySensorEntityDescription,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .coordinator import MdmDataUpdateCoordinator
from .entity import MdmEntity


@dataclass(frozen=True, kw_only=True)
class MdmBinarySensorDescription(BinarySensorEntityDescription):
    """Describes an MDM binary sensor entity."""

    is_on_fn: Callable[[MdmDataUpdateCoordinator], bool | None]
    always_available: bool = False


BINARY_SENSOR_DESCRIPTIONS: tuple[MdmBinarySensorDescription, ...] = (
    MdmBinarySensorDescription(
        key="downloading",
        translation_key="downloading",
        icon="mdi:download-network",
        device_class=BinarySensorDeviceClass.RUNNING,
        is_on_fn=lambda coord: coord.data.active_count > 0 if coord.data else None,
    ),
    MdmBinarySensorDescription(
        key="has_failed_downloads",
        translation_key="has_failed_downloads",
        icon="mdi:alert-circle",
        device_class=BinarySensorDeviceClass.PROBLEM,
        is_on_fn=lambda coord: coord.data.error_count > 0 if coord.data else None,
    ),
    MdmBinarySensorDescription(
        key="low_disk_space",
        translation_key="low_disk_space",
        icon="mdi:harddisk-remove",
        device_class=BinarySensorDeviceClass.PROBLEM,
        is_on_fn=lambda coord: (
            coord.data.free_space is not None
            and coord.data.free_space < coord.low_disk_threshold_bytes
            if coord.data
            else None
        ),
    ),
    MdmBinarySensorDescription(
        key="connectivity",
        translation_key="connectivity",
        icon="mdi:server-network",
        device_class=BinarySensorDeviceClass.CONNECTIVITY,
        entity_category=EntityCategory.DIAGNOSTIC,
        always_available=True,
        is_on_fn=lambda coord: coord.last_update_success,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up Mister Download Manager binary sensors from a config entry."""
    coordinator: MdmDataUpdateCoordinator = entry.runtime_data
    async_add_entities(
        MdmBinarySensorEntity(coordinator, entry, description)
        for description in BINARY_SENSOR_DESCRIPTIONS
    )


class MdmBinarySensorEntity(MdmEntity, BinarySensorEntity):
    """Representation of a Mister Download Manager binary sensor."""

    entity_description: MdmBinarySensorDescription

    def __init__(
        self,
        coordinator: MdmDataUpdateCoordinator,
        entry: ConfigEntry,
        description: MdmBinarySensorDescription,
    ) -> None:
        super().__init__(coordinator, entry, description.key)
        self.entity_description = description

    @property
    def available(self) -> bool:
        """Return availability (diagnostic connectivity stays available when offline)."""
        if self.entity_description.always_available:
            return True
        return super().available

    @property
    def is_on(self) -> bool | None:
        """Return True if the binary condition is active."""
        return self.entity_description.is_on_fn(self.coordinator)
