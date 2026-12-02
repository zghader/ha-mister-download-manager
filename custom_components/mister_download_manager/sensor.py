"""Sensor entities for Mister Download Manager."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import UnitOfDataRate, UnitOfInformation
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN, STATUS_DOWNLOADING
from .coordinator import MdmDataUpdateCoordinator, MdmSnapshot


@dataclass(frozen=True, kw_only=True)
class MdmSensorDescription(SensorEntityDescription):
    """Describes an MDM sensor entity."""

    value_fn: Callable[[MdmSnapshot], int | float | None]
    attrs_fn: Callable[[MdmSnapshot], dict[str, Any]] | None = None


def _active_download_attrs(snapshot: MdmSnapshot) -> dict[str, Any]:
    active = []
    for item in snapshot.downloads:
        if item.get("status") == STATUS_DOWNLOADING:
            size = item.get("size")
            downloaded = int(item.get("downloaded") or 0)
            pct = round((100.0 * downloaded / size), 1) if size else None
            active.append(
                {
                    "id": item.get("id"),
                    "file": item.get("file"),
                    "progress": pct,
                    "speed": item.get("speed", 0),
                    "downloaded": downloaded,
                    "size": size,
                    "left": item.get("left"),
                    "kind": item.get("kind"),
                    "category": item.get("category"),
                }
            )
    return {
        "downloads": active,
        "total_downloads": snapshot.total_count,
    }


SENSOR_DESCRIPTIONS: tuple[MdmSensorDescription, ...] = (
    MdmSensorDescription(
        key="download_speed",
        translation_key="download_speed",
        name="Download speed",
        icon="mdi:download-network",
        device_class=SensorDeviceClass.DATA_RATE,
        native_unit_of_measurement=UnitOfDataRate.BYTES_PER_SECOND,
        suggested_unit_of_measurement=UnitOfDataRate.MEGABYTES_PER_SECOND,
        suggested_display_precision=2,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda data: data.speed,
    ),
    MdmSensorDescription(
        key="active_downloads",
        translation_key="active_downloads",
        name="Active downloads",
        icon="mdi:download",
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda data: data.active_count,
        attrs_fn=_active_download_attrs,
    ),
    MdmSensorDescription(
        key="queued_downloads",
        translation_key="queued_downloads",
        name="Queued downloads",
        icon="mdi:tray-full",
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda data: data.queued_count,
    ),
    MdmSensorDescription(
        key="stopped_downloads",
        translation_key="stopped_downloads",
        name="Paused downloads",
        icon="mdi:pause-circle-outline",
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda data: data.stopped_count,
    ),
    MdmSensorDescription(
        key="completed_downloads",
        translation_key="completed_downloads",
        name="Completed downloads",
        icon="mdi:check-circle-outline",
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda data: data.complete_count,
    ),
    MdmSensorDescription(
        key="error_downloads",
        translation_key="error_downloads",
        name="Failed downloads",
        icon="mdi:alert-circle-outline",
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda data: data.error_count,
    ),
    MdmSensorDescription(
        key="free_space",
        translation_key="free_space",
        name="Free disk space",
        icon="mdi:harddisk",
        device_class=SensorDeviceClass.DATA_SIZE,
        native_unit_of_measurement=UnitOfInformation.BYTES,
        suggested_unit_of_measurement=UnitOfInformation.GIGABYTES,
        suggested_display_precision=1,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda data: data.free_space,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up Mister Download Manager sensors from a config entry."""
    coordinator: MdmDataUpdateCoordinator = entry.runtime_data
    async_add_entities(
        MdmSensorEntity(coordinator, entry, description)
        for description in SENSOR_DESCRIPTIONS
    )


class MdmSensorEntity(CoordinatorEntity[MdmDataUpdateCoordinator], SensorEntity):
    """Representation of a Mister Download Manager sensor."""

    entity_description: MdmSensorDescription
    _attr_has_entity_name = True

    def __init__(
        self,
        coordinator: MdmDataUpdateCoordinator,
        entry: ConfigEntry,
        description: MdmSensorDescription,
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

    @property
    def native_value(self) -> int | float | None:
        """Return the sensor value."""
        if not self.coordinator.data:
            return None
        return self.entity_description.value_fn(self.coordinator.data)

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        """Return optional extra state attributes."""
        if not self.coordinator.data or self.entity_description.attrs_fn is None:
            return None
        return self.entity_description.attrs_fn(self.coordinator.data)
