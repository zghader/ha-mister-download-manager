"""Constants for the Mister Download Manager integration."""

from __future__ import annotations

DOMAIN = "mister_download_manager"
VERSION = "1.0.0"

CONF_URL = "url"
CONF_TOKEN = "token"
CONF_PAIR_CODE = "pair_code"
CONF_DEVICE_NAME = "device_name"
CONF_DEVICE_ID = "device_id"
CONF_VERIFY_SSL = "verify_ssl"
CONF_ACTIVE_INTERVAL = "active_interval"
CONF_IDLE_INTERVAL = "idle_interval"

DEFAULT_URL = "https://127.0.0.1:8463"
DEFAULT_DEVICE_NAME = "Home Assistant"
DEFAULT_VERIFY_SSL = False
DEFAULT_ACTIVE_INTERVAL = 3
DEFAULT_IDLE_INTERVAL = 15

FRONTEND_URL_BASE = f"/{DOMAIN}"
CARD_FILENAME = "mister-download-manager-card.js"
CARD_URL = f"{FRONTEND_URL_BASE}/{CARD_FILENAME}"

STATUS_DOWNLOADING = "Downloading"
STATUS_QUEUED = "Queued"
STATUS_STOPPED = "Stopped"
STATUS_COMPLETE = "Complete"
STATUS_ERROR = "Error"

EVENT_DOWNLOAD_COMPLETED = f"{DOMAIN}_download_completed"
EVENT_DOWNLOAD_FAILED = f"{DOMAIN}_download_failed"

SERVICE_ADD_DOWNLOAD = "add_download"
SERVICE_ADD_TORRENT = "add_torrent"
SERVICE_PAUSE_DOWNLOAD = "pause_download"
SERVICE_RESUME_DOWNLOAD = "resume_download"
SERVICE_REMOVE_DOWNLOAD = "remove_download"
SERVICE_SET_QUEUE = "set_queue"

MAX_TORRENT_BYTES = 10 * 1024 * 1024
REQUEST_TIMEOUT_SECONDS = 15
