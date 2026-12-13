// RetroTINK panel, Console tab: type a command for the RT4K's serial console and
// see what it answers. Loaded by rt4k-files-panel.js the first time the tab opens.
//
// Made of Home Assistant's own elements and theme variables. The log is shown as
// Settings > System > Logs shows the raw log: monospace lines in an outlined card,
// errors in the error color. The command box and its suggestion chips follow the
// Assist dialog.
//
// It sends rt4k_hd15/command, which refuses what would upset the serial session
// (get, put, baud, fwup, and -a transfers); the reply is every line the RT4K sends
// until it has been quiet for half a second.

const DOMAIN = "rt4k_hd15";
const MAX_HISTORY = 50;
const MAX_LOG = 400; // entries kept on screen
const SUGGESTIONS = ["ver", "prof get", "input", "output", "snap"];

const ICONS = {
  broom: "M19.36,2.72L20.78,4.14L15.06,9.85C16.13,11.39 16.28,13.24 15.38,14.44L9.06,8.12C10.26,7.22 12.11,7.37 13.65,8.44L19.36,2.72M5.93,17.57C3.92,15.56 2.69,13.16 2.35,10.92L7.23,8.83L14.67,16.27L12.58,21.15C10.34,20.81 7.94,19.58 5.93,17.57Z",
  consoleLine: "M13,19V16H21V19H13M8.5,13L2.47,7H6.71L11.67,11.95C12.25,12.54 12.25,13.5 11.67,14.07L6.74,19H2.5L8.5,13Z",
  send: "M2,21L23,12L2,3V10L17,12L2,14V21Z",
};

const CSS = `
:host {
  display: block;
}
:host([narrow]) {
  height: 100%;
}
[hidden] {
  display: none !important;
}
.content {
  box-sizing: border-box;
  max-width: var(--ha-content-width-narrow, 800px);
  margin: 0 auto;
  padding: var(--ha-space-7) var(--ha-content-gutter, var(--ha-space-4)) var(--ha-space-8);
}
:host([narrow]) .content {
  display: flex;
  flex-direction: column;
  height: 100%;
  padding: var(--ha-space-2);
}
ha-card {
  display: flex;
  flex-direction: column;
  min-width: 0;
}
:host([narrow]) ha-card {
  flex: 1 1 0;
  min-height: 0;
}
.card-header {
  display: flex;
  align-items: center;
  gap: var(--ha-space-2);
  min-height: 56px;
  padding: var(--ha-space-1) var(--ha-space-1) 0 var(--ha-space-4);
}
.card-title {
  flex: 1 1 auto;
  margin: 0;
  color: var(--ha-card-header-color, var(--primary-text-color));
  font-family: var(--ha-card-header-font-family, inherit);
  font-size: var(--ha-card-header-font-size, var(--ha-font-size-2xl));
  font-weight: var(--ha-font-weight-normal);
  letter-spacing: -0.012em;
  line-height: var(--ha-line-height-expanded);
}
:host([narrow]) .card-header {
  min-height: 48px;
}
:host([narrow]) .card-title {
  font-size: var(--ha-font-size-xl);
}
.intro {
  margin: 0;
  padding: 0 var(--ha-space-4) var(--ha-space-3);
  color: var(--secondary-text-color);
  font-size: var(--ha-font-size-s);
  line-height: var(--ha-line-height-normal);
}
/* the log, as the raw log in Settings > System > Logs */
.log {
  box-sizing: border-box;
  height: 360px;
  margin: 0 var(--ha-space-4);
  padding: var(--ha-space-2) var(--ha-space-3);
  overflow: auto;
  border: 1px solid var(--divider-color);
  border-radius: var(--ha-border-radius-md, 8px);
  background-color: var(--secondary-background-color);
  font-family: var(--ha-font-family-code, monospace);
  font-size: var(--ha-font-size-s);
  line-height: var(--ha-line-height-normal);
  white-space: pre-wrap;
  overflow-wrap: anywhere;
  user-select: text;
}
:host([narrow]) .log {
  flex: 1 1 auto;
  height: auto;
  min-height: 120px;
}
.log .empty {
  color: var(--secondary-text-color);
  font-family: var(--ha-font-family-body, inherit);
}
.entry + .entry {
  margin-top: var(--ha-space-2);
}
.sent {
  display: flex;
  gap: var(--ha-space-2);
  color: var(--primary-color);
  font-weight: var(--ha-font-weight-medium);
}
.sent .text {
  flex: 1 1 auto;
  min-width: 0;
}
.sent .time {
  flex: none;
  color: var(--secondary-text-color);
  font-weight: var(--ha-font-weight-normal);
}
.line {
  color: var(--primary-text-color);
}
.line.bad {
  color: var(--warning-color);
}
.note {
  color: var(--secondary-text-color);
  font-style: italic;
}
.error {
  color: var(--error-color);
}
.chips {
  display: flex;
  flex-wrap: wrap;
  gap: var(--ha-space-2);
  padding: var(--ha-space-3) var(--ha-space-4) 0;
}
.chips ha-assist-chip {
  --ha-assist-chip-container-shape: var(--ha-border-radius-pill, 16px);
}
.chips .chip-text {
  font-family: var(--ha-font-family-code, monospace);
}
.input-row {
  display: flex;
  align-items: center;
  gap: var(--ha-space-2);
  padding: var(--ha-space-3) var(--ha-space-4) var(--ha-space-4);
}
.input-row ha-input {
  flex: 1 1 auto;
  min-width: 0;
}
`;

function el(tag, attrs, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(attrs || {})) {
    if (value === undefined || value === null || value === false) continue;
    if (key === "class") node.className = value;
    else if (key === "text") node.textContent = value;
    else if (key === "props") Object.assign(node, value);
    else if (key.startsWith("on") && typeof value === "function") node.addEventListener(key.slice(2), value);
    else node.setAttribute(key, value === true ? "" : String(value));
  }
  for (const child of children.flat(Infinity)) {
    if (child === undefined || child === null || child === false) continue;
    node.append(child instanceof Node ? child : document.createTextNode(String(child)));
  }
  return node;
}

function icon(path, attrs = {}) {
  return el("ha-svg-icon", { ...attrs, props: { path } });
}

function errorText(err) {
  if (!err) return "Unknown error";
  if (typeof err === "string") return err;
  return err.message || err.code || JSON.stringify(err);
}

class Rt4kConsoleView extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._hass = null;
    this._entryId = null;
    this._narrow = false;
    this._active = false;
    this._built = false;
    this._busy = false;
    this._log = [];
    try {
      this._history = JSON.parse(localStorage.getItem(`${DOMAIN}.console.history`) || "[]");
      if (!Array.isArray(this._history)) this._history = [];
    } catch (_err) {
      this._history = [];
    }
    this._historyAt = this._history.length;
    this._draft = "";
  }

  setup({ hass, entryId, narrow }) {
    this._hass = hass;
    this.narrow = narrow;
    this.entryId = entryId;
  }

  set hass(hass) {
    this._hass = hass;
  }

  get hass() {
    return this._hass;
  }

  set narrow(value) {
    this._narrow = Boolean(value);
    this.toggleAttribute("narrow", this._narrow);
  }

  set entryId(entryId) {
    if ((entryId || null) === this._entryId) return;
    this._entryId = entryId || null;
    this._log = [];
    if (this._built) this._renderLog();
  }

  set active(value) {
    const was = this._active;
    this._active = Boolean(value);
    if (this._active && !was && this._built) {
      // the box is ready to type in when the tab opens, except on phones
      if (!this._narrow) requestAnimationFrame(() => this._input.focus());
    }
  }

  connectedCallback() {
    if (!this._built) this._build();
  }

  _build() {
    this._built = true;
    this._logEl = el("div", { class: "log", role: "log", "aria-live": "polite", "aria-label": "Console" });
    this._input = el("ha-input", {
      props: { label: "Command", autocomplete: "off", spellcheck: false, autocapitalize: "off" },
      onkeydown: (ev) => this._keyDown(ev),
    });
    this._sendButton = el(
      "ha-button",
      { variant: "brand", onclick: () => this._send() },
      icon(ICONS.send, { slot: "start" }),
      "Send",
    );
    const clear = el("ha-icon-button", {
      props: { path: ICONS.broom, label: "Clear" },
      title: "Clear",
      onclick: () => {
        this._log = [];
        this._renderLog();
      },
    });
    const chips = el(
      "div",
      { class: "chips", role: "group", "aria-label": "Try" },
      SUGGESTIONS.map((command) =>
        el("ha-assist-chip", {
          props: { label: command },
          class: "chip",
          onclick: () => this._send(command),
        }),
      ),
    );
    const card = el(
      "ha-card",
      { outlined: true },
      el("div", { class: "card-header" }, el("h2", { class: "card-title", text: "Serial console" }), clear),
      el("p", {
        class: "intro",
        text:
          "Sends one line to the RT4K's serial console and shows what it answers. " +
          "File transfers (get, put), speed changes (baud) and firmware installs (fwup) are left to the Files tab " +
          "and the firmware update.",
      }),
      this._logEl,
      chips,
      el("div", { class: "input-row" }, this._input, this._sendButton),
    );
    this.shadowRoot.replaceChildren(el("style", { text: CSS }), el("div", { class: "content" }, card));
    this._renderLog();
  }

  _keyDown(ev) {
    if (ev.isComposing) return;
    if (ev.key === "Enter") {
      ev.preventDefault();
      this._send();
    } else if (ev.key === "ArrowUp" && this._history.length) {
      ev.preventDefault();
      if (this._historyAt === this._history.length) this._draft = this._input.value || "";
      this._historyAt = Math.max(0, this._historyAt - 1);
      this._input.value = this._history[this._historyAt];
    } else if (ev.key === "ArrowDown" && this._historyAt < this._history.length) {
      ev.preventDefault();
      this._historyAt += 1;
      this._input.value = this._historyAt === this._history.length ? this._draft : this._history[this._historyAt];
    }
  }

  _remember(command) {
    this._history = this._history.filter((item) => item !== command);
    this._history.push(command);
    if (this._history.length > MAX_HISTORY) this._history.splice(0, this._history.length - MAX_HISTORY);
    this._historyAt = this._history.length;
    this._draft = "";
    try {
      localStorage.setItem(`${DOMAIN}.console.history`, JSON.stringify(this._history));
    } catch (_err) {
      // a full or blocked storage only loses the history
    }
  }

  async _send(text) {
    const command = (text ?? this._input.value ?? "").trim();
    if (!command || this._busy || !this._hass || !this._entryId) return;
    this._remember(command);
    if (text === undefined) this._input.value = "";
    const entry = { command, time: new Date(), lines: null, error: null };
    this._log.push(entry);
    if (this._log.length > MAX_LOG) this._log.splice(0, this._log.length - MAX_LOG);
    this._setBusy(true);
    this._renderLog();
    try {
      const result = await this._hass.callWS({ type: `${DOMAIN}/command`, entry_id: this._entryId, command });
      entry.lines = result.reply || [];
    } catch (err) {
      entry.error = err?.code === "rt4k_no_reply" ? "No answer: the RT4K may be in standby." : errorText(err);
    }
    this._setBusy(false);
    this._renderLog();
    if (!this._narrow) this._input.focus();
  }

  _setBusy(busy) {
    this._busy = busy;
    this._sendButton.loading = busy;
    this._sendButton.disabled = busy;
  }

  _time(date) {
    try {
      return new Intl.DateTimeFormat(this._hass?.locale?.language, { timeStyle: "medium" }).format(date);
    } catch (_err) {
      return date.toLocaleTimeString();
    }
  }

  _renderLog() {
    if (!this._logEl) return;
    if (!this._log.length) {
      this._logEl.replaceChildren(el("div", { class: "empty", text: "Type a command below, for example ver." }));
      return;
    }
    const nodes = this._log.map((entry) => {
      const lines = [];
      lines.push(
        el(
          "div",
          { class: "sent" },
          el("span", { class: "text", text: `› ${entry.command}` }),
          el("span", { class: "time", text: this._time(entry.time) }),
        ),
      );
      if (entry.error) {
        lines.push(el("div", { class: "error", text: entry.error }));
      } else if (entry.lines === null) {
        lines.push(el("div", { class: "note", text: "Waiting for the answer…" }));
      } else if (!entry.lines.length) {
        lines.push(el("div", { class: "note", text: "No answer." }));
      } else {
        for (const line of entry.lines) {
          lines.push(el("div", { class: line.startsWith("Bad Command") ? "line bad" : "line", text: line }));
        }
      }
      return el("div", { class: "entry" }, lines);
    });
    this._logEl.replaceChildren(...nodes);
    this._logEl.scrollTop = this._logEl.scrollHeight;
  }
}

if (!customElements.get("rt4k-console-view")) {
  customElements.define("rt4k-console-view", Rt4kConsoleView);
}
