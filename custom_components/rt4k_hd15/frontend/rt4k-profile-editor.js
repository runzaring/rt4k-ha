// RT4K profile editor: views and edits the settings inside a RetroTINK 4K .rt4 profile.
//
// Opened by the RetroTINK panel for a .rt4 file. Like the panel it is a plain custom
// element made of Home Assistant's own elements and theme variables:
// - top app bar, back arrow and overflow menu: the Files panel (the Media panel's)
// - outlined cards with a header per menu page, setting rows: Settings pages, with the
//   layout of Home Assistant's ha-settings-row copied here
// - select fields: the look of Home Assistant's ha-select (an ha-picker-field-style field
//   that opens an ha-dropdown), built from ha-dropdown, which the panel already needs,
//   because ha-select itself is only loaded once a Settings page has been opened
// - number and text fields: ha-input
// - the floating Save button that appears with unsaved changes: the automation editor
// - "Saved" message with a Load action: Home Assistant's toast
//
// The integration decodes and encodes the profile (rt4k_hd15/profile_read and
// rt4k_hd15/profile_save); this page only shows values and collects edits.

const DOMAIN = "rt4k_hd15";

const ICONS = {
  alertCircleOutline: "M11,15H13V17H11V15M11,7H13V13H11V7M12,2C6.47,2 2,6.5 2,12A10,10 0 0,0 12,22A10,10 0 0,0 22,12A10,10 0 0,0 12,2M12,20A8,8 0 0,1 4,12A8,8 0 0,1 12,4A8,8 0 0,1 20,12A8,8 0 0,1 12,20Z",
  close: "M19,6.41L17.59,5L12,10.59L6.41,5L5,6.41L10.59,12L5,17.59L6.41,19L12,13.41L17.59,19L19,17.59L13.41,12L19,6.41Z",
  contentSave: "M15,9H5V5H15M12,19A3,3 0 0,1 9,16A3,3 0 0,1 12,13A3,3 0 0,1 15,16A3,3 0 0,1 12,19M17,3H5C3.89,3 3,3.9 3,5V19A2,2 0 0,0 5,21H19A2,2 0 0,0 21,19V7L17,3Z",
  contentSaveOutline: "M17 3H5C3.89 3 3 3.9 3 5V19C3 20.1 3.89 21 5 21H19C20.1 21 21 20.1 21 19V7L17 3M19 19H5V5H16.17L19 7.83V19M12 12C10.34 12 9 13.34 9 15S10.34 18 12 18 15 16.66 15 15 13.66 12 12 12M6 6H15V10H6V6Z",
  dotsVertical: "M12,16A2,2 0 0,1 14,18A2,2 0 0,1 12,20A2,2 0 0,1 10,18A2,2 0 0,1 12,16M12,10A2,2 0 0,1 14,12A2,2 0 0,1 12,14A2,2 0 0,1 10,12A2,2 0 0,1 12,10M12,4A2,2 0 0,1 14,6A2,2 0 0,1 12,8A2,2 0 0,1 10,6A2,2 0 0,1 12,4Z",
  fileDocumentPlusOutline: "M23 18H20V15H18V18H15V20H18V23H20V20H23M6 2C4.89 2 4 2.9 4 4V20C4 21.11 4.89 22 6 22H13.81C13.45 21.38 13.2 20.7 13.08 20H6V4H13V9H18V13.08C18.33 13.03 18.67 13 19 13C19.34 13 19.67 13.03 20 13.08V8L14 2M8 12V14H16V12M8 16V18H13V16Z",
  informationOutline: "M11,9H13V7H11M12,20C7.59,20 4,16.41 4,12C4,7.59 7.59,4 12,4C16.41,4 20,7.59 20,12C20,16.41 16.41,20 12,20M12,2A10,10 0 0,0 2,12A10,10 0 0,0 12,22A10,10 0 0,0 22,12A10,10 0 0,0 12,2M11,17H13V11H11V17Z",
  magnify: "M9.5,3A6.5,6.5 0 0,1 16,9.5C16,11.11 15.41,12.59 14.44,13.73L14.71,14H15.5L20.5,19L19,20.5L14,15.5V14.71L13.73,14.44C12.59,15.41 11.11,16 9.5,16A6.5,6.5 0 0,1 3,9.5A6.5,6.5 0 0,1 9.5,3M9.5,5C7,5 5,7 5,9.5C5,12 7,14 9.5,14C12,14 14,12 14,9.5C14,7 12,5 9.5,5Z",
  menuDown: "M7,10L12,15L17,10H7Z",
  playBoxOutline: "M19,19H5V5H19M19,3H5A2,2 0 0,0 3,5V19A2,2 0 0,0 5,21H19A2,2 0 0,0 21,19V5C21,3.89 20.1,3 19,3M10,8V16L15,12L10,8Z",
  refresh: "M17.65,6.35C16.2,4.9 14.21,4 12,4A8,8 0 0,0 4,12A8,8 0 0,0 12,20C15.73,20 18.84,17.45 19.73,14H17.65C16.83,16.33 14.61,18 12,18A6,6 0 0,1 6,12A6,6 0 0,1 12,6C13.66,6 15.14,6.69 16.22,7.78L13,11H20V4L17.65,6.35Z",
  restore: "M13,3A9,9 0 0,0 4,12H1L4.89,15.89L4.96,16.03L9,12H6A7,7 0 0,1 13,5A7,7 0 0,1 20,12A7,7 0 0,1 13,19C11.07,19 9.32,18.21 8.06,16.94L6.64,18.36C8.27,20 10.5,21 13,21A9,9 0 0,0 22,12A9,9 0 0,0 13,3Z",
  tuneVariant: "M8 13C6.14 13 4.59 14.28 4.14 16H2V18H4.14C4.59 19.72 6.14 21 8 21S11.41 19.72 11.86 18H22V16H11.86C11.41 14.28 9.86 13 8 13M8 19C6.9 19 6 18.1 6 17C6 15.9 6.9 15 8 15S10 15.9 10 17C10 18.1 9.1 19 8 19M19.86 6C19.41 4.28 17.86 3 16 3S12.59 4.28 12.14 6H2V8H12.14C12.59 9.72 14.14 11 16 11S19.41 9.72 19.86 8H22V6H19.86M16 9C14.9 9 14 8.1 14 7C14 5.9 14.9 5 16 5S18 5.9 18 7C18 8.1 17.1 9 16 9Z",
  undo: "M12.5,8C9.85,8 7.45,9 5.6,10.6L2,7V16H11L7.38,12.38C8.77,11.22 10.54,10.5 12.5,10.5C16.04,10.5 19.05,12.81 20.1,16L22.47,15.22C21.08,11.03 17.15,8 12.5,8Z",
  videoInputComponent: "M18,10A2,2 0 0,1 20,12A2,2 0 0,1 18,14A2,2 0 0,1 16,12A2,2 0 0,1 18,10M18,8A4,4 0 0,0 14,12A4,4 0 0,0 18,16A4,4 0 0,0 22,12A4,4 0 0,0 18,8M6,10A2,2 0 0,1 8,12A2,2 0 0,1 6,14A2,2 0 0,1 4,12A2,2 0 0,1 6,10M6,8A4,4 0 0,0 2,12A4,4 0 0,0 6,16A4,4 0 0,0 10,12A4,4 0 0,0 6,8M12,4A2,2 0 0,1 14,6A2,2 0 0,1 12,8A2,2 0 0,1 10,6A2,2 0 0,1 12,4M12,2A4,4 0 0,0 8,6A4,4 0 0,0 12,10A4,4 0 0,0 16,6A4,4 0 0,0 12,2Z",
};

const CSS = `
:host {
  display: block;
  position: relative;
  height: 100%;
  background-color: var(--primary-background-color);
  color: var(--primary-text-color);
}
[hidden] {
  display: none !important;
}
.secondary {
  color: var(--secondary-text-color);
}
.page-title {
  font-family: var(--ha-font-family-heading);
  font-weight: var(--ha-font-weight-normal);
  font-size: inherit;
  margin: inherit;
  line-height: inherit;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.toolbar-actions {
  display: flex;
  align-items: center;
}
.content {
  padding: var(--ha-space-7) var(--ha-content-gutter)
    calc(var(--ha-space-20) + var(--safe-area-inset-bottom, 0px));
  max-width: var(--ha-content-width-narrow);
  margin: 0 auto;
}
ha-card {
  display: block;
  margin-bottom: var(--ha-space-3);
}
ha-list-base {
  --ha-list-padding: var(--ha-space-2) 0;
}
.graphic {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 40px;
  color: var(--secondary-text-color);
}
.details {
  white-space: normal;
  overflow-wrap: anywhere;
}
.card-alert {
  display: block;
  padding: 0 var(--ha-space-4) var(--ha-space-4);
}
.card-actions {
  display: flex;
  justify-content: flex-end;
  gap: var(--ha-space-2);
  padding: var(--ha-space-2);
  border-top: 1px solid var(--divider-color);
}
.loading {
  display: flex;
  justify-content: center;
  padding: var(--ha-space-8);
}

/* Search, as the search field above Home Assistant's data tables */
.search {
  display: block;
  margin-bottom: var(--ha-space-3);
}
.search ha-svg-icon {
  color: var(--secondary-text-color);
}
.search-summary {
  margin: calc(var(--ha-space-2) * -1) var(--ha-space-1) var(--ha-space-3);
  font-size: var(--ha-font-size-s);
}

/* Sub-headings inside a card, as on Settings pages */
.subheader {
  margin: 0;
  padding: var(--ha-space-4) var(--ha-space-4) 0;
  font-size: var(--ha-font-size-m);
  font-weight: var(--ha-font-weight-medium);
  line-height: var(--ha-line-height-normal);
  color: var(--secondary-text-color);
}
.subheader:first-child {
  padding-top: 0;
}
.rows {
  padding-bottom: var(--ha-space-2);
}

/* Setting rows: the layout of Home Assistant's ha-settings-row */
.row {
  display: flex;
  align-items: center;
  padding: 0 var(--ha-space-4);
}
.row .body {
  display: flex;
  flex-direction: column;
  justify-content: center;
  flex: 1;
  flex-basis: 0.000000001px;
  min-height: 40px;
  padding: var(--ha-space-2) var(--ha-space-4) var(--ha-space-2) 0;
  overflow: hidden;
}
.row .label {
  overflow-wrap: anywhere;
}
.row .description {
  display: block;
  padding-top: var(--ha-space-1);
  font-size: var(--ha-font-size-s);
  line-height: normal;
  color: var(--secondary-text-color);
  white-space: normal;
}
.row .description:empty {
  display: none;
}
.row .description .warning {
  color: var(--warning-color);
}
.row .control {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  gap: var(--ha-space-1);
  padding: var(--ha-space-2) 0;
}
.row .control > .field,
.row .control > ha-input {
  width: 240px;
}
.row .control > ha-input.number {
  width: 160px;
}
.row .control > ha-input.text {
  width: 320px;
}
.row .control > .raw {
  font-family: var(--ha-font-family-code);
  font-size: var(--ha-font-size-s);
  color: var(--secondary-text-color);
  overflow-wrap: anywhere;
}
.row.inactive .label {
  color: var(--secondary-text-color);
}
.row.changed .label {
  font-weight: var(--ha-font-weight-medium);
}
.undo {
  color: var(--secondary-text-color);
}
.undo.hidden {
  visibility: hidden;
}
.undo-space {
  flex: none;
  width: 48px;
}
:host([narrow]) .undo-space {
  display: none;
}
:host([narrow]) .row {
  flex-direction: column;
  align-items: stretch;
  border-top: 1px solid var(--divider-color);
  padding-bottom: var(--ha-space-2);
}
:host([narrow]) .subheader + .rows > .row:first-child {
  border-top: none;
}
:host([narrow]) .row .body {
  padding-inline-end: 0;
}
:host([narrow]) .row .control {
  padding-top: 0;
}
:host([narrow]) .row .control > .field,
:host([narrow]) .row .control > ha-input,
:host([narrow]) .row .control > ha-input.number,
:host([narrow]) .row .control > ha-input.text {
  flex: 1;
  width: auto;
  min-width: 0;
}

/* Select field: the look of ha-select (ha-picker-field) */
.field {
  position: relative;
  display: flex;
  align-items: center;
  box-sizing: border-box;
  min-height: 56px;
  padding-inline-end: var(--ha-space-2);
  background-color: var(--ha-color-form-background);
  border-radius: var(--ha-border-radius-sm);
  border-end-end-radius: 0;
  border-end-start-radius: 0;
  cursor: pointer;
}
.field.unknown {
  background-color: var(--ha-color-fill-warning-quiet-resting);
}
.field.disabled {
  background-color: var(--ha-color-form-background-disabled);
  opacity: 0.5;
  cursor: not-allowed;
}
.field::after {
  content: "";
  position: absolute;
  pointer-events: none;
  left: 0;
  right: 0;
  bottom: 0;
  height: 1px;
  background-color: var(--ha-color-border-neutral-loud);
  transition:
    height var(--wa-transition-normal, 150ms) ease-in-out,
    background-color var(--wa-transition-normal, 150ms) ease-in-out;
}
.field:focus-within::after,
.field.open::after {
  height: 2px;
  background-color: var(--primary-color);
}
.field .trigger {
  display: flex;
  flex: 1;
  flex-direction: column;
  justify-content: center;
  align-self: stretch;
  min-width: 0;
  margin: 0;
  padding: var(--ha-space-2) 0 var(--ha-space-2) var(--ha-space-4);
  border: none;
  background: none;
  color: inherit;
  font: inherit;
  text-align: start;
  cursor: inherit;
  -webkit-tap-highlight-color: transparent;
}
.field .trigger:focus-visible {
  outline: none;
}
.field .overline {
  font-size: var(--ha-font-size-xs);
  line-height: var(--ha-line-height-condensed);
  color: var(--secondary-text-color);
}
.field .value {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.field .arrow {
  --mdc-icon-size: 20px;
  width: 32px;
  flex: none;
  color: var(--secondary-text-color);
}
ha-dropdown::part(menu) {
  min-width: var(--select-menu-width, 240px);
  max-height: min(420px, 60vh);
}
ha-dropdown-item.selected {
  font-weight: var(--ha-font-weight-medium);
  color: var(--primary-color);
  background-color: var(--ha-color-fill-primary-quiet-resting);
}
.empty-state {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: var(--ha-space-4);
  max-width: 500px;
  margin: 0 auto;
  padding: var(--ha-space-8) var(--ha-space-4);
  text-align: center;
}
.empty-state ha-svg-icon {
  --mdc-icon-size: 64px;
  color: var(--secondary-text-color);
}
.empty-state h2 {
  margin: 0;
  font-size: var(--ha-font-size-xl);
  font-weight: var(--ha-font-weight-medium);
  line-height: var(--ha-line-height-condensed);
}
.empty-state p {
  margin: 0;
  color: var(--secondary-text-color);
}
.empty-state .buttons {
  display: flex;
  gap: var(--ha-space-2);
}

/* Save button, where the automation editor has it */
#fab {
  position: absolute;
  inset-inline-end: calc(16px + var(--safe-area-inset-right, 0px));
  bottom: calc(16px + var(--safe-area-inset-bottom, 0px));
  z-index: 1;
  --ha-button-box-shadow: var(--ha-box-shadow-l);
}
#fab[is-wide] {
  bottom: calc(24px + var(--safe-area-inset-bottom, 0px));
  inset-inline-end: calc(24px + var(--safe-area-inset-right, 0px));
}
.about p {
  margin: 0 0 var(--ha-space-3);
}
.about ul {
  margin: 0 0 var(--ha-space-3);
  padding-inline-start: var(--ha-space-5);
}
.about li {
  margin-bottom: var(--ha-space-2);
}
.about a {
  color: var(--primary-color);
}
`;

// ------------------------------------------------------------------ helpers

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

function iconButton(path, label, onclick, attrs = {}) {
  return el("ha-icon-button", { ...attrs, props: { path, label }, onclick });
}

function textButton(label, onclick, options = {}) {
  const { appearance, variant, size, slot, iconPath } = options;
  return el(
    "ha-button",
    { appearance, variant, size, slot, onclick },
    iconPath ? icon(iconPath, { slot: "start" }) : null,
    label,
  );
}

function errorText(err) {
  if (!err) return "Unknown error";
  if (typeof err === "string") return err;
  return err.message || err.code || JSON.stringify(err);
}

function baseName(path) {
  return path.split("/").filter(Boolean).pop() || path;
}

function parentPath(path) {
  const idx = path.lastIndexOf("/");
  return idx <= 0 ? "/" : path.slice(0, idx);
}

function joinPath(folder, name) {
  return folder === "/" ? `/${name}` : `${folder}/${name}`;
}

function numberLocale(locale) {
  switch (locale?.number_format) {
    case "comma_decimal":
      return ["en-US", "en"];
    case "decimal_comma":
      return ["de", "es", "it"];
    case "space_comma":
      return ["fr", "sv", "cs"];
    case "quote_decimal":
      return ["de-CH"];
    case "system":
      return undefined;
    default:
      return locale?.language;
  }
}

function formatNumber(value, locale, decimals) {
  try {
    return new Intl.NumberFormat(numberLocale(locale), {
      useGrouping: locale?.number_format !== "none",
      minimumFractionDigits: decimals ?? 0,
      maximumFractionDigits: decimals ?? 6,
    }).format(value);
  } catch (_err) {
    return String(value);
  }
}

// Some option names in the map were read off the OSD with a live reading after them
// ("Min. Lag (100.0 ms"): shown without the reading; the full name is still what is saved.
function optionLabel(text) {
  const value = String(text ?? "");
  const open = value.lastIndexOf(" (");
  return open > 0 && value.indexOf(")", open) < 0 ? value.slice(0, open) : value;
}

// The text in a field as the user typed it: the native input's, which ha-input copies
// to its own value only after the event has passed
function typedValue(ev, field) {
  const origin = ev.composedPath?.()[0];
  if (origin && "value" in origin && origin !== field) return String(origin.value ?? "");
  return String(field.value ?? "");
}

function plural(count, one, many) {
  return `${count} ${count === 1 ? one : many}`;
}

// The settings map is the same for every profile: fetched once per page load.
let schemaPromise = null;

function loadSchema(hass) {
  if (!schemaPromise) {
    schemaPromise = hass.callWS({ type: `${DOMAIN}/profile_schema` }).catch((err) => {
      schemaPromise = null;
      throw err;
    });
  }
  return schemaPromise;
}

// ------------------------------------------------------------------ select field

// A field with the look and behavior of ha-select: label above the value, an arrow, and a
// dropdown with the options. options: [{value, label, divider}]. onSelect(value).
function selectField({ label, value, valueText, options, onSelect, unknown = false, disabled = false }) {
  const valueEl = el("span", { class: "value", text: valueText ?? String(value ?? "") });
  const trigger = el(
    "button",
    { class: "trigger", type: "button", slot: "trigger", disabled, "aria-label": label },
    el("span", { class: "overline", text: label }),
    valueEl,
  );
  const field = el(
    "div",
    { class: `field${unknown ? " unknown" : ""}${disabled ? " disabled" : ""}` },
    trigger,
    icon(ICONS.menuDown, { class: "arrow", "aria-hidden": "true" }),
  );
  if (disabled) return field;
  const items = options.map((option) =>
    option.divider
      ? el("wa-divider")
      : el(
          "ha-dropdown-item",
          {
            value: String(option.value),
            class: String(option.value) === String(value) ? "selected" : null,
            props: { selected: String(option.value) === String(value) },
          },
          option.label,
        ),
  );
  const dropdown = el(
    "ha-dropdown",
    {
      placement: "bottom-start",
      "onwa-select": (ev) => {
        const picked = ev.detail?.item?.value;
        const option = options.find((o) => !o.divider && String(o.value) === picked);
        if (option && String(option.value) !== String(value)) onSelect(option.value);
      },
      "onwa-show": () => field.classList.add("open"),
      "onwa-hide": () => field.classList.remove("open"),
    },
    trigger,
    items,
  );
  field.replaceChildren(dropdown, icon(ICONS.menuDown, { class: "arrow", "aria-hidden": "true" }));
  field.addEventListener("click", (ev) => {
    // the whole field opens the menu, as ha-picker-field does
    if (ev.target === field) trigger.click();
  });
  dropdown.style.flex = "1";
  dropdown.style.minWidth = "0";
  dropdown.style.alignSelf = "stretch";
  dropdown.style.display = "flex";
  return field;
}

// ------------------------------------------------------------------ editor

class Rt4kProfileEditor extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._narrow = false;
    this._schema = null;
    this._doc = null;
    this._error = null;
    this._edits = new Map();
    this._view = { mode: 0, slot: -1, port: 0, search: "" };
    this._saving = false;
    this._built = false;
  }

  // host: the Files panel, for its dialogs and toasts
  setup({ hass, host, entryId, path, narrow, onClose }) {
    this._hass = hass;
    this._host = host;
    this._entryId = entryId;
    this._path = path;
    this._onClose = onClose;
    this.narrow = narrow;
    if (!this._built) this._build();
    this._load();
  }

  set hass(hass) {
    this._hass = hass;
  }

  set narrow(value) {
    this._narrow = Boolean(value);
    this.toggleAttribute("narrow", this._narrow);
    if (this._built) {
      this._topBar.narrow = this._narrow;
      this._renderFab();
      this._renderBody();
    }
  }

  get dirty() {
    return this._edits.size > 0;
  }

  // ---------------------------------------------------------------- structure

  _build() {
    this._built = true;
    this._title = el("h1", { class: "page-title", slot: "title" });
    const back = el("ha-icon-button-arrow-prev", { slot: "navigationIcon", onclick: () => this.close() });
    this._reloadButton = iconButton(ICONS.refresh, "Read again from the RT4K", () => this._reload());
    this._menuTrigger = iconButton(ICONS.dotsVertical, "Menu", null, { slot: "trigger" });
    const item = (value, label, path, variant) =>
      el("ha-dropdown-item", { value, variant }, icon(path, { slot: "icon" }), label);
    this._menuItems = {
      saveLoad: item("save_load", "Save and load on RT4K", ICONS.playBoxOutline),
      saveAs: item("save_as", "Save as new profile", ICONS.fileDocumentPlusOutline),
      discard: item("discard", "Discard changes", ICONS.undo),
      load: item("load", "Load on RT4K", ICONS.playBoxOutline),
      about: item("about", "About these settings", ICONS.informationOutline),
    };
    this._menu = el(
      "ha-dropdown",
      { placement: "bottom-end", "onwa-select": (ev) => this._onMenu(ev.detail?.item?.value) },
      this._menuTrigger,
      this._menuItems.saveLoad,
      this._menuItems.saveAs,
      this._menuItems.discard,
      el("wa-divider"),
      this._menuItems.load,
      el("wa-divider"),
      this._menuItems.about,
    );
    this._body = el("div", { class: "content" });
    this._topBar = el(
      "ha-top-app-bar-fixed",
      { props: { narrow: this._narrow } },
      back,
      this._title,
      el("div", { slot: "actionItems", class: "toolbar-actions" }, this._reloadButton, this._menu),
      this._body,
    );
    this._saveButton = el(
      "ha-button",
      { size: "l", onclick: () => this._save() },
      icon(ICONS.contentSave, { slot: "start" }),
      "Save",
    );
    this._fab = el("div", { id: "fab" }, this._saveButton);
    this.shadowRoot.replaceChildren(el("style", { text: CSS }), this._topBar, this._fab);
  }

  // ---------------------------------------------------------------- data

  async _ws(type, data = {}) {
    return this._hass.callWS({ type: `${DOMAIN}/${type}`, entry_id: this._entryId, ...data });
  }

  async _load() {
    this._doc = null;
    this._error = null;
    this._edits = new Map();
    this._renderAll();
    try {
      const [schema, doc] = await Promise.all([loadSchema(this._hass), this._ws("profile_read", { path: this._path })]);
      this._schema = schema;
      this._byId = new Map(schema.settings.map((s) => [s.id, s]));
      this._setDoc(doc);
    } catch (err) {
      this._error = err;
    }
    this._renderAll();
  }

  _setDoc(doc) {
    this._doc = doc;
    this._path = doc.path;
    const modes = doc.modes_used || [];
    if (!modes.includes(this._view.mode)) this._view.mode = modes.find((m) => m !== 0) ?? modes[0] ?? 0;
    if (this._view.slot >= 0 && !(doc.slots_used || []).includes(this._view.slot)) this._view.slot = -1;
  }

  async _reload() {
    if (this.dirty) {
      const ok = await this._host._confirm({
        title: "Discard changes?",
        text: "Reading the profile again from the RT4K discards the changes you have not saved.",
        confirmText: "Discard",
        destructive: true,
      });
      if (!ok) return;
    }
    this._load();
  }

  async close() {
    if (this.dirty) {
      const ok = await this._host._confirm({
        title: "Discard changes?",
        text: `You have ${plural(this._edits.size, "unsaved change", "unsaved changes")} to ${baseName(this._path)}.`,
        confirmText: "Discard",
        destructive: true,
      });
      if (!ok) return;
    }
    this._edits = new Map();
    if (this._onClose) this._onClose();
  }

  // ---------------------------------------------------------------- values

  // Where a setting's value lives for the signal being viewed
  _where(setting) {
    if (setting.per === "port") return { element: this._view.port, slot: -1 };
    if (setting.per === "mode") {
      if (setting.per_rate && this._view.slot >= 0) return { element: 0, slot: this._view.slot };
      return { element: this._view.mode, slot: -1 };
    }
    return { element: 0, slot: -1 };
  }

  _editKey(id, where) {
    return `${id}|${where.element}|${where.slot}`;
  }

  _original(setting, where = this._where(setting)) {
    const doc = this._doc;
    let pair;
    if (where.slot >= 0) pair = doc.rate_values?.[setting.id]?.[where.slot];
    else if (setting.per) pair = doc.values[setting.id]?.[where.element];
    else pair = doc.values[setting.id];
    return { value: pair ? pair[0] : null, hex: pair ? pair[1] : "" };
  }

  _current(setting, where = this._where(setting)) {
    const edit = this._edits.get(this._editKey(setting.id, where));
    if (edit) return { value: edit.value, hex: "", edited: true };
    return { ...this._original(setting, where), edited: false };
  }

  _setValue(setting, value) {
    const where = this._where(setting);
    const key = this._editKey(setting.id, where);
    const original = this._original(setting, where);
    const same =
      setting.type === "number"
        ? (value === null && original.value === null) || (value !== null && original.value !== null && Number(value) === Number(original.value))
        : value === original.value;
    if (same) this._edits.delete(key);
    else {
      const edit = { id: setting.id, value };
      if (setting.per) edit.element = where.element;
      if (where.slot >= 0) edit.slot = where.slot;
      this._edits.set(key, edit);
    }
    this._renderFab();
    this._syncMenu();
  }

  // Whether a setting applies, from the "when" the map records: shown, hidden or inactive
  _applies(setting) {
    const when = setting.when;
    if (!when) return "shown";
    const dep = this._byId.get(when.id);
    if (!dep) return "shown";
    const value = this._current(dep).value;
    if (Array.isArray(when.hide)) return when.hide.includes(value) ? "hidden" : "shown";
    if (when.is.includes(value)) return "shown";
    return when.hide === true ? "hidden" : "inactive";
  }

  // ---------------------------------------------------------------- rendering

  _renderAll() {
    this._title.textContent = baseName(this._path || "");
    this._renderBody();
    this._renderFab();
    this._syncMenu();
  }

  _syncMenu() {
    const ready = Boolean(this._doc?.editable);
    const inProfile = (this._path || "").toLowerCase().startsWith("/profile/");
    this._menuItems.saveLoad.disabled = !ready || !this.dirty || !inProfile;
    this._menuItems.saveAs.disabled = !ready;
    this._menuItems.discard.disabled = !this.dirty;
    this._menuItems.load.disabled = !inProfile || !this._doc;
    this._reloadButton.disabled = this._saving;
  }

  _renderFab() {
    this._fab.hidden = !this.dirty;
    this._fab.toggleAttribute("is-wide", !this._narrow);
    this._saveButton.loading = this._saving;
    this._saveButton.disabled = this._saving;
  }

  _renderBody() {
    if (!this._built) return;
    const scroller = this._topBar.scrollTarget;
    const top = scroller && scroller !== window ? scroller.scrollTop : 0;
    const focused = this.shadowRoot.activeElement;
    if (this._error) {
      this._body.replaceChildren(this._errorState(this._error));
      return;
    }
    if (!this._doc || !this._schema) {
      this._body.replaceChildren(el("div", { class: "loading" }, el("ha-spinner")));
      return;
    }
    if (focused && focused.classList?.contains("search-input")) {
      // typing in the search box re-renders only the cards below it
      this._cards.replaceChildren(...this._settingCards());
      return;
    }
    this._cards = el("div");
    this._cards.replaceChildren(...this._settingCards());
    this._body.replaceChildren(this._fileCard(), this._signalCard(), this._searchField(), this._cards);
    if (scroller && scroller !== window) scroller.scrollTop = top;
  }

  _errorState(err) {
    const retry = textButton("Try again", () => this._load());
    const back = textButton("Back to files", () => this.close(), { appearance: "plain" });
    let heading = "Could not read this profile";
    if (err?.code === "rt4k_no_reply") heading = "The RT4K did not answer";
    if (err?.code === "profile_invalid") heading = "This is not a profile the editor can read";
    return el(
      "div",
      { class: "empty-state" },
      icon(ICONS.alertCircleOutline),
      el("h2", { text: heading }),
      el("p", { text: errorText(err) }),
      el("div", { class: "buttons" }, retry, back),
    );
  }

  _fileCard() {
    const doc = this._doc;
    const locale = this._hass?.locale;
    const facts = [
      `${formatNumber(doc.size, locale)} bytes`,
      doc.crc_ok ? "Checksum OK" : "Checksum wrong",
      `Settings version ${doc.struct_version}`,
    ];
    const rows = [
      el(
        "ha-list-item-base",
        { "wrap-supporting-text": true },
        el("div", { slot: "start", class: "graphic" }, icon(ICONS.tuneVariant)),
        el("span", { slot: "headline", class: "details", text: this._path }),
        el("span", { slot: "supporting-text", class: "details", text: facts.join(" · ") }),
      ),
    ];
    const alerts = [];
    if (!doc.editable) {
      alerts.push(
        el(
          "ha-alert",
          { "alert-type": "error", class: "card-alert" },
          `Its settings block is ${formatNumber(doc.body_size, locale)} bytes. The editor knows the ${formatNumber(doc.expected_body_size, locale)}-byte layout of firmware 1.92 to 1.99 only, so it cannot show or change this file.`,
        ),
      );
    } else if (!doc.crc_ok) {
      alerts.push(
        el(
          "ha-alert",
          { "alert-type": "warning", class: "card-alert" },
          "The checksum in this file does not match its contents, so the RT4K will refuse to load it. Saving writes a correct checksum.",
        ),
      );
    }
    const unknown = this._unknownCount();
    if (unknown) {
      alerts.push(
        el(
          "ha-alert",
          { "alert-type": "info", class: "card-alert" },
          `${plural(unknown, "setting holds a value", "settings hold values")} the settings map has no name for, probably added by newer firmware. They are marked below and kept as they are unless you change them.`,
        ),
      );
    }
    return el("ha-card", { outlined: true }, el("ha-list-base", { "aria-label": "Profile file" }, rows), alerts);
  }

  _unknownCount() {
    let count = 0;
    for (const setting of this._schema.settings) {
      if (setting.type !== "list") continue;
      if (setting.per) continue;
      if (this._original(setting).value === null) count += 1;
    }
    return count;
  }

  _signalCard() {
    const doc = this._doc;
    if (!doc.editable) return null;
    const names = this._schema.mode_names;
    const used = doc.modes_used || [];
    const modeLabel = (m) => `${m}: ${names[String(m)] || "Unused"}`;
    const modeOptions = [
      ...used.map((m) => ({ value: m, label: modeLabel(m) })),
      ...(used.length ? [{ divider: true }] : []),
      ...Array.from({ length: 128 }, (_, m) => m)
        .filter((m) => !used.includes(m) && names[String(m)])
        .map((m) => ({ value: m, label: modeLabel(m) })),
    ];
    const slots = doc.slots_used || [];
    const rateOptions = [
      { value: -1, label: "None: the input mode's own" },
      ...slots.map((k) => ({ value: k, label: this._schema.rate_names[k] })),
      ...(slots.length ? [{ divider: true }] : []),
      ...this._schema.rate_names.map((name, k) => ({ value: k, label: name })).filter((o) => !slots.includes(o.value)),
    ];
    const portOptions = Array.from({ length: 8 }, (_, k) => ({ value: k, label: `Audio input ${k}` }));
    const select = (label, description, value, options, onSelect) =>
      this._row({
        label,
        description,
        control: selectField({
          label,
          value,
          valueText: options.find((o) => !o.divider && o.value === value)?.label,
          options,
          onSelect,
        }),
        // the width of a setting row's undo button, so the fields line up
        extra: el("span", { class: "undo-space", "aria-hidden": "true" }),
      });
    const changeView = (key) => (value) => {
      this._view[key] = Number(value);
      this._renderBody();
    };
    return el(
      "ha-card",
      { outlined: true, props: { header: "Signal" } },
      el(
        "div",
        { class: "rows" },
        select(
          "Input mode",
          used.length
            ? `Trims, scaling, kernels and ADC settings are kept for each input mode. This profile has settings for ${plural(used.length, "mode", "modes")}, listed first.`
            : "Trims, scaling, kernels and ADC settings are kept for each input mode. This profile has none yet.",
          this._view.mode,
          modeOptions,
          changeView("mode"),
        ),
        select(
          "Detected rate",
          "With Sample Rate Detection on, trims, scaling and sub-phase are kept for each detected rate instead.",
          this._view.slot,
          rateOptions,
          changeView("slot"),
        ),
        select("Audio input", "Pre-amp and input settings are kept for each audio input.", this._view.port, portOptions, changeView("port")),
      ),
    );
  }

  _searchField() {
    const input = el("ha-input", {
      class: "search search-input",
      props: { label: "Search settings", value: this._view.search, autocomplete: "off", spellcheck: false, type: "search" },
    });
    input.append(icon(ICONS.magnify, { slot: "start" }));
    input.addEventListener("input", (ev) => {
      this._view.search = typedValue(ev, input);
      this._cards.replaceChildren(...this._settingCards());
    });
    return input;
  }

  _settingCards() {
    if (!this._doc.editable) return [];
    const query = this._view.search.trim().toLowerCase();
    const cards = [];
    let shown = 0;
    for (const group of this._schema.groups) {
      const settings = group.settings.map((id) => this._byId.get(id)).filter(Boolean);
      const matches = settings.filter((s) => {
        if (!query) return true;
        return [s.label, s.heading, s.section, group.title, s.key].some((t) => t && t.toLowerCase().includes(query));
      });
      const parts = [];
      let heading;
      let block = null;
      for (const setting of matches) {
        const state = this._applies(setting);
        if (state === "hidden" && !query) continue;
        const head = setting.heading || "";
        if (head !== heading || !block) {
          heading = head;
          if (head) parts.push(el("h3", { class: "subheader", text: head }));
          block = el("div", { class: "rows" });
          parts.push(block);
        }
        block.append(this._settingRow(setting, state));
        shown += 1;
      }
      if (!parts.length) continue;
      cards.push(el("ha-card", { outlined: true, props: { header: group.title } }, el("div", {}, parts)));
    }
    if (query) {
      cards.unshift(
        el("p", {
          class: "search-summary secondary",
          text: shown ? `${plural(shown, "setting", "settings")} match` : "No setting matches",
        }),
      );
    }
    return cards;
  }

  // One row with the layout of ha-settings-row
  _row({ label, description, control, extra, className }) {
    return el(
      "div",
      { class: `row${className ? ` ${className}` : ""}` },
      el("div", { class: "body" }, el("span", { class: "label", text: label }), el("span", { class: "description" }, description || [])),
      el("div", { class: "control" }, control, extra),
    );
  }

  _settingRow(setting, state) {
    const current = this._current(setting);
    const original = this._original(setting);
    const locale = this._hass?.locale;
    const label = setting.section && setting.section !== setting.heading ? `${setting.section} ${setting.label}` : setting.label;
    const describe = () => {
      const now = this._current(setting);
      const bits = [];
      if (setting.per === "mode") bits.push(this._view.slot >= 0 && setting.per_rate ? "For the detected rate" : "For this input mode");
      if (setting.per === "port") bits.push("For this audio input");
      // notes that only say where bytes live are for map authors, not for this page
      if (setting.note && !/0x[0-9a-f]/i.test(setting.note)) bits.push(setting.note);
      if (state === "inactive" && setting.when) bits.push(this._whenText(setting.when));
      if (setting.asks) bits.push(`The RT4K warns: ${setting.asks}`);
      if (setting.type === "number" && now.value !== null && now.value !== "" && setting.min !== null && setting.min !== undefined) {
        const v = Number(now.value);
        if (v < setting.min - 1e-9 || v > setting.max + 1e-9) {
          bits.push(
            el("span", {
              class: "warning",
              text: `Outside the menu's range of ${formatNumber(setting.min, locale)} to ${formatNumber(setting.max, locale)} as mapped on firmware 1.92`,
            }),
          );
        }
      }
      if (setting.type === "list" && now.value === null) {
        bits.push(el("span", { class: "warning", text: `Holds 0x${original.hex.split("|")[0]}, a value the map has no name for` }));
      }
      if (setting.type === "raw") bits.push("Not decoded, so it is shown as stored and cannot be changed");
      if (now.edited) bits.push(`Was ${this._display(setting, original.value)}`);
      const out = [];
      bits.forEach((bit, i) => {
        if (i) out.push(" · ");
        out.push(bit);
      });
      return out;
    };
    const descriptionEl = el("span", { class: "description" });
    const undo = iconButton(ICONS.restore, "Undo change", () => {
      this._edits.delete(this._editKey(setting.id, this._where(setting)));
      this._renderFab();
      this._syncMenu();
      this._refreshCards();
    });
    undo.classList.add("undo");
    const row = el(
      "div",
      { class: `row${state === "inactive" ? " inactive" : ""}` },
      el("div", { class: "body" }, el("span", { class: "label", text: label }), descriptionEl),
    );
    const sync = () => {
      const now = this._current(setting);
      row.classList.toggle("changed", now.edited);
      undo.classList.toggle("hidden", !now.edited);
      descriptionEl.replaceChildren(...describe());
    };
    const control = this._control(setting, current, label, (value, rerender) => {
      this._setValue(setting, value);
      if (rerender) this._refreshCards();
      else sync();
    });
    row.append(el("div", { class: "control" }, control, undo));
    sync();
    return row;
  }

  _whenText(when) {
    const dep = this._byId.get(when.id);
    const others = dep?.type === "list" ? dep.options.filter((o) => !when.is.includes(o)) : [];
    if (others.length && others.length < when.is.length) {
      return `Not used while ${when.label} is ${others.map(optionLabel).join(" or ")}`;
    }
    return `Used when ${when.label} is ${when.is.map(optionLabel).join(", ")}`;
  }

  _refreshCards() {
    const scroller = this._topBar.scrollTarget;
    const top = scroller && scroller !== window ? scroller.scrollTop : 0;
    this._cards.replaceChildren(...this._settingCards());
    if (scroller && scroller !== window) scroller.scrollTop = top;
  }

  _display(setting, value) {
    if (value === null || value === undefined || value === "") {
      if (setting.type === "text") return "none";
      if (setting.zero_means) return setting.zero_means;
      return "unknown";
    }
    if (setting.type === "number") {
      const text = formatNumber(Number(value), this._hass?.locale, setting.decimals);
      return setting.unit ? `${text} ${setting.unit}` : text;
    }
    return String(value);
  }

  _control(setting, current, label, commit) {
    const readonly = setting.readonly || this._saving;
    if (setting.type === "list") {
      const unknown = current.value === null;
      const options = setting.options.map((o) => ({ value: o, label: optionLabel(o) }));
      return selectField({
        label,
        value: current.value,
        valueText: unknown ? `Unknown (0x${(current.hex || this._original(setting).hex).split("|")[0]})` : optionLabel(current.value),
        options,
        unknown,
        disabled: readonly,
        onSelect: async (value) => {
          if (setting.asks && value !== setting.options[0]) {
            const ok = await this._host._confirm({
              title: `Change ${setting.label}?`,
              text: `The RT4K shows this warning for this setting: ${setting.asks}`,
              confirmText: "Change",
            });
            if (!ok) {
              this._refreshCards();
              return;
            }
          }
          // a list can show or hide other settings, so the cards are drawn again
          commit(value, true);
        },
      });
    }
    if (setting.type === "number") {
      const input = el("ha-input", {
        class: "number",
        props: {
          type: "number",
          label,
          value: current.value === null || current.value === undefined ? "" : String(current.value),
          step: setting.step ?? "any",
          inputSuffix: setting.unit || undefined,
          placeholder: setting.zero_means || "",
          disabled: readonly,
          autocomplete: "off",
        },
      });
      input.addEventListener("input", (ev) => {
        const raw = typedValue(ev, input).trim();
        if (raw === "") {
          if (setting.zero_means) commit(null, false);
          return;
        }
        const number = Number(raw);
        if (Number.isFinite(number)) commit(number, false);
      });
      input.addEventListener("change", () => {
        if (String(input.value ?? "").trim() === "" && !setting.zero_means) {
          // an empty field goes back to the value it had
          const now = this._current(setting);
          input.value = now.value === null ? "" : String(now.value);
        }
      });
      return input;
    }
    if (setting.type === "text") {
      const input = el("ha-input", {
        class: "text",
        props: {
          label,
          value: current.value ?? "",
          placeholder: "No mask",
          maxlength: setting.max_length,
          disabled: readonly,
          autocomplete: "off",
          spellcheck: false,
        },
      });
      input.addEventListener("input", (ev) => commit(typedValue(ev, input), false));
      return input;
    }
    return el("span", { class: "raw", text: (current.hex || "").replace(/\|/g, " ") });
  }

  // ---------------------------------------------------------------- actions

  async _onMenu(value) {
    if (value === "save_load") this._save({ load: true });
    else if (value === "save_as") this._saveAs();
    else if (value === "discard") this._discard();
    else if (value === "load") this._loadOnRt4k();
    else if (value === "about") this._about();
  }

  async _discard() {
    const ok = await this._host._confirm({
      title: "Discard changes?",
      text: `${plural(this._edits.size, "change", "changes")} to ${baseName(this._path)} will be lost.`,
      confirmText: "Discard",
      destructive: true,
    });
    if (!ok) return;
    this._edits = new Map();
    this._renderAll();
  }

  async _save({ load = false, target = null, overwrite = false, check = true } = {}) {
    if (this._saving || !this._doc?.editable) return;
    if (!this.dirty && !target) return;
    this._saving = true;
    this._renderFab();
    this._syncMenu();
    const edits = [...this._edits.values()];
    try {
      const data = { path: this._path, edits, load, overwrite, check };
      if (target) data.target = target;
      const result = await this._ws("profile_save", data);
      this._edits = new Map();
      this._setDoc(result.document);
      this._saving = false;
      const scroller = this._topBar.scrollTarget;
      const top = scroller && scroller !== window ? scroller.scrollTop : 0;
      this._renderAll();
      if (scroller && scroller !== window) scroller.scrollTop = top;
      const name = baseName(result.path);
      const inProfile = result.path.toLowerCase().startsWith("/profile/");
      this._host._toastWith(
        result.loaded ? `Saved and loaded ${name}` : `Saved ${name}`,
        !result.loaded && inProfile ? { text: "Load", action: () => this._loadOnRt4k() } : undefined,
      );
      this._host._scheduleRefresh?.();
    } catch (err) {
      this._saving = false;
      this._renderFab();
      this._syncMenu();
      if (err?.code === "profile_changed") {
        const overwriteIt = await this._host._confirm({
          title: "Profile changed on the RT4K",
          text: `${baseName(this._path)} on the SD card is no longer the file you opened. Save anyway to apply your changes to the file as you opened it and replace what is there now, or cancel and use Read again to see the current settings.`,
          confirmText: "Save anyway",
          destructive: true,
        });
        if (overwriteIt) this._save({ load, target, overwrite, check: false });
        return;
      }
      if (err?.code === "rt4k_exists" && target && !overwrite) {
        const replace = await this._host._confirm({
          title: "Replace file?",
          text: `${target} already exists. Saving replaces it.`,
          confirmText: "Replace",
          destructive: true,
        });
        if (replace) this._save({ load, target, overwrite: true, check });
        return;
      }
      await this._host._alert("Failed to save the profile", errorText(err));
    }
  }

  async _saveAs() {
    const stem = baseName(this._path).replace(/\.rt4$/i, "");
    const name = await this._host._prompt({
      title: "Save as new profile",
      text: `The new profile goes in ${parentPath(this._path)}. To put it elsewhere, enter a full path that starts with /.`,
      label: "Name",
      value: `${stem} copy.rt4`,
      confirmText: "Save",
      selectStem: true,
      validate: (text) => Boolean(text.trim()) && !text.trim().endsWith("/"),
    });
    if (name === null) return;
    let answer = name.trim();
    if (!/\.rt4$/i.test(answer)) answer += ".rt4";
    const target = answer.startsWith("/") ? answer : joinPath(parentPath(this._path), answer);
    if (target === this._path) {
      this._save();
      return;
    }
    this._save({ target });
  }

  async _loadOnRt4k() {
    if (this.dirty) {
      const ok = await this._host._confirm({
        title: "Load without your changes?",
        text: "The RT4K loads the file as it is on the SD card. Save first to load it with your changes.",
        confirmText: "Load anyway",
      });
      if (!ok) return;
    }
    try {
      const result = await this._ws("load_profile", { path: this._path });
      this._host._toastWith(`Loaded profile ${result?.profile || baseName(this._path)}`);
    } catch (err) {
      await this._host._alert("Failed to load profile", errorText(err));
    }
  }

  _about() {
    const counts = {};
    for (const setting of this._schema.settings) counts[setting.source] = (counts[setting.source] || 0) + 1;
    const sources = Object.entries(this._schema.sources)
      .filter(([key]) => counts[key])
      .map(([key, source]) =>
        el(
          "li",
          {},
          el("a", { href: source.url, target: "_blank", rel: "noreferrer", text: source.name }),
          `: ${plural(counts[key], "setting", "settings")}. ${source.detail}. ${source.license}.`,
        ),
      );
    this._host._showDialog((dialog, close) => {
      Object.assign(dialog, { type: "standard", accessibleLabel: "About these settings" });
      dialog.append(
        el(
          "ha-dialog-header",
          { slot: "header" },
          iconButton(ICONS.close, "Close", () => close(true), { slot: "navigationIcon", "data-dialog": "close" }),
          el("h1", { class: "title", slot: "title", text: "About these settings" }),
        ),
        el(
          "div",
          { class: "dialog-body about" },
          el("p", {
            text: "A profile is a 128-byte header (the text RT4K Profile and a CRC-16 checksum) followed by the settings the RT4K runs on. That much was checked against all 1,112 profiles on RetroTINK's official SD card image.",
          }),
          el("p", { text: "RetroTINK does not publish where each setting is kept. The names and positions shown here come from these maps:" }),
          el("ul", {}, sources),
          el("p", {
            text: "Saving changes only the bytes of the settings you changed and writes a new checksum. Everything else in the file, including settings no map names, stays as it was.",
          }),
        ),
        el(
          "ha-dialog-footer",
          { slot: "footer" },
          textButton("OK", () => close(true), { slot: "primaryAction", variant: "brand" }),
        ),
      );
    });
  }
}

if (!customElements.get("rt4k-profile-editor")) {
  customElements.define("rt4k-profile-editor", Rt4kProfileEditor);
}
