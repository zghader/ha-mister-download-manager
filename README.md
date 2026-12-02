# Mister Download Manager (MDM) for Home Assistant

A native Home Assistant custom integration + bundled compact Lovelace dashboard card for **[Mister Download Manager](https://github.com/anefzaoui/misterdownloadmanager)** using MDM's built-in Remote Control HTTPS API (default port `8463`).

## Features

- **Easy Pairing Setup (UI Config Flow):** Pair directly with MDM's one-time 8-digit pairing code (or supply an existing Bearer token).
- **Bundled Compact Lovelace Card (`custom:mister-download-manager-card`):** Auto-registered by the integration — no separate frontend install required!
  - Paste any **HTTP/HTTPS/FTP link**, **video link**, or **`magnet:?`** URI and start immediately.
  - Upload **`.torrent` files** directly from your phone or browser (proxied safely through Home Assistant WebSocket).
  - **Pause / Resume** individual downloads or **Pause All / Resume All**.
  - **Remove** downloads (with safe inline confirmation & optional *Delete file on disk*).
  - **Start / Stop** MDM queues and pick **Category** or **Queue** when adding.
  - Live progress bars, speed, ETA, and free disk space.
- **Native Home Assistant Entities:**
  - **Sensors:** Download speed, Active / Queued / Paused / Completed / Failed counts, Free disk space.
  - **Buttons:** Pause all downloads, Resume all downloads.
  - **Switches:** One switch per MDM queue (e.g. `Main queue`) to automate schedules (e.g., pause when on solar battery).
- **Services & Events:**
  - Actions: `add_download`, `add_torrent`, `pause_download`, `resume_download`, `remove_download`, `set_queue`.
  - Events: `mister_download_manager_download_completed` and `mister_download_manager_download_failed` for mobile notifications.

---

## Installation

### Method 1: Manual Copy (Home Assistant Container / Docker)

1. Copy the `custom_components/mister_download_manager` folder into your Home Assistant `/config/custom_components/` directory.
2. Restart Home Assistant.

### Method 2: HACS Custom Repository

1. Push this folder to a GitHub repository.
2. In Home Assistant → **HACS** → **⋮** → **Custom repositories**, add the repo URL as category **Integration**.
3. Download **Mister Download Manager** and restart Home Assistant.

---

## Configuration

1. Make sure MDM Remote Control is enabled on your server:
   - **Headless / Docker MDM:** Remote Control is enabled by default on port `8463`. Generate a pairing code with:
     ```sh
     docker exec mdm misterdownloadmanager-cli pair
     ```
     *(If running without Docker: `misterdownloadmanager-cli pair`)*
   - **Desktop MDM:** Go to **Options → Remote**, enable **Let phones and computers on the local network control MDM**, then click **Pair a device…**.
2. In Home Assistant, go to **Settings → Devices & Services → + Add Integration → Mister Download Manager**.
3. Enter:
   - **MDM Remote Control URL:** e.g. `https://10.0.1.11:8463` *(use your server's LAN IP so MDM's Host check accepts it, or add the hostname to `MDM_REMOTE_HOSTS`)*
   - **8-digit Pairing Code:** the code MDM just showed you
   - Leave **Verify SSL certificate** unchecked for MDM's self-signed certificate.

---

## Adding the Compact Dashboard Card

After restarting Home Assistant and setting up the integration, the card is automatically loaded.

1. Open any dashboard → **Edit Dashboard** → **+ Add Card**.
2. Search for **Mister Download Manager** (or choose **Manual** and paste):

```yaml
type: custom:mister-download-manager-card
title: Mister Download Manager
max_items: 10
show_queues: true
show_add_options: true
```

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
      title: Download Complete
      message: "{{ trigger.event.data.file }} finished downloading."
```
