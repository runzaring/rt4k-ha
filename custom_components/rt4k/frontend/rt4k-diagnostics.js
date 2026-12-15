// RetroTINK panel, Diagnostics tab: the RT4K's three status pages (STAT) and its
// diagnostic console (DIAG), as they were last read off its screen. Loaded by
// rt4k-files-panel.js the first time the tab opens.
//
// Made of Home Assistant's own elements and theme variables. Each page is an
// outlined card; its "Label: value" rows are laid out like the attributes in an
// entity's more-info dialog, and the console like the raw log in Settings >
// System > Logs. The cards sit in one column on phones, two at medium widths and
// four on a wide screen.
//
// Reading presses STAT and DIAG on the RT4K (rt4k/read_status_screens);
// "status_screens" events from the panel's subscription say how far it is.

const DOMAIN = "rt4k";

// Icon paths from @mdi/js 7.4.47, the version Home Assistant's frontend uses
const ICONS = {
  clipboardPulseOutline: "M19,3H14.82C14.4,1.84 13.3,1 12,1C10.7,1 9.6,1.84 9.18,3H5A2,2 0 0,0 3,5V19A2,2 0 0,0 5,21H19A2,2 0 0,0 21,19V5A2,2 0 0,0 19,3M12,3A1,1 0 0,1 13,4A1,1 0 0,1 12,5A1,1 0 0,1 11,4A1,1 0 0,1 12,3M5,15H8.11L9.62,12.15L10.38,17.92L14.07,13.21L15.89,15H19V19H5V15M19,13.46H16.53L13.93,10.86L11.44,14.05L10.5,7.08L7.17,13.46H5V5H7V6H17V5H19V6L19,13.46Z",
  contentCopy: "M19,21H8V7H19M19,5H8A2,2 0 0,0 6,7V21A2,2 0 0,0 8,23H19A2,2 0 0,0 21,21V7A2,2 0 0,0 19,5M16,1H4A2,2 0 0,0 2,3V17H4V3H16V1Z",
  refresh: "M17.65,6.35C16.2,4.9 14.21,4 12,4A8,8 0 0,0 4,12A8,8 0 0,0 12,20C15.73,20 18.84,17.45 19.73,14H17.65C16.83,16.33 14.61,18 12,18A6,6 0 0,1 6,12A6,6 0 0,1 12,6C13.66,6 15.14,6.69 16.22,7.78L13,11H20V4L17.65,6.35Z",
};

// The names the pages go by when the RT4K shows no title of its own
const PAGE_NAMES = {
  1: "Status",
  2: "HDMI input",
  3: "HDMI output",
};

const CSS = `
:host {
  display: block;
  container-type: inline-size;
}
[hidden] {
  display: none !important;
}
.content {
  box-sizing: border-box;
  padding: var(--ha-space-7) var(--ha-content-gutter, var(--ha-space-4)) var(--ha-space-8);
}
:host([narrow]) .content {
  padding: var(--ha-space-4) var(--ha-space-2) var(--ha-space-8);
}
.narrow-column {
  max-width: var(--ha-content-width-narrow, 800px);
  margin: 0 auto;
}
ha-card {
  display: flex;
  flex-direction: column;
  min-width: 0;
}
/* the summary above the cards: when they were read, and the button to read again */
.summary {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: var(--ha-space-2) var(--ha-space-4);
  margin-bottom: var(--ha-space-4);
}
.summary-text {
  display: flex;
  flex-direction: column;
  min-width: 0;
}
.summary-title {
  margin: 0;
  color: var(--primary-text-color);
  font-family: var(--ha-font-family-heading, inherit);
  font-size: var(--ha-font-size-xl);
  font-weight: var(--ha-font-weight-normal);
  line-height: var(--ha-line-height-condensed);
}
.summary-detail {
  color: var(--secondary-text-color);
  font-size: var(--ha-font-size-s);
  line-height: var(--ha-line-height-normal);
}
.alerts {
  display: flex;
  flex-direction: column;
  gap: var(--ha-space-2);
  margin-bottom: var(--ha-space-4);
}
.alerts:empty {
  display: none;
}
/* one column on phones, two at medium widths, four on a wide screen */
.grid {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: var(--ha-space-3);
}
@container (min-width: 600px) {
  .grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}
@container (min-width: 1120px) {
  .grid {
    grid-template-columns: repeat(4, minmax(0, 1fr));
  }
}
.card-header {
  display: flex;
  align-items: flex-start;
  gap: var(--ha-space-1);
  padding: var(--ha-space-3) var(--ha-space-1) 0 var(--ha-space-4);
}
.card-heading {
  flex: 1 1 auto;
  min-width: 0;
  padding-top: var(--ha-space-1);
}
.overline {
  color: var(--secondary-text-color);
  font-size: var(--ha-font-size-s);
  line-height: var(--ha-line-height-normal);
}
.card-title {
  margin: 0;
  color: var(--ha-card-header-color, var(--primary-text-color));
  font-family: var(--ha-card-header-font-family, inherit);
  font-size: var(--ha-font-size-l);
  font-weight: var(--ha-font-weight-medium);
  line-height: var(--ha-line-height-condensed);
  overflow-wrap: anywhere;
}
.card-body {
  padding: var(--ha-space-2) var(--ha-space-4) var(--ha-space-4);
}
.section + .section {
  margin-top: var(--ha-space-4);
}
.section-title {
  margin: 0 0 var(--ha-space-1);
  color: var(--primary-text-color);
  font-size: var(--ha-font-size-m);
  font-weight: var(--ha-font-weight-medium);
  line-height: var(--ha-line-height-normal);
}
/* "Label: value" rows, as the attributes in an entity's more-info dialog */
.row {
  display: flex;
  justify-content: space-between;
  align-items: baseline;
  gap: var(--ha-space-4);
  padding: 2px 0;
  font-size: var(--ha-font-size-m);
  line-height: var(--ha-line-height-normal);
}
.label {
  flex: 0 1 auto;
  min-width: 0;
  color: var(--secondary-text-color);
  overflow-wrap: anywhere;
}
.value {
  flex: 0 1 auto;
  min-width: 0;
  color: var(--primary-text-color);
  text-align: end;
  font-variant-numeric: tabular-nums;
  overflow-wrap: anywhere;
}
.text {
  padding: 2px 0;
  color: var(--primary-text-color);
  font-family: var(--ha-font-family-code, monospace);
  font-size: var(--ha-font-size-s);
  line-height: var(--ha-line-height-normal);
  overflow-wrap: anywhere;
}
.tone-grey,
.tone-black {
  color: var(--secondary-text-color);
}
.tone-red {
  color: var(--error-color);
}
.tone-yellow {
  color: var(--warning-color);
}
/* the console, as the raw log in Settings > System > Logs */
.log {
  box-sizing: border-box;
  margin-top: var(--ha-space-1);
  padding: var(--ha-space-2) var(--ha-space-3);
  border: 1px solid var(--divider-color);
  border-radius: var(--ha-border-radius-md, 8px);
  background-color: var(--secondary-background-color);
  font-family: var(--ha-font-family-code, monospace);
  font-size: var(--ha-font-size-s);
  line-height: var(--ha-line-height-normal);
  overflow-wrap: anywhere;
  user-select: text;
}
/* a line too long for a narrow column carries on indented, so each line still stands out */
.log-line {
  padding-left: 2ch;
  text-indent: -2ch;
}
.log-line .tag {
  color: var(--secondary-text-color);
}
.empty-text {
  color: var(--secondary-text-color);
  font-size: var(--ha-font-size-s);
}
/* before the first reading, as Home Assistant's empty states */
.empty {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: var(--ha-space-2);
  padding: var(--ha-space-8) var(--ha-space-4);
  text-align: center;
}
.empty .graphic {
  --mdc-icon-size: 48px;
  margin-bottom: var(--ha-space-2);
  color: var(--secondary-text-color);
}
.empty h2 {
  margin: 0;
  font-family: var(--ha-font-family-heading, inherit);
  font-size: var(--ha-font-size-xl);
  font-weight: var(--ha-font-weight-normal);
  line-height: var(--ha-line-height-condensed);
}
.empty p {
  max-width: 480px;
  margin: 0 0 var(--ha-space-2);
  color: var(--secondary-text-color);
  line-height: var(--ha-line-height-normal);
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

// A character from the RT4K's own font travels as U+E000 plus its code; shown as a dot here
function plain(text) {
  return String(text ?? "").replace(/[-]/g, "·");
}

class Rt4kDiagnosticsView extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._hass = null;
    this._host = null;
    this._entryId = null;
    this._narrow = false;
    this._active = false;
    this._built = false;
    this._screens = null;
    this._step = null;
    this._error = null;
    this._power = null;
    this._reading = false;
  }

  setup({ hass, host, entryId, narrow }) {
    this._hass = hass;
    this._host = host;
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
    this._screens = null;
    this._step = null;
    this._error = null;
    this._render();
  }

  set active(value) {
    this._active = Boolean(value);
  }

  connectedCallback() {
    if (!this._built) {
      this._built = true;
      this._render();
    }
  }

  // events from the panel's rt4k/subscribe, and the snapshot it starts with
  managerEvent(event) {
    if (!event || (this._entryId && event.entry_id && event.entry_id !== this._entryId)) return;
    if (event.type === "snapshot") {
      this._screens = event.status_screens || null;
      this._step = event.status_screens_step || null;
      this._power = event.live?.power ?? null;
    } else if (event.type === "status_screens") {
      if (event.reading) {
        this._step = event.step || null;
        this._error = null;
      } else {
        this._step = null;
        if (event.screens) this._screens = event.screens;
        if (event.error) this._error = event.error;
      }
    } else if (event.type === "live") {
      this._power = event.live?.power ?? null;
    } else {
      return;
    }
    this._render();
  }

  async _read() {
    if (!this._hass || !this._entryId || this._reading) return;
    this._reading = true;
    this._error = null;
    this._step = this._step || "Connecting";
    this._render();
    try {
      const result = await this._hass.callWS({ type: `${DOMAIN}/read_status_screens`, entry_id: this._entryId });
      if (result) this._screens = result;
    } catch (err) {
      this._error = err?.code === "rt4k_no_reply" ? "standby" : errorText(err);
    } finally {
      this._reading = false;
      this._step = null;
      this._render();
    }
  }

  _time(iso) {
    const date = new Date(iso);
    if (Number.isNaN(date.getTime())) return "";
    const language = this._hass?.locale?.language;
    const today = new Date().toDateString() === date.toDateString();
    try {
      const time = new Intl.DateTimeFormat(language, { timeStyle: "short" }).format(date);
      if (today) return `today at ${time}`;
      return new Intl.DateTimeFormat(language, { dateStyle: "medium", timeStyle: "short" }).format(date);
    } catch (_err) {
      return date.toLocaleString();
    }
  }

  async _copy(page) {
    const text = (page.lines || []).map((line) => plain(line).trimEnd()).join("\n");
    try {
      await navigator.clipboard.writeText(text);
      this._toast("Copied to the clipboard");
    } catch (_err) {
      this._toast("Copying is not available here");
    }
  }

  _toast(message) {
    this.dispatchEvent(new CustomEvent("hass-notification", { bubbles: true, composed: true, detail: { message } }));
  }

  // ---------------------------------------------------------------- rendering

  _render() {
    if (!this._built) return;
    const busy = this._reading || Boolean(this._step);
    const parts = [];
    if (!this._screens) {
      parts.push(this._emptyCard(busy));
    } else {
      parts.push(this._summary(busy));
      parts.push(this._alerts());
      const pages = this._screens.pages || [];
      parts.push(el("div", { class: "grid" }, pages.map((page) => this._pageCard(page))));
    }
    const content = el("div", { class: "content" }, parts);
    this.shadowRoot.replaceChildren(el("style", { text: CSS }), content);
  }

  _readButton(busy, label) {
    return el(
      "ha-button",
      { props: { loading: busy, disabled: !this._entryId }, onclick: () => this._read() },
      icon(ICONS.refresh, { slot: "start" }),
      label,
    );
  }

  _errorAlert() {
    if (!this._error) return null;
    const text =
      this._error === "standby"
        ? "The RT4K did not answer. It may be in standby: turn it on and read again."
        : `The reading stopped: ${this._error}`;
    return el("ha-alert", { "alert-type": "error" }, text);
  }

  _emptyCard(busy) {
    const text = busy
      ? `${this._step || "Reading"}…`
      : "Reads the RT4K's three status pages (STAT) and its diagnostic console (DIAG), " +
        "and keeps them here. Your TV shows each one for a moment while they are read.";
    return el(
      "div",
      { class: "narrow-column" },
      this._errorAlert() ? el("div", { class: "alerts" }, this._errorAlert()) : null,
      el(
        "ha-card",
        { outlined: true },
        el(
          "div",
          { class: "empty" },
          icon(ICONS.clipboardPulseOutline, { class: "graphic" }),
          el("h2", { text: "Status and diagnostics" }),
          el("p", { text }),
          this._readButton(busy, "Read status screens"),
        ),
      ),
    );
  }

  _summary(busy) {
    const screens = this._screens;
    let detail;
    if (busy) detail = `${this._step || "Reading"}…`;
    else {
      const facts = [`Read ${this._time(screens.taken)}`];
      if (screens.firmware) facts.push(`firmware ${screens.firmware}`);
      detail = facts.join(" · ");
    }
    return el(
      "div",
      { class: "summary" },
      el(
        "div",
        { class: "summary-text" },
        el("h2", { class: "summary-title", text: "Status and diagnostics" }),
        el("span", { class: "summary-detail", role: "status", text: detail }),
      ),
      this._readButton(busy, "Read again"),
    );
  }

  _alerts() {
    const alerts = [];
    const error = this._errorAlert();
    if (error) alerts.push(error);
    for (const note of this._screens?.notes || []) {
      alerts.push(el("ha-alert", { "alert-type": "warning" }, note));
    }
    return el("div", { class: "alerts" }, alerts);
  }

  _pageCard(page) {
    const isConsole = page.source === "diag";
    const overline = isConsole ? "DIAG" : `STAT · page ${page.number ?? "?"}`;
    const title = plain(page.title) || (isConsole ? "Diagnostic console" : PAGE_NAMES[page.number] || "Status");
    const copy = el("ha-icon-button", {
      props: { path: ICONS.contentCopy, label: "Copy as text" },
      title: "Copy as text",
      onclick: () => this._copy(page),
    });
    const body = isConsole ? this._consoleBody(page) : this._statusBody(page);
    return el(
      "ha-card",
      { outlined: true },
      el(
        "div",
        { class: "card-header" },
        el(
          "div",
          { class: "card-heading" },
          el("div", { class: "overline", text: overline }),
          el("h3", { class: "card-title", text: title }),
        ),
        copy,
      ),
      el("div", { class: "card-body" }, body),
    );
  }

  _statusBody(page) {
    const sections = (page.sections || []).filter((section) => section.heading || section.rows?.length);
    if (!sections.length) return el("div", { class: "empty-text", text: "This page showed nothing to read." });
    return sections.map((section) =>
      el(
        "div",
        { class: "section" },
        section.heading ? el("h4", { class: "section-title", text: plain(section.heading) }) : null,
        (section.rows || []).map((row) =>
          "label" in row
            ? el(
                "div",
                { class: "row" },
                el("span", { class: "label", text: plain(row.label) }),
                el("span", { class: `value tone-${row.tone || "white"}`, text: plain(row.value) }),
              )
            : el("div", { class: `text tone-${row.tone || "white"}`, text: plain(row.text) }),
        ),
      ),
    );
  }

  _consoleBody(page) {
    const rows = (page.sections || []).flatMap((section) => section.rows || []);
    if (!rows.length) return el("div", { class: "empty-text", text: "The console was empty." });
    return el(
      "div",
      { class: "log", role: "log", "aria-label": "Diagnostic console" },
      rows.map((row) =>
        row.tag
          ? el("div", { class: "log-line" }, el("span", { class: "tag", text: `[${plain(row.tag)}]` }), " ", plain(row.message))
          : el("div", { class: `log-line tone-${row.tone || "white"}`, text: plain(row.text) }),
      ),
    );
  }
}

if (!customElements.get("rt4k-diagnostics-view")) {
  customElements.define("rt4k-diagnostics-view", Rt4kDiagnosticsView);
}
