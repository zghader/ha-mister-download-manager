# Mister Download Manager (MDM) for Home Assistant

A 100% native Home Assistant custom integration for **[Mister Download Manager](https://github.com/anefzaoui/misterdownloadmanager)** using MDM's built-in Remote Control HTTPS API (default port `8463`).

## Features

- **UI Config, Reconfigure, Reauth & Options Flows:** Pair directly with MDM's one-time 8-digit pairing code (or supply an existing Bearer token), update host/port/SSL without deleting the entry, configure active/idle polling intervals and low-disk space threshold (GB), and automatically unpair on entry removal.
- **Native Home Assistant Entities (100% Native Cards Ready):**
  - **Sensors (14):** Status (ENUM: `downloading`, `queued`, `paused`, `error`, `idle`), Download speed, Free disk space, Active / Queued / Paused / Completed / Failed / Total downloads, Overall progress, Remaining data, ETA, Current download, Current download progress (all with decimal SI formatting and Recorder-safe `_unrecorded_attributes`).
  - **Binary Sensors (4):** Downloading, Has failed downloads, Low disk space, and diagnostic Connectivity (stays available when offline).
  - **Buttons (8):** Pause all, Resume all, Retry failed, Clear completed, Refresh (stays available when offline), plus scoped single-item Pause / Resume / Remove selected download buttons.
  - **Select (2):** Selected download dropdown (`#<id> · <file> (<status>)`) for mobile-friendly single-item control, and live **Save location** dropdown (`Automatic` + your MDM desktop Categories/folders).
  - **Switches (Dynamic):** One switch per MDM queue (e.g. `Main download queue`) to automate schedules or solar/battery guards.
- **Services & Events:**
  - Actions (all supporting optional response data): `add_download` (HTTP/HTTPS/FTP URLs, video URLs, magnet links, and bare 40-hex/32-base32 BitTorrent infohashes), `add_torrent` (native phone/browser `.torrent` file picker upload via `file_upload`, base64, or allowlisted file path), `pause_download`, `resume_download`, `remove_download`, `set_queue`.
  - Events: `mister_download_manager_download_completed` and `mister_download_manager_download_failed` for actionable mobile notifications.

---

## Installation

### Method 1: HACS Custom Repository (Recommended)

1. In Home Assistant → **HACS** → **⋮** → **Custom repositories**, add `https://github.com/zghader/ha-mister-download-manager` as category **Integration**.
2. Download **Mister Download Manager** and restart Home Assistant.

### Method 2: Manual Copy

1. Copy the `custom_components/mister_download_manager` folder into your Home Assistant `/config/custom_components/` directory.
2. Restart Home Assistant.

---

## Configuration

1. Make sure MDM Remote Control is enabled on your server:
   - **Headless / Docker MDM:** Generate a pairing code with:
     ```sh
     docker exec mdm misterdownloadmanager-cli pair
     ```
     *(If running without Docker: `misterdownloadmanager-cli pair`)*
   - **Desktop MDM:** Go to **Options → Remote**, enable **Let phones and computers on the local network control MDM**, then click **Pair a device…**.
2. In Home Assistant, go to **Settings → Devices & Services → + Add Integration → Mister Download Manager**.
3. Enter:
   - **MDM Remote Control URL:** e.g. `https://192.168.4.67:6800` *(use your server's LAN IP so MDM's Host check accepts it, or add the hostname to `MDM_REMOTE_HOSTS`)*
   - **8-digit Pairing Code:** the code MDM just showed you
   - Leave **Verify SSL certificate** unchecked for MDM's self-signed certificate.

---

## Example Automation: Notify When a Download Finishes

```yaml
alias: MDM Download Completed Notification
trigger:
  - trigger: event
    event_type: mister_download_manager_download_completed
action:
  - action: notify.mobile_app_pixel_8_pro
    data:
      title: "✅ Download Complete"
      message: "{{ trigger.event.data.file }} finished downloading."
```
