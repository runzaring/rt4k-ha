// RetroTINK: a Home Assistant panel for the RetroTINK 4K's SD card over HD-15 serial.
//
// A plain custom element with no build step. It is made of Home Assistant's own
// elements and theme variables and follows the Home Assistant design guidelines
// (design.home-assistant.io). Each part copies the Home Assistant page that does
// the same job:
// - top app bar, back arrow and overflow menu: the Media panel
// - content column, outlined cards, two-line lists and usage bar: Settings > System > Storage
// - row overflow menus and the floating Upload button: Settings > System > Backups
// - sort chip and menu: Home Assistant's data tables
// - confirmation, prompt and alert dialogs: Home Assistant's generic dialog box
// - "Profile loaded" message: Home Assistant's toast
// - Files, Favorites, Remote, Diagnostics and Console tabs: Settings pages with
//   tabs (hass-tabs-subpage), in the top bar on wide screens (icons only where
//   the names don't fit) and at the bottom on phones
//
// It talks to the rt4k integration through websocket commands (rt4k/*)
// and two HTTP endpoints for file bytes. Opening a .rt4 file shows the profile
// editor (rt4k-profile-editor.js, loaded on first use) in place of the file list.
// The Favorites tab lists the profiles starred in Files, each loaded with a tap.
// The Remote tab (rt4k-remote.js, also loaded on first use) shows the RT4K's
// on-screen menu, a remote control pad and screenshots. The Diagnostics tab
// (rt4k-diagnostics.js, loaded on first use) shows the RT4K's status pages and
// diagnostic console. The Console tab (rt4k-console.js, loaded on first use)
// sends typed commands to the RT4K.

const DOMAIN = "rt4k";
const SERIAL_MTIME = 1577836800; // files written over serial get 2020-01-01 00:00

// Icon paths from @mdi/js 7.4.47, the version Home Assistant's frontend uses
const ICONS = {
  alertCircleOutline: "M11,15H13V17H11V15M11,7H13V13H11V7M12,2C6.47,2 2,6.5 2,12A10,10 0 0,0 12,22A10,10 0 0,0 22,12A10,10 0 0,0 12,2M12,20A8,8 0 0,1 4,12A8,8 0 0,1 12,4A8,8 0 0,1 20,12A8,8 0 0,1 12,20Z",
  arrowDown: "M11,4H13V16L18.5,10.5L19.92,11.92L12,19.84L4.08,11.92L5.5,10.5L11,16V4Z",
  arrowUp: "M13,20H11V8L5.5,13.5L4.08,12.08L12,4.16L19.92,12.08L18.5,13.5L13,8V20Z",
  chevronRight: "M8.59,16.58L13.17,12L8.59,7.41L10,6L16,12L10,18L8.59,16.58Z",
  camera: "M4,4H7L9,2H15L17,4H20A2,2 0 0,1 22,6V18A2,2 0 0,1 20,20H4A2,2 0 0,1 2,18V6A2,2 0 0,1 4,4M12,7A5,5 0 0,0 7,12A5,5 0 0,0 12,17A5,5 0 0,0 17,12A5,5 0 0,0 12,7M12,9A3,3 0 0,1 15,12A3,3 0 0,1 12,15A3,3 0 0,1 9,12A3,3 0 0,1 12,9Z",
  chip: "M6,4H18V5H21V7H18V9H21V11H18V13H21V15H18V17H21V19H18V20H6V19H3V17H6V15H3V13H6V11H3V9H6V7H3V5H6V4M11,15V18H12V15H11M13,15V18H14V15H13M15,15V18H16V15H15Z",
  clipboardPulseOutline: "M19,3H14.82C14.4,1.84 13.3,1 12,1C10.7,1 9.6,1.84 9.18,3H5A2,2 0 0,0 3,5V19A2,2 0 0,0 5,21H19A2,2 0 0,0 21,19V5A2,2 0 0,0 19,3M12,3A1,1 0 0,1 13,4A1,1 0 0,1 12,5A1,1 0 0,1 11,4A1,1 0 0,1 12,3M5,15H8.11L9.62,12.15L10.38,17.92L14.07,13.21L15.89,15H19V19H5V15M19,13.46H16.53L13.93,10.86L11.44,14.05L10.5,7.08L7.17,13.46H5V5H7V6H17V5H19V6L19,13.46Z",
  close: "M19,6.41L17.59,5L12,10.59L6.41,5L5,6.41L10.59,12L5,17.59L6.41,19L12,13.41L17.59,19L19,17.59L13.41,12L19,6.41Z",
  consoleLine: "M13,19V16H21V19H13M8.5,13L2.47,7H6.71L11.67,11.95C12.25,12.54 12.25,13.5 11.67,14.07L6.74,19H2.5L8.5,13Z",
  contentSaveOutline: "M17 3H5C3.89 3 3 3.9 3 5V19C3 20.1 3.89 21 5 21H19C20.1 21 21 20.1 21 19V7L17 3M19 19H5V5H16.17L19 7.83V19M12 12C10.34 12 9 13.34 9 15S10.34 18 12 18 15 16.66 15 15 13.66 12 12 12M6 6H15V10H6V6Z",
  delete: "M19,4H15.5L14.5,3H9.5L8.5,4H5V6H19M6,19A2,2 0 0,0 8,21H16A2,2 0 0,0 18,19V7H6V19Z",
  dotsVertical: "M12,16A2,2 0 0,1 14,18A2,2 0 0,1 12,20A2,2 0 0,1 10,18A2,2 0 0,1 12,16M12,10A2,2 0 0,1 14,12A2,2 0 0,1 12,14A2,2 0 0,1 10,12A2,2 0 0,1 12,10M12,4A2,2 0 0,1 14,6A2,2 0 0,1 12,8A2,2 0 0,1 10,6A2,2 0 0,1 12,4Z",
  download: "M5,20H19V18H5M19,9H15V3H9V9H5L12,16L19,9Z",
  fileDocumentOutline: "M6,2A2,2 0 0,0 4,4V20A2,2 0 0,0 6,22H18A2,2 0 0,0 20,20V8L14,2H6M6,4H13V9H18V20H6V4M8,12V14H16V12H8M8,16V18H13V16H8Z",
  fileImageOutline: "M14,2L20,8V20A2,2 0 0,1 18,22H6A2,2 0 0,1 4,20V4A2,2 0 0,1 6,2H14M18,20V9H13V4H6V20H18M17,13V19H7L12,14L14,16M10,10.5A1.5,1.5 0 0,1 8.5,12A1.5,1.5 0 0,1 7,10.5A1.5,1.5 0 0,1 8.5,9A1.5,1.5 0 0,1 10,10.5Z",
  fileOutline: "M14,2H6A2,2 0 0,0 4,4V20A2,2 0 0,0 6,22H18A2,2 0 0,0 20,20V8L14,2M18,20H6V4H13V9H18V20Z",
  folder: "M10,4H4C2.89,4 2,4.89 2,6V18A2,2 0 0,0 4,20H20A2,2 0 0,0 22,18V8C22,6.89 21.1,6 20,6H12L10,4Z",
  folderDownloadOutline: "M20 18H4V8H20M20 6H12L10 4H4A2 2 0 0 0 2 6V18A2 2 0 0 0 4 20H20A2 2 0 0 0 22 18V8A2 2 0 0 0 20 6M14 9H16V13H19L15 17L11 13H14Z",
  folderOutline: "M20,18H4V8H20M20,6H12L10,4H4C2.89,4 2,4.89 2,6V18A2,2 0 0,0 4,20H20A2,2 0 0,0 22,18V8C22,6.89 21.1,6 20,6Z",
  folderOpenOutline: "M6.1,10L4,18V8H21A2,2 0 0,0 19,6H12L10,4H4A2,2 0 0,0 2,6V18A2,2 0 0,0 4,20H19C19.9,20 20.7,19.4 20.9,18.5L23.2,10H6.1M19,18H6L7.6,12H20.6L19,18Z",
  folderSearchOutline: "M16.5,12C19,12 21,14 21,16.5C21,17.38 20.75,18.21 20.31,18.9L23.39,22L22,23.39L18.88,20.32C18.19,20.75 17.37,21 16.5,21C14,21 12,19 12,16.5C12,14 14,12 16.5,12M16.5,14A2.5,2.5 0 0,0 14,16.5A2.5,2.5 0 0,0 16.5,19A2.5,2.5 0 0,0 19,16.5A2.5,2.5 0 0,0 16.5,14M19,8H3V18H10.17C10.34,18.72 10.63,19.39 11,20H3C1.89,20 1,19.1 1,18V6C1,4.89 1.89,4 3,4H9L11,6H19A2,2 0 0,1 21,8V11.81C20.42,11.26 19.75,10.81 19,10.5V8Z",
  folderPlusOutline: "M13 19C13 19.34 13.04 19.67 13.09 20H4C2.9 20 2 19.11 2 18V6C2 4.89 2.89 4 4 4H10L12 6H20C21.1 6 22 6.89 22 8V13.81C21.39 13.46 20.72 13.22 20 13.09V8H4V18H13.09C13.04 18.33 13 18.66 13 19M20 18V15H18V18H15V20H18V23H20V20H23V18H20Z",
  lanDisconnect: "M4,1C2.89,1 2,1.89 2,3V7C2,8.11 2.89,9 4,9H1V11H13V9H10C11.11,9 12,8.11 12,7V3C12,1.89 11.11,1 10,1H4M4,3H10V7H4V3M14,13C12.89,13 12,13.89 12,15V19C12,20.11 12.89,21 14,21H11V23H23V21H20C21.11,21 22,20.11 22,19V15C22,13.89 21.11,13 20,13H14M3.88,13.46L2.46,14.88L4.59,17L2.46,19.12L3.88,20.54L6,18.41L8.12,20.54L9.54,19.12L7.41,17L9.54,14.88L8.12,13.46L6,15.59L3.88,13.46M14,15H20V19H14V15Z",
  menuDown: "M7,10L12,15L17,10H7Z",
  playBoxOutline: "M19,19H5V5H19M19,3H5A2,2 0 0,0 3,5V19A2,2 0 0,0 5,21H19A2,2 0 0,0 21,19V5C21,3.89 20.1,3 19,3M10,8V16L15,12L10,8Z",
  power: "M16.56,5.44L15.11,6.89C16.84,7.94 18,9.83 18,12A6,6 0 0,1 12,18A6,6 0 0,1 6,12C6,9.83 7.16,7.94 8.88,6.88L7.44,5.44C5.36,6.88 4,9.28 4,12A8,8 0 0,0 12,20A8,8 0 0,0 20,12C20,9.28 18.64,6.88 16.56,5.44M13,3H11V13H13",
  refresh: "M17.65,6.35C16.2,4.9 14.21,4 12,4A8,8 0 0,0 4,12A8,8 0 0,0 12,20C15.73,20 18.84,17.45 19.73,14H17.65C16.83,16.33 14.61,18 12,18A6,6 0 0,1 6,12A6,6 0 0,1 12,6C13.66,6 15.14,6.69 16.22,7.78L13,11H20V4L17.65,6.35Z",
  remote: "M12,0C8.96,0 6.21,1.23 4.22,3.22L5.63,4.63C7.26,3 9.5,2 12,2C14.5,2 16.74,3 18.36,4.64L19.77,3.23C17.79,1.23 15.04,0 12,0M7.05,6.05L8.46,7.46C9.37,6.56 10.62,6 12,6C13.38,6 14.63,6.56 15.54,7.46L16.95,6.05C15.68,4.78 13.93,4 12,4C10.07,4 8.32,4.78 7.05,6.05M12,15A2,2 0 0,1 10,13A2,2 0 0,1 12,11A2,2 0 0,1 14,13A2,2 0 0,1 12,15M15,9H9A1,1 0 0,0 8,10V22A1,1 0 0,0 9,23H15A1,1 0 0,0 16,22V10A1,1 0 0,0 15,9Z",
  renameOutline: "M15 16L11 20H21V16H15M12.06 7.19L3 16.25V20H6.75L15.81 10.94L12.06 7.19M5.92 18H5V17.08L12.06 10L13 10.94L5.92 18M18.71 8.04C19.1 7.65 19.1 7 18.71 6.63L16.37 4.29C16.17 4.09 15.92 4 15.66 4C15.41 4 15.15 4.1 14.96 4.29L13.13 6.12L16.88 9.87L18.71 8.04Z",
  sd: "M18,8H16V4H18M15,8H13V4H15M12,8H10V4H12M18,2H10L4,8V20A2,2 0 0,0 6,22H18A2,2 0 0,0 20,20V4A2,2 0 0,0 18,2Z",
  star: "M12,17.27L18.18,21L16.54,13.97L22,9.24L14.81,8.62L12,2L9.19,8.62L2,9.24L7.45,13.97L5.82,21L12,17.27Z",
  starOutline: "M12,15.39L8.24,17.66L9.23,13.38L5.91,10.5L10.29,10.13L12,6.09L13.71,10.13L18.09,10.5L14.77,13.38L15.76,17.66M22,9.24L14.81,8.63L12,2L9.19,8.63L2,9.24L7.45,13.97L5.82,21L12,17.27L18.18,21L16.54,13.97L22,9.24Z",
  swapHorizontal: "M21,9L17,5V8H10V10H17V13M7,11L3,15L7,19V16H14V14H7V11Z",
  tuneVariant: "M8 13C6.14 13 4.59 14.28 4.14 16H2V18H4.14C4.59 19.72 6.14 21 8 21S11.41 19.72 11.86 18H22V16H11.86C11.41 14.28 9.86 13 8 13M8 19C6.9 19 6 18.1 6 17C6 15.9 6.9 15 8 15S10 15.9 10 17C10 18.1 9.1 19 8 19M19.86 6C19.41 4.28 17.86 3 16 3S12.59 4.28 12.14 6H2V8H12.14C12.59 9.72 14.14 11 16 11S19.41 9.72 19.86 8H22V6H19.86M16 9C14.9 9 14 8.1 14 7C14 5.9 14.9 5 16 5S18 5.9 18 7C18 8.1 17.1 9 16 9Z",
  upload: "M9,16V10H5L12,3L19,10H15V16H9M5,20V18H19V20H5Z",
  videoInputHdmi: "M18,7V4A2,2 0 0,0 16,2H8A2,2 0 0,0 6,4V7H5V13L8,19V22H16V19L19,13V7H18M8,4H16V7H14V5H13V7H11V5H10V7H8V4Z",
};


// Home Assistant defines all of these before it loads a panel (checked on 2026.12)
const REQUIRED_ELEMENTS = [
  "ha-top-app-bar-fixed",
  "ha-icon-button",
  "ha-icon-button-arrow-prev",
  "ha-svg-icon",
  "ha-button",
  "ha-card",
  "ha-list-base",
  "ha-list-item-base",
  "ha-list-item-button",
  "ha-dropdown",
  "ha-dropdown-item",
  "ha-assist-chip",
  "ha-dialog",
  "ha-dialog-header",
  "ha-dialog-footer",
  "ha-input",
  "ha-alert",
  "ha-spinner",
];

const FINISHED_STATES = ["done", "error", "cancelled"];
const TABS = [
  ["files", "Files", ICONS.folderOutline],
  ["favorites", "Favorites", ICONS.star],
  ["remote", "Remote", ICONS.remote],
  ["diagnostics", "Diagnostics", ICONS.clipboardPulseOutline],
  ["console", "Console", ICONS.consoleLine],
];
const TAB_ROUTE = /^\/(favorites|remote|diagnostics|console)(\/|$)/;
// Inside the Home Assistant Android or iOS app. Their web views only save a
// file reliably when a tap starts the save, so there a finished download waits
// for one (see _saveDownload).
const inApp = () => Boolean(window.externalApp || window.externalAppV2 || window.webkit?.messageHandlers?.getExternalAuth);
const SORT_COLUMNS = { name: "Name", size: "Size", date: "Date modified" };
const JOB_ICONS = {
  download: ICONS.download,
  upload: ICONS.upload,
  delete: ICONS.delete,
  save: ICONS.contentSaveOutline,
  firmware: ICONS.chip,
  screenshot: ICONS.camera,
};
const STATE_TEXT = {
  idle: "Idle",
  connecting: "Connecting",
  busy: "Working",
  ready: "Connected",
  no_reply: "No reply",
  error: "Serial port error",
};

const CSS = `
:host {
  display: block;
  position: relative;
  height: 100%;
  background-color: var(--primary-background-color);
  color: var(--primary-text-color);
  font-family: var(--ha-font-family-body);
  -webkit-font-smoothing: var(--ha-font-smoothing);
  -moz-osx-font-smoothing: var(--ha-moz-osx-font-smoothing);
  font-size: var(--ha-font-size-m);
  font-weight: var(--ha-font-weight-normal);
  line-height: var(--ha-line-height-normal);
}
[hidden] {
  display: none !important;
}
.secondary {
  color: var(--secondary-text-color);
}
.error {
  color: var(--error-color);
}

/* Top app bar, as in the Media panel */
.page-title {
  font-family: var(--ha-font-family-heading);
  font-weight: var(--ha-font-weight-normal);
  font-size: inherit;
  margin: inherit;
  line-height: inherit;
}
.toolbar-actions {
  display: flex;
  align-items: center;
}

/* Content column and cards, as on Settings > System > Storage */
.content {
  padding: var(--ha-space-7) var(--ha-content-gutter)
    calc(var(--ha-space-20) + var(--safe-area-inset-bottom, 0px));
  max-width: var(--ha-content-width-narrow);
  margin: 0 auto;
}
ha-card {
  display: flex;
  flex-direction: column;
  justify-content: space-between;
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
.graphic.error {
  color: var(--error-color);
}
.details {
  white-space: normal;
}
.row-actions {
  display: flex;
  align-items: center;
  /* the buttons reach into the row's padding, so rows with and without buttons are the same
     height, as in Home Assistant's data table settings list */
  margin-block: calc(var(--ha-space-3) * -1);
  margin-inline-end: calc(var(--ha-space-3) * -1);
}
.state-no_reply {
  color: var(--warning-color);
}
.state-error {
  color: var(--error-color);
}
.card-alert {
  display: block;
  padding: 0 var(--ha-space-4) var(--ha-space-4);
}
.card-actions {
  display: flex;
  justify-content: flex-end;
}
.more {
  margin: 0;
  padding: 0 var(--ha-space-4) var(--ha-space-4);
  font-size: var(--ha-font-size-s);
}

/* SD card usage, as the network storage usage on the Storage page (ha-bar) */
.usage {
  display: flex;
  align-items: center;
  gap: var(--ha-space-2);
  margin-top: var(--ha-space-1);
}
.bar {
  --ha-bar-primary-color: var(--metric-bar-ok-color, var(--success-color));
  display: flex;
  flex: 0 0 72px;
  height: 12px;
  overflow: hidden;
  border-radius: var(--ha-bar-border-radius, var(--ha-border-radius-sm));
  background-color: var(--ha-bar-background-color, var(--secondary-background-color));
}
.bar.target-warning {
  --ha-bar-primary-color: var(--metric-bar-warning-color, var(--warning-color));
}
.bar.target-critical {
  --ha-bar-primary-color: var(--metric-bar-critical-color, var(--error-color));
}
.bar > span {
  background-color: var(--ha-bar-primary-color, var(--primary-color));
}

/* Folder path and sort chip, laid out like a data table header */
.files-toolbar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: var(--ha-space-2) var(--ha-space-4);
  min-height: 56px;
  padding: var(--ha-space-2) var(--ha-space-4) var(--ha-space-2) var(--ha-space-2);
  box-sizing: border-box;
  border-bottom: 1px solid var(--divider-color);
}
.breadcrumbs {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  min-width: 0;
}
.breadcrumbs ha-svg-icon {
  --mdc-icon-size: 16px;
  color: var(--secondary-text-color);
}
.breadcrumbs .current {
  padding: 0 var(--ha-space-3);
  font-weight: var(--ha-font-weight-medium);
  line-height: 32px;
  overflow-wrap: anywhere;
}
ha-dropdown ha-assist-chip {
  --ha-assist-chip-trailing-space: 8px;
}
ha-dropdown-item.selected {
  border: 1px solid var(--primary-color);
  font-weight: var(--ha-font-weight-medium);
  color: var(--primary-color);
  background-color: var(--ha-color-fill-primary-quiet-resting);
  --icon-primary-color: var(--primary-color);
}
.files-alert {
  padding: var(--ha-space-4) var(--ha-space-4) 0;
}

/* Loading, as on the Storage page */
.list-wrap {
  position: relative;
}
.loading {
  display: flex;
  justify-content: center;
  padding: var(--ha-space-8);
}
.loading-overlay {
  position: absolute;
  inset: 0;
  display: flex;
  justify-content: center;
  align-items: center;
  background-color: rgba(var(--rgb-card-background-color), 0.75);
}

/* Same look as Home Assistant's ha-empty-state */
.empty-state {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: var(--ha-space-4);
  box-sizing: border-box;
  max-width: 500px;
  margin: 0 auto;
  padding: var(--ha-space-8) var(--ha-space-4);
  text-align: center;
}
.empty-state ha-svg-icon {
  --mdc-icon-size: var(--ha-empty-state-icon-size, 64px);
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
  flex-wrap: wrap;
  justify-content: center;
  gap: var(--ha-space-2);
}

/* Drop target, as Home Assistant's file upload field */
.drop-overlay {
  display: none;
  position: absolute;
  inset: 0;
  border-radius: var(--ha-card-border-radius, var(--ha-border-radius-lg));
  background-color: var(--primary-color);
  opacity: var(--dark-divider-opacity, 0.12);
  pointer-events: none;
}
ha-card.dragged {
  --ha-card-border-color: var(--primary-color);
}
ha-card.dragged .drop-overlay {
  display: block;
}

/* Transfer progress: the look of ha-progress-bar at the height Home Assistant's timer list uses */
.progress {
  position: relative;
  display: flex;
  overflow: hidden;
  height: 4px;
  margin-top: var(--ha-space-1);
  border-radius: var(--ha-progress-bar-border-radius, var(--ha-border-radius-pill));
  background-color: var(--ha-progress-bar-track-color, var(--ha-color-fill-neutral-normal-hover));
}
.progress > span {
  width: 0;
  background: var(
    --ha-progress-bar-indicator-background,
    var(--ha-progress-bar-indicator-color, var(--ha-color-on-primary-normal))
  );
  transition: all var(--ha-animation-duration-slow) ease;
}
.progress.indeterminate > span {
  position: absolute;
  inset-block: 0;
  inline-size: 50%;
  animation: progress-indeterminate var(--ha-progress-bar-animation-duration, 2.5s) infinite
    cubic-bezier(0.37, 0, 0.63, 1);
}
@keyframes progress-indeterminate {
  0% {
    inset-inline-start: -50%;
  }
  75%,
  100% {
    inset-inline-start: 100%;
  }
}
@media (prefers-reduced-motion: reduce) {
  .progress > span {
    transition: none;
  }
  .progress.indeterminate > span {
    inset-inline-start: 0;
    inline-size: 100%;
    animation: none;
  }
}

/* Floating action button, as on Settings pages */
#fab {
  position: absolute;
  inset-inline-end: calc(16px + var(--safe-area-inset-right, 0px));
  inset-inline-start: initial;
  bottom: calc(16px + var(--safe-area-inset-bottom, 0px));
  z-index: 1;
  display: flex;
  flex-wrap: wrap;
  justify-content: flex-end;
  gap: var(--ha-space-2);
  --ha-button-box-shadow: var(--ha-box-shadow-l);
}
#fab[is-wide] {
  bottom: calc(24px + var(--safe-area-inset-bottom, 0px));
  inset-inline-end: calc(24px + var(--safe-area-inset-right, 0px));
}

/* Dialogs, as Home Assistant's generic dialog box */
.dialog-body p {
  margin: 0;
  color: var(--primary-text-color);
}
.dialog-body ha-input {
  width: 100%;
}
.title {
  font-weight: inherit;
  font-size: inherit;
  margin: inherit;
}
.title.alert {
  padding: 0 var(--ha-space-2);
}
@media all and (min-width: 450px) and (min-height: 500px) {
  .title.alert {
    padding: 0 var(--ha-space-1);
  }
}
.unsupported {
  padding: var(--ha-space-4);
}

/* Files, Remote and Console tabs, as on Settings pages with tabs (hass-tabs-subpage
   and ha-tab): centered in the top bar on wide screens, a bar at the bottom on phones */
.tabbar {
  display: flex;
  overflow: hidden;
  font-size: var(--ha-font-size-m);
  font-weight: var(--ha-font-weight-normal);
  line-height: var(--ha-line-height-normal);
}
/* Centered on the whole top bar, so the tabs line up with the content below
   whatever buttons are on either side. They keep clear of those buttons: up to
   three on the end side (each 48px, in a section padded 12px), and at most a
   back or menu button on the start side. */
.tabbar:not(.bottom-bar) {
  --tabbar-clearance: calc(3 * 48px + var(--ha-space-3) + var(--ha-space-2));
  position: absolute;
  top: var(--safe-area-inset-top, 0px);
  inset-inline: 0;
  justify-content: center;
  box-sizing: border-box;
  width: fit-content;
  max-width: calc(100% - 2 * var(--tabbar-clearance));
  height: var(--header-height);
  margin-inline: auto;
}
.tab {
  position: relative;
  display: flex;
  align-items: center;
  justify-content: center;
  box-sizing: border-box;
  height: var(--header-height);
  max-width: 45%;
  padding: 0;
  overflow: hidden;
  color: var(--sidebar-text-color);
  text-align: center;
  text-decoration: none;
  cursor: pointer;
  outline: none;
  -webkit-tap-highlight-color: transparent;
}
.tab:focus-visible {
  outline: var(--wa-focus-ring);
  outline-offset: calc(-1 * var(--wa-focus-ring-width));
  background-color: rgba(var(--rgb-secondary-text-color), 0.08);
}
.tab-content {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  min-width: 0;
  max-width: 100%;
}
.tab-name {
  min-width: 0;
  max-width: 100%;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.tab[aria-current="page"] {
  color: var(--primary-color);
}
.tabbar:not(.bottom-bar) .tab::before,
.tabbar:not(.bottom-bar) .tab::after {
  content: "";
  width: var(--ha-space-8);
  min-width: 0;
}
.tabbar:not(.bottom-bar) .tab-content {
  flex-direction: row;
  flex-shrink: 0;
  gap: var(--ha-space-2);
}
.tabbar:not(.bottom-bar) .tab[aria-current="page"] {
  border-bottom: 2px solid var(--primary-color);
}
.tabbar.bottom-bar {
  position: absolute;
  bottom: 0;
  left: 0;
  z-index: 2;
  justify-content: space-around;
  box-sizing: border-box;
  width: 100%;
  padding: 0 calc(16px + var(--safe-area-inset-right, 0px)) var(--safe-area-inset-bottom, 0px)
    calc(16px + var(--safe-area-inset-left, 0px));
  border-top: 1px solid var(--divider-color);
  background-color: var(--sidebar-background-color);
  font-size: var(--ha-font-size-s);
}
.bottom-bar .tab {
  width: 20%;
  max-width: none;
  padding: 0 4px;
}
/* With little room in the top bar the tabs show their icons only; the names stay for
   screen readers and as tooltips */
.tabbar.compact .tab-name {
  position: absolute;
  width: 1px;
  height: 1px;
  margin: -1px;
  overflow: hidden;
  clip-path: inset(50%);
  white-space: nowrap;
}
.tabbar.compact .tab::before,
.tabbar.compact .tab::after {
  width: var(--ha-space-4);
}
.bottom-bar .tab ha-svg-icon {
  margin-bottom: var(--ha-space-1);
}
/* the top bar's own height is 100vh, so the page is as tall as the screen and
   the tab bar sits at its bottom */
:host([show-tabs][narrow]) {
  height: 100vh;
}
:host([show-tabs][narrow]) ha-top-app-bar-fixed {
  height: calc(100% - var(--header-height) - var(--safe-area-inset-bottom, 0px));
}
:host([show-tabs][narrow]) #fab {
  bottom: calc(84px + var(--safe-area-inset-bottom, 0px));
}
.visually-hidden {
  position: absolute;
  width: 1px;
  height: 1px;
  margin: -1px;
  overflow: hidden;
  clip-path: inset(50%);
  white-space: nowrap;
}
:host([narrow]) .remote-box,
:host([narrow]) .console-box {
  height: 100%;
}

/* Favorites: a filled star is a favorite, as stars are across Home Assistant */
ha-icon-button.starred {
  color: var(--amber-color, #ffc107);
}
.loaded-mark {
  color: var(--primary-color);
  font-weight: var(--ha-font-weight-medium);
}
.graphic.loaded {
  color: var(--primary-color);
}
.favorites-hint {
  margin: 0;
  padding: 0 var(--ha-space-4) var(--ha-space-4);
  color: var(--secondary-text-color);
  font-size: var(--ha-font-size-s);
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
  const { appearance, variant, size, slot, iconPath, autofocus } = options;
  return el(
    "ha-button",
    { appearance, variant, size, slot, autofocus, onclick },
    iconPath ? icon(iconPath, { slot: "start" }) : null,
    label,
  );
}

function graphic(path, cls = "") {
  return el("div", { slot: "start", class: `graphic ${cls}`.trim() }, icon(path));
}

function emptyState(path, heading, description, buttons = []) {
  return el(
    "div",
    { class: "empty-state" },
    icon(path),
    el("h2", { text: heading }),
    description ? el("p", { text: description }) : null,
    buttons.length ? el("div", { class: "buttons" }, buttons) : null,
  );
}

async function whenDefined(names, timeoutMs) {
  const pending = names.filter((name) => !customElements.get(name));
  if (pending.length) {
    await Promise.race([
      Promise.all(pending.map((name) => customElements.whenDefined(name))),
      new Promise((resolve) => {
        setTimeout(resolve, timeoutMs);
      }),
    ]);
  }
  return names.filter((name) => !customElements.get(name));
}

// Number and date formats follow the user's Home Assistant profile, like
// Home Assistant's own formatNumber and formatShortDateTimeWithYear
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

function formatNumber(value, locale) {
  try {
    return new Intl.NumberFormat(numberLocale(locale), {
      useGrouping: locale?.number_format !== "none",
    }).format(value);
  } catch (_err) {
    return String(value);
  }
}

function useAmPm(locale) {
  const format = locale?.time_format;
  if (format === "12") return true;
  if (format === "24") return false;
  const language = format === "system" ? undefined : locale?.language;
  return new Date("January 1, 2023 22:00:00").toLocaleString(language).includes("10");
}

function formatCardTime(mtime, locale) {
  const ampm = useAmPm(locale);
  try {
    // The RT4K reports the card's FAT wall-clock times as if they were UTC
    return new Intl.DateTimeFormat(locale?.language, {
      year: "numeric",
      month: "short",
      day: "numeric",
      hour: ampm ? "numeric" : "2-digit",
      minute: "2-digit",
      hourCycle: ampm ? "h12" : "h23",
      timeZone: "UTC",
    }).format(new Date(mtime * 1000));
  } catch (_err) {
    return new Date(mtime * 1000).toUTCString();
  }
}

// Same output as Home Assistant's bytesToString
function bytesToString(value = 0, decimals = 2) {
  if (!value) return "0 Bytes";
  const k = 1024;
  const sizes = ["Bytes", "KB", "MB", "GB", "TB", "PB"];
  let i = Math.min(Math.floor(Math.log(value) / Math.log(k)), sizes.length - 1);
  let rounded = parseFloat((value / k ** i).toFixed(decimals));
  if (rounded >= k && i < sizes.length - 1) {
    i += 1;
    rounded = parseFloat((value / k ** i).toFixed(decimals));
  }
  return `${rounded} ${sizes[i]}`;
}

function plural(count, one, many) {
  return `${count} ${count === 1 ? one : many}`;
}

function joinPath(folder, name) {
  return folder === "/" ? `/${name}` : `${folder}/${name}`;
}

function parentPath(path) {
  if (path === "/") return "/";
  const idx = path.lastIndexOf("/");
  return idx <= 0 ? "/" : path.slice(0, idx);
}

function baseName(path) {
  return path.split("/").filter(Boolean).pop() || "/";
}

// A profile's name: its file name without .rt4
function profileName(path) {
  const name = baseName(path);
  return name.toLowerCase().endsWith(".rt4") ? name.slice(0, -4) : name;
}

function folderLabel(path) {
  return path === "/" ? "the top of the SD card" : path;
}

function errorText(err) {
  if (!err) return "Unknown error";
  if (typeof err === "string") return err;
  return err.message || err.code || JSON.stringify(err);
}

function fileIcon(name) {
  const lower = name.toLowerCase();
  if (lower.endsWith(".rt4")) return ICONS.tuneVariant;
  if (/\.(png|bmp|jpg|jpeg)$/.test(lower)) return ICONS.fileImageOutline;
  if (/\.(bin|rbf)$/.test(lower)) return ICONS.chip;
  if (/\.(txt|html|htm|md|json|csv)$/.test(lower)) return ICONS.fileDocumentOutline;
  return ICONS.fileOutline;
}

function readSort() {
  try {
    const saved = JSON.parse(localStorage.getItem(`${DOMAIN}.sort`) || "null");
    if (saved && saved.key in SORT_COLUMNS) return { key: saved.key, asc: saved.asc !== false };
  } catch (_err) {
    // ignore a damaged setting
  }
  return { key: "name", asc: true };
}

// ------------------------------------------------------------------ panel

class Rt4kFilesPanel extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._narrow = false;
    this._entries = [];
    this._entriesLoaded = false;
    this._entriesError = null;
    this._entryId = null;
    this._status = null;
    this._jobs = new Map();
    this._jobRows = new Map();
    this._path = "/";
    this._listing = null;
    this._listingError = null;
    this._loading = false;
    this._sort = readSort();
    this._myDownloads = new Set();
    this._unsub = null;
    this._started = false;
    this._built = false;
    this._listToken = 0;
    this._dragDepth = 0;
    this._uploading = 0;
    this._editor = null;
    this._tab = "files";
    this._shownTab = null;
    this._remote = null;
    this._remoteLoading = false;
    this._console = null;
    this._consoleLoading = false;
    this._diag = null;
    this._diagLoading = false;
    this._screenshot = null;
    this._shotSource = "output";
    this._favorites = [];
    this._live = null;
    this._statusScreens = null;
    this._screensStep = null;
  }

  set hass(hass) {
    const first = !this._hass;
    this._hass = hass;
    if (this._editor) this._editor.hass = hass;
    if (this._remote) this._remote.hass = hass;
    if (this._console) this._console.hass = hass;
    if (this._diag) this._diag.hass = hass;
    if (first) this._start();
  }

  get hass() {
    return this._hass;
  }

  set narrow(narrow) {
    const value = Boolean(narrow);
    if (value === this._narrow) return;
    this._narrow = value;
    this.toggleAttribute("narrow", value);
    if (this._built) {
      this._topBar.narrow = value;
      this._renderAppBar();
      this._renderFab();
    }
    if (this._editor) this._editor.narrow = value;
    if (this._remote) this._remote.narrow = value;
    if (this._console) this._console.narrow = value;
    if (this._diag) this._diag.narrow = value;
  }

  get narrow() {
    return this._narrow;
  }

  // /<panel> shows the files, /<panel>/favorites the favorites, /<panel>/remote the
  // remote, /<panel>/diagnostics the status screens and /<panel>/console the console
  set route(route) {
    this._route = route;
    const path = route?.path || "";
    const tab = TAB_ROUTE.exec(path)?.[1] || "files";
    if (tab === this._tab) return;
    this._tab = tab;
    if (this._built) this._renderTab();
  }

  set panel(panel) {
    this._panel = panel;
    if (this._built) this._renderAppBar();
  }

  connectedCallback() {
    if (this._hass && !this._started) this._start();
  }

  disconnectedCallback() {
    this._stopSubscription();
    this._started = false;
  }

  // ---------------------------------------------------------------- structure

  _build() {
    this._built = true;
    this._title = el("h1", { class: "page-title", slot: "title" });
    this._backButton = el("ha-icon-button-arrow-prev", {
      slot: "navigationIcon",
      onclick: () => this._navigate(parentPath(this._path)),
    });
    this._createFolderButton = iconButton(ICONS.folderPlusOutline, "Create folder", () => this._createFolder());
    this._refreshButton = iconButton(ICONS.refresh, "Refresh", () => this._loadListing());
    this._appMenu = this._buildAppMenu();
    this._toolbarActions = el(
      "div",
      { slot: "actionItems", class: "toolbar-actions" },
      this._createFolderButton,
      this._refreshButton,
      this._appMenu,
    );

    this._pageState = el("div");
    this._deviceCard = el("ha-card", { outlined: true });

    this._breadcrumbs = el("nav", { class: "breadcrumbs", "aria-label": "Folder path" });
    this._sortMenu = this._buildSortMenu();
    this._filesAlert = el("div", { class: "files-alert" });
    this._listWrap = el("div", { class: "list-wrap" });
    this._filesCard = el(
      "ha-card",
      { outlined: true },
      el("div", { class: "files-toolbar" }, this._breadcrumbs, this._sortMenu),
      this._filesAlert,
      this._listWrap,
      el("div", { class: "drop-overlay" }),
    );

    this._jobsList = el("ha-list-base", { "aria-label": "Transfers" });
    this._jobsMore = el("p", { class: "more secondary" });
    this._jobsActions = el(
      "div",
      { class: "card-actions" },
      textButton("Clear finished", () => this._clearJobs(), { appearance: "plain" }),
    );
    this._jobsCard = el(
      "ha-card",
      { outlined: true, props: { header: "Transfers" } },
      this._jobsList,
      this._jobsMore,
      this._jobsActions,
    );

    this._content = el("div", { class: "content" }, this._pageState, this._deviceCard, this._filesCard, this._jobsCard);
    this._favoritesBox = el("div", { class: "content favorites-box", hidden: true });
    this._remoteBox = el("div", { class: "remote-box", hidden: true });
    this._diagBox = el("div", { class: "diag-box", hidden: true });
    this._consoleBox = el("div", { class: "console-box", hidden: true });
    this._topBar = el(
      "ha-top-app-bar-fixed",
      { props: { narrow: this._narrow } },
      this._title,
      this._toolbarActions,
      this._content,
      this._favoritesBox,
      this._remoteBox,
      this._diagBox,
      this._consoleBox,
    );
    this._tabBar = this._buildTabs();
    // the tabs show icons only when their names don't fit beside the buttons
    this._tabsObserver = new ResizeObserver(() => this._fitTabs());
    this._tabsObserver.observe(this);

    this._uploadButton = el(
      "ha-button",
      { size: "l", onclick: () => this._fileInput.click() },
      icon(ICONS.upload, { slot: "start" }),
      "Upload",
    );
    this._fab = el("div", { id: "fab" }, this._uploadButton);
    this._rowMenu = this._buildRowMenu();
    this._fileInput = el("input", {
      type: "file",
      multiple: true,
      hidden: true,
      onchange: (ev) => this._uploadFiles([...ev.target.files]),
    });
    this._dialogs = el("div");
    this.shadowRoot.replaceChildren(
      el("style", { text: CSS }),
      this._topBar,
      this._fab,
      this._rowMenu,
      this._fileInput,
      this._dialogs,
    );
    this._setupDrop();
  }

  _buildTabs() {
    this._tabLinks = {};
    return el(
      "nav",
      { class: "tabbar", "aria-label": "RetroTINK pages" },
      TABS.map(([id, label, path]) => {
        const link = el(
          "a",
          {
            class: "tab",
            href: this._tabPath(id),
            onclick: (ev) => {
              if (ev.button || ev.ctrlKey || ev.metaKey || ev.shiftKey || ev.altKey) return;
              ev.preventDefault();
              this._selectTab(id);
            },
          },
          el("span", { class: "tab-content" }, icon(path), el("span", { class: "tab-name", text: label })),
          el("ha-ripple"),
        );
        this._tabLinks[id] = link;
        return link;
      }),
    );
  }

  _buildAppMenu() {
    const item = (value, label, path) => el("ha-dropdown-item", { value }, icon(path, { slot: "icon" }), label);
    this._appItems = {
      createFolder: item("create_folder", "Create folder", ICONS.folderPlusOutline),
      downloadFolder: item("download_folder", "Download folder", ICONS.folderDownloadOutline),
      wake: item("wake", "Wake RT4K", ICONS.power),
      release: item("release", "Release serial port", ICONS.lanDisconnect),
    };
    this._appMenuTrigger = iconButton(ICONS.dotsVertical, "Menu", null, { slot: "trigger" });
    return el("ha-dropdown", { placement: "bottom-end", "onwa-select": (ev) => this._onAppMenuSelect(ev) });
  }

  _buildSortMenu() {
    this._sortChip = el("ha-assist-chip", { slot: "trigger" }, icon(ICONS.menuDown, { slot: "trailing-icon" }));
    this._sortItems = {};
    for (const [key, title] of Object.entries(SORT_COLUMNS)) {
      this._sortItems[key] = el("ha-dropdown-item", { value: key }, title);
    }
    const menu = el(
      "ha-dropdown",
      { "onwa-select": (ev) => this._onSortSelect(ev) },
      this._sortChip,
      Object.values(this._sortItems),
    );
    this._syncSortMenu();
    return menu;
  }

  _buildRowMenu() {
    const item = (value, label, path, variant) =>
      el("ha-dropdown-item", { value, variant }, icon(path, { slot: "icon" }), label);
    this._rowItems = {
      load: item("load", "Load profile", ICONS.playBoxOutline),
      edit: item("edit", "Edit settings", ICONS.tuneVariant),
      favorite: item("favorite", "Add to favorites", ICONS.starOutline),
      download: item("download", "Download", ICONS.download),
      rename: item("rename", "Rename", ICONS.renameOutline),
      delete: item("delete", "Delete", ICONS.delete, "danger"),
      showInFiles: item("show_in_files", "Show in Files", ICONS.folderSearchOutline),
      moveUp: item("move_up", "Move up", ICONS.arrowUp),
      moveDown: item("move_down", "Move down", ICONS.arrowDown),
      unfavorite: item("unfavorite", "Remove from favorites", ICONS.starOutline),
    };
    // One menu for every row, opened at the row's button, as on the Backups page
    const menu = el(
      "ha-dropdown",
      {
        placement: "bottom-end",
        "onwa-select": (ev) => this._onRowMenuSelect(ev),
        "onwa-after-show": () => {
          this._openingRowMenu = false;
        },
        "onwa-after-hide": () => {
          // changing the anchor closes the menu first; that close is not the user's
          if (!this._openingRowMenu) menu.anchorElement = undefined;
        },
      },
      this._rowItems.download,
      this._rowItems.rename,
      this._rowItems.delete,
    );
    return menu;
  }

  _setupDrop() {
    const card = this._filesCard;
    const hasFiles = (ev) => Boolean(this._entryId) && Boolean(ev.dataTransfer) && [...ev.dataTransfer.types].includes("Files");
    card.addEventListener("dragenter", (ev) => {
      if (!hasFiles(ev)) return;
      ev.preventDefault();
      this._dragDepth += 1;
      card.classList.add("dragged");
    });
    card.addEventListener("dragover", (ev) => {
      if (!hasFiles(ev)) return;
      ev.preventDefault();
      ev.dataTransfer.dropEffect = "copy";
      card.classList.add("dragged");
    });
    card.addEventListener("dragleave", () => {
      this._dragDepth = Math.max(0, this._dragDepth - 1);
      if (!this._dragDepth) card.classList.remove("dragged");
    });
    card.addEventListener("drop", (ev) => {
      if (!hasFiles(ev)) return;
      ev.preventDefault();
      this._dragDepth = 0;
      card.classList.remove("dragged");
      const files = [...(ev.dataTransfer?.files || [])];
      if (files.length) this._uploadFiles(files);
    });
  }

  // ---------------------------------------------------------------- data

  async _start() {
    if (this._started || !this._hass) return;
    this._started = true;
    if (!this._built) {
      const missing = await whenDefined(REQUIRED_ELEMENTS, 15000);
      if (missing.length) {
        this.shadowRoot.replaceChildren(
          el("style", { text: CSS }),
          el("p", {
            class: "unsupported",
            text: `The RetroTINK panel needs Home Assistant 2026.12 or newer. Missing: ${missing.join(", ")}.`,
          }),
        );
        this._started = false;
        return;
      }
      this._build();
    }
    this._entriesLoaded = false;
    this._entriesError = null;
    this._renderAll();
    try {
      this._entries = await this._hass.callWS({ type: `${DOMAIN}/entries` });
    } catch (err) {
      this._entries = [];
      this._entriesError = err;
    }
    this._entriesLoaded = true;
    const loaded = this._entries.filter((entry) => entry.loaded);
    const saved = localStorage.getItem(`${DOMAIN}.entry`);
    const pick = loaded.find((entry) => entry.entry_id === saved) || loaded[0];
    if (pick) {
      await this._selectEntry(pick.entry_id);
    } else {
      this._entryId = null;
      this._renderAll();
    }
  }

  async _selectEntry(entryId) {
    this._stopSubscription();
    this._entryId = entryId;
    this._jobs = new Map();
    this._jobRows = new Map();
    this._status = null;
    this._listing = null;
    this._listingError = null;
    localStorage.setItem(`${DOMAIN}.entry`, entryId);
    this._path = localStorage.getItem(`${DOMAIN}.path.${entryId}`) || "/";
    if (this._remote) this._remote.entryId = entryId;
    if (this._console) this._console.entryId = entryId;
    if (this._diag) this._diag.entryId = entryId;
    this._screenshot = null;
    this._favorites = [];
    this._live = null;
    this._statusScreens = null;
    this._screensStep = null;
    this._renderAll();
    try {
      this._unsub = await this._hass.connection.subscribeMessage((event) => this._onEvent(event), {
        type: `${DOMAIN}/subscribe`,
        entry_id: entryId,
      });
    } catch (err) {
      this._alert("Failed to follow the RT4K", errorText(err));
    }
    await this._loadListing();
  }

  _stopSubscription() {
    if (this._unsub) {
      const unsub = this._unsub;
      this._unsub = null;
      Promise.resolve(unsub)
        .then((fn) => typeof fn === "function" && fn())
        .catch(() => {});
    }
  }

  _onEvent(event) {
    if (!event || event.entry_id !== this._entryId) return;
    if (this._remote) this._remote.managerEvent(event);
    if (this._diag) this._diag.managerEvent(event);
    if (event.type === "snapshot") {
      this._status = event;
      this._screenshot = event.screenshot || null;
      this._shotSource = event.screenshot_source || "output";
      this._jobs = new Map((event.jobs || []).map((job) => [job.id, job]));
      this._favorites = event.favorites || [];
      this._live = event.live || null;
      this._statusScreens = event.status_screens || null;
      this._screensStep = event.status_screens_step || null;
      this._renderDevice();
      this._syncAppMenuState();
      this._renderJobs();
      this._renderFavorites();
      this._renderList();
    } else if (event.type === "favorites") {
      this._favorites = event.favorites || [];
      this._renderFavorites();
      this._renderList();
    } else if (event.type === "live") {
      this._live = event.live || null;
      this._renderFavorites();
    } else if (event.type === "status_screens") {
      if (event.screens) this._statusScreens = event.screens;
      this._screensStep = event.reading ? event.step || null : null;
    } else if (event.type === "status") {
      this._status = event.status;
      this._renderDevice();
      this._syncAppMenuState();
    } else if (event.type === "job") {
      const job = event.job;
      const before = this._jobs.get(job.id);
      this._jobs.set(job.id, job);
      this._renderJobs();
      const finished = FINISHED_STATES.includes(job.state);
      const wasFinished = before && FINISHED_STATES.includes(before.state);
      if (finished && !wasFinished) this._jobFinished(job);
    } else if (event.type === "job_removed") {
      this._jobs.delete(event.job_id);
      this._renderJobs();
    } else if (event.type === "screenshot") {
      this._screenshot = event.screenshot || null;
    }
  }

  // what the Remote and Diagnostics tabs need when they open
  _managerSnapshot() {
    return {
      type: "snapshot",
      entry_id: this._entryId,
      jobs: [...this._jobs.values()],
      screenshot: this._screenshot,
      screenshot_source: this._shotSource,
      live: this._live,
      favorites: this._favorites,
      status_screens: this._statusScreens,
      status_screens_step: this._screensStep,
    };
  }

  _jobFinished(job) {
    if (job.kind === "download" && job.state === "done" && this._myDownloads.has(job.id)) {
      this._myDownloads.delete(job.id);
      this._saveDownload(job, { tapped: false });
    }
    if (job.state === "error") this._myDownloads.delete(job.id);
    if (["upload", "delete", "firmware", "screenshot"].includes(job.kind) && parentPath(job.path) === this._path) {
      this._scheduleRefresh();
    }
    if (job.kind === "delete" && job.state === "done" && (this._path === job.path || this._path.startsWith(`${job.path}/`))) {
      this._navigate(parentPath(job.path));
    }
  }

  _scheduleRefresh() {
    clearTimeout(this._refreshTimer);
    this._refreshTimer = setTimeout(() => this._loadListing(true), 300);
  }

  async _ws(type, data = {}) {
    return this._hass.callWS({ type: `${DOMAIN}/${type}`, entry_id: this._entryId, ...data });
  }

  async _loadListing(quiet = false) {
    if (!this._entryId) return;
    const token = ++this._listToken;
    const path = this._path;
    this._loading = true;
    if (!quiet) this._listingError = null;
    this._renderFiles();
    try {
      const listing = await this._ws("list", { path });
      if (token !== this._listToken) return;
      this._listing = listing;
      this._listingError = null;
      if (!this._status?.disk) this._ws("df").catch(() => {});
    } catch (err) {
      if (token !== this._listToken) return;
      if (err?.code === "rt4k_not_found" && path !== "/") {
        // the folder went away, so start again from the top of the card
        this._path = "/";
        localStorage.setItem(`${DOMAIN}.path.${this._entryId}`, "/");
        this._loading = false;
        this._renderAppBar();
        this._loadListing();
        return;
      }
      this._listing = null;
      this._listingError = err;
    } finally {
      if (token === this._listToken) {
        this._loading = false;
        this._renderFiles();
      }
    }
  }

  _navigate(path) {
    this._path = path || "/";
    localStorage.setItem(`${DOMAIN}.path.${this._entryId}`, this._path);
    this._listing = null;
    this._listingError = null;
    const scroller = this._topBar.scrollTarget;
    if (scroller && scroller !== window) scroller.scrollTop = 0;
    this._renderAppBar();
    this._renderFiles();
    this._loadListing();
  }

  _isProfileFile(entry) {
    return entry.type === "file" && entry.name.toLowerCase().endsWith(".rt4");
  }

  _isProfile(entry) {
    return (
      entry.type === "file" &&
      entry.name.toLowerCase().endsWith(".rt4") &&
      (this._path === "/profile" || this._path.startsWith("/profile/"))
    );
  }

  // ---------------------------------------------------------------- actions

  async _download(entry) {
    const path = joinPath(this._path, entry.name);
    try {
      const result = await this._ws("download", { path });
      if (result?.job_id) {
        this._myDownloads.add(result.job_id);
        const job = this._jobs.get(result.job_id);
        if (job && job.state === "done") this._jobFinished(job);
      }
    } catch (err) {
      await this._alert("Failed to download", errorText(err));
    }
  }

  async _downloadFolder() {
    if (this._path === "/") {
      const ok = await this._confirm({
        title: "Download SD card?",
        text: "Everything on the card goes into one ZIP file. Over the serial line this takes hours if the card holds firmware files. To download less, open a folder first.",
        confirmText: "Download",
      });
      if (!ok) return;
    }
    await this._download({ name: "", type: "dir" });
  }

  async _saveDownload(job, { tapped = true } = {}) {
    const name = job.filename || "download.bin";
    // The apps' web views drop a save that no tap started. A download that took
    // more than a few seconds is past the tap that asked for it, so the app
    // gets a toast with a Save button instead; its tap starts the save.
    if (!tapped && inApp() && !navigator.userActivation?.isActive) {
      this.dispatchEvent(
        new CustomEvent("hass-notification", {
          bubbles: true,
          composed: true,
          detail: {
            message: `${name} is ready`,
            action: { text: "Save", action: () => this._saveDownload(job) },
            duration: 30000,
            dismissable: true,
            // above the tab bar at the bottom of a phone screen
            bottomOffset: this._tabBar.classList.contains("bottom-bar") ? this._tabBar.offsetHeight : 0,
          },
        }),
      );
      return;
    }
    // The name also ends the address: the Home Assistant Android app names the
    // file from there when it can't read the header.
    const tail = encodeURIComponent(name.replace(/[^\p{L}\p{N} ._()-]/gu, "_"));
    const url = `/api/${DOMAIN}/download/${job.id}/${tail}?entry_id=${encodeURIComponent(this._entryId)}`;
    try {
      let href;
      let blob = null;
      try {
        const signed = await this._hass.callWS({ type: "auth/sign_path", path: url, expires: 300 });
        href = signed.path;
      } catch (_err) {
        const response = await this._hass.fetchWithAuth(url);
        if (!response.ok) throw new Error(`${response.status} ${response.statusText}`);
        blob = URL.createObjectURL(await response.blob());
        href = blob;
      }
      // As Home Assistant's own downloads do: target _blank lets the apps hand
      // the address to their download handling
      const link = el("a", { href, download: name, target: "_blank", style: "display: none" });
      document.body.append(link);
      link.dispatchEvent(new MouseEvent("click"));
      link.remove();
      if (blob) setTimeout(() => URL.revokeObjectURL(blob), 60000);
    } catch (err) {
      await this._alert("Failed to save the file", `${job.filename}: ${errorText(err)}`);
    }
  }

  async _uploadFiles(files) {
    this._fileInput.value = "";
    if (!files.length || !this._entryId) return;
    const folder = this._path;
    const existing = new Map((this._listing?.entries || []).map((entry) => [entry.name, entry]));
    const clashes = files.filter((file) => existing.has(file.name));
    const folders = clashes.filter((file) => existing.get(file.name).type === "dir");
    if (folders.length) {
      await this._alert(
        "Failed to upload",
        `There is already a folder named ${folders.map((file) => file.name).join(", ")} in ${folderLabel(folder)}.`,
      );
      return;
    }
    let overwrite = false;
    if (clashes.length) {
      const one = clashes.length === 1;
      overwrite = await this._confirm({
        title: one ? "Replace file?" : "Replace files?",
        text: one
          ? `${clashes[0].name} already exists in ${folderLabel(folder)}. Uploading replaces it.`
          : `${clashes.length} files already exist in ${folderLabel(folder)}: ${clashes.map((file) => file.name).join(", ")}. Uploading replaces them.`,
        confirmText: "Replace",
        destructive: true,
      });
      if (!overwrite) return;
    }
    const form = new FormData();
    form.append("entry_id", this._entryId);
    form.append("folder", folder);
    form.append("overwrite", overwrite ? "true" : "false");
    for (const file of files) {
      // the name field travels as plain UTF-8, whatever the browser does to file names
      form.append("name", file.name);
      form.append("file", file, file.name);
    }
    this._uploading += 1;
    this._renderFab();
    try {
      const response = await this._hass.fetchWithAuth(`/api/${DOMAIN}/upload`, { method: "POST", body: form });
      const body = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(body.message || `${response.status} ${response.statusText}`);
    } catch (err) {
      await this._alert("Failed to upload", errorText(err));
    } finally {
      this._uploading -= 1;
      this._renderFab();
    }
  }

  async _createFolder() {
    const name = await this._prompt({
      title: "Create folder",
      label: "Folder name",
      confirmText: "Create",
      validate: (value) => Boolean(value.trim()) && !value.includes("/"),
    });
    if (name === null) return;
    try {
      await this._ws("mkdir", { path: joinPath(this._path, name.trim()) });
      this._loadListing(true);
    } catch (err) {
      await this._alert("Failed to create folder", errorText(err));
    }
  }

  async _rename(entry) {
    const isDir = entry.type === "dir";
    const source = joinPath(this._path, entry.name);
    const value = await this._prompt({
      title: isDir ? "Rename folder" : "Rename file",
      text: "To move it to another folder, enter a full path that starts with /.",
      label: "Name",
      value: entry.name,
      confirmText: "Rename",
      selectStem: !isDir,
      validate: (text) => Boolean(text.trim()) && text.trim() !== entry.name,
    });
    if (value === null) return;
    const answer = value.trim();
    const target = answer.startsWith("/") ? answer : joinPath(this._path, answer);
    const failed = isDir ? "Failed to rename folder" : "Failed to rename file";
    try {
      await this._ws("move", { source, target });
    } catch (err) {
      if (err?.code !== "rt4k_exists" || isDir) {
        await this._alert(failed, errorText(err));
        return;
      }
      const replace = await this._confirm({
        title: "Replace file?",
        text: `${target} already exists. Renaming ${entry.name} replaces it.`,
        confirmText: "Replace",
        destructive: true,
      });
      if (!replace) return;
      try {
        await this._ws("move", { source, target, overwrite: true });
      } catch (err2) {
        await this._alert(failed, errorText(err2));
        return;
      }
    }
    this._loadListing(true);
  }

  async _delete(entry) {
    const path = joinPath(this._path, entry.name);
    const isDir = entry.type === "dir";
    const confirmed = await this._confirm({
      title: isDir ? "Delete folder?" : "Delete file?",
      text: isDir
        ? `${path} and everything in it will be permanently deleted from the SD card.`
        : `${path} will be permanently deleted from the SD card.`,
      confirmText: "Delete",
      destructive: true,
    });
    if (!confirmed) return;
    try {
      await this._ws("delete", { path, recursive: isDir });
    } catch (err) {
      await this._alert(isDir ? "Failed to delete folder" : "Failed to delete file", errorText(err));
    }
  }

  async _loadProfile(entry) {
    await this._loadProfilePath(joinPath(this._path, entry.name));
  }

  async _loadProfilePath(path) {
    try {
      const result = await this._ws("load_profile", { path });
      this._toast(`Loaded profile ${result?.profile || baseName(path)}`);
    } catch (err) {
      const text = err?.code === "rt4k_no_reply" ? "The RT4K did not answer. It may be in standby." : errorText(err);
      await this._alert("Failed to load profile", text);
    }
  }

  // ---------------------------------------------------------------- favorites

  _isFavorite(path) {
    const key = path.toLowerCase();
    return this._favorites.some((item) => item.toLowerCase() === key);
  }

  async _setFavorite(path, favorite, index) {
    const data = { path, favorite };
    if (index !== undefined) data.index = index;
    // where a removed favorite was, so Undo puts it back in the same place
    const at = this._favorites.findIndex((item) => item.toLowerCase() === path.toLowerCase());
    try {
      const result = await this._ws("favorite", data);
      this._favorites = result?.favorites || this._favorites;
      this._renderFavorites();
      this._renderList();
      if (index === undefined) {
        const name = profileName(path);
        if (favorite) this._toast(`Added ${name} to favorites`);
        else this._toastWith(`Removed ${name} from favorites`, { text: "Undo", action: () => this._setFavorite(path, true, at < 0 ? undefined : at) });
      }
    } catch (err) {
      await this._alert(favorite ? "Failed to add the favorite" : "Failed to remove the favorite", errorText(err));
    }
  }

  _moveFavorite(path, delta) {
    const index = this._favorites.findIndex((item) => item.toLowerCase() === path.toLowerCase());
    if (index < 0) return;
    const target = index + delta;
    if (target < 0 || target >= this._favorites.length) return;
    this._setFavorite(path, true, target);
  }

  _showInFiles(path) {
    this._selectTab("files");
    this._navigate(parentPath(path));
  }

  _renderFavorites() {
    const box = this._favoritesBox;
    if (!box || !this._entryId) {
      box?.replaceChildren();
      return;
    }
    if (this._shownTab !== "favorites") return;
    if (this._rowMenu.open && this._rowMenuContext?.kind === "favorite") this._rowMenu.open = false;
    const loaded = (this._live?.power === "on" && this._live?.profile) || null;
    if (!this._favorites.length) {
      box.replaceChildren(
        el(
          "ha-card",
          { outlined: true },
          emptyState(
            ICONS.starOutline,
            "No favorites yet",
            "Star a profile in Files to keep it here, one tap from loading. Your favorites also show up in Home Assistant as the Favorite profile dropdown.",
            [textButton("Open Files", () => this._selectTab("files"))],
          ),
        ),
      );
      return;
    }
    const rows = this._favorites.map((path, index) => {
      const isLoaded = Boolean(loaded) && loaded.toLowerCase() === path.toLowerCase();
      const folder = parentPath(path);
      const where = folder === "/profile" ? "/profile" : folder.slice("/profile/".length);
      const unstar = iconButton(ICONS.star, "Remove from favorites", () => this._setFavorite(path, false));
      unstar.classList.add("starred");
      const more = iconButton(ICONS.dotsVertical, "Overflow menu", (ev) => this._toggleFavoriteMenu(ev, path, index));
      return el(
        "ha-list-item-button",
        {
          headline: profileName(path),
          "wrap-headline": true,
          onclick: () => this._loadProfilePath(path),
        },
        graphic(ICONS.tuneVariant, isLoaded ? "loaded" : ""),
        el(
          "span",
          { slot: "supporting-text", class: "details" },
          isLoaded ? el("span", { class: "loaded-mark", text: "Loaded" }) : null,
          isLoaded ? " · " : null,
          where,
        ),
        el("div", { slot: "end", class: "row-actions", onclick: (ev) => ev.stopPropagation() }, unstar, more),
      );
    });
    box.replaceChildren(
      el(
        "ha-card",
        { outlined: true },
        el("ha-list-base", { "aria-label": "Favorite profiles" }, rows),
        el("p", { class: "favorites-hint", text: "Tap a profile to load it. Star more in Files." }),
      ),
    );
  }

  _toggleFavoriteMenu(ev, path, index) {
    ev.stopPropagation();
    const menu = this._rowMenu;
    const button = ev.currentTarget;
    if (menu.anchorElement === button) {
      menu.anchorElement = undefined;
      return;
    }
    this._rowMenuContext = { kind: "favorite", path, index };
    const items = [this._rowItems.load, this._rowItems.edit, this._rowItems.showInFiles];
    if (index > 0) items.push(this._rowItems.moveUp);
    if (index < this._favorites.length - 1) items.push(this._rowItems.moveDown);
    items.push(this._rowItems.unfavorite);
    menu.replaceChildren(...items);
    this._openingRowMenu = true;
    menu.anchorElement = button;
    menu.open = true;
  }

  async _wake(button) {
    if (button) button.loading = true;
    try {
      await this._ws("wake");
      this._loadListing();
    } catch (err) {
      await this._alert("Failed to wake the RT4K", errorText(err));
    } finally {
      if (button) button.loading = false;
    }
  }

  async _retryFullScan(button) {
    // a full search tries every HD-15 speed, for an RT4K another tool left at an unusual one
    if (button) button.loading = true;
    await this._ws("connect", { full_scan: true }).catch(() => {});
    if (button) button.loading = false;
    this._loadListing();
  }

  async _release() {
    try {
      await this._ws("release");
    } catch (err) {
      await this._alert("Failed to release the serial port", errorText(err));
    }
  }

  async _cancelJob(job) {
    try {
      await this._ws("cancel", { job_id: job.id });
    } catch (err) {
      await this._alert("Failed to cancel", errorText(err));
    }
  }

  async _clearJobs() {
    try {
      await this._ws("clear_jobs");
    } catch (err) {
      await this._alert("Failed to clear transfers", errorText(err));
    }
  }

  _toast(message) {
    // Home Assistant's notification manager shows this as a toast
    this.dispatchEvent(new CustomEvent("hass-notification", { bubbles: true, composed: true, detail: { message } }));
  }

  _toastWith(message, action) {
    const detail = action ? { message, action } : { message };
    this.dispatchEvent(new CustomEvent("hass-notification", { bubbles: true, composed: true, detail }));
  }

  // ---------------------------------------------------------------- profile editor

  async _openEditor(entry) {
    await this._openEditorPath(joinPath(this._path, entry.name));
  }

  async _openEditorPath(path) {
    try {
      if (!customElements.get("rt4k-profile-editor")) {
        // same version query as this file, so both are fetched again after an update
        await import(new URL(`./rt4k-profile-editor.js${new URL(import.meta.url).search}`, import.meta.url).href);
      }
    } catch (err) {
      await this._alert("Failed to open the profile editor", errorText(err));
      return;
    }
    if (this._rowMenu.open) this._rowMenu.open = false;
    const editor = document.createElement("rt4k-profile-editor");
    this._editor = editor;
    this._topBar.hidden = true;
    this._fab.hidden = true;
    this._renderTabs();
    this.shadowRoot.insertBefore(editor, this._rowMenu);
    editor.setup({
      hass: this._hass,
      host: this,
      entryId: this._entryId,
      path,
      narrow: this._narrow,
      onClose: () => this._closeEditor(),
    });
  }

  _closeEditor() {
    if (!this._editor) return;
    this._editor.remove();
    this._editor = null;
    this._topBar.hidden = false;
    this._renderTabs();
    this._renderFab();
    this._loadListing(true);
  }

  _goTo(path) {
    history.pushState(null, "", path);
    window.dispatchEvent(new CustomEvent("location-changed", { detail: { replace: false } }));
  }

  // ---------------------------------------------------------------- tabs

  _tabPath(tab) {
    const base = `/${this._panel?.url_path || "rt4k-files"}`;
    return tab === "files" ? base : `${base}/${tab}`;
  }

  _selectTab(tab) {
    if (tab === this._tab) return;
    this._goTo(this._tabPath(tab));
    // Home Assistant sets route again; this shows the tab at once
    this._tab = tab;
    this._renderTab();
  }

  _renderTab() {
    const shown = this._entryId ? this._tab : "files";
    const remote = shown === "remote";
    const consoleTab = shown === "console";
    const diagnostics = shown === "diagnostics";
    const switched = shown !== this._shownTab;
    this._shownTab = shown;
    this._content.hidden = shown !== "files";
    this._favoritesBox.hidden = shown !== "favorites";
    this._remoteBox.hidden = !remote;
    this._diagBox.hidden = !diagnostics;
    this._consoleBox.hidden = !consoleTab;
    if (remote) this._ensureRemote();
    if (diagnostics) this._ensureDiagnostics();
    if (consoleTab) this._ensureConsole();
    if (shown === "favorites") this._renderFavorites();
    if (this._remote) this._remote.active = remote && !this._editor;
    if (this._diag) this._diag.active = diagnostics && !this._editor;
    if (this._console) this._console.active = consoleTab && !this._editor;
    if (switched) {
      const scroller = this._topBar.scrollTarget;
      if (scroller && scroller !== window) scroller.scrollTop = 0;
    }
    this._renderAppBar();
    this._renderFab();
  }

  async _ensureRemote() {
    if (this._remote || this._remoteLoading) return;
    this._remoteLoading = true;
    this._remoteBox.replaceChildren(el("div", { class: "loading" }, el("ha-spinner")));
    try {
      if (!customElements.get("rt4k-remote-view")) {
        // same version query as this file, so both are fetched again after an update
        await import(new URL(`./rt4k-remote.js${new URL(import.meta.url).search}`, import.meta.url).href);
      }
    } catch (err) {
      this._remoteLoading = false;
      this._remoteBox.replaceChildren(
        emptyState(ICONS.alertCircleOutline, "Could not open the remote", errorText(err), [
          textButton("Try again", () => this._ensureRemote()),
        ]),
      );
      return;
    }
    const view = document.createElement("rt4k-remote-view");
    view.setup({ hass: this._hass, host: this, entryId: this._entryId, narrow: this._narrow });
    view.managerEvent(this._managerSnapshot());
    this._remote = view;
    this._remoteLoading = false;
    this._remoteBox.replaceChildren(view);
    view.active = this._tab === "remote" && Boolean(this._entryId) && !this._editor;
  }

  async _ensureDiagnostics() {
    if (this._diag || this._diagLoading) return;
    this._diagLoading = true;
    this._diagBox.replaceChildren(el("div", { class: "loading" }, el("ha-spinner")));
    try {
      if (!customElements.get("rt4k-diagnostics-view")) {
        await import(new URL(`./rt4k-diagnostics.js${new URL(import.meta.url).search}`, import.meta.url).href);
      }
    } catch (err) {
      this._diagLoading = false;
      this._diagBox.replaceChildren(
        emptyState(ICONS.alertCircleOutline, "Could not open diagnostics", errorText(err), [
          textButton("Try again", () => this._ensureDiagnostics()),
        ]),
      );
      return;
    }
    const view = document.createElement("rt4k-diagnostics-view");
    view.setup({ hass: this._hass, host: this, entryId: this._entryId, narrow: this._narrow });
    view.managerEvent(this._managerSnapshot());
    this._diag = view;
    this._diagLoading = false;
    this._diagBox.replaceChildren(view);
    view.active = this._tab === "diagnostics" && Boolean(this._entryId) && !this._editor;
  }

  async _ensureConsole() {
    if (this._console || this._consoleLoading) return;
    this._consoleLoading = true;
    this._consoleBox.replaceChildren(el("div", { class: "loading" }, el("ha-spinner")));
    try {
      if (!customElements.get("rt4k-console-view")) {
        await import(new URL(`./rt4k-console.js${new URL(import.meta.url).search}`, import.meta.url).href);
      }
    } catch (err) {
      this._consoleLoading = false;
      this._consoleBox.replaceChildren(
        emptyState(ICONS.alertCircleOutline, "Could not open the console", errorText(err), [
          textButton("Try again", () => this._ensureConsole()),
        ]),
      );
      return;
    }
    const view = document.createElement("rt4k-console-view");
    view.setup({ hass: this._hass, entryId: this._entryId, narrow: this._narrow });
    this._console = view;
    this._consoleLoading = false;
    this._consoleBox.replaceChildren(view);
    view.active = this._tab === "console" && Boolean(this._entryId) && !this._editor;
  }

  _renderTabs() {
    const show = Boolean(this._entryId) && !this._editor;
    this.toggleAttribute("show-tabs", show);
    for (const [id, link] of Object.entries(this._tabLinks)) {
      link.href = this._tabPath(id);
      if (id === this._tab) link.setAttribute("aria-current", "page");
      else link.removeAttribute("aria-current");
    }
    const inTopBar = show && !this._narrow;
    if (inTopBar) {
      // the tabs take the title's place, which stays for screen readers
      this._title.removeAttribute("slot");
      this._title.classList.add("visually-hidden");
      if (this._title.parentNode !== this._topBar) this._topBar.prepend(this._title);
      this._tabBar.slot = "title";
      this._tabBar.classList.remove("bottom-bar");
      if (this._tabBar.parentNode !== this._topBar) this._topBar.append(this._tabBar);
      this._fitTabs();
      return;
    }
    this._title.slot = "title";
    this._title.classList.remove("visually-hidden");
    this._tabBar.removeAttribute("slot");
    this._fitTabs();
    if (show) {
      this._tabBar.classList.add("bottom-bar");
      if (this._tabBar.parentNode !== this.shadowRoot) this.shadowRoot.insertBefore(this._tabBar, this._fab);
    } else {
      this._tabBar.remove();
    }
  }

  // Icons only when the names don't fit beside the top bar's buttons with some room
  // around each, as the names would otherwise run into each other
  _fitTabs() {
    const bar = this._tabBar;
    if (!bar) return;
    const top = bar.isConnected && !bar.classList.contains("bottom-bar") && bar.slot === "title";
    bar.classList.remove("compact");
    let compact = false;
    if (top && bar.clientWidth) {
      const links = Object.values(this._tabLinks);
      const needed = links.reduce((sum, link) => sum + link.querySelector(".tab-content").offsetWidth + 32, 0);
      compact = bar.clientWidth + 1 < needed;
    }
    bar.classList.toggle("compact", compact);
    for (const [id, label] of TABS) {
      const link = this._tabLinks[id];
      if (compact) link.title = label;
      else link.removeAttribute("title");
    }
  }

  // ---------------------------------------------------------------- menus

  _onAppMenuSelect(ev) {
    const value = ev.detail?.item?.value;
    if (value === "create_folder") this._createFolder();
    else if (value === "download_folder") this._downloadFolder();
    else if (value === "wake") this._wake();
    else if (value === "release") this._release();
    else if (typeof value === "string" && value.startsWith("entry:")) {
      const entryId = value.slice("entry:".length);
      if (entryId !== this._entryId) this._selectEntry(entryId);
    }
  }

  _onSortSelect(ev) {
    ev.preventDefault(); // keeps the menu open, as in Home Assistant's data tables
    const key = ev.detail?.item?.value;
    if (!(key in SORT_COLUMNS)) return;
    this._sort = { key, asc: this._sort.key === key ? !this._sort.asc : true };
    localStorage.setItem(`${DOMAIN}.sort`, JSON.stringify(this._sort));
    this._syncSortMenu();
    this._renderList();
  }

  _syncSortMenu() {
    const { key, asc } = this._sort;
    this._sortChip.label = `Sort by ${SORT_COLUMNS[key]}`;
    for (const [id, item] of Object.entries(this._sortItems)) {
      item.classList.toggle("selected", id === key);
      item.querySelector('[slot="details"]')?.remove();
      // Home Assistant's data tables put this arrow in an "end" slot that the menu item does not
      // have, so it never shows there; "details" is the item's slot for content after the label
      if (id === key) item.append(icon(asc ? ICONS.arrowUp : ICONS.arrowDown, { slot: "details" }));
    }
  }

  _toggleRowMenu(ev, entry) {
    ev.stopPropagation();
    const menu = this._rowMenu;
    const button = ev.currentTarget;
    if (menu.anchorElement === button) {
      menu.anchorElement = undefined;
      return;
    }
    this._rowMenuEntry = entry;
    this._rowMenuContext = { kind: "file", entry };
    const isDir = entry.type === "dir";
    const items = [];
    if (this._isProfile(entry)) items.push(this._rowItems.load);
    if (this._isProfileFile(entry)) items.push(this._rowItems.edit);
    if (this._isProfile(entry)) {
      const starred = this._isFavorite(joinPath(this._path, entry.name));
      this._rowItems.favorite.replaceChildren(
        icon(starred ? ICONS.star : ICONS.starOutline, { slot: "icon" }),
        starred ? "Remove from favorites" : "Add to favorites",
      );
      items.push(this._rowItems.favorite);
    }
    this._rowItems.download.replaceChildren(
      icon(isDir ? ICONS.folderDownloadOutline : ICONS.download, { slot: "icon" }),
      isDir ? "Download as ZIP" : "Download",
    );
    items.push(this._rowItems.download, this._rowItems.rename, this._rowItems.delete);
    menu.replaceChildren(...items);
    this._openingRowMenu = true;
    menu.anchorElement = button;
    menu.open = true;
  }

  _onRowMenuSelect(ev) {
    const context = this._rowMenuContext;
    const value = ev.detail?.item?.value;
    if (context?.kind === "favorite") {
      const { path } = context;
      if (value === "load") this._loadProfilePath(path);
      else if (value === "edit") this._openEditorPath(path);
      else if (value === "show_in_files") this._showInFiles(path);
      else if (value === "move_up") this._moveFavorite(path, -1);
      else if (value === "move_down") this._moveFavorite(path, 1);
      else if (value === "unfavorite") this._setFavorite(path, false);
      return;
    }
    const entry = this._rowMenuEntry;
    if (!entry) return;
    if (value === "favorite") {
      const path = joinPath(this._path, entry.name);
      this._setFavorite(path, !this._isFavorite(path));
    } else if (value === "load") this._loadProfile(entry);
    else if (value === "edit") this._openEditor(entry);
    else if (value === "download") this._download(entry);
    else if (value === "rename") this._rename(entry);
    else if (value === "delete") this._delete(entry);
  }

  // ---------------------------------------------------------------- dialogs

  _showDialog(build) {
    return new Promise((resolve) => {
      let result = null;
      const dialog = el("ha-dialog");
      const close = (value) => {
        result = value;
        dialog.open = false;
      };
      build(dialog, close);
      dialog.addEventListener("closed", (ev) => {
        if (ev.target !== dialog) return;
        dialog.remove();
        resolve(result);
      });
      dialog.open = true;
      this._dialogs.append(dialog);
    });
  }

  // Confirmation dialog, as showConfirmationDialog: no close icon, Cancel and the action
  _confirm({ title, text, confirmText, destructive = false }) {
    return this._showDialog((dialog, close) => {
      Object.assign(dialog, { type: "alert", preventScrimClose: true, accessibleLabel: title });
      dialog.append(
        el("ha-dialog-header", { slot: "header" }, el("h1", { class: "title alert", slot: "title", text: title })),
        el("div", { class: "dialog-body" }, el("p", { text })),
        el(
          "ha-dialog-footer",
          { slot: "footer" },
          textButton("Cancel", () => close(false), { slot: "secondaryAction", appearance: "plain", autofocus: destructive }),
          textButton(confirmText, () => close(true), {
            slot: "primaryAction",
            variant: destructive ? "danger" : "brand",
            autofocus: !destructive,
          }),
        ),
      );
    }).then((value) => value === true);
  }

  // Prompt dialog, as showPromptDialog
  _prompt({ title, text, label, value = "", confirmText, validate, selectStem = false }) {
    return this._showDialog((dialog, close) => {
      Object.assign(dialog, { type: "alert", accessibleLabel: title });
      const input = el("ha-input", {
        autofocus: true,
        props: { label, value, autocomplete: "off", spellcheck: false },
      });
      const submitButton = textButton(confirmText, () => submit(), { slot: "primaryAction", variant: "brand" });
      const current = () => input.value ?? "";
      const check = () => {
        const valid = validate ? validate(current()) : true;
        submitButton.disabled = !valid;
        // a changed form is not closed by a click outside, as in Home Assistant
        dialog.preventScrimClose = current() !== value;
        return valid;
      };
      const submit = () => {
        if (check()) close(current());
      };
      input.addEventListener("input", check);
      input.addEventListener("keydown", (ev) => {
        if (ev.key === "Enter" && !ev.isComposing) {
          ev.preventDefault();
          submit();
        }
      });
      if (selectStem) {
        dialog.addEventListener(
          "after-show",
          () => {
            const dot = current().lastIndexOf(".");
            if (dot > 0) input.setSelectionRange(0, dot);
          },
          { once: true },
        );
      }
      dialog.append(
        el("ha-dialog-header", { slot: "header" }, el("h1", { class: "title alert", slot: "title", text: title })),
        el("div", { class: "dialog-body" }, text ? el("p", { text }) : null, input),
        el(
          "ha-dialog-footer",
          { slot: "footer" },
          textButton("Cancel", () => close(null), { slot: "secondaryAction", appearance: "plain" }),
          submitButton,
        ),
      );
      check();
    });
  }

  // Alert dialog, as showAlertDialog: close icon and OK
  _alert(title, text) {
    return this._showDialog((dialog, close) => {
      Object.assign(dialog, { type: "standard", accessibleLabel: title });
      dialog.append(
        el(
          "ha-dialog-header",
          { slot: "header" },
          iconButton(ICONS.close, "Close", () => close(true), { slot: "navigationIcon", "data-dialog": "close" }),
          el("h1", { class: "title", slot: "title", text: title }),
        ),
        el("div", { class: "dialog-body" }, el("p", { text })),
        el(
          "ha-dialog-footer",
          { slot: "footer" },
          textButton("OK", () => close(true), { slot: "primaryAction", variant: "brand", autofocus: true }),
        ),
      );
    });
  }

  // ---------------------------------------------------------------- rendering

  _renderAll() {
    this._renderAppBar();
    this._renderPageState();
    this._renderDevice();
    this._renderFiles();
    this._renderJobs();
    this._renderTab();
  }

  _renderAppBar() {
    const has = Boolean(this._entryId);
    const files = this._tab === "files" || !has;
    const inFolder = files && has && this._path !== "/";
    if (inFolder) {
      if (this._backButton.parentNode !== this._topBar) this._topBar.prepend(this._backButton);
    } else {
      this._backButton.remove();
    }
    this._title.textContent = inFolder ? baseName(this._path) : this._panel?.title || "RetroTINK";
    this._createFolderButton.hidden = this._narrow || !files;
    this._createFolderButton.disabled = !has;
    this._refreshButton.hidden = !files;
    this._refreshButton.disabled = !has;
    this._renderTabs();
    this._syncAppMenu();
  }

  _syncAppMenu() {
    const items = [];
    const files = this._tab === "files" || !this._entryId;
    if (this._narrow && files) items.push(this._appItems.createFolder);
    this._appItems.downloadFolder.replaceChildren(
      icon(ICONS.folderDownloadOutline, { slot: "icon" }),
      this._path === "/" ? "Download SD card" : "Download folder",
    );
    if (files) items.push(this._appItems.downloadFolder, el("wa-divider"));
    items.push(this._appItems.wake, this._appItems.release);
    const loaded = this._entries.filter((entry) => entry.loaded);
    if (loaded.length > 1) {
      items.push(el("wa-divider"));
      for (const entry of loaded) {
        items.push(
          el(
            "ha-dropdown-item",
            { value: `entry:${entry.entry_id}`, class: entry.entry_id === this._entryId ? "selected" : null },
            icon(ICONS.swapHorizontal, { slot: "icon" }),
            entry.title,
          ),
        );
      }
    }
    this._appMenu.replaceChildren(this._appMenuTrigger, ...items);
    this._syncAppMenuState();
  }

  _syncAppMenuState() {
    const has = Boolean(this._entryId);
    this._appMenuTrigger.disabled = !has;
    for (const item of Object.values(this._appItems)) item.disabled = !has;
    this._appItems.release.disabled = !has || (this._status?.state || "idle") === "idle";
  }

  _renderPageState() {
    const box = this._pageState;
    if (this._entryId) {
      box.replaceChildren();
      return;
    }
    if (!this._entriesLoaded) {
      box.replaceChildren(el("div", { class: "loading" }, el("ha-spinner")));
      return;
    }
    if (this._entriesError) {
      box.replaceChildren(
        emptyState(ICONS.alertCircleOutline, "Could not reach the RetroTINK 4K integration", errorText(this._entriesError), [
          textButton("Try again", () => this._start()),
        ]),
      );
      return;
    }
    if (this._entries.length) {
      box.replaceChildren(
        emptyState(
          ICONS.videoInputHdmi,
          "RetroTINK 4K is not loaded",
          "Its integration did not start. The integration page shows why.",
          [textButton("Open integration", () => this._goTo(`/config/integrations/integration/${DOMAIN}`))],
        ),
      );
      return;
    }
    box.replaceChildren(
      emptyState(
        ICONS.videoInputHdmi,
        "No RetroTINK 4K set up",
        "Add the RetroTINK integration to browse the SD card here.",
        [textButton("Add integration", () => this._goTo(`/config/integrations/dashboard/add?domain=${DOMAIN}`))],
      ),
    );
  }

  _renderDevice() {
    const card = this._deviceCard;
    card.hidden = !this._entryId;
    if (!this._entryId) {
      card.replaceChildren();
      return;
    }
    const locale = this._hass?.locale;
    const status = this._status || {};
    const state = status.state || "idle";
    const entry = this._entries.find((item) => item.entry_id === this._entryId);
    const version = status.version;
    const working = state === "busy" || state === "connecting";
    let stateText = STATE_TEXT[state] || state;
    if (working && status.detail) stateText = status.detail;
    const facts = [];
    if (version) facts.push(`Firmware ${version.firmware}`);
    if (status.baud) facts.push(`${formatNumber(status.baud, locale)} baud`);
    const rows = [
      el(
        "ha-list-item-base",
        { "wrap-supporting-text": true },
        graphic(ICONS.videoInputHdmi),
        el("span", { slot: "headline", text: version?.name || version?.model || entry?.title || "RetroTINK 4K" }),
        el(
          "span",
          { slot: "supporting-text", class: "details", title: state === "error" || state === "no_reply" ? status.detail || "" : null },
          el("span", { class: `state-${state}`, text: stateText }),
          facts.length ? ` · ${facts.join(" · ")}` : null,
        ),
        working ? el("ha-spinner", { slot: "end", size: "small", "aria-hidden": "true" }) : null,
      ),
    ];
    if (status.disk?.total_kib) {
      const total = status.disk.total_kib * 1024;
      const used = Math.max(0, total - status.disk.free_kib * 1024);
      const percent = (used / total) * 100;
      const level = percent > 95 ? " target-critical" : percent > 85 ? " target-warning" : "";
      rows.push(
        el(
          "ha-list-item-base",
          {},
          graphic(ICONS.sd),
          el("span", { slot: "headline", text: "SD card" }),
          el(
            "span",
            { slot: "supporting-text", class: "details" },
            el(
              "span",
              { class: "usage" },
              el("span", { class: `bar${level}`, "aria-hidden": "true" }, el("span", { style: `width: ${percent.toFixed(1)}%` })),
              el("span", { text: `${bytesToString(used)} of ${bytesToString(total)} used` }),
            ),
          ),
        ),
      );
    }
    card.replaceChildren(
      ...[
        el("ha-list-base", { "aria-label": "RetroTINK 4K" }, rows),
        status.speed_note ? el("ha-alert", { "alert-type": "warning", class: "card-alert" }, status.speed_note) : null,
      ].filter(Boolean),
    );
  }

  _renderFiles() {
    const has = Boolean(this._entryId);
    this._filesCard.hidden = !has;
    if (!has) return;
    this._renderBreadcrumbs();
    const listing = this._listing;
    const incomplete = Boolean(listing) && listing.complete === false;
    this._filesAlert.hidden = !incomplete;
    this._filesAlert.replaceChildren(
      ...(incomplete
        ? [
            el(
              "ha-alert",
              { "alert-type": "warning" },
              `The RT4K reported ${listing.reported ?? "more"} entries but ${listing.entries.length} arrived. A faster speed in the integration options helps.`,
            ),
          ]
        : []),
    );
    this._renderList();
  }

  _renderBreadcrumbs() {
    const crumbs = [{ label: "SD card", path: "/" }];
    let acc = "";
    for (const part of this._path.split("/").filter(Boolean)) {
      acc += `/${part}`;
      crumbs.push({ label: part, path: acc });
    }
    const nodes = [];
    crumbs.forEach((crumb, index) => {
      if (index > 0) nodes.push(icon(ICONS.chevronRight, { "aria-hidden": "true" }));
      if (index === crumbs.length - 1) {
        nodes.push(el("span", { class: "current", "aria-current": "page", text: crumb.label }));
      } else {
        nodes.push(textButton(crumb.label, () => this._navigate(crumb.path), { appearance: "plain", size: "s" }));
      }
    });
    this._breadcrumbs.replaceChildren(...nodes);
  }

  _renderList() {
    if (!this._entryId) return;
    if (this._rowMenu.open) this._rowMenu.open = false;
    const parts = [];
    if (this._listingError) {
      parts.push(this._errorState(this._listingError));
    } else if (this._listing) {
      const entries = this._sorted(this._listing.entries);
      if (entries.length) {
        parts.push(el("ha-list-base", { "aria-label": `Files in ${this._path}` }, entries.map((entry) => this._entryRow(entry))));
      } else {
        parts.push(
          emptyState(ICONS.folderOpenOutline, "This folder is empty", "Drop files here or select Upload to add some."),
        );
      }
    } else {
      parts.push(el("div", { class: "loading" }, el("ha-spinner")));
    }
    if (this._loading && (this._listing || this._listingError)) {
      parts.push(el("div", { class: "loading-overlay" }, el("ha-spinner")));
    }
    this._listWrap.replaceChildren(...parts);
  }

  _sorted(entries) {
    const { key, asc } = this._sort;
    const dir = asc ? 1 : -1;
    return [...entries].sort((a, b) => {
      if (a.type !== b.type) return a.type === "dir" ? -1 : 1;
      let cmp = 0;
      if (key === "size") cmp = (a.size || 0) - (b.size || 0);
      else if (key === "date") cmp = (a.mtime || 0) - (b.mtime || 0);
      if (cmp === 0) cmp = a.name.localeCompare(b.name, undefined, { numeric: true, sensitivity: "base" });
      return cmp * dir;
    });
  }

  _entryDetails(entry) {
    const parts = [entry.type === "dir" ? "Folder" : bytesToString(entry.size)];
    if (entry.mtime && entry.mtime !== SERIAL_MTIME) parts.push(formatCardTime(entry.mtime, this._hass?.locale));
    return parts.join(" · ");
  }

  _entryRow(entry) {
    const isDir = entry.type === "dir";
    const actions = [];
    if (this._isProfile(entry)) {
      const path = joinPath(this._path, entry.name);
      const starred = this._isFavorite(path);
      const star = iconButton(starred ? ICONS.star : ICONS.starOutline, starred ? "Remove from favorites" : "Add to favorites", () =>
        this._setFavorite(path, !starred),
      );
      if (starred) star.classList.add("starred");
      actions.push(star);
      actions.push(iconButton(ICONS.playBoxOutline, "Load profile", () => this._loadProfile(entry)));
    }
    actions.push(iconButton(ICONS.dotsVertical, "Overflow menu", (ev) => this._toggleRowMenu(ev, entry)));
    const children = [
      graphic(isDir ? ICONS.folder : fileIcon(entry.name)),
      // a tap on a button is the button's, not the row's (which opens the folder or editor)
      el("div", { slot: "end", class: "row-actions", onclick: (ev) => ev.stopPropagation() }, actions),
    ];
    const attrs = { headline: entry.name, "supporting-text": this._entryDetails(entry), "wrap-headline": true };
    if (isDir) {
      return el("ha-list-item-button", { ...attrs, onclick: () => this._navigate(joinPath(this._path, entry.name)) }, children);
    }
    if (this._isProfileFile(entry)) {
      // a profile opens in the settings editor, as a folder opens its list
      return el("ha-list-item-button", { ...attrs, onclick: () => this._openEditor(entry) }, children);
    }
    return el("ha-list-item-base", attrs, children);
  }

  _errorState(err) {
    const code = err?.code;
    if (code === "rt4k_no_reply") {
      const wake = textButton("Wake RT4K", () => this._wake(wake));
      const retry = textButton("Try again", () => this._retryFullScan(retry), { appearance: "plain" });
      return emptyState(
        ICONS.alertCircleOutline,
        "The RT4K did not answer",
        "It may be in standby or off, or the serial wiring may be loose.",
        [wake, retry],
      );
    }
    const retry = textButton("Try again", () => this._loadListing());
    if (code === "rt4k_port_error") {
      return emptyState(
        ICONS.alertCircleOutline,
        "The serial port could not be used",
        `${errorText(err)}. Check that the ESPHome device is online.`,
        [retry],
      );
    }
    if (code === "rt4k_unsupported") {
      return emptyState(ICONS.alertCircleOutline, "This firmware has no file commands", errorText(err), [retry]);
    }
    return emptyState(ICONS.alertCircleOutline, "Could not read this folder", errorText(err), [retry]);
  }

  _renderJobs() {
    const jobs = [...this._jobs.values()].sort((a, b) => b.created - a.created);
    this._jobsCard.hidden = !this._entryId || jobs.length === 0;
    const isFinished = (job) => FINISHED_STATES.includes(job.state);
    const finished = jobs.filter(isFinished);
    // every running or waiting transfer, and the latest finished ones
    const shownFinished = new Set(finished.slice(0, 8));
    const shown = jobs.filter((job) => !isFinished(job) || shownFinished.has(job));
    const ids = new Set(shown.map((job) => job.id));
    for (const id of [...this._jobRows.keys()]) {
      if (!ids.has(id)) this._jobRows.delete(id);
    }
    const rows = shown.map((job) => {
      let row = this._jobRows.get(job.id);
      if (!row) {
        row = this._createJobRow();
        this._jobRows.set(job.id, row);
      }
      this._updateJobRow(row, job);
      return row.root;
    });
    // rows are updated in place, so a click on Cancel is not lost to a progress update
    const current = [...this._jobsList.children];
    if (current.length !== rows.length || current.some((node, index) => node !== rows[index])) {
      this._jobsList.replaceChildren(...rows);
    }
    const hidden = jobs.length - shown.length;
    this._jobsMore.hidden = hidden === 0;
    this._jobsMore.textContent = hidden ? `${plural(hidden, "older finished transfer", "older finished transfers")} not shown` : "";
    this._jobsActions.hidden = finished.length === 0;
  }

  _createJobRow() {
    const iconEl = icon(ICONS.fileOutline);
    const graphicEl = el("div", { slot: "start", class: "graphic" }, iconEl);
    const headline = el("span", { slot: "headline" });
    const detail = el("span");
    const indicator = el("span");
    const bar = el("div", { class: "progress", role: "progressbar", "aria-valuemin": "0", "aria-valuemax": "100" }, indicator);
    const supporting = el("span", { slot: "supporting-text", class: "details" }, detail, bar);
    const actions = el("div", { slot: "end", class: "row-actions" });
    const root = el("ha-list-item-base", { "wrap-supporting-text": true }, graphicEl, headline, supporting);
    return { root, iconEl, graphicEl, headline, detail, bar, indicator, actions, actionsKey: "" };
  }

  _updateJobRow(row, job) {
    const running = job.state === "running";
    const queued = job.state === "queued";
    const failed = job.state === "error";
    row.iconEl.path = failed ? ICONS.alertCircleOutline : JOB_ICONS[job.kind] || ICONS.fileOutline;
    row.graphicEl.classList.toggle("error", failed);
    row.headline.textContent = job.title;
    row.detail.textContent = this._jobDetail(job);
    row.detail.className = failed ? "error" : "";
    const active = running || queued;
    row.bar.hidden = !active;
    if (active) {
      // a firmware install reports its own percentage across download, upload and install
      const hasPercent = typeof job.percent === "number";
      const indeterminate = queued || (hasPercent ? false : !job.total);
      const percent = hasPercent ? Math.min(100, job.percent) : job.total ? Math.min(100, (job.done / job.total) * 100) : 0;
      row.bar.classList.toggle("indeterminate", indeterminate);
      row.bar.setAttribute("aria-label", job.title);
      if (indeterminate) {
        row.indicator.style.width = "";
        row.bar.removeAttribute("aria-valuenow");
      } else {
        row.indicator.style.width = `${percent}%`;
        row.bar.setAttribute("aria-valuenow", String(Math.round(percent)));
      }
    }
    const canSave = job.kind === "download" && job.state === "done" && job.has_result;
    const key = `${active && job.cancellable !== false ? "cancel" : ""}${canSave ? "save" : ""}`;
    if (key !== row.actionsKey) {
      row.actionsKey = key;
      const buttons = [];
      if (active && job.cancellable !== false) buttons.push(iconButton(ICONS.close, "Cancel", () => this._cancelJob(job)));
      if (canSave) buttons.push(iconButton(ICONS.download, "Save to this computer", () => this._saveDownload(job)));
      row.actions.replaceChildren(...buttons);
      if (buttons.length) row.root.append(row.actions);
      else row.actions.remove();
    }
  }

  _jobDetail(job) {
    if (job.state === "queued") return "Waiting for the serial port";
    if ((job.kind === "firmware" || job.kind === "screenshot") && job.state === "running" && job.detail) {
      // the step it is on; while copying, how far the copy has gotten
      if (job.total && job.done > 0 && job.done < job.total && job.detail.startsWith("Copying")) {
        return `${job.detail} · ${this._bytesDetail(job)}`;
      }
      return job.detail;
    }
    if ((job.kind === "firmware" || job.kind === "screenshot") && job.state === "done" && job.detail) return job.detail;
    if (job.state === "running") {
      if (job.unit === "items") return job.total ? `${job.done} of ${job.total} items` : "Starting";
      if (job.total === null || job.total === undefined) return "Starting";
      return this._bytesDetail(job);
    }
    if (job.state === "done") {
      if (job.kind === "download") {
        return job.has_result ? `Ready, ${bytesToString(job.done || job.total || 0)}` : "Finished, no longer held";
      }
      if (job.kind === "save") return `Saved ${plural(job.saved, "file", "files")}`;
      if (job.kind === "upload") {
        const size = bytesToString(job.total ?? job.done ?? 0);
        return job.saved > 1 ? `Uploaded ${job.saved} files, ${size}` : `Uploaded, ${size}`;
      }
      if (job.kind === "delete") return "Deleted";
      return "Finished";
    }
    if (job.state === "cancelled") return "Canceled";
    if (job.state === "error") return job.error || "Failed";
    return job.state;
  }

  _bytesDetail(job) {
    let detail = `${bytesToString(job.done)} of ${bytesToString(job.total)}`;
    const elapsed = job.started ? Date.now() / 1000 - job.started : 0;
    if (elapsed > 1 && job.done > 0) {
      const rate = job.done / elapsed;
      const left = job.total > job.done ? (job.total - job.done) / rate : 0;
      detail += ` · ${bytesToString(rate)}/s · ${left > 90 ? `${Math.round(left / 60)} min` : `${Math.round(left)} s`} left`;
    }
    return detail;
  }

  _renderFab() {
    this._fab.hidden = !this._entryId || Boolean(this._editor) || this._tab !== "files";
    this._fab.toggleAttribute("is-wide", !this._narrow);
    this._uploadButton.loading = this._uploading > 0;
  }
}

if (!customElements.get("rt4k-files-panel")) {
  customElements.define("rt4k-files-panel", Rt4kFilesPanel);
}
