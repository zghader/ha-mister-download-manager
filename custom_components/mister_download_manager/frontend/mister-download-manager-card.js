/* Mister Download Manager — Compact Home Assistant Lovelace Card
 * Bundled automatically by the mister_download_manager custom integration.
 */
(() => {
  "use strict";

  const CARD_TAG = "mister-download-manager-card";
  const DOMAIN = "mister_download_manager";
  const MAX_TORRENT_BYTES = 10 * 1024 * 1024;

  function fmtBytes(bytes) {
    if (bytes == null || isNaN(bytes)) return "—";
    const n = Number(bytes);
    if (n < 1024) return `${n} B`;
    if (n < 1048576) return `${(n / 1024).toFixed(n < 10240 ? 1 : 0)} KB`;
    if (n < 1073741824) return `${(n / 1048576).toFixed(1)} MB`;
    return `${(n / 1073741824).toFixed(2)} GB`;
  }

  function fmtSpeed(bps) {
    if (!bps || bps <= 0) return "0 KB/s";
    if (bps < 1048576) return `${(bps / 1024).toFixed(1)} KB/s`;
    return `${(bps / 1048576).toFixed(2)} MB/s`;
  }

  function fmtEta(secs) {
    if (secs == null || secs <= 0 || !isFinite(secs)) return "";
    const s = Math.floor(secs);
    if (s < 60) return `${s}s left`;
    const m = Math.floor(s / 60);
    if (m < 60) return `${m}m ${s % 60}s left`;
    const h = Math.floor(m / 60);
    return `${h}h ${m % 60}m left`;
  }

  function escapeHtml(str) {
    return String(str ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function arrayBufferToBase64(buffer) {
    const bytes = new Uint8Array(buffer);
    const chunkSize = 0x8000;
    let binary = "";
    for (let i = 0; i < bytes.length; i += chunkSize) {
      binary += String.fromCharCode.apply(null, bytes.subarray(i, i + chunkSize));
    }
    return btoa(binary);
  }

  const STYLES = `
    :host {
      display: block;
      --mdm-radius: 10px;
      --mdm-accent: var(--primary-color, #03a9f4);
      --mdm-ok: var(--success-color, #4caf50);
      --mdm-warn: var(--warning-color, #ff9800);
      --mdm-err: var(--error-color, #f44336);
      --mdm-border: var(--divider-color, rgba(127, 127, 127, 0.22));
      --mdm-surface: var(--secondary-background-color, rgba(127, 127, 127, 0.08));
    }
    ha-card {
      overflow: hidden;
      padding: 14px;
      box-sizing: border-box;
      color: var(--primary-text-color);
    }
    .header {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 8px;
      margin-bottom: 10px;
      flex-wrap: wrap;
    }
    .title-wrap {
      display: flex;
      align-items: center;
      gap: 8px;
      min-width: 0;
    }
    .dot {
      width: 9px;
      height: 9px;
      border-radius: 50%;
      flex-shrink: 0;
      background: var(--mdm-err);
    }
    .dot.online { background: var(--mdm-ok); }
    .title {
      font-size: 15px;
      font-weight: 600;
      white-space: nowrap;
      overflow: hidden;
      text-overflow: ellipsis;
    }
    .stats {
      font-size: 12px;
      color: var(--secondary-text-color);
      margin-top: 1px;
    }
    .header-actions {
      display: flex;
      align-items: center;
      gap: 6px;
      flex-shrink: 0;
    }
    .btn {
      appearance: none;
      border: 1px solid var(--mdm-border);
      background: var(--mdm-surface);
      color: var(--primary-text-color);
      border-radius: 8px;
      padding: 5px 9px;
      font-size: 12px;
      font-weight: 500;
      cursor: pointer;
      display: inline-flex;
      align-items: center;
      gap: 4px;
      line-height: 1.2;
      transition: opacity 0.15s, background 0.15s;
    }
    .btn:hover:not(:disabled) { opacity: 0.85; }
    .btn:disabled { opacity: 0.45; cursor: not-allowed; }
    .btn.primary {
      background: var(--mdm-accent);
      border-color: var(--mdm-accent);
      color: var(--text-primary-color, #fff);
    }
    .btn.danger {
      background: var(--mdm-err);
      border-color: var(--mdm-err);
      color: #fff;
    }
    .btn.icon-only {
      padding: 5px 7px;
      font-size: 13px;
    }
    .add-box {
      display: flex;
      flex-direction: column;
      gap: 6px;
      margin-bottom: 10px;
      padding: 8px;
      border-radius: var(--mdm-radius);
      background: var(--mdm-surface);
      border: 1px solid var(--mdm-border);
    }
    .add-row {
      display: flex;
      gap: 6px;
      align-items: center;
    }
    .url-input {
      flex: 1;
      min-width: 0;
      border: 1px solid var(--mdm-border);
      background: var(--card-background-color, transparent);
      color: var(--primary-text-color);
      border-radius: 8px;
      padding: 7px 9px;
      font-size: 13px;
      outline: none;
    }
    .url-input:focus { border-color: var(--mdm-accent); }
    .file-input { display: none; }
    .file-chip {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 8px;
      padding: 4px 8px;
      border-radius: 7px;
      font-size: 12px;
      background: rgba(3, 169, 244, 0.14);
      border: 1px solid rgba(3, 169, 244, 0.35);
    }
    .file-chip[hidden] { display: none; }
    .file-chip-name {
      overflow: hidden;
      text-overflow: ellipsis;
      white-space: nowrap;
    }
    .opts-row {
      display: flex;
      gap: 6px;
      flex-wrap: wrap;
    }
    .opts-row[hidden] { display: none; }
    .sel {
      flex: 1;
      min-width: 120px;
      border: 1px solid var(--mdm-border);
      background: var(--card-background-color, #1c1c1c);
      color: var(--primary-text-color);
      border-radius: 7px;
      padding: 4px 7px;
      font-size: 12px;
      outline: none;
    }
    .sel option {
      background: var(--card-background-color, #1c1c1c);
      color: var(--primary-text-color);
    }
    .queues {
      display: flex;
      flex-wrap: wrap;
      gap: 6px;
      margin-bottom: 10px;
    }
    .queues[hidden] { display: none; }
    .q-chip {
      display: inline-flex;
      align-items: center;
      gap: 6px;
      padding: 3px 6px 3px 9px;
      border-radius: 999px;
      font-size: 11px;
      border: 1px solid var(--mdm-border);
      background: var(--mdm-surface);
    }
    .q-chip.running {
      border-color: var(--mdm-ok);
      background: rgba(76, 175, 80, 0.14);
    }
    .q-btn {
      border: none;
      background: var(--mdm-border);
      color: var(--primary-text-color);
      border-radius: 999px;
      padding: 2px 7px;
      font-size: 11px;
      font-weight: 600;
      cursor: pointer;
    }
    .q-chip.running .q-btn {
      background: var(--mdm-ok);
      color: #fff;
    }
    .tabs {
      display: flex;
      gap: 4px;
      margin-bottom: 8px;
    }
    .tab {
      flex: 1;
      border: 1px solid var(--mdm-border);
      background: transparent;
      color: var(--secondary-text-color);
      border-radius: 7px;
      padding: 4px 6px;
      font-size: 12px;
      font-weight: 500;
      cursor: pointer;
      text-align: center;
    }
    .tab.active {
      background: var(--mdm-accent);
      border-color: var(--mdm-accent);
      color: var(--text-primary-color, #fff);
    }
    .toast {
      margin-bottom: 8px;
      padding: 6px 10px;
      border-radius: 8px;
      font-size: 12px;
      background: rgba(76, 175, 80, 0.16);
      border: 1px solid rgba(76, 175, 80, 0.4);
    }
    .toast.err {
      background: rgba(244, 67, 54, 0.16);
      border-color: rgba(244, 67, 54, 0.45);
    }
    .toast[hidden] { display: none; }
    .list {
      display: flex;
      flex-direction: column;
      gap: 6px;
    }
    .item {
      padding: 8px 9px;
      border-radius: 9px;
      border: 1px solid var(--mdm-border);
      background: var(--mdm-surface);
    }
    .item-top {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 8px;
    }
    .item-name {
      font-size: 13px;
      font-weight: 500;
      min-width: 0;
      overflow: hidden;
      text-overflow: ellipsis;
      white-space: nowrap;
      flex: 1;
    }
    .item-badges {
      display: flex;
      align-items: center;
      gap: 4px;
      flex-shrink: 0;
    }
    .badge {
      font-size: 10px;
      font-weight: 600;
      padding: 2px 6px;
      border-radius: 999px;
      text-transform: uppercase;
      letter-spacing: 0.02em;
    }
    .b-kind {
      background: rgba(127, 127, 127, 0.22);
      color: var(--secondary-text-color);
    }
    .b-downloading { background: rgba(3, 169, 244, 0.2); color: var(--mdm-accent); }
    .b-complete { background: rgba(76, 175, 80, 0.2); color: var(--mdm-ok); }
    .b-stopped, .b-queued { background: rgba(255, 152, 0, 0.2); color: var(--mdm-warn); }
    .b-error { background: rgba(244, 67, 54, 0.2); color: var(--mdm-err); }
    .bar-track {
      height: 5px;
      border-radius: 999px;
      background: var(--mdm-border);
      overflow: hidden;
      margin: 6px 0 5px;
    }
    .bar-fill {
      height: 100%;
      border-radius: 999px;
      background: var(--mdm-accent);
      transition: width 0.25s ease;
    }
    .bar-fill.paused { background: var(--mdm-warn); }
    .bar-fill.error { background: var(--mdm-err); }
    .item-bottom {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 8px;
      margin-top: 4px;
    }
    .item-meta {
      font-size: 11px;
      color: var(--secondary-text-color);
      min-width: 0;
      overflow: hidden;
      text-overflow: ellipsis;
      white-space: nowrap;
    }
    .item-err {
      font-size: 11px;
      color: var(--mdm-err);
      margin-top: 3px;
      word-break: break-word;
    }
    .item-actions {
      display: flex;
      align-items: center;
      gap: 4px;
      flex-shrink: 0;
    }
    .confirm-bar {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 6px;
      margin-top: 6px;
      padding-top: 6px;
      border-top: 1px dashed var(--mdm-border);
      font-size: 11px;
      flex-wrap: wrap;
    }
    .empty {
      text-align: center;
      padding: 16px 8px;
      font-size: 12px;
      color: var(--secondary-text-color);
    }
  `;

  class MisterDownloadManagerCard extends HTMLElement {
    constructor() {
      super();
      this.attachShadow({ mode: "open" });
      this._hass = null;
      this._config = {};
      this._data = null;
      this._connected = false;
      this._filter = "all";
      this._chosenFile = null;
      this._confirmRemoveId = null;
      this._pollTimer = null;
      this._toastTimer = null;
      this._busy = false;
      this._mounted = false;
      this._lastCatKey = "";
      this._lastWhenKey = "";
      this._onVisibilityChange = () => {
        if (document.visibilityState === "visible") {
          this._fetchList(false);
        } else {
          this._stopPolling();
        }
      };
    }

    static getStubConfig() {
      return {
        title: "Mister Download Manager",
        max_items: 10,
        show_queues: true,
        show_add_options: true,
      };
    }

    setConfig(config) {
      this._config = {
        title: "Mister Download Manager",
        max_items: 10,
        show_queues: true,
        show_add_options: true,
        entry_id: undefined,
        ...config,
      };
      if (this._mounted) {
        this._syncConfigUI();
      }
    }

    set hass(hass) {
      const first = !this._hass;
      this._hass = hass;
      if (!this._mounted) {
        this._buildShell();
      }
      if (first && this.isConnected) {
        this._fetchList(false);
      }
    }

    connectedCallback() {
      document.addEventListener("visibilitychange", this._onVisibilityChange);
      if (this._hass && this._mounted) {
        this._fetchList(false);
      }
    }

    disconnectedCallback() {
      document.removeEventListener("visibilitychange", this._onVisibilityChange);
      this._stopPolling();
      clearTimeout(this._toastTimer);
    }

    getCardSize() {
      const count = this._data?.downloads?.length ?? 0;
      return Math.min(8, 3 + Math.min(count, this._config.max_items || 10));
    }

    _buildShell() {
      this._mounted = true;
      this.shadowRoot.innerHTML = `
        <style>${STYLES}</style>
        <ha-card>
          <div class="header">
            <div class="title-wrap">
              <span class="dot" id="dot"></span>
              <div style="min-width:0">
                <div class="title" id="title"></div>
                <div class="stats" id="stats">Connecting…</div>
              </div>
            </div>
            <div class="header-actions">
              <button class="btn" id="btn-pause-all" title="Pause all active downloads">⏸ Pause</button>
              <button class="btn" id="btn-resume-all" title="Resume paused/queued downloads">▶ Resume</button>
              <button class="btn icon-only" id="btn-refresh" title="Refresh">↻</button>
            </div>
          </div>

          <div class="toast" id="toast" hidden></div>

          <form class="add-box" id="add-form">
            <div class="add-row">
              <input
                class="url-input"
                id="url-input"
                type="text"
                placeholder="Paste HTTP link or magnet:?…"
                autocomplete="off"
              />
              <input class="file-input" id="torrent-file" type="file" accept=".torrent,application/x-bittorrent" />
              <button class="btn" type="button" id="btn-torrent" title="Select a .torrent file">🧲 .torrent</button>
              <button class="btn primary" type="submit" id="btn-add">Add</button>
            </div>
            <div class="file-chip" id="file-chip" hidden>
              <span class="file-chip-name" id="file-chip-name"></span>
              <button class="btn icon-only" type="button" id="btn-clear-file" title="Clear file">✕</button>
            </div>
            <div class="opts-row" id="opts-row">
              <select class="sel" id="sel-category" aria-label="Category">
                <option value="">Auto category</option>
              </select>
              <select class="sel" id="sel-when" aria-label="Start or queue">
                <option value="">Start immediately</option>
              </select>
            </div>
          </form>

          <div class="queues" id="queues" hidden></div>

          <div class="tabs" id="tabs">
            <button class="tab active" type="button" data-filter="all" id="tab-all">All</button>
            <button class="tab" type="button" data-filter="active" id="tab-active">Active</button>
            <button class="tab" type="button" data-filter="done" id="tab-done">Done</button>
          </div>

          <div class="list" id="list"></div>
        </ha-card>
      `;

      const $ = (id) => this.shadowRoot.getElementById(id);
      this._els = {
        dot: $("dot"),
        title: $("title"),
        stats: $("stats"),
        toast: $("toast"),
        btnPauseAll: $("btn-pause-all"),
        btnResumeAll: $("btn-resume-all"),
        btnRefresh: $("btn-refresh"),
        addForm: $("add-form"),
        urlInput: $("url-input"),
        torrentFile: $("torrent-file"),
        btnTorrent: $("btn-torrent"),
        btnAdd: $("btn-add"),
        fileChip: $("file-chip"),
        fileChipName: $("file-chip-name"),
        btnClearFile: $("btn-clear-file"),
        optsRow: $("opts-row"),
        selCategory: $("sel-category"),
        selWhen: $("sel-when"),
        queues: $("queues"),
        tabs: $("tabs"),
        tabAll: $("tab-all"),
        tabActive: $("tab-active"),
        tabDone: $("tab-done"),
        list: $("list"),
      };

      this._els.btnPauseAll.addEventListener("click", () => this._act("pause_all", []));
      this._els.btnResumeAll.addEventListener("click", () => this._act("resume_all", []));
      this._els.btnRefresh.addEventListener("click", () => this._fetchList(true));

      this._els.btnTorrent.addEventListener("click", () => this._els.torrentFile.click());
      this._els.torrentFile.addEventListener("change", () => this._onFileChosen());
      this._els.btnClearFile.addEventListener("click", () => this._clearFile());
      this._els.urlInput.addEventListener("input", () => {
        if (this._els.urlInput.value && this._chosenFile) {
          this._clearFile();
        }
      });

      this._els.addForm.addEventListener("submit", (ev) => {
        ev.preventDefault();
        this._submitAdd();
      });

      this._els.tabs.addEventListener("click", (ev) => {
        const btn = ev.target.closest("button[data-filter]");
        if (!btn) return;
        this._filter = btn.dataset.filter;
        for (const t of this._els.tabs.querySelectorAll(".tab")) {
          t.classList.toggle("active", t === btn);
        }
        this._renderList();
      });

      this._els.queues.addEventListener("click", (ev) => {
        const btn = ev.target.closest("button[data-queue]");
        if (!btn) return;
        const name = btn.dataset.queue;
        const start = btn.dataset.start === "true";
        this._toggleQueue(name, start);
      });

      this._els.list.addEventListener("click", (ev) => {
        const btn = ev.target.closest("button[data-cmd]");
        if (!btn) return;
        const cmd = btn.dataset.cmd;
        const id = Number(btn.dataset.id);
        if (cmd === "toggle") {
          const action = btn.dataset.action;
          this._act(action, [id]);
        } else if (cmd === "ask-remove") {
          this._confirmRemoveId = this._confirmRemoveId === id ? null : id;
          this._renderList();
        } else if (cmd === "cancel-remove") {
          this._confirmRemoveId = null;
          this._renderList();
        } else if (cmd === "confirm-remove") {
          this._confirmRemoveId = null;
          this._act("remove", [id]);
        } else if (cmd === "confirm-delete") {
          this._confirmRemoveId = null;
          this._act("delete", [id]);
        }
      });

      this._syncConfigUI();
    }

    _syncConfigUI() {
      if (!this._els) return;
      this._els.title.textContent = this._config.title || "Mister Download Manager";
      this._els.optsRow.hidden = this._config.show_add_options === false;
      this._els.queues.hidden = this._config.show_queues === false || !(this._data?.queues?.length);
    }

    _toast(message, isErr = false) {
      if (!this._els) return;
      this._els.toast.textContent = message;
      this._els.toast.classList.toggle("err", isErr);
      this._els.toast.hidden = false;
      clearTimeout(this._toastTimer);
      this._toastTimer = setTimeout(() => {
        this._els.toast.hidden = true;
      }, isErr ? 5500 : 3000);
    }

    _onFileChosen() {
      const file = this._els.torrentFile.files?.[0];
      if (!file) return;
      if (file.size > MAX_TORRENT_BYTES) {
        this._toast("Torrent file is larger than 10 MB.", true);
        this._clearFile();
        return;
      }
      this._chosenFile = file;
      this._els.urlInput.value = "";
      this._els.fileChipName.textContent = `${file.name} (${fmtBytes(file.size)})`;
      this._els.fileChip.hidden = false;
    }

    _clearFile() {
      this._chosenFile = null;
      if (this._els) {
        this._els.torrentFile.value = "";
        this._els.fileChip.hidden = true;
      }
    }

    _stopPolling() {
      clearTimeout(this._pollTimer);
      this._pollTimer = null;
    }

    _schedulePoll() {
      this._stopPolling();
      if (!this.isConnected || document.visibilityState !== "visible") return;
      const active = this._data?.counts?.active ?? 0;
      const ms = active > 0 ? 3000 : 10000;
      this._pollTimer = setTimeout(() => this._fetchList(false), ms);
    }

    _wsBase(extra = {}) {
      const msg = { ...extra };
      if (this._config.entry_id) {
        msg.entry_id = this._config.entry_id;
      }
      return msg;
    }

    async _fetchList(forceRefresh) {
      if (!this._hass) return;
      try {
        const res = await this._hass.callWS(
          this._wsBase({ type: `${DOMAIN}/list`, refresh: !!forceRefresh })
        );
        this._connected = !!res.connected;
        this._data = res.data || null;
        this._renderAll();
      } catch (err) {
        this._connected = false;
        this._renderStatusOnly(err?.message || "Unable to reach MDM");
      }
      this._schedulePoll();
    }

    async _submitAdd() {
      if (this._busy || !this._hass) return;
      const url = this._els.urlInput.value.trim();
      const category = this._els.selCategory.value;
      const queue = this._els.selWhen.value;
      const start = queue === "";

      if (!url && !this._chosenFile) {
        this._els.urlInput.focus();
        return;
      }

      this._busy = true;
      this._els.btnAdd.disabled = true;
      try {
        let res;
        if (this._chosenFile) {
          const buf = await this._chosenFile.arrayBuffer();
          const b64 = arrayBufferToBase64(buf);
          res = await this._hass.callWS(
            this._wsBase({
              type: `${DOMAIN}/torrent`,
              torrent_base64: b64,
              category,
              queue,
              start,
            })
          );
          this._clearFile();
        } else {
          res = await this._hass.callWS(
            this._wsBase({
              type: `${DOMAIN}/add`,
              url,
              category,
              queue,
              start,
            })
          );
          this._els.urlInput.value = "";
        }

        if (res?.data) {
          this._data = res.data;
          this._connected = true;
          this._renderAll();
        }
        const pending = res?.result?.pending;
        this._toast(
          pending
            ? "Torrent added — reading metadata…"
            : start
            ? "Download added and started."
            : `Added to ${queue}.`
        );
      } catch (err) {
        this._toast(err?.message || "Failed to add download.", true);
      } finally {
        this._busy = false;
        this._els.btnAdd.disabled = false;
      }
    }

    async _act(action, ids) {
      if (!this._hass) return;
      try {
        const res = await this._hass.callWS(
          this._wsBase({ type: `${DOMAIN}/act`, action, ids })
        );
        if (res?.data) {
          this._data = res.data;
          this._connected = true;
          this._renderAll();
        }
      } catch (err) {
        this._toast(err?.message || "Action failed.", true);
      }
    }

    async _toggleQueue(name, start) {
      if (!this._hass) return;
      try {
        const res = await this._hass.callWS(
          this._wsBase({ type: `${DOMAIN}/queue`, name, start })
        );
        if (res?.data) {
          this._data = res.data;
          this._connected = true;
          this._renderAll();
        }
      } catch (err) {
        this._toast(err?.message || "Queue update failed.", true);
      }
    }

    _renderStatusOnly(msg) {
      if (!this._els) return;
      this._els.dot.classList.remove("online");
      this._els.stats.textContent = msg;
      if (!this._data) {
        this._els.list.innerHTML = `<div class="empty">${escapeHtml(msg)}</div>`;
      }
    }

    _syncSelect(sel, options, cacheProp) {
      const key = JSON.stringify(options);
      if (this[cacheProp] === key) return;
      const prev = sel.value;
      sel.innerHTML = options
        .map(([val, label]) => `<option value="${escapeHtml(val)}">${escapeHtml(label)}</option>`)
        .join("");
      this[cacheProp] = key;
      if (options.some(([v]) => v === prev)) {
        sel.value = prev;
      }
    }

    _renderAll() {
      if (!this._els) return;
      this._els.dot.classList.toggle("online", this._connected);

      const d = this._data;
      if (!d) {
        this._els.stats.textContent = this._connected ? "Connected" : "Offline";
        this._els.list.innerHTML = `<div class="empty">No data from MDM yet.</div>`;
        return;
      }

      const counts = d.counts || {};
      const parts = [];
      if (counts.active > 0) {
        parts.push(`${fmtSpeed(d.speed)} · ${counts.active} active`);
      } else {
        parts.push("Idle");
      }
      if (d.free_space != null) {
        parts.push(`${fmtBytes(d.free_space)} free`);
      }
      this._els.stats.textContent = parts.join(" · ");

      this._els.btnPauseAll.disabled = !(counts.active > 0);
      this._els.btnResumeAll.disabled = !((counts.stopped || 0) + (counts.queued || 0) + (counts.error || 0) > 0);

      // Update Category & Queue dropdowns without losing selection
      const cats = [["", "Auto category"]].concat(
        (d.categories || []).map((c) => [c.key, c.name])
      );
      this._syncSelect(this._els.selCategory, cats, "_lastCatKey");

      const whenOpts = [["", "Start immediately"]].concat(
        (d.queues || []).map((q) => [q.name, `Wait in ${q.name}`])
      );
      this._syncSelect(this._els.selWhen, whenOpts, "_lastWhenKey");

      // Render Queue chips
      const queues = d.queues || [];
      this._els.queues.hidden = this._config.show_queues === false || queues.length === 0;
      if (!this._els.queues.hidden) {
        this._els.queues.innerHTML = queues
          .map((q) => {
            const running = !!q.running;
            const len = (q.ids || []).length;
            return `
              <span class="q-chip ${running ? "running" : ""}">
                <span>${escapeHtml(q.name)} (${len})</span>
                <button
                  class="q-btn"
                  type="button"
                  data-queue="${escapeHtml(q.name)}"
                  data-start="${running ? "false" : "true"}"
                >${running ? "Stop" : "Start"}</button>
              </span>
            `;
          })
          .join("");
      }

      // Update tab counts
      const unfinished = (counts.total || 0) - (counts.complete || 0);
      this._els.tabAll.textContent = `All (${counts.total || 0})`;
      this._els.tabActive.textContent = `Active (${unfinished})`;
      this._els.tabDone.textContent = `Done (${counts.complete || 0})`;

      this._renderList();
    }

    _renderList() {
      if (!this._els || !this._data) return;
      const downloads = this._data.downloads || [];
      let items = downloads.filter((x) => {
        if (this._filter === "active") return x.status !== "Complete";
        if (this._filter === "done") return x.status === "Complete";
        return true;
      });

      // Sort active downloading first, then newest IDs
      items = [...items].sort((a, b) => {
        const rank = (s) => (s === "Downloading" ? 0 : s === "Error" ? 1 : s === "Queued" ? 2 : s === "Stopped" ? 3 : 4);
        const diff = rank(a.status) - rank(b.status);
        return diff !== 0 ? diff : Number(b.id) - Number(a.id);
      });

      const maxItems = Number(this._config.max_items) || 10;
      const hiddenCount = Math.max(0, items.length - maxItems);
      items = items.slice(0, maxItems);

      if (items.length === 0) {
        this._els.list.innerHTML = `<div class="empty">No downloads in this view.</div>`;
        return;
      }

      const html = items
        .map((x) => {
          const status = String(x.status || "Stopped");
          const statusLower = status.toLowerCase();
          const isComplete = status === "Complete";
          const isDownloading = status === "Downloading";
          const size = x.size;
          const downloaded = Number(x.downloaded || 0);
          const pct = size ? Math.min(100, (100 * downloaded) / size) : isComplete ? 100 : 0;

          let meta = "";
          if (isComplete) {
            meta = fmtBytes(size != null ? size : downloaded);
          } else if (size) {
            meta = `${pct.toFixed(1)}% · ${fmtBytes(downloaded)} / ${fmtBytes(size)}`;
          } else {
            meta = fmtBytes(downloaded);
          }
          if (isDownloading && x.speed > 0) {
            meta += ` · ${fmtSpeed(x.speed)}`;
            const eta = fmtEta(x.left);
            if (eta) meta += ` · ${eta}`;
          }

          const barClass = status === "Error" ? "error" : isDownloading ? "" : "paused";
          const kindBadge = x.kind
            ? `<span class="badge b-kind">${escapeHtml(x.kind)}</span>`
            : "";

          const itemId = Number(x.id);
          const confirmOpen = this._confirmRemoveId === itemId;

          return `
            <div class="item">
              <div class="item-top">
                <div class="item-name" title="${escapeHtml(x.file)}">${escapeHtml(x.file)}</div>
                <div class="item-badges">
                  ${kindBadge}
                  <span class="badge b-${escapeHtml(statusLower)}">${escapeHtml(status)}</span>
                </div>
              </div>
              ${
                isComplete
                  ? ""
                  : `<div class="bar-track"><div class="bar-fill ${barClass}" style="width:${pct.toFixed(1)}%"></div></div>`
              }
              <div class="item-bottom">
                <div class="item-meta">${escapeHtml(meta)}</div>
                <div class="item-actions">
                  ${
                    isComplete
                      ? ""
                      : `<button class="btn" type="button" data-cmd="toggle" data-id="${itemId}" data-action="${
                          isDownloading ? "pause" : "start"
                        }">${isDownloading ? "⏸ Pause" : "▶ Resume"}</button>`
                  }
                  <button class="btn icon-only" type="button" data-cmd="ask-remove" data-id="${itemId}" title="Remove">✕</button>
                </div>
              </div>
              ${x.error ? `<div class="item-err">${escapeHtml(x.error)}</div>` : ""}
              ${
                confirmOpen
                  ? `<div class="confirm-bar">
                      <span>Remove download?</span>
                      <div class="item-actions">
                        <button class="btn" type="button" data-cmd="confirm-remove" data-id="${itemId}">Keep file</button>
                        <button class="btn danger" type="button" data-cmd="confirm-delete" data-id="${itemId}">Delete file</button>
                        <button class="btn" type="button" data-cmd="cancel-remove" data-id="${itemId}">Cancel</button>
                      </div>
                    </div>`
                  : ""
              }
            </div>
          `;
        })
        .join("");

      const moreNote =
        hiddenCount > 0
          ? `<div class="empty" style="padding:6px 0">+ ${hiddenCount} more (increase max_items to show)</div>`
          : "";

      this._els.list.innerHTML = html + moreNote;
    }
  }

  if (!customElements.get(CARD_TAG)) {
    customElements.define(CARD_TAG, MisterDownloadManagerCard);
  }

  window.customCards = window.customCards || [];
  if (!window.customCards.some((c) => c.type === CARD_TAG)) {
    window.customCards.push({
      type: CARD_TAG,
      name: "Mister Download Manager",
      description: "Compact dashboard to add links/magnets/torrents and pause, resume, or manage MDM downloads.",
      preview: true,
    });
  }
})();
