"""Sensor entities for Mister Download Manager."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
import json
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import PERCENTAGE, UnitOfDataRate, UnitOfInformation
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import (
    MAX_ATTR_DOWNLOADS,
    MAX_ATTR_JSON_BYTES,
    STATUS_COMPLETE,
    STATUS_DOWNLOADING,
    STATUS_ERROR,
    STATUS_QUEUED,
    STATUS_STOPPED,
)
from .coordinator import MdmDataUpdateCoordinator, MdmSnapshot, _safe_int
from .entity import MdmEntity

_STATUS_ORDER: dict[str, int] = {
    STATUS_DOWNLOADING: 0,
    STATUS_ERROR: 1,
    STATUS_QUEUED: 2,
    STATUS_STOPPED: 3,
    STATUS_COMPLETE: 4,
}


@dataclass(frozen=True, kw_only=True)
class MdmSensorDescription(SensorEntityDescription):
    """Describes an MDM sensor entity."""

    value_fn: Callable[[MdmSnapshot], str | int | float | None]
    attrs_fn: Callable[[MdmSnapshot], dict[str, Any]] | None = None


@dataclass(slots=True)
class _UnfinishedTotals:
    """Aggregated metrics across unfinished downloads."""

    unfinished: int = 0
    downloaded: int = 0
    total_size: int = 0
    remaining: int = 0
    active_remaining: int = 0
    known_active_speed: int = 0
    unknown_size_count: int = 0
    unknown_active_count: int = 0


def _fmt_bytes(value: int | float | None) -> str:
    """Format a byte count into a compact decimal SI (1000-based) string."""
    if value is None or value < 0:
        return "Unknown"
    num = float(value)
    if num < 1_000:
        return f"{int(num)} B"
    if num < 1_000_000:
        return f"{num / 1_000:.1f} KB"
    if num < 1_000_000_000:
        return f"{num / 1_000_000:.1f} MB"
    if num < 1_000_000_000_000:
        return f"{num / 1_000_000_000:.2f} GB"
    return f"{num / 1_000_000_000_000:.2f} TB"


def _fmt_speed(bps: int | float | None) -> str:
    """Format bytes/second into a compact decimal SI (1000-based) rate."""
    if not bps or bps <= 0:
        return "0 KB/s"
    num = float(bps)
    if num < 1_000_000:
        return f"{num / 1_000:.1f} KB/s"
    return f"{num / 1_000_000:.2f} MB/s"


def _fmt_eta(seconds: int | float | None) -> str | None:
    """Format remaining seconds into a compact duration string."""
    if seconds is None or seconds <= 0:
        return None
    total = int(seconds)
    if total < 60:
        return f"{total}s"
    minutes, sec = divmod(total, 60)
    if minutes < 60:
        return f"{minutes}m {sec}s"
    hours, rem_min = divmod(minutes, 60)
    if hours < 24:
        return f"{hours}h {rem_min}m"
    days, rem_hr = divmod(hours, 24)
    return f"{days}d {rem_hr}h"


def _truncate(text: str | None, limit: int) -> str:
    """Truncate text cleanly for Home Assistant states and attributes."""
    if not text:
        return ""
    cleaned = str(text).strip()
    if len(cleaned) <= limit:
        return cleaned
    return f"{cleaned[: limit - 1]}…"


def _normalize_download(item: dict[str, Any]) -> dict[str, Any]:
    """Build a compact, dashboard-friendly representation of an MDM download."""
    status = str(item.get("status") or STATUS_STOPPED)
    raw_size = _safe_int(item.get("size"), None)
    downloaded = max(0, _safe_int(item.get("downloaded"), 0) or 0)
    speed = max(0, _safe_int(item.get("speed"), 0) or 0)

    if raw_size is not None and raw_size > 0:
        size: int | None = raw_size
    elif status == STATUS_COMPLETE and downloaded > 0:
        size = downloaded
    else:
        size = None

    if size is not None and size > 0:
        progress: float | None = round(min(100.0, (100.0 * downloaded) / size), 1)
        remaining: int | None = max(0, size - downloaded)
    elif status == STATUS_COMPLETE:
        progress = 100.0
        remaining = 0
    else:
        progress = None
        remaining = None

    raw_left = item.get("left")
    eta_seconds: int | None = None
    if isinstance(raw_left, (int, float)) and not isinstance(raw_left, bool) and raw_left > 0:
        eta_seconds = int(raw_left)
    elif status == STATUS_DOWNLOADING and remaining is not None and speed > 0:
        eta_seconds = int(remaining / speed)

    normalized: dict[str, Any] = {
        "id": _safe_int(item.get("id"), None),
        "file": _truncate(item.get("file") or "Unnamed download", 120),
        "status": status,
        "progress": progress,
        "downloaded": downloaded,
        "downloaded_fmt": _fmt_bytes(downloaded),
        "size": size,
        "size_fmt": _fmt_bytes(size),
        "remaining": remaining,
        "remaining_fmt": _fmt_bytes(remaining) if remaining is not None else None,
        "speed": speed,
        "speed_fmt": _fmt_speed(speed),
        "eta_seconds": eta_seconds,
        "eta_fmt": _fmt_eta(eta_seconds),
        "category": item.get("category") or "",
        "added": item.get("added"),
    }
    if item.get("kind"):
        normalized["kind"] = item["kind"]
    if item.get("error"):
        normalized["error"] = _truncate(item["error"], 160)
    return normalized


def _sorted_downloads(snapshot: MdmSnapshot) -> list[dict[str, Any]]:
    """Sort downloads: active first, then error, queued, paused, completed; newest ID first."""
    return sorted(
        snapshot.downloads,
        key=lambda item: (
            _STATUS_ORDER.get(str(item.get("status") or ""), 5),
            -(_safe_int(item.get("id"), 0) or 0),
        ),
    )


def _cap_normalized_downloads(
    items: list[dict[str, Any]],
    *,
    max_items: int = MAX_ATTR_DOWNLOADS,
    max_bytes: int = MAX_ATTR_JSON_BYTES,
) -> tuple[list[dict[str, Any]], bool]:
    """Normalize downloads while staying strictly within count and UTF-8 JSON byte budgets."""
    result: list[dict[str, Any]] = []
    used_bytes = 2  # JSON array brackets "[]"
    truncated = False

    for index, item in enumerate(items):
        if index >= max_items:
            truncated = True
            break
        normalized = _normalize_download(item)
        item_bytes = len(
            json.dumps(normalized, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        )
        separator_bytes = 1 if result else 0
        if result and (used_bytes + separator_bytes + item_bytes) > max_bytes:
            truncated = True
            break
        result.append(normalized)
        used_bytes += separator_bytes + item_bytes

    return result, truncated


def _downloads_by_status(
    snapshot: MdmSnapshot, status: str, limit: int = 25
) -> list[dict[str, Any]]:
    """Return normalized downloads matching a given status, newest first, within safe byte caps."""
    matched = [
        item for item in _sorted_downloads(snapshot) if str(item.get("status") or "") == status
    ]
    capped, _ = _cap_normalized_downloads(matched, max_items=limit)
    return capped


def _unfinished_totals(snapshot: MdmSnapshot) -> _UnfinishedTotals:
    """Compute byte, speed, and unknown-size totals across unfinished downloads."""
    totals = _UnfinishedTotals()

    for item in snapshot.downloads:
        status = str(item.get("status") or "")
        if status == STATUS_COMPLETE:
            continue
        totals.unfinished += 1
        downloaded = max(0, _safe_int(item.get("downloaded"), 0) or 0)
        raw_size = _safe_int(item.get("size"), None)
        speed = max(0, _safe_int(item.get("speed"), 0) or 0)

        if raw_size is not None and raw_size > 0:
            clamped = min(downloaded, raw_size)
            rem = max(0, raw_size - downloaded)
            totals.downloaded += clamped
            totals.total_size += raw_size
            totals.remaining += rem
            if status == STATUS_DOWNLOADING:
                totals.active_remaining += rem
                totals.known_active_speed += speed
        else:
            totals.unknown_size_count += 1
            if status == STATUS_DOWNLOADING:
                totals.unknown_active_count += 1

    return totals


def _overall_progress(snapshot: MdmSnapshot) -> float:
    """Compute overall completion percentage across unfinished downloads."""
    totals = _unfinished_totals(snapshot)
    if totals.unfinished == 0:
        return 100.0 if snapshot.complete_count > 0 else 0.0
    if totals.total_size <= 0:
        return 0.0
    return round(min(100.0, (100.0 * totals.downloaded) / totals.total_size), 1)


def _eta_seconds(snapshot: MdmSnapshot) -> int | None:
    """Compute overall estimated seconds remaining for active downloads with known sizes."""
    if snapshot.active_count <= 0:
        return None
    totals = _unfinished_totals(snapshot)

    effective_speed = totals.known_active_speed
    if effective_speed <= 0 and totals.unknown_active_count == 0 and snapshot.speed > 0:
        effective_speed = snapshot.speed

    if effective_speed > 0 and totals.active_remaining > 0:
        return int(totals.active_remaining / effective_speed)

    max_left = 0
    for item in snapshot.downloads:
        if item.get("status") == STATUS_DOWNLOADING:
            left = item.get("left")
            if isinstance(left, (int, float)) and not isinstance(left, bool) and left > max_left:
                max_left = int(left)
    return max_left if max_left > 0 else None


def _eta_text(snapshot: MdmSnapshot) -> str:
    """Return human-readable ETA for active downloads."""
    if snapshot.active_count <= 0:
        return "Idle"
    secs = _eta_seconds(snapshot)
    if secs is None:
        return "Calculating..."
    return _fmt_eta(secs) or "<1s"


def _status_value(snapshot: MdmSnapshot) -> str:
    """Return high-level MDM operational status (lowercase ENUM slug)."""
    if snapshot.active_count > 0:
        return "downloading"
    if snapshot.error_count > 0:
        return "error"
    if snapshot.queued_count > 0:
        return "queued"
    if snapshot.stopped_count > 0:
        return "paused"
    return "idle"


def _primary_download(snapshot: MdmSnapshot) -> dict[str, Any] | None:
    """Return the most relevant unfinished download (active > error > queued > paused)."""
    for item in _sorted_downloads(snapshot):
        if item.get("status") != STATUS_COMPLETE:
            return _normalize_download(item)
    return None


def _queue_summaries(snapshot: MdmSnapshot) -> list[dict[str, Any]]:
    """Summarize queues compactly for sensor attributes."""
    return [
        {
            "name": str(q.get("name") or ""),
            "running": bool(q.get("running", False)),
            "count": len(q.get("ids") or []),
        }
        for q in snapshot.queues
    ]


def _category_summaries(snapshot: MdmSnapshot) -> list[dict[str, str]]:
    """Summarize categories compactly for sensor attributes."""
    return [
        {
            "key": str(c.get("key") or ""),
            "name": str(c.get("name") or c.get("key") or ""),
        }
        for c in snapshot.categories
    ]


def _active_download_attrs(snapshot: MdmSnapshot) -> dict[str, Any]:
    return {
        "downloads": _downloads_by_status(snapshot, STATUS_DOWNLOADING),
        "total_downloads": snapshot.total_count,
    }


def _status_attrs(snapshot: MdmSnapshot) -> dict[str, Any]:
    cats = _category_summaries(snapshot)
    return {
        "active_count": snapshot.active_count,
        "paused_count": snapshot.stopped_count,
        "queued_count": snapshot.queued_count,
        "completed_count": snapshot.complete_count,
        "failed_count": snapshot.error_count,
        "total_count": snapshot.total_count,
        "categories": [c["name"] for c in cats],
        "category_keys": [c["key"] for c in cats],
        "queues": _queue_summaries(snapshot),
    }


def _total_download_attrs(snapshot: MdmSnapshot) -> dict[str, Any]:
    totals = _unfinished_totals(snapshot)
    sorted_all = _sorted_downloads(snapshot)
    capped, truncated = _cap_normalized_downloads(sorted_all, max_items=MAX_ATTR_DOWNLOADS)
    return {
        "downloads": capped,
        "truncated": truncated,
        "unfinished_count": totals.unfinished,
        "unknown_size_count": totals.unknown_size_count,
        "total_downloaded_fmt": _fmt_bytes(totals.downloaded),
        "total_size_fmt": _fmt_bytes(totals.total_size) if totals.total_size > 0 else "0 B",
        "total_remaining_fmt": _fmt_bytes(totals.remaining),
        "categories": _category_summaries(snapshot),
        "queues": _queue_summaries(snapshot),
    }


def _overall_progress_attrs(snapshot: MdmSnapshot) -> dict[str, Any]:
    totals = _unfinished_totals(snapshot)
    return {
        "unfinished_count": totals.unfinished,
        "unknown_size_count": totals.unknown_size_count,
        "downloaded_fmt": _fmt_bytes(totals.downloaded),
        "total_size_fmt": _fmt_bytes(totals.total_size) if totals.total_size > 0 else "0 B",
        "remaining_fmt": _fmt_bytes(totals.remaining),
    }


def _remaining_data_attrs(snapshot: MdmSnapshot) -> dict[str, Any]:
    totals = _unfinished_totals(snapshot)
    return {
        "total_downloaded_bytes": totals.downloaded,
        "total_size_bytes": totals.total_size,
        "unknown_size_count": totals.unknown_size_count,
        "formatted": _fmt_bytes(totals.remaining),
    }


def _current_download_value(snapshot: MdmSnapshot) -> str | None:
    primary = _primary_download(snapshot)
    if not primary:
        return None
    return primary.get("file") or None


def _current_download_attrs(snapshot: MdmSnapshot) -> dict[str, Any]:
    primary = _primary_download(snapshot)
    return dict(primary) if primary else {}


def _current_download_progress_value(snapshot: MdmSnapshot) -> float:
    primary = _primary_download(snapshot)
    if not primary or primary.get("progress") is None:
        return 0.0
    return float(primary["progress"])


def _current_download_progress_attrs(snapshot: MdmSnapshot) -> dict[str, Any]:
    primary = _primary_download(snapshot)
    if not primary:
        return {}
    return {
        "file": primary.get("file"),
        "status": primary.get("status"),
        "downloaded_fmt": primary.get("downloaded_fmt"),
        "size_fmt": primary.get("size_fmt"),
        "speed_fmt": primary.get("speed_fmt"),
        "eta_fmt": primary.get("eta_fmt"),
    }


SENSOR_DESCRIPTIONS: tuple[MdmSensorDescription, ...] = (
    MdmSensorDescription(
        key="status",
        translation_key="status",
        icon="mdi:cloud-download-outline",
        device_class=SensorDeviceClass.ENUM,
        options=["downloading", "queued", "paused", "error", "idle"],
        value_fn=_status_value,
        attrs_fn=_status_attrs,
    ),
    MdmSensorDescription(
        key="download_speed",
        translation_key="download_speed",
        icon="mdi:download-network",
        device_class=SensorDeviceClass.DATA_RATE,
        native_unit_of_measurement=UnitOfDataRate.BYTES_PER_SECOND,
        suggested_unit_of_measurement=UnitOfDataRate.MEGABYTES_PER_SECOND,
        suggested_display_precision=2,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda data: data.speed,
        attrs_fn=lambda data: {
            "speed_bps": data.speed,
            "formatted": _fmt_speed(data.speed),
        },
    ),
    MdmSensorDescription(
        key="active_downloads",
        translation_key="active_downloads",
        icon="mdi:download",
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda data: data.active_count,
        attrs_fn=_active_download_attrs,
    ),
    MdmSensorDescription(
        key="queued_downloads",
        translation_key="queued_downloads",
        icon="mdi:tray-full",
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda data: data.queued_count,
        attrs_fn=lambda data: {"downloads": _downloads_by_status(data, STATUS_QUEUED)},
    ),
    MdmSensorDescription(
        key="stopped_downloads",
        translation_key="stopped_downloads",
        icon="mdi:pause-circle-outline",
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda data: data.stopped_count,
        attrs_fn=lambda data: {"downloads": _downloads_by_status(data, STATUS_STOPPED)},
    ),
    MdmSensorDescription(
        key="completed_downloads",
        translation_key="completed_downloads",
        icon="mdi:check-circle-outline",
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda data: data.complete_count,
        attrs_fn=lambda data: {"downloads": _downloads_by_status(data, STATUS_COMPLETE)},
    ),
    MdmSensorDescription(
        key="error_downloads",
        translation_key="error_downloads",
        icon="mdi:alert-circle-outline",
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda data: data.error_count,
        attrs_fn=lambda data: {"downloads": _downloads_by_status(data, STATUS_ERROR)},
    ),
    MdmSensorDescription(
        key="total_downloads",
        translation_key="total_downloads",
        icon="mdi:format-list-bulleted",
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda data: data.total_count,
        attrs_fn=_total_download_attrs,
    ),
    MdmSensorDescription(
        key="overall_progress",
        translation_key="overall_progress",
        icon="mdi:progress-download",
        native_unit_of_measurement=PERCENTAGE,
        suggested_display_precision=1,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=_overall_progress,
        attrs_fn=_overall_progress_attrs,
    ),
    MdmSensorDescription(
        key="remaining_data",
        translation_key="remaining_data",
        icon="mdi:database-arrow-down",
        device_class=SensorDeviceClass.DATA_SIZE,
        native_unit_of_measurement=UnitOfInformation.BYTES,
        suggested_unit_of_measurement=UnitOfInformation.GIGABYTES,
        suggested_display_precision=2,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda data: _unfinished_totals(data).remaining,
        attrs_fn=_remaining_data_attrs,
    ),
    MdmSensorDescription(
        key="eta",
        translation_key="eta",
        icon="mdi:timer-sand",
        value_fn=_eta_text,
        attrs_fn=lambda data: {"seconds": _eta_seconds(data)},
    ),
    MdmSensorDescription(
        key="current_download",
        translation_key="current_download",
        icon="mdi:file-download",
        value_fn=_current_download_value,
        attrs_fn=_current_download_attrs,
    ),
    MdmSensorDescription(
        key="current_download_progress",
        translation_key="current_download_progress",
        icon="mdi:percent-circle",
        native_unit_of_measurement=PERCENTAGE,
        suggested_display_precision=1,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=_current_download_progress_value,
        attrs_fn=_current_download_progress_attrs,
    ),
    MdmSensorDescription(
        key="free_space",
        translation_key="free_space",
        icon="mdi:harddisk",
        device_class=SensorDeviceClass.DATA_SIZE,
        native_unit_of_measurement=UnitOfInformation.BYTES,
        suggested_unit_of_measurement=UnitOfInformation.GIGABYTES,
        suggested_display_precision=1,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda data: data.free_space,
        attrs_fn=lambda data: {
            "free_bytes": data.free_space,
            "formatted": _fmt_bytes(data.free_space),
        },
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


class MdmSensorEntity(MdmEntity, SensorEntity):
    """Representation of a Mister Download Manager sensor."""

    entity_description: MdmSensorDescription
    _unrecorded_attributes = frozenset(
        {
            "downloads",
            "categories",
            "category_keys",
            "queues",
            "formatted",
            "downloaded_fmt",
            "size_fmt",
            "remaining_fmt",
            "speed_fmt",
            "eta_fmt",
            "total_size_fmt",
            "total_downloaded_fmt",
            "total_remaining_fmt",
        }
    )

    def __init__(
        self,
        coordinator: MdmDataUpdateCoordinator,
        entry: ConfigEntry,
        description: MdmSensorDescription,
    ) -> None:
        super().__init__(coordinator, entry, description.key)
        self.entity_description = description

    @property
    def native_value(self) -> str | int | float | None:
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
