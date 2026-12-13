// RetroTINK: the Remote page of the RetroTINK panel, loaded on first use.
//
// It shows the RetroTINK 4K's on-screen menu as it is now and has a remote
// control pad. It is made of Home Assistant's own elements and theme variables,
// like the rest of the panel, and each part copies the Home Assistant part that
// does the same job:
// - cards, headers and empty states: the Settings pages
// - menu rows: the Settings page's list (ha-config-navigation-list): a white
//   icon on a round badge in one of its colors, the name, and the value's
//   control at the end: ha-switch for On and Off, ha-control-number-buttons for
//   a value Left and Right step through, a plain ha-button for something to
//   start (as a script's Run), and the next arrow for a page
// - a group's name: a section header; a blank line: a divider
// - the highlighted row: the sidebar's selected item (the primary color at 12%)
// - help text and the RT4K's messages: ha-alert; the status line: ha-badge
// - the pad: the alarm panel keypad's round control buttons (ha-control-button)
// - "More buttons": ha-expansion-panel
// - Screenshot: a picture card, with the transfer list's progress bar, the data
//   tables' sort chip for what it is of, and on phones a dialog
//
// The integration reads the RT4K's screen over serial only while this page is
// open and visible (websocket rt4k_hd15/mirror) and presses buttons with
// rt4k_hd15/press. Tapping a row moves the RT4K's highlight to it; tapping the
// highlighted row presses OK. A row's own control moves the highlight there
// first, then presses Left, Right or OK, and checks the screen that comes back.
//
// Screenshots: rt4k_hd15/screenshot starts one; its progress comes as job events
// and the small copy (sharper with each pass) from /api/rt4k_hd15/screenshot,
// through the panel's own subscription (managerEvent).

const DOMAIN = "rt4k_hd15";

// Icon paths from @mdi/js 7.4.47, the version Home Assistant's frontend uses
const ICONS = {
  alertCircleOutline: "M11,15H13V17H11V15M11,7H13V13H11V7M12,2C6.47,2 2,6.5 2,12A10,10 0 0,0 12,22A10,10 0 0,0 22,12A10,10 0 0,0 12,2M12,20A8,8 0 0,1 4,12A8,8 0 0,1 12,4A8,8 0 0,1 20,12A8,8 0 0,1 12,20Z",
  arrowULeftTop: "M20 13.5C20 17.09 17.09 20 13.5 20H6V18H13.5C16 18 18 16 18 13.5S16 9 13.5 9H7.83L10.91 12.09L9.5 13.5L4 8L9.5 2.5L10.92 3.91L7.83 7H13.5C17.09 7 20 9.91 20 13.5Z",
  chevronDown: "M7.41,8.58L12,13.17L16.59,8.58L18,10L12,16L6,10L7.41,8.58Z",
  chevronLeft: "M15.41,16.58L10.83,12L15.41,7.41L14,6L8,12L14,18L15.41,16.58Z",
  chevronRight: "M8.59,16.58L13.17,12L8.59,7.41L10,6L16,12L10,18L8.59,16.58Z",
  chevronUp: "M7.41,15.41L12,10.83L16.59,15.41L18,14L12,8L6,14L7.41,15.41Z",
  dotsHorizontal: "M16,12A2,2 0 0,1 18,10A2,2 0 0,1 20,12A2,2 0 0,1 18,14A2,2 0 0,1 16,12M10,12A2,2 0 0,1 12,10A2,2 0 0,1 14,12A2,2 0 0,1 12,14A2,2 0 0,1 10,12M4,12A2,2 0 0,1 6,10A2,2 0 0,1 8,12A2,2 0 0,1 6,14A2,2 0 0,1 4,12Z",
  formatListBulleted: "M7,5H21V7H7V5M7,13V11H21V13H7M4,4.5A1.5,1.5 0 0,1 5.5,6A1.5,1.5 0 0,1 4,7.5A1.5,1.5 0 0,1 2.5,6A1.5,1.5 0 0,1 4,4.5M4,10.5A1.5,1.5 0 0,1 5.5,12A1.5,1.5 0 0,1 4,13.5A1.5,1.5 0 0,1 2.5,12A1.5,1.5 0 0,1 4,10.5M7,19V17H21V19H7M4,16.5A1.5,1.5 0 0,1 5.5,18A1.5,1.5 0 0,1 4,19.5A1.5,1.5 0 0,1 2.5,18A1.5,1.5 0 0,1 4,16.5Z",
  menu: "M3,6H21V8H3V6M3,11H21V13H3V11M3,16H21V18H3V16Z",
  monitor: "M21,16H3V4H21M21,2H3C1.89,2 1,2.89 1,4V16A2,2 0 0,0 3,18H10V20H8V22H16V20H14V18H21A2,2 0 0,0 23,16V4C23,2.89 22.1,2 21,2Z",
  power: "M16.56,5.44L15.11,6.89C16.84,7.94 18,9.83 18,12A6,6 0 0,1 12,18A6,6 0 0,1 6,12C6,9.83 7.16,7.94 8.88,6.88L7.44,5.44C5.36,6.88 4,9.28 4,12A8,8 0 0,0 12,20A8,8 0 0,0 20,12C20,9.28 18.64,6.88 16.56,5.44M13,3H11V13H13",
  powerStandby: "M13,3H11V13H13V3M17.83,5.17L16.41,6.59C18.05,7.91 19,9.9 19,12A7,7 0 0,1 12,19C8.14,19 5,15.88 5,12C5,9.91 5.95,7.91 7.58,6.58L6.17,5.17C2.38,8.39 1.92,14.07 5.14,17.86C8.36,21.64 14.04,22.1 17.83,18.88C19.85,17.17 21,14.65 21,12C21,9.37 19.84,6.87 17.83,5.17Z",
  televisionGuide: "M21,17V5H3V17H21M21,3A2,2 0 0,1 23,5V17A2,2 0 0,1 21,19H16V21H8V19H3A2,2 0 0,1 1,17V5A2,2 0 0,1 3,3H21M5,7H11V11H5V7M5,13H11V15H5V13M13,7H19V9H13V7M13,11H19V15H13V11Z",
  televisionOff: "M0.5,2.77L1.78,1.5L21,20.72L19.73,22L16.73,19H16V21H8V19H3A2,2 0 0,1 1,17V5C1,4.5 1.17,4.07 1.46,3.73L0.5,2.77M21,17V5H7.82L5.82,3H21A2,2 0 0,1 23,5V17C23,17.85 22.45,18.59 21.7,18.87L19.82,17H21M3,17H14.73L3,5.27V17Z",
  arrowLeft: "M20,11V13H8L13.5,18.5L12.08,19.92L4.16,12L12.08,4.08L13.5,5.5L8,11H20Z",
  camera: "M4,4H7L9,2H15L17,4H20A2,2 0 0,1 22,6V18A2,2 0 0,1 20,20H4A2,2 0 0,1 2,18V6A2,2 0 0,1 4,4M12,7A5,5 0 0,0 7,12A5,5 0 0,0 12,17A5,5 0 0,0 17,12A5,5 0 0,0 12,7M12,9A3,3 0 0,1 15,12A3,3 0 0,1 12,15A3,3 0 0,1 9,12A3,3 0 0,1 12,9Z",
  close: "M19,6.41L17.59,5L12,10.59L6.41,5L5,6.41L10.59,12L5,17.59L6.41,19L12,13.41L17.59,19L19,17.59L13.41,12L19,6.41Z",
  imageOutline: "M19,19H5V5H19M19,3H5A2,2 0 0,0 3,5V19A2,2 0 0,0 5,21H19A2,2 0 0,0 21,19V5A2,2 0 0,0 19,3M13.96,12.29L11.21,15.83L9.25,13.47L6.5,17H17.5L13.96,12.29Z",
  menuDown: "M7,10L12,15L17,10H7Z",
  aspectRatio: "M19,12H17V15H14V17H19V12M7,9H10V7H5V12H7V9M21,3H3A2,2 0 0,0 1,5V19A2,2 0 0,0 3,21H21A2,2 0 0,0 23,19V5A2,2 0 0,0 21,3M21,19H3V5H21V19Z",
  autoFix: "M7.5,5.6L5,7L6.4,4.5L5,2L7.5,3.4L10,2L8.6,4.5L10,7L7.5,5.6M19.5,15.4L22,14L20.6,16.5L22,19L19.5,17.6L17,19L18.4,16.5L17,14L19.5,15.4M22,2L20.6,4.5L22,7L19.5,5.6L17,7L18.4,4.5L17,2L19.5,3.4L22,2M13.34,12.78L15.78,10.34L13.66,8.22L11.22,10.66L13.34,12.78M14.37,7.29L16.71,9.63C17.1,10 17.1,10.65 16.71,11.04L5.04,22.71C4.65,23.1 4,23.1 3.63,22.71L1.29,20.37C0.9,20 0.9,19.35 1.29,18.96L12.96,7.29C13.35,6.9 14,6.9 14.37,7.29Z",
  chip: "M6,4H18V5H21V7H18V9H21V11H18V13H21V15H18V17H21V19H18V20H6V19H3V17H6V15H3V13H6V11H3V9H6V7H3V5H6V4M11,15V18H12V15H11M13,15V18H14V15H13M15,15V18H16V15H15Z",
  cog: "M12,15.5A3.5,3.5 0 0,1 8.5,12A3.5,3.5 0 0,1 12,8.5A3.5,3.5 0 0,1 15.5,12A3.5,3.5 0 0,1 12,15.5M19.43,12.97C19.47,12.65 19.5,12.33 19.5,12C19.5,11.67 19.47,11.34 19.43,11L21.54,9.37C21.73,9.22 21.78,8.95 21.66,8.73L19.66,5.27C19.54,5.05 19.27,4.96 19.05,5.05L16.56,6.05C16.04,5.66 15.5,5.32 14.87,5.07L14.5,2.42C14.46,2.18 14.25,2 14,2H10C9.75,2 9.54,2.18 9.5,2.42L9.13,5.07C8.5,5.32 7.96,5.66 7.44,6.05L4.95,5.05C4.73,4.96 4.46,5.05 4.34,5.27L2.34,8.73C2.21,8.95 2.27,9.22 2.46,9.37L4.57,11C4.53,11.34 4.5,11.67 4.5,12C4.5,12.33 4.53,12.65 4.57,12.97L2.46,14.63C2.27,14.78 2.21,15.05 2.34,15.27L4.34,18.73C4.46,18.95 4.73,19.03 4.95,18.95L7.44,17.94C7.96,18.34 8.5,18.68 9.13,18.93L9.5,21.58C9.54,21.82 9.75,22 10,22H14C14.25,22 14.46,21.82 14.5,21.58L14.87,18.93C15.5,18.67 16.04,18.34 16.56,17.94L19.05,18.95C19.27,19.03 19.54,18.95 19.66,18.73L21.66,15.27C21.78,15.05 21.73,14.78 21.54,14.63L19.43,12.97Z",
  contentSave: "M15,9H5V5H15M12,19A3,3 0 0,1 9,16A3,3 0 0,1 12,13A3,3 0 0,1 15,16A3,3 0 0,1 12,19M17,3H5C3.89,3 3,3.9 3,5V19A2,2 0 0,0 5,21H19A2,2 0 0,0 21,19V7L17,3Z",
  crop: "M7,17V1H5V5H1V7H5V17A2,2 0 0,0 7,19H17V23H19V19H23V17M17,15H19V7C19,5.89 18.1,5 17,5H9V7H17V15Z",
  fileCogOutline: "M6 2C4.89 2 4 2.9 4 4V20C4 21.11 4.89 22 6 22H12V20H6V4H13V9H18V12H20V8L14 2M18 14C17.87 14 17.76 14.09 17.74 14.21L17.55 15.53C17.25 15.66 16.96 15.82 16.7 16L15.46 15.5C15.35 15.5 15.22 15.5 15.15 15.63L14.15 17.36C14.09 17.47 14.11 17.6 14.21 17.68L15.27 18.5C15.25 18.67 15.24 18.83 15.24 19C15.24 19.17 15.25 19.33 15.27 19.5L14.21 20.32C14.12 20.4 14.09 20.53 14.15 20.64L15.15 22.37C15.21 22.5 15.34 22.5 15.46 22.5L16.7 22C16.96 22.18 17.24 22.35 17.55 22.47L17.74 23.79C17.76 23.91 17.86 24 18 24H20C20.11 24 20.22 23.91 20.24 23.79L20.43 22.47C20.73 22.34 21 22.18 21.27 22L22.5 22.5C22.63 22.5 22.76 22.5 22.83 22.37L23.83 20.64C23.89 20.53 23.86 20.4 23.77 20.32L22.7 19.5C22.72 19.33 22.74 19.17 22.74 19C22.74 18.83 22.73 18.67 22.7 18.5L23.76 17.68C23.85 17.6 23.88 17.47 23.82 17.36L22.82 15.63C22.76 15.5 22.63 15.5 22.5 15.5L21.27 16C21 15.82 20.73 15.65 20.42 15.53L20.23 14.21C20.22 14.09 20.11 14 20 14M19 17.5C19.83 17.5 20.5 18.17 20.5 19C20.5 19.83 19.83 20.5 19 20.5C18.16 20.5 17.5 19.83 17.5 19C17.5 18.17 18.17 17.5 19 17.5Z",
  folderCog: "M4 4C2.89 4 2 4.89 2 6V18C2 19.11 2.9 20 4 20H12.08A7 7 0 0 1 12 19A7 7 0 0 1 19 12A7 7 0 0 1 22 12.69V8C22 6.89 21.1 6 20 6H12L10 4H4M18 14C17.87 14 17.76 14.09 17.74 14.21L17.55 15.53C17.25 15.66 16.96 15.82 16.7 16L15.46 15.5C15.35 15.5 15.22 15.5 15.15 15.63L14.15 17.36C14.09 17.47 14.11 17.6 14.21 17.68L15.27 18.5C15.25 18.67 15.24 18.83 15.24 19C15.24 19.17 15.25 19.33 15.27 19.5L14.21 20.32C14.12 20.4 14.09 20.53 14.15 20.64L15.15 22.37C15.21 22.5 15.34 22.5 15.46 22.5L16.7 22C16.96 22.18 17.24 22.35 17.55 22.47L17.74 23.79C17.76 23.91 17.86 24 18 24H20C20.11 24 20.22 23.91 20.24 23.79L20.43 22.47C20.73 22.34 21 22.18 21.27 22L22.5 22.5C22.63 22.5 22.76 22.5 22.83 22.37L23.83 20.64C23.89 20.53 23.86 20.4 23.77 20.32L22.7 19.5C22.72 19.33 22.74 19.17 22.74 19C22.74 18.83 22.73 18.67 22.7 18.5L23.76 17.68C23.85 17.6 23.88 17.47 23.82 17.36L22.82 15.63C22.76 15.5 22.63 15.5 22.5 15.5L21.27 16C21 15.82 20.73 15.65 20.42 15.53L20.23 14.21C20.22 14.09 20.11 14 20 14H18M19 17.5C19.83 17.5 20.5 18.17 20.5 19C20.5 19.83 19.83 20.5 19 20.5C18.16 20.5 17.5 19.83 17.5 19C17.5 18.17 18.17 17.5 19 17.5Z",
  folderOpen: "M19,20H4C2.89,20 2,19.1 2,18V6C2,4.89 2.89,4 4,4H10L12,6H19A2,2 0 0,1 21,8H21L4,8V18L6.14,10H23.21L20.93,18.5C20.7,19.37 19.92,20 19,20Z",
  folderStar: "M20,6H12L10,4H4A2,2 0 0,0 2,6V18A2,2 0 0,0 4,20H20A2,2 0 0,0 22,18V8A2,2 0 0,0 20,6M17.94,17L15,15.28L12.06,17L12.84,13.67L10.25,11.43L13.66,11.14L15,8L16.34,11.14L19.75,11.43L17.16,13.67L17.94,17Z",
  hdr: "M21,11.5V10.5C21,9.7 20.3,9 19.5,9H16V15H17.5V13H18.6L19.5,15H21L20.1,12.9C20.6,12.6 21,12.1 21,11.5M19.5,11.5H17.5V10.5H19.5V11.5M6.5,11H4.5V9H3V15H4.5V12.5H6.5V15H8V9H6.5V11M13,9H9.5V15H13C13.8,15 14.5,14.3 14.5,13.5V10.5C14.5,9.7 13.8,9 13,9M13,13.5H11V10.5H13V13.5Z",
  informationOutline: "M11,9H13V7H11M12,20C7.59,20 4,16.41 4,12C4,7.59 7.59,4 12,4C16.41,4 20,7.59 20,12C20,16.41 16.41,20 12,20M12,2A10,10 0 0,0 2,12A10,10 0 0,0 12,22A10,10 0 0,0 22,12A10,10 0 0,0 12,2M11,17H13V11H11V17Z",
  minus: "M19,13H5V11H19V13Z",
  palette: "M17.5,12A1.5,1.5 0 0,1 16,10.5A1.5,1.5 0 0,1 17.5,9A1.5,1.5 0 0,1 19,10.5A1.5,1.5 0 0,1 17.5,12M14.5,8A1.5,1.5 0 0,1 13,6.5A1.5,1.5 0 0,1 14.5,5A1.5,1.5 0 0,1 16,6.5A1.5,1.5 0 0,1 14.5,8M9.5,8A1.5,1.5 0 0,1 8,6.5A1.5,1.5 0 0,1 9.5,5A1.5,1.5 0 0,1 11,6.5A1.5,1.5 0 0,1 9.5,8M6.5,12A1.5,1.5 0 0,1 5,10.5A1.5,1.5 0 0,1 6.5,9A1.5,1.5 0 0,1 8,10.5A1.5,1.5 0 0,1 6.5,12M12,3A9,9 0 0,0 3,12A9,9 0 0,0 12,21A1.5,1.5 0 0,0 13.5,19.5C13.5,19.11 13.35,18.76 13.11,18.5C12.88,18.23 12.73,17.88 12.73,17.5A1.5,1.5 0 0,1 14.23,16H16A5,5 0 0,0 21,11C21,6.58 16.97,3 12,3Z",
  panHorizontal: "M7,8L2.5,12L7,16V8M17,8V16L21.5,12L17,8M12,10A2,2 0 0,0 10,12A2,2 0 0,0 12,14A2,2 0 0,0 14,12A2,2 0 0,0 12,10Z",
  panVertical: "M12,2.5L8,7H16L12,2.5M12,10A2,2 0 0,0 10,12A2,2 0 0,0 12,14A2,2 0 0,0 14,12A2,2 0 0,0 12,10M8,17L12,21.5L16,17H8Z",
  phoneRotateLandscape: "M9,1H3A2,2 0 0,0 1,3V16A2,2 0 0,0 3,18H9A2,2 0 0,0 11,16V3A2,2 0 0,0 9,1M9,15H3V3H9V15M21,13H13V15H21V21H9V20H6V21A2,2 0 0,0 8,23H21A2,2 0 0,0 23,21V15A2,2 0 0,0 21,13M23,10L19,8L20.91,7.09C19.74,4.31 17,2.5 14,2.5V1A9,9 0 0,1 23,10Z",
  plus: "M19,13H13V19H11V13H5V11H11V5H13V11H19V13Z",
  remote: "M12,0C8.96,0 6.21,1.23 4.22,3.22L5.63,4.63C7.26,3 9.5,2 12,2C14.5,2 16.74,3 18.36,4.64L19.77,3.23C17.79,1.23 15.04,0 12,0M7.05,6.05L8.46,7.46C9.37,6.56 10.62,6 12,6C13.38,6 14.63,6.56 15.54,7.46L16.95,6.05C15.68,4.78 13.93,4 12,4C10.07,4 8.32,4.78 7.05,6.05M12,15A2,2 0 0,1 10,13A2,2 0 0,1 12,11A2,2 0 0,1 14,13A2,2 0 0,1 12,15M15,9H9A1,1 0 0,0 8,10V22A1,1 0 0,0 9,23H15A1,1 0 0,0 16,22V10A1,1 0 0,0 15,9Z",
  resize: "M10.59,12L14.59,8H11V6H18V13H16V9.41L12,13.41V16H20V4H8V12H10.59M22,2V18H12V22H2V12H6V2H22M10,14H4V20H10V14Z",
  restore: "M13,3A9,9 0 0,0 4,12H1L4.89,15.89L4.96,16.03L9,12H6A7,7 0 0,1 13,5A7,7 0 0,1 20,12A7,7 0 0,1 13,19C11.07,19 9.32,18.21 8.06,16.94L6.64,18.36C8.27,20 10.5,21 13,21A9,9 0 0,0 22,12A9,9 0 0,0 13,3Z",
  stethoscope: "M19,8C19.56,8 20,8.43 20,9A1,1 0 0,1 19,10C18.43,10 18,9.55 18,9C18,8.43 18.43,8 19,8M2,2V11C2,13.96 4.19,16.5 7.14,16.91C7.76,19.92 10.42,22 13.5,22A6.5,6.5 0 0,0 20,15.5V11.81C21.16,11.39 22,10.29 22,9A3,3 0 0,0 19,6A3,3 0 0,0 16,9C16,10.29 16.84,11.4 18,11.81V15.41C18,17.91 16,19.91 13.5,19.91C11.5,19.91 9.82,18.7 9.22,16.9C12,16.3 14,13.8 14,11V2H10V5H12V11A4,4 0 0,1 8,15A4,4 0 0,1 4,11V5H6V2H2Z",
  timerOutline: "M12,20A7,7 0 0,1 5,13A7,7 0 0,1 12,6A7,7 0 0,1 19,13A7,7 0 0,1 12,20M19.03,7.39L20.45,5.97C20,5.46 19.55,5 19.04,4.56L17.62,6C16.07,4.74 14.12,4 12,4A9,9 0 0,0 3,13A9,9 0 0,0 12,22C17,22 21,17.97 21,13C21,10.88 20.26,8.93 19.03,7.39M11,14H13V8H11M15,1H9V3H15V1Z",
  translate: "M12.87,15.07L10.33,12.56L10.36,12.53C12.1,10.59 13.34,8.36 14.07,6H17V4H10V2H8V4H1V6H12.17C11.5,7.92 10.44,9.75 9,11.35C8.07,10.32 7.3,9.19 6.69,8H4.69C5.42,9.63 6.42,11.17 7.67,12.56L2.58,17.58L4,19L9,14L12.11,17.11L12.87,15.07M18.5,10H16.5L12,22H14L15.12,19H19.87L21,22H23L18.5,10M15.88,17L17.5,12.67L19.12,17H15.88Z",
  tuneVariant: "M8 13C6.14 13 4.59 14.28 4.14 16H2V18H4.14C4.59 19.72 6.14 21 8 21S11.41 19.72 11.86 18H22V16H11.86C11.41 14.28 9.86 13 8 13M8 19C6.9 19 6 18.1 6 17C6 15.9 6.9 15 8 15S10 15.9 10 17C10 18.1 9.1 19 8 19M19.86 6C19.41 4.28 17.86 3 16 3S12.59 4.28 12.14 6H2V8H12.14C12.59 9.72 14.14 11 16 11S19.41 9.72 19.86 8H22V6H19.86M16 9C14.9 9 14 8.1 14 7C14 5.9 14.9 5 16 5S18 5.9 18 7C18 8.1 17.1 9 16 9Z",
  videoInputComponent: "M5,2A1,1 0 0,0 4,1A1,1 0 0,0 3,2V6H1V12H7V6H5V2M9,16C9,17.3 9.84,18.4 11,18.82V23H13V18.82C14.16,18.41 15,17.31 15,16V14H9V16M1,16C1,17.3 1.84,18.4 3,18.82V23H5V18.82C6.16,18.4 7,17.3 7,16V14H1V16M21,6V2A1,1 0 0,0 20,1A1,1 0 0,0 19,2V6H17V12H23V6H21M13,2A1,1 0 0,0 12,1A1,1 0 0,0 11,2V6H9V12H15V6H13V2M17,16C17,17.3 17.84,18.4 19,18.82V23H21V18.82C22.16,18.41 23,17.31 23,16V14H17V16Z",
  videoOffOutline: "M3.41,1.86L2,3.27L4.73,6H4A1,1 0 0,0 3,7V17A1,1 0 0,0 4,18H16C16.21,18 16.39,17.92 16.55,17.82L19.73,21L21.14,19.59L12.28,10.73L3.41,1.86M5,16V8H6.73L14.73,16H5M15,8V10.61L21,16.61V6.5L17,10.5V7A1,1 0 0,0 16,6H10.39L12.39,8H15Z",
  videoOutline: "M15,8V16H5V8H15M16,6H4A1,1 0 0,0 3,7V17A1,1 0 0,0 4,18H16A1,1 0 0,0 17,17V13.5L21,17.5V6.5L17,10.5V7A1,1 0 0,0 16,6Z",
  volumeHigh: "M14,3.23V5.29C16.89,6.15 19,8.83 19,12C19,15.17 16.89,17.84 14,18.7V20.77C18,19.86 21,16.28 21,12C21,7.72 18,4.14 14,3.23M16.5,12C16.5,10.23 15.5,8.71 14,7.97V16C15.5,15.29 16.5,13.76 16.5,12M3,9V15H7L12,20V4L7,9H3Z",
};

// The pad, three by three, as the RT4K's remote has them around its arrows
const PAD = [
  { key: "menu", label: "Menu", icon: "menu" },
  { key: "up", label: "Up", icon: "chevronUp", repeat: true },
  { key: "back", label: "Back", icon: "arrowULeftTop" },
  { key: "left", label: "Left", icon: "chevronLeft", repeat: true },
  { key: "ok", label: "OK", text: "OK", cls: "ok" },
  { key: "right", label: "Right", icon: "chevronRight", repeat: true },
  { key: "diag", label: "Diagnostics", text: "DIAG", cls: "small" },
  { key: "down", label: "Down", icon: "chevronDown", repeat: true },
  { key: "stat", label: "Status", text: "STAT", cls: "small" },
];

// The rest of the remote's buttons
const MORE_KEYS = [
  {
    title: "Settings",
    keys: [
      ["input", "Input"],
      ["output", "Output"],
      ["scaler", "Scaler"],
      ["sfx", "SFX"],
      ["adc", "ADC"],
      ["col", "Color"],
      ["aud", "Audio"],
      ["prof", "Profiles"],
    ],
  },
  { title: "Profiles", keys: Array.from({ length: 12 }, (_, i) => [`prof${i + 1}`, String(i + 1)]) },
  {
    title: "Output resolution",
    keys: [
      ["res4k", "4K"],
      ["res1440p", "1440p"],
      ["res1080p", "1080p"],
      ["res480p", "480p"],
      ["res1", "Res 1"],
      ["res2", "Res 2"],
      ["res3", "Res 3"],
      ["res4", "Res 4"],
    ],
  },
  {
    title: "Signal",
    keys: [
      ["gain", "Auto gain"],
      ["phase", "Auto phase"],
      ["pause", "Pause"],
      ["safe", "Safe mode"],
      ["genlock", "Genlock"],
      ["buffer", "Triple buffer"],
    ],
  },
  { title: "Aux", keys: Array.from({ length: 8 }, (_, i) => [`aux${i + 1}`, `Aux ${i + 1}`]) },
];

const KEYBOARD = {
  ArrowUp: "up",
  ArrowDown: "down",
  ArrowLeft: "left",
  ArrowRight: "right",
  Enter: "ok",
  Escape: "back",
  Backspace: "back",
};

const REPEAT_DELAY = 400; // ms before a held arrow repeats
const REPEAT_EVERY = 150;
const MAX_QUEUED = 3; // presses waiting their turn; more are dropped
const ANSWER_TIMEOUT = 4000; // ms to wait for the screen read after a press
const MAX_STEPS = 40;

// The RT4K's own colors, for the TV view: text is two bits each of red, green
// and blue; the background is none, light, green or red
const BACKGROUNDS = [null, "rgb(233,237,243)", "rgb(0,136,0)", "rgb(170,0,0)"];
const ALERT_TYPES = { green: "success", red: "error", yellow: "warning" };

// Menu rows get an icon by what their name (or their group's name) is about,
// on a badge in one of the colors of Home Assistant's Settings page
const ICON_COLOURS = {
  input: "#0D47A1",
  output: "#3263C3",
  profile: "#E48629",
  scaling: "#518C43",
  colour: "#B1345C",
  processing: "#7A5AA6",
  audio: "#24A5CB",
  timing: "#653249",
  system: "#301ABE",
  about: "#4A5963",
  other: "#616161",
};
const ROW_ICONS = [
  [/^red$/i, "palette", "var(--red-color, #f44336)"],
  [/^green$/i, "palette", "var(--green-color, #4caf50)"],
  [/^blue$/i, "palette", "var(--blue-color, #2196f3)"],
  [/\bsave\b/i, "contentSave", "profile"],
  [/starter/i, "folderStar", "profile"],
  [/manage/i, "folderCog", "profile"],
  [/profile|\bload\b|browse/i, "fileCogOutline", "profile"],
  [/crop|trim/i, "crop", "scaling"],
  [/aspect/i, "aspectRatio", "scaling"],
  [/rotat/i, "phoneRotateLandscape", "scaling"],
  [/vert\S*\s+pan|\bpan\b.*vert/i, "panVertical", "scaling"],
  [/\bpan\b/i, "panHorizontal", "scaling"],
  [/scal|factor|zoom|integer|\bfit\b|\bsize\b/i, "resize", "scaling"],
  [/audio|sound|volume|spdif|mute|sample rate/i, "volumeHigh", "audio"],
  [/colou?r|gamma|bright|contrast|satur|\bhue\b|tint|palette/i, "palette", "colour"],
  [/\bhdr\b/i, "hdr", "output"],
  [/output|resolution|hdmi|refresh|\bhz\b|\bvrr\b|\b4k\b|blank/i, "monitor", "output"],
  [/input|source|\badc\b|sampl|phase|gain|\bsync\b|scart|component|composite|s-?video/i, "videoInputComponent", "input"],
  [/scan ?line|mask|\bcrt\b|shader|bloom|blur|sharp|smooth|filter|\bsfx\b|effect|process|deinterlac|motion/i, "autoFix", "processing"],
  [/buffer|\blag\b|latency|frame|genlock|timing|clock|delay/i, "timerOutline", "timing"],
  [/\bosd\b|firmware|update|version/i, "chip", "system"],
  [/language/i, "translate", "system"],
  [/reset|default|restore/i, "restore", "system"],
  [/advanced|setting|system|option|config|setup/i, "cog", "system"],
  [/diag/i, "stethoscope", "about"],
  [/info|about|status|\bstat\b/i, "informationOutline", "about"],
  [/power|standby|sleep/i, "power", "about"],
  [/remote|button|\baux\b/i, "remote", "system"],
];
// Values shown as a switch, and values shown with minus and plus
const SWITCH_VALUES = { on: true, off: false, enabled: true, disabled: false, yes: true, no: false };
const NUMBER = /^[+-]?\d+(?:\.\d+)?\s*(?:%|ms|px|x|db|hz|khz|mhz)?$/i;

const CSS = `
:host {
  display: block;
  container-type: inline-size;
}
:host([narrow]) {
  height: 100%;
}
[hidden] {
  display: none !important;
}

/* Two columns on wide screens; on phones the menu fills the space above the pad */
.layout {
  box-sizing: border-box;
  display: grid;
  grid-template-columns: minmax(0, 1fr) 328px;
  gap: var(--ha-space-4);
  align-items: start;
  max-width: 1080px;
  margin: 0 auto;
  padding: var(--ha-space-7) var(--ha-content-gutter, var(--ha-space-4)) var(--ha-space-8);
}
@container (max-width: 760px) {
  .layout {
    grid-template-columns: minmax(0, 1fr);
    max-width: var(--ha-content-width-narrow, 800px);
  }
}
:host([narrow]) .layout {
  display: flex;
  flex-direction: column;
  align-items: stretch;
  height: 100%;
  gap: var(--ha-space-2);
  padding: var(--ha-space-2) var(--ha-space-2) var(--ha-space-2);
}
ha-card {
  display: flex;
  flex-direction: column;
  min-width: 0;
}
/* The side column: the remote, and the screenshot below it */
.side {
  position: sticky;
  top: var(--ha-space-4);
  display: flex;
  flex-direction: column;
  gap: var(--ha-space-4);
  min-width: 0;
}
:host([narrow]) .side {
  display: contents;
}
:host([narrow]) .shot-card {
  display: none;
}
:host([narrow]) .pad-card {
  flex: none;
}
:host([narrow]) .screen-card {
  flex: 1 1 0;
  min-height: 200px;
}
:host([narrow]) .screen-body {
  flex: 1 1 auto;
  min-height: 0;
  overflow: auto;
}

/* Card headers, as ha-card's own, with room for a button */
.card-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--ha-space-2);
  min-height: 56px;
  padding: var(--ha-space-1) var(--ha-space-1) 0 var(--ha-space-4);
}
.card-title {
  flex: 1 1 auto;
  margin: 0;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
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
.card-header.has-back {
  padding-inline-start: var(--ha-space-1);
}
.card-header .back {
  flex: none;
}
/* Screenshot: the picture as on a picture card, its progress as the transfer list's */
.shot-content {
  display: flex;
  flex-direction: column;
  gap: var(--ha-space-3);
  padding: 0 var(--ha-space-4) var(--ha-space-4);
}
.dialog-body .shot-content {
  padding: 0;
}
.frame {
  position: relative;
  overflow: hidden;
  aspect-ratio: 16 / 9;
  border-radius: var(--ha-border-radius-md, 8px);
  background-color: var(--secondary-background-color);
}
.frame img {
  display: block;
  width: 100%;
  height: 100%;
  object-fit: contain;
}
.frame .placeholder {
  position: absolute;
  inset: 0;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: var(--ha-space-2);
  padding: var(--ha-space-4);
  color: var(--secondary-text-color);
  font-size: var(--ha-font-size-s);
  text-align: center;
}
.frame .placeholder ha-svg-icon {
  --mdc-icon-size: 40px;
  color: var(--disabled-text-color);
}
.shot-progress {
  display: flex;
  flex-direction: column;
  gap: var(--ha-space-1);
}
.shot-progress .line {
  display: flex;
  align-items: center;
  gap: var(--ha-space-2);
  min-height: 40px;
}
.shot-progress .detail {
  flex: 1 1 auto;
  min-width: 0;
  color: var(--secondary-text-color);
  font-size: var(--ha-font-size-s);
  line-height: var(--ha-line-height-normal);
}
.progress {
  position: relative;
  display: flex;
  overflow: hidden;
  height: 4px;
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
.shot-meta {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: var(--ha-space-2) var(--ha-space-3);
}
.shot-meta ha-dropdown ha-assist-chip {
  --ha-assist-chip-trailing-space: 8px;
}
ha-dropdown-item.selected {
  border: 1px solid var(--primary-color);
  font-weight: var(--ha-font-weight-medium);
  color: var(--primary-color);
  background-color: var(--ha-color-fill-primary-quiet-resting);
}
.shot-caption {
  flex: 1 1 160px;
  min-width: 0;
  color: var(--secondary-text-color);
  font-size: var(--ha-font-size-s);
  line-height: var(--ha-line-height-normal);
}
.shot-caption .where {
  overflow-wrap: anywhere;
}
.dialog-title {
  font-weight: inherit;
  font-size: inherit;
  margin: inherit;
}
.alerts:not(:empty) {
  display: flex;
  flex-direction: column;
  gap: var(--ha-space-2);
  padding: 0 var(--ha-space-4) var(--ha-space-2);
}
.screen-card.stale .screen-body {
  opacity: 0.6;
}

/* The menu as a Settings list (ha-config-navigation-list): a white icon on a
   round badge, the name, and the value's control at the end. The highlighted
   row looks like the sidebar's selected item. */
.menu-list {
  padding: 0 0 var(--ha-space-2);
}
.row {
  position: relative;
  display: flex;
  align-items: center;
  gap: var(--ha-space-4);
  box-sizing: border-box;
  min-height: 56px;
  margin: 0 var(--ha-space-2);
  padding: var(--ha-space-2);
  border-radius: var(--ha-border-radius-lg);
  color: var(--primary-text-color);
  font-size: var(--ha-font-size-m);
  line-height: var(--ha-line-height-normal);
  cursor: pointer;
  -webkit-tap-highlight-color: transparent;
  outline: none;
  --ha-ripple-color: var(--primary-text-color);
  transition: background-color 150ms ease-out;
}
.row.selected {
  background-color: rgba(var(--rgb-primary-color), 0.12);
  --ha-ripple-color: var(--primary-color);
}
.row.selected .headline {
  color: var(--primary-color);
}
.row-icon {
  flex: none;
  display: block;
  width: 24px;
  height: 24px;
  padding: var(--ha-space-2);
  border-radius: var(--ha-border-radius-circle, 50%);
  color: #fff;
}
.row.disabled .headline {
  color: var(--disabled-text-color);
}
.row.disabled .row-icon {
  background-color: var(--disabled-color) !important;
}
.content {
  flex: 1 1 auto;
  min-width: 0;
}
.headline {
  display: block;
  overflow-wrap: anywhere;
}
.end {
  position: relative;
  flex: 0 1 auto;
  display: flex;
  align-items: center;
  justify-content: flex-end;
  min-width: 0;
  max-width: 60%;
}
.value-text {
  color: var(--secondary-text-color);
  text-align: end;
  overflow-wrap: anywhere;
}
.next {
  flex: none;
  color: var(--secondary-text-color);
}
.row.heading {
  min-height: 40px;
  margin-top: var(--ha-space-2);
  padding-block: var(--ha-space-1);
}
.row.heading .headline {
  color: var(--secondary-text-color);
  font-size: var(--ha-font-size-s);
  font-weight: var(--ha-font-weight-medium);
}
.row.heading.selected .headline {
  color: var(--primary-color);
}
.divider {
  height: 1px;
  margin: var(--ha-space-2) 0;
  background-color: var(--divider-color);
}
.gap {
  height: var(--ha-space-2);
}

/* On and Off, as ha-switch */
.switch {
  position: relative;
  flex: none;
  display: flex;
  align-items: center;
  justify-content: center;
  box-sizing: border-box;
  width: 48px;
  height: 24px;
  margin: 0 var(--ha-space-1);
  padding: 0;
  border: 1px solid var(--ha-color-border-neutral-normal, var(--secondary-text-color));
  border-radius: 24px;
  background-color: var(--ha-color-fill-disabled-quiet-resting, transparent);
  direction: ltr;
  cursor: pointer;
  outline: none;
  -webkit-tap-highlight-color: transparent;
  transition: background-color 150ms ease-out, border-color 150ms ease-out;
}
.switch::before {
  content: "";
  position: absolute;
  top: 50%;
  left: 50%;
  width: 100%;
  height: 100%;
  min-width: 40px;
  min-height: 40px;
  transform: translate(-50%, -50%);
}
.switch .thumb {
  width: 18px;
  height: 18px;
  border-radius: 50%;
  background-color: var(--ha-color-on-neutral-normal, var(--secondary-text-color));
  box-shadow: var(--ha-box-shadow-s, none);
  translate: -12px;
  transition: translate 150ms ease-out, background-color 150ms ease-out;
}
.switch[aria-checked="true"] {
  border-color: var(--ha-color-border-primary-loud, var(--primary-color));
  background-color: var(--ha-color-fill-primary-normal-resting, var(--primary-color));
}
.switch[aria-checked="true"] .thumb {
  background-color: var(--ha-color-on-primary-normal, #fff);
  translate: 12px;
}
.switch:focus-visible {
  outline: 2px solid var(--ha-color-focus, var(--primary-color));
  outline-offset: 2px;
}

/* A value Left and Right step through, as ha-control-number-buttons */
.stepper {
  position: relative;
  flex: 0 1 auto;
  display: flex;
  align-items: stretch;
  min-width: 128px;
  min-height: 36px;
  border-radius: var(--ha-border-radius-md);
  color: var(--primary-text-color);
  font-weight: var(--ha-font-weight-medium);
  overflow: hidden;
  --mdc-icon-size: 16px;
}
.stepper::before {
  content: "";
  position: absolute;
  inset: 0;
  background-color: var(--disabled-color);
  opacity: 0.2;
  pointer-events: none;
}
.row.selected .stepper::before {
  background-color: var(--primary-color);
}
.step {
  position: relative;
  flex: none;
  display: flex;
  align-items: center;
  justify-content: center;
  width: 35px;
  margin: 0;
  padding: 0;
  border: none;
  border-radius: inherit;
  background: none;
  color: inherit;
  cursor: pointer;
  outline: none;
  -webkit-tap-highlight-color: transparent;
  --ha-ripple-color: var(--secondary-text-color);
}
.step:focus-visible {
  box-shadow: inset 0 0 0 2px var(--secondary-text-color);
}
.step-value {
  position: relative;
  flex: 1 1 auto;
  align-self: center;
  min-width: 0;
  padding: var(--ha-space-1) 0;
  text-align: center;
  line-height: var(--ha-line-height-condensed);
  overflow-wrap: anywhere;
}

/* Text, help and dialogs */
.text {
  margin: var(--ha-space-2) var(--ha-space-4);
}
.text.title {
  font-weight: var(--ha-font-weight-medium);
}
.menu-hint {
  display: block;
  margin: 0 var(--ha-space-4) var(--ha-space-4);
}
.menu-hint p {
  margin: 0;
}
.menu-hint p + p {
  margin-top: var(--ha-space-1);
}
.rich .tone-white,
.rich .tone-black {
  color: inherit;
}
.rich .tone-cyan,
.rich .tone-blue {
  color: var(--primary-color);
  font-weight: var(--ha-font-weight-medium);
}
.rich .tone-red {
  color: var(--error-color);
}
.rich .tone-green {
  color: var(--success-color);
}
.rich .tone-grey {
  color: var(--disabled-text-color);
}
.rich .tone-yellow {
  color: var(--warning-color);
}
.rich .tone-magenta {
  color: var(--accent-color);
}
.dialog-buttons {
  display: flex;
  flex-wrap: wrap;
  justify-content: flex-end;
  gap: var(--ha-space-2);
  padding: var(--ha-space-2) var(--ha-space-4);
}
.glyph {
  display: inline-block;
  width: 0.5em;
  height: 1em;
  vertical-align: -0.12em;
  background-color: currentColor;
  -webkit-mask: var(--glyph) center / 100% 100% no-repeat;
  mask: var(--glyph) center / 100% 100% no-repeat;
}

/* The RT4K's status line, as ha-badge */
.badges {
  display: flex;
  flex-wrap: wrap;
  gap: var(--ha-space-2);
  padding: var(--ha-space-3) var(--ha-space-4) var(--ha-space-4);
  border-top: 1px solid var(--divider-color);
}
:host([narrow]) .badges {
  padding: var(--ha-space-2) var(--ha-space-3);
}
.badge {
  display: flex;
  align-items: center;
  gap: var(--ha-space-2);
  box-sizing: border-box;
  height: 36px;
  min-width: 36px;
  max-width: 100%;
  padding: 0 12px;
  border: var(--ha-card-border-width, 1px) solid var(--ha-card-border-color, var(--divider-color));
  border-radius: 18px;
  background: var(--ha-card-background, var(--card-background-color));
  --badge-color: var(--secondary-text-color);
}
.badge ha-svg-icon {
  flex: none;
  --mdc-icon-size: 18px;
  margin-inline: -4px 0;
  color: var(--badge-color);
}
.badge-info {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  min-width: 0;
  overflow: hidden;
}
.badge-label {
  color: var(--secondary-text-color);
  font-size: var(--ha-font-size-xs);
  font-weight: var(--ha-font-weight-medium);
  letter-spacing: 0.1px;
  line-height: 10px;
}
.badge-content {
  max-width: 100%;
  overflow: hidden;
  color: var(--primary-text-color);
  font-size: var(--ha-font-size-s);
  font-weight: var(--ha-font-weight-medium);
  letter-spacing: 0.1px;
  line-height: var(--ha-line-height-condensed);
  text-overflow: ellipsis;
  white-space: nowrap;
}

/* The TV view: the RT4K's own pixels on black, the card's full width, as
   artwork on a media card. Each RT4K pixel is a whole number of screen pixels. */
.tv {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: var(--ha-space-3);
  min-height: 100%;
  box-sizing: border-box;
  margin-top: var(--ha-space-2);
  padding: var(--ha-space-4) 0;
  border-radius: 0 0 var(--ha-card-border-radius, var(--ha-border-radius-lg))
    var(--ha-card-border-radius, var(--ha-border-radius-lg));
  background-color: #000;
}
.tv-message {
  align-self: flex-end;
}
.tv canvas {
  display: block;
  max-width: 100%;
  height: auto;
}

/* Same look as Home Assistant's ha-empty-state */
.empty-state {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: var(--ha-space-4);
  box-sizing: border-box;
  max-width: 500px;
  margin: auto;
  padding: var(--ha-space-8) var(--ha-space-4);
  text-align: center;
}
.empty-state > ha-svg-icon {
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
.loading {
  display: flex;
  justify-content: center;
  margin: auto;
  padding: var(--ha-space-8);
}

/* The pad: ha-control-button, round as on the alarm panel keypad. On phones the
   card has no header: power and More buttons sit beside the pad */
.pad-row {
  display: flex;
  align-items: flex-start;
  justify-content: center;
  gap: var(--ha-space-3);
}
.pad-side {
  display: none;
}
:host([narrow]) .pad-card .card-header,
:host([narrow]) .pad-card .hint,
:host([narrow]) .more-toggle {
  display: none;
}
:host([narrow]) .pad-side {
  display: flex;
  flex-direction: column;
  padding-top: var(--ha-space-3);
}
.pad-side .control {
  width: 40px;
  height: 40px;
  --mdc-icon-size: 20px;
}
.pad-side .control.on {
  color: var(--primary-color);
}
.pad-side .control[aria-expanded="true"] {
  --control-button-background-color: var(--primary-color);
  color: var(--primary-color);
}
.pad {
  display: grid;
  grid-template-columns: repeat(3, 56px);
  grid-auto-rows: 56px;
  gap: var(--ha-space-4);
  justify-content: center;
  direction: ltr;
  padding: var(--ha-space-2) var(--ha-space-4) var(--ha-space-4);
}
:host([narrow]) .pad {
  gap: var(--ha-space-3) var(--ha-space-4);
  padding: var(--ha-space-3) 0;
}
.control {
  position: relative;
  display: flex;
  align-items: center;
  justify-content: center;
  box-sizing: border-box;
  width: 100%;
  height: 100%;
  margin: 0;
  padding: 8px;
  overflow: hidden;
  border: none;
  outline: none;
  border-radius: var(--ha-border-radius-4xl);
  background: none;
  color: var(--primary-text-color);
  font-family: var(--ha-font-family-body);
  font-size: var(--ha-font-size-xl);
  font-weight: var(--ha-font-weight-medium);
  line-height: 1;
  cursor: pointer;
  -webkit-tap-highlight-color: transparent;
  touch-action: manipulation;
  user-select: none;
  -webkit-user-select: none;
  --mdc-icon-size: 24px;
  --ha-ripple-color: var(--secondary-text-color);
  transition: box-shadow 180ms ease-in-out;
}
.control::before {
  content: "";
  position: absolute;
  inset: 0;
  background-color: var(--control-button-background-color, var(--disabled-color));
  opacity: var(--control-button-background-opacity, 0.2);
  pointer-events: none;
  transition: opacity 180ms ease-in-out;
}
.control:focus-visible {
  box-shadow: 0 0 0 2px var(--secondary-text-color);
}
.control.held::before {
  opacity: 0.4;
}
.control:disabled {
  cursor: not-allowed;
  color: var(--disabled-text-color);
}
.control > * {
  pointer-events: none;
}
.control.ok {
  --control-button-background-color: var(--primary-color);
  color: var(--primary-color);
}
.control.ok:disabled {
  --control-button-background-color: var(--disabled-color);
  color: var(--disabled-text-color);
}
.control.small {
  font-size: var(--ha-font-size-s);
  letter-spacing: 0.04em;
}
.hint {
  margin: 0 var(--ha-space-4) var(--ha-space-4);
  color: var(--secondary-text-color);
  font-size: var(--ha-font-size-s);
  text-align: center;
}
.hint.coarse {
  display: none;
}
@media (pointer: coarse) {
  .hint.fine {
    display: none;
  }
  .hint.coarse {
    display: block;
  }
}
.power.on {
  color: var(--primary-color);
}

/* More buttons, as ha-expansion-panel */
.more-toggle {
  position: relative;
  display: flex;
  align-items: center;
  justify-content: space-between;
  width: 100%;
  min-height: 48px;
  margin: 0;
  padding: 0 var(--ha-space-4);
  border: none;
  border-top: 1px solid var(--divider-color);
  background: none;
  color: var(--primary-text-color);
  font-family: inherit;
  font-size: var(--ha-font-size-m);
  font-weight: var(--ha-font-weight-medium);
  text-align: start;
  cursor: pointer;
  outline: none;
  -webkit-tap-highlight-color: transparent;
}
.more-toggle:focus-visible {
  background-color: rgba(var(--rgb-primary-text-color), 0.06);
}
.more-toggle ha-svg-icon {
  color: var(--secondary-text-color);
  transition: transform 150ms cubic-bezier(0.4, 0, 0.2, 1);
}
.more-toggle[aria-expanded="true"] ha-svg-icon {
  transform: rotate(180deg);
}
.more {
  padding: 0 var(--ha-space-4) var(--ha-space-4);
}
:host([narrow]) .more {
  max-height: 35vh;
  overflow: auto;
  border-top: 1px solid var(--divider-color);
}
.group-title {
  margin: var(--ha-space-3) 0 var(--ha-space-2);
  color: var(--secondary-text-color);
  font-size: var(--ha-font-size-s);
  font-weight: var(--ha-font-weight-medium);
}
.keys {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(64px, 1fr));
  gap: var(--ha-space-2);
}
.keys .control {
  height: 40px;
  padding: 0 var(--ha-space-1);
  border-radius: var(--ha-border-radius-md);
  font-size: var(--ha-font-size-s);
  line-height: var(--ha-line-height-condensed);
}
@media (prefers-reduced-motion: reduce) {
  .control,
  .control::before,
  .more-toggle ha-svg-icon {
    transition: none;
  }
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

function textButton(label, onclick, options = {}) {
  const { appearance, variant, iconPath } = options;
  return el("ha-button", { appearance, variant, onclick }, iconPath ? icon(iconPath, { slot: "start" }) : null, label);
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

function errorText(err) {
  if (!err) return "Unknown error";
  if (typeof err === "string") return err;
  return err.message || err.code || JSON.stringify(err);
}

function decodeBase64(text) {
  const binary = atob(text || "");
  const out = new Uint8Array(binary.length);
  for (let i = 0; i < binary.length; i += 1) out[i] = binary.charCodeAt(i);
  return out;
}

// A character of the RT4K's own arrives as U+E000 plus its code
function glyphCode(char) {
  const point = char.codePointAt(0);
  return point >= 0xe000 && point <= 0xe0ff ? point - 0xe000 : null;
}

// Text without the RT4K's own characters, for titles and labels read aloud
function plain(text) {
  let out = "";
  for (const char of text || "") {
    const code = glyphCode(char);
    if (code === null) out += char;
    else if (code >= 0xa0) out += String.fromCharCode(code);
  }
  return out;
}

function colourOf(colour) {
  const r = ((colour >> 4) & 3) * 85;
  const g = ((colour >> 2) & 3) * 85;
  const b = (colour & 3) * 85;
  return [r, g, b];
}

// The icon and badge color for a menu row
function rowIcon(label, section) {
  for (const text of [plain(label), plain(section)]) {
    if (!text) continue;
    for (const [pattern, name, colour] of ROW_ICONS) {
      if (pattern.test(text)) return { path: ICONS[name], colour: ICON_COLOURS[colour] || colour };
    }
  }
  return { path: ICONS.tuneVariant, colour: ICON_COLOURS.other };
}

function rowSpans(row) {
  return row.spans?.length ? row.spans : [{ text: row.label, tone: "white" }];
}

// The status line's parts: "v1.99.28, Mode: No Signal" is two
function footerParts(line) {
  return plain(line)
    .split(/,\s+(?=[^,:]{1,24}:\s)/)
    .map((part) => part.trim())
    .filter(Boolean);
}

// ------------------------------------------------------------------ the page

class Rt4kRemoteView extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._hass = null;
    this._host = null;
    this._narrow = false;
    this._entryId = null;
    this._active = false;
    this._built = false;
    this._unsub = null;
    this._subToken = 0;
    this._subscribedTo = null;
    this._screen = null;
    this._error = null;
    this._font = null;
    this._glyphUrls = new Map();
    this._atlases = new Map();
    this._view = localStorage.getItem(`${DOMAIN}.remote.view`) === "tv" ? "tv" : "list";
    this._moreOpen = localStorage.getItem(`${DOMAIN}.remote.more`) === "open";
    this._pending = 0;
    this._queue = Promise.resolve();
    this._answerWaiters = [];
    this._moveToken = 0;
    this._lastSelected = null;
    this._lastToast = 0;
    this._onKeyDown = (ev) => this._keyDown(ev);
    this._onVisibility = () => this._syncSubscription();
    // screenshots: the last one (or the one being read), the latest screenshot job,
    // and what the next one is of (this browser's choice, else the integration's)
    this._shot = null;
    this._shotJob = null;
    this._shotDefault = "output";
    const source = localStorage.getItem(`${DOMAIN}.shot.source`);
    this._shotSource = source === "input" || source === "output" ? source : null;
    this._shotStarting = false;
    this._shotStartError = null;
    this._shotUrlFor = null;
    this._shotDialog = null;
    this._shotDialogTake = null;
  }

  // host: the RetroTINK panel, for its toasts
  setup({ hass, host, entryId, narrow }) {
    this._host = host;
    this.narrow = narrow;
    this._hass = hass;
    this.entryId = entryId;
  }

  set hass(hass) {
    this._hass = hass;
    this._syncSubscription();
  }

  get hass() {
    return this._hass;
  }

  set narrow(value) {
    this._narrow = Boolean(value);
    this.toggleAttribute("narrow", this._narrow);
    // the screenshot dialog is for phones; wider, the card shows it
    if (!this._narrow && this._shotDialog) this._shotDialog.open = false;
    this._renderShot();
  }

  set entryId(entryId) {
    if (entryId === this._entryId) return;
    this._entryId = entryId || null;
    this._screen = null;
    this._error = null;
    this._font = null;
    this._glyphUrls.clear();
    this._atlases.clear();
    this._shot = null;
    this._shotJob = null;
    this._shotStartError = null;
    this._shotUrlFor = null;
    this._stop();
    this._render();
    this._syncSubscription();
  }

  // The panel's events about this RT4K: its snapshot, jobs and screenshots
  managerEvent(event) {
    if (!event || (event.entry_id && this._entryId && event.entry_id !== this._entryId)) return;
    if (event.type === "snapshot") {
      this._shot = event.screenshot || null;
      this._shotDefault = event.screenshot_source === "input" ? "input" : "output";
      const jobs = (event.jobs || []).filter((job) => job.kind === "screenshot");
      this._shotJob = jobs.sort((a, b) => b.created - a.created)[0] || null;
    } else if (event.type === "job" && event.job?.kind === "screenshot") {
      const job = event.job;
      if (!this._shotJob || job.id === this._shotJob.id || job.created >= this._shotJob.created) {
        this._shotJob = job;
      }
    } else if (event.type === "job_removed" && event.job_id === this._shotJob?.id) {
      this._shotJob = null;
    } else if (event.type === "screenshot") {
      this._shot = event.screenshot || null;
    } else {
      return;
    }
    this._renderShot();
  }

  // shown: the Remote tab is open
  set active(value) {
    this._active = Boolean(value);
    if (!this._active) this._moveToken += 1;
    this._syncSubscription();
  }

  connectedCallback() {
    if (!this._built) this._build();
    window.addEventListener("keydown", this._onKeyDown);
    document.addEventListener("visibilitychange", this._onVisibility);
    this._render();
    this._syncSubscription();
  }

  disconnectedCallback() {
    window.removeEventListener("keydown", this._onKeyDown);
    this._answerWaiters.splice(0).forEach((waiter) => waiter.resolve(false));
    document.removeEventListener("visibilitychange", this._onVisibility);
    this._stop();
  }

  // ---------------------------------------------------------------- structure

  _build() {
    this._built = true;
    this._title = el("h2", { class: "card-title" });
    this._backButton = el("ha-icon-button", {
      class: "back",
      props: { path: ICONS.arrowLeft, label: "Back" },
      onclick: () => this._userPress("back"),
    });
    this._viewButton = el("ha-icon-button", { class: "view", onclick: () => this._toggleView() });
    // on phones the screenshot has no card of its own: this opens it in a dialog
    this._shotButton = el("ha-icon-button", {
      class: "shot",
      props: { path: ICONS.camera, label: "Take screenshot" },
      onclick: () => this._takeScreenshot(),
    });
    this._header = el(
      "div",
      { class: "card-header" },
      this._backButton,
      this._title,
      this._shotButton,
      this._viewButton,
    );
    this._alerts = el("div", { class: "alerts" });
    this._body = el("div", { class: "screen-body" });
    this._footer = el("div", { class: "badges", role: "list", "aria-label": "Status" });
    this._screenCard = el(
      "ha-card",
      { outlined: true, class: "screen-card" },
      this._header,
      this._alerts,
      this._body,
      this._footer,
    );

    this._powerButton = el("ha-icon-button", {
      class: "power",
      props: { path: ICONS.power, label: "Turn on" },
      onclick: () => this._togglePower(),
    });
    this._padButtons = PAD.map((spec) => this._control(spec));
    this._sidePower = el(
      "button",
      { class: "control", type: "button", title: "Turn on", "aria-label": "Turn on", onclick: () => this._togglePower() },
      icon(ICONS.power),
      el("ha-ripple"),
    );
    this._sideMore = el(
      "button",
      {
        class: "control",
        type: "button",
        title: "More buttons",
        "aria-label": "More buttons",
        "aria-expanded": String(this._moreOpen),
        onclick: () => this._toggleMore(),
      },
      icon(ICONS.dotsHorizontal),
      el("ha-ripple"),
    );
    this._moreButtons = [];
    const groups = MORE_KEYS.map((group) =>
      el(
        "section",
        { class: "group" },
        el("h3", { class: "group-title", text: group.title }),
        el(
          "div",
          { class: "keys" },
          group.keys.map(([key, label]) => {
            const button = this._control({ key, label, text: label });
            this._moreButtons.push(button);
            return button;
          }),
        ),
      ),
    );
    this._moreToggle = el(
      "button",
      {
        class: "more-toggle",
        type: "button",
        "aria-expanded": String(this._moreOpen),
        onclick: () => this._toggleMore(),
      },
      el("span", { text: "More buttons" }),
      icon(ICONS.chevronDown),
      el("ha-ripple"),
    );
    this._more = el("div", { class: "more", hidden: !this._moreOpen }, groups);
    this._padCard = el(
      "ha-card",
      { outlined: true, class: "pad-card" },
      el("div", { class: "card-header" }, el("h2", { class: "card-title", text: "Remote" }), this._powerButton),
      el(
        "div",
        { class: "pad-row" },
        el("div", { class: "pad-side" }, this._sidePower),
        el("div", { class: "pad", role: "group", "aria-label": "Remote control" }, this._padButtons),
        el("div", { class: "pad-side" }, this._sideMore),
      ),
      el("p", { class: "hint fine", text: "Click a menu row to move there, and again for OK. Arrow keys, Enter and Esc work too." }),
      el("p", { class: "hint coarse", text: "Tap a menu row to move there, and again for OK." }),
      this._moreToggle,
      this._more,
    );
    this._buildShot();
    this.shadowRoot.replaceChildren(
      el("style", { text: CSS }),
      el("div", { class: "layout" }, this._screenCard, el("div", { class: "side" }, this._padCard, this._shotCard)),
    );
    // the TV view's size follows the card's width
    this._bodyWidth = 0;
    this._resize = new ResizeObserver(() => {
      const width = this._body.clientWidth;
      if (width === this._bodyWidth) return;
      this._bodyWidth = width;
      if (this._view === "tv" && this._screen?.menu) this._renderScreen();
    });
    this._resize.observe(this._body);
  }

  _buildShot() {
    this._shotImg = el("img", { class: "picture", alt: "", hidden: true });
    this._shotPlaceholder = el(
      "div",
      { class: "placeholder" },
      icon(ICONS.imageOutline),
      el("span", { text: "No screenshot yet" }),
    );
    this._shotFrame = el("div", { class: "frame" }, this._shotImg, this._shotPlaceholder);
    this._shotBar = el("span");
    this._shotProgressBar = el(
      "div",
      { class: "progress", role: "progressbar", "aria-valuemin": "0", "aria-valuemax": "100", "aria-label": "Screenshot" },
      this._shotBar,
    );
    this._shotDetail = el("span", { class: "detail" });
    this._shotCancel = el("ha-icon-button", {
      props: { path: ICONS.close, label: "Cancel" },
      onclick: () => this._cancelShot(),
    });
    this._shotProgress = el(
      "div",
      { class: "shot-progress", hidden: true },
      this._shotProgressBar,
      el("div", { class: "line" }, this._shotDetail, this._shotCancel),
    );
    this._shotAlert = el("ha-alert", { "alert-type": "error", hidden: true });
    this._shotSourceChip = el("ha-assist-chip", { slot: "trigger" }, icon(ICONS.menuDown, { slot: "trailing-icon" }));
    this._shotSourceItems = {
      output: el("ha-dropdown-item", { value: "output" }, "Output: what the TV shows"),
      input: el("ha-dropdown-item", { value: "input" }, "Input: what the RT4K receives"),
    };
    const sourceMenu = el(
      "ha-dropdown",
      { "onwa-select": (ev) => this._onShotSource(ev) },
      this._shotSourceChip,
      Object.values(this._shotSourceItems),
    );
    this._shotCaption = el("div", { class: "shot-caption" });
    this._shotContent = el(
      "div",
      { class: "shot-content" },
      this._shotFrame,
      this._shotProgress,
      this._shotAlert,
      el("div", { class: "shot-meta" }, sourceMenu, this._shotCaption),
    );
    this._shotTake = el("ha-icon-button", {
      class: "take",
      props: { path: ICONS.camera, label: "Take screenshot" },
      onclick: () => this._takeScreenshot(),
    });
    this._shotCard = el(
      "ha-card",
      { outlined: true, class: "shot-card" },
      el("div", { class: "card-header" }, el("h2", { class: "card-title", text: "Screenshot" }), this._shotTake),
      this._shotContent,
    );
  }

  // One remote button. A held arrow repeats, as on the RT4K's remote.
  _control(spec) {
    const button = el(
      "button",
      {
        class: `control${spec.cls ? ` ${spec.cls}` : ""}`,
        type: "button",
        title: spec.label,
        "aria-label": spec.label,
        oncontextmenu: (ev) => ev.preventDefault(),
      },
      spec.icon ? icon(ICONS[spec.icon]) : el("span", { text: spec.text }),
      el("ha-ripple"),
    );
    let timer = null;
    const stop = () => {
      clearTimeout(timer);
      clearInterval(timer);
      timer = null;
      button.classList.remove("held");
    };
    button.addEventListener("pointerdown", (ev) => {
      if (ev.button !== 0 || button.disabled) return;
      button.setPointerCapture?.(ev.pointerId);
      this._userPress(spec.key);
      if (!spec.repeat) return;
      stop();
      button.classList.add("held");
      timer = setTimeout(() => {
        timer = setInterval(() => {
          if (this._pending === 0) this._press(spec.key);
        }, REPEAT_EVERY);
      }, REPEAT_DELAY);
    });
    for (const type of ["pointerup", "pointercancel", "lostpointercapture"]) button.addEventListener(type, stop);
    // Enter or Space on a focused button; a pointer already pressed it on pointerdown
    button.addEventListener("click", (ev) => {
      if (ev.detail === 0) this._userPress(spec.key);
    });
    return button;
  }

  // ---------------------------------------------------------------- following the screen

  _wanted() {
    return Boolean(
      this._active && this.isConnected && this._hass && this._entryId && document.visibilityState !== "hidden",
    );
  }

  _syncSubscription() {
    const want = this._wanted() && !this._error;
    if (want && this._subscribedTo === this._entryId) return;
    if (!want) {
      if (this._subscribedTo) this._stop();
      return;
    }
    this._stop();
    const entryId = this._entryId;
    const token = ++this._subToken;
    this._subscribedTo = entryId;
    this._hass.connection
      .subscribeMessage(
        (event) => {
          if (token === this._subToken) this._onMirror(event);
        },
        { type: `${DOMAIN}/mirror`, entry_id: entryId },
      )
      .then((unsub) => {
        if (token === this._subToken) this._unsub = unsub;
        else unsub();
      })
      .catch((err) => {
        if (token !== this._subToken) return;
        this._subscribedTo = null;
        this._error = err;
        this._render();
      });
  }

  _stop() {
    this._subToken += 1;
    this._subscribedTo = null;
    this._moveToken += 1;
    const unsub = this._unsub;
    this._unsub = null;
    if (unsub) {
      Promise.resolve()
        .then(() => unsub())
        .catch(() => {});
    }
  }

  _retry() {
    this._error = null;
    this._render();
    this._syncSubscription();
  }

  _onMirror(event) {
    if (event?.type === "font") {
      this._setFont(event.font);
      this._render();
    } else if (event?.type === "screen") {
      this._screen = event;
      this._render();
      const answered = event.answers ?? 0;
      const waiting = [];
      for (const waiter of this._answerWaiters) {
        if (answered >= waiter.press) waiter.resolve(true);
        else waiting.push(waiter);
      }
      this._answerWaiters = waiting;
    }
  }

  // The screen read after a press: true once it is here (it comes even when the
  // press changed nothing), false if it doesn't come
  _screenAfter(press, timeoutMs = ANSWER_TIMEOUT) {
    if (press === null || press === undefined) return Promise.resolve(false);
    if ((this._screen?.answers ?? 0) >= press) return Promise.resolve(true);
    return new Promise((resolve) => {
      const waiter = { press, resolve: null };
      const timer = setTimeout(() => {
        this._answerWaiters = this._answerWaiters.filter((item) => item !== waiter);
        resolve(false);
      }, timeoutMs);
      waiter.resolve = (ok) => {
        clearTimeout(timer);
        resolve(ok);
      };
      this._answerWaiters.push(waiter);
    });
  }

  // ---------------------------------------------------------------- the font

  _setFont(font) {
    this._font = null;
    this._glyphUrls.clear();
    this._atlases.clear();
    if (!font || font.width !== 8 || font.height !== 16) return;
    const data = decodeBase64(font.data);
    if (data.length >= 16 * 256) this._font = { data };
  }

  // A glyph as a mask image, so it takes the color of the text around it
  _glyphUrl(code) {
    if (!this._font) return null;
    if (this._glyphUrls.has(code)) return this._glyphUrls.get(code);
    const canvas = document.createElement("canvas");
    canvas.width = 8;
    canvas.height = 16;
    const ctx = canvas.getContext("2d");
    const image = ctx.createImageData(8, 16);
    let lit = false;
    for (let gy = 0; gy < 16; gy += 1) {
      const bits = this._font.data[gy * 256 + code];
      for (let gx = 0; gx < 8; gx += 1) {
        if (!(bits & (1 << gx))) continue;
        image.data.set([255, 255, 255, 255], (gy * 8 + gx) * 4);
        lit = true;
      }
    }
    ctx.putImageData(image, 0, 0);
    const url = lit ? canvas.toDataURL() : null;
    this._glyphUrls.set(code, url);
    return url;
  }

  // Every glyph in one color, for the TV view
  _atlas(colour) {
    let atlas = this._atlases.get(colour);
    if (atlas) return atlas;
    atlas = document.createElement("canvas");
    atlas.width = 256 * 8;
    atlas.height = 16;
    const ctx = atlas.getContext("2d");
    const image = ctx.createImageData(atlas.width, 16);
    const [r, g, b] = colourOf(colour);
    for (let gy = 0; gy < 16; gy += 1) {
      for (let code = 0; code < 256; code += 1) {
        const bits = this._font.data[gy * 256 + code];
        if (!bits) continue;
        for (let gx = 0; gx < 8; gx += 1) {
          if (bits & (1 << gx)) image.data.set([r, g, b, 255], (gy * atlas.width + code * 8 + gx) * 4);
        }
      }
    }
    ctx.putImageData(image, 0, 0);
    this._atlases.set(colour, atlas);
    return atlas;
  }

  // Text with the RT4K's own characters drawn from its font
  _rich(text) {
    const out = [];
    let run = "";
    for (const char of text || "") {
      const code = glyphCode(char);
      if (code === null) {
        run += char;
        continue;
      }
      const url = this._glyphUrl(code);
      if (url) {
        if (run) out.push(run);
        run = "";
        out.push(el("span", { class: "glyph", style: `--glyph: url("${url}")`, role: "img", "aria-label": plain(char) || null }));
      } else if (code >= 0xa0) {
        run += String.fromCharCode(code);
      }
    }
    if (run) out.push(run);
    return out;
  }

  _spans(spans) {
    return spans.map((span) => el("span", { class: `tone-${span.tone || "white"}` }, this._rich(span.text)));
  }

  // ---------------------------------------------------------------- buttons

  _userPress(key) {
    this._moveToken += 1; // a button pressed by hand stops a move to a tapped row
    return this._press(key);
  }

  // Presses a button after the ones before it. Resolves with the press's number,
  // which the screen read after it carries, or null.
  _press(key) {
    if (!this._hass || !this._entryId) return Promise.resolve(null);
    if (this._pending >= MAX_QUEUED) return Promise.resolve(null);
    this._pending += 1;
    const entryId = this._entryId;
    const run = async () => {
      try {
        const result = await this._hass.callWS({ type: `${DOMAIN}/press`, entry_id: entryId, key });
        return result?.press ?? null;
      } catch (err) {
        const now = Date.now();
        if (now - this._lastToast > 3000) {
          this._lastToast = now;
          this._host?._toast?.(`The RT4K did not take the button: ${errorText(err)}`);
        }
        return null;
      } finally {
        this._pending -= 1;
      }
    };
    const result = this._queue.then(run);
    this._queue = result;
    return result;
  }

  _togglePower() {
    const power = this._screen?.power;
    this._userPress(power === "on" ? "power_off" : "power_on");
  }

  _keyDown(ev) {
    if (!this._active || !this.isConnected || ev.defaultPrevented) return;
    if (ev.ctrlKey || ev.metaKey || ev.altKey || ev.shiftKey) return;
    const key = KEYBOARD[ev.key];
    if (!key || !this._entryId) return;
    const path = ev.composedPath();
    const target = path[0];
    if (target instanceof HTMLElement) {
      if (target.isContentEditable || ["INPUT", "TEXTAREA", "SELECT"].includes(target.tagName)) return;
    }
    // dialogs, menus and pickers keep their own keys
    if (path.some((node) => /dialog|dropdown|quick-bar|picker|menu-item/.test(node.localName || ""))) return;
    if (ev.key === "Enter" && path.some((node) => node.matches?.("button, a, ha-button, ha-icon-button, [role=button]"))) {
      return;
    }
    if (this._screen?.power === "standby") return;
    ev.preventDefault();
    if (ev.repeat && this._pending > 0) return;
    this._userPress(key);
  }

  // The row as the screen shows it now
  _rowNow(row) {
    return this._screen?.menu?.rows.find((item) => item.y === row.y && item.kind === row.kind) || null;
  }

  // Tapping a row moves the RT4K's highlight there; tapping the highlighted row presses OK
  async _tapRow(row) {
    if (this._rowNow(row)?.selected) {
      this._userPress("ok");
      return;
    }
    await this._moveTo(row);
  }

  // Moves the highlight to a row one press at a time, looking at the screen after
  // each. True once the row is highlighted; false if it can't be, or if another
  // button came first.
  async _moveTo(row) {
    const token = ++this._moveToken;
    const title = this._screen?.menu?.title;
    let lastKey = null;
    let stuck = 0;
    for (let step = 0; token === this._moveToken; step += 1) {
      const menu = this._screen?.menu;
      if (!menu || menu.title !== title) return false;
      const current = menu.rows.find((item) => item.selected && item.kind !== "buttons");
      if (!current) return false;
      if (current.y === row.y) return true;
      if (step >= MAX_STEPS) return false;
      const key = row.y > current.y ? "down" : "up";
      if (lastKey && key !== lastKey) return false; // the highlight went past it: it can't be chosen
      lastKey = key;
      if (!(await this._screenAfter(await this._press(key)))) return false;
      const after = this._screen?.menu?.rows.find((item) => item.selected && item.kind !== "buttons");
      if (after?.y === current.y) {
        stuck += 1;
        if (stuck >= 2) return false;
      } else {
        stuck = 0;
      }
    }
    return false;
  }

  // A row's own control: the highlight goes there, then the button
  async _rowPress(row, key) {
    if (await this._moveTo(row)) await this._press(key);
  }

  // A switch: Left from On or Right from Off, and the other way if that changed nothing
  async _toggleRow(row) {
    if (!(await this._moveTo(row))) return;
    const token = this._moveToken;
    const before = this._rowNow(row)?.value;
    const name = plain(before).trim().toLowerCase();
    if (!Object.hasOwn(SWITCH_VALUES, name)) return;
    const on = SWITCH_VALUES[name];
    if (!(await this._screenAfter(await this._press(on ? "left" : "right")))) return;
    if (token !== this._moveToken) return;
    if (this._rowNow(row)?.value === before) await this._press(on ? "right" : "left");
  }

  // A dialog's button: the RT4K's choice moves there, then OK
  async _tapDialogButton(row, index) {
    const choice = () => {
      const now = this._screen?.menu?.rows.find((item) => item.kind === "buttons" && item.y === row.y);
      return now ? now.buttons.findIndex((button) => button.selected) : null;
    };
    const token = ++this._moveToken;
    for (let step = 0; step < 8 && token === this._moveToken; step += 1) {
      const now = choice();
      if (now === null || now < 0) return;
      if (now === index) {
        await this._press("ok");
        return;
      }
      if (!(await this._screenAfter(await this._press(index > now ? "right" : "left")))) return;
      if (choice() === now) return;
    }
  }

  _toggleView() {
    this._view = this._view === "tv" ? "list" : "tv";
    localStorage.setItem(`${DOMAIN}.remote.view`, this._view);
    this._lastSelected = null;
    this._render();
  }

  _toggleMore() {
    this._moreOpen = !this._moreOpen;
    localStorage.setItem(`${DOMAIN}.remote.more`, this._moreOpen ? "open" : "closed");
    this._moreToggle.setAttribute("aria-expanded", String(this._moreOpen));
    this._sideMore.setAttribute("aria-expanded", String(this._moreOpen));
    this._more.hidden = !this._moreOpen;
  }

  // ---------------------------------------------------------------- rendering

  _render() {
    if (!this._built) return;
    this._renderScreen();
    this._renderPad();
    this._renderShot();
  }

  // ---------------------------------------------------------------- screenshots

  _shotOf() {
    return this._shotSource || this._shotDefault || "output";
  }

  _shotRunning() {
    const state = this._shotJob?.state;
    return state === "queued" || state === "running";
  }

  _onShotSource(ev) {
    const value = ev.detail?.item?.value;
    if (value !== "input" && value !== "output") return;
    this._shotSource = value;
    localStorage.setItem(`${DOMAIN}.shot.source`, value);
    this._renderShot();
  }

  async _takeScreenshot() {
    if (!this._hass || !this._entryId) return;
    if (this._narrow) this._openShotDialog();
    // a screenshot under way is shown, not taken again
    if (this._shotRunning() || this._shotStarting) return;
    this._shotStarting = true;
    this._shotStartError = null;
    this._renderShot();
    try {
      await this._hass.callWS({ type: `${DOMAIN}/screenshot`, entry_id: this._entryId, source: this._shotOf() });
    } catch (err) {
      this._shotStartError = errorText(err);
    }
    this._shotStarting = false;
    this._renderShot();
  }

  async _cancelShot() {
    const job = this._shotJob;
    if (!job || !this._hass) return;
    try {
      await this._hass.callWS({ type: `${DOMAIN}/cancel`, entry_id: this._entryId, job_id: job.id });
    } catch (err) {
      this._shotStartError = errorText(err);
      this._renderShot();
    }
  }

  _openShotDialog() {
    if (this._shotDialog) return;
    const dialog = el("ha-dialog");
    Object.assign(dialog, { type: "standard", accessibleLabel: "Screenshot" });
    const close = () => {
      dialog.open = false;
    };
    this._shotDialogTake = el(
      "ha-button",
      { slot: "primaryAction", variant: "brand", onclick: () => this._takeScreenshot() },
      icon(ICONS.camera, { slot: "start" }),
      "Take screenshot",
    );
    dialog.append(
      el(
        "ha-dialog-header",
        { slot: "header" },
        el("ha-icon-button", {
          slot: "navigationIcon",
          "data-dialog": "close",
          props: { path: ICONS.close, label: "Close" },
          onclick: close,
        }),
        el("h1", { class: "dialog-title", slot: "title", text: "Screenshot" }),
      ),
      el("div", { class: "dialog-body" }, this._shotContent),
      el(
        "ha-dialog-footer",
        { slot: "footer" },
        el("ha-button", { slot: "secondaryAction", appearance: "plain", onclick: close }, "Close"),
        this._shotDialogTake,
      ),
    );
    dialog.addEventListener("closed", (ev) => {
      if (ev.target !== dialog) return;
      dialog.remove();
      this._shotDialog = null;
      this._shotDialogTake = null;
      // the screenshot goes back in its card, for wider screens
      this._shotCard.append(this._shotContent);
    });
    this._shotDialog = dialog;
    this.shadowRoot.append(dialog);
    dialog.open = true;
    this._renderShot();
  }

  _shotTime(iso) {
    const date = new Date(iso);
    if (Number.isNaN(date.getTime())) return "";
    const language = this._hass?.locale?.language;
    const sameDay = date.toDateString() === new Date().toDateString();
    try {
      return new Intl.DateTimeFormat(language, sameDay ? { timeStyle: "short" } : { dateStyle: "medium", timeStyle: "short" }).format(date);
    } catch (_err) {
      return date.toLocaleString();
    }
  }

  async _showShotPicture(shot) {
    if (!shot || !this._hass || !this._entryId) {
      this._shotUrlFor = null;
      this._shotImg.removeAttribute("src");
      return;
    }
    const key = `${this._entryId}:${shot.version}`;
    if (key === this._shotUrlFor) return;
    this._shotUrlFor = key;
    try {
      const path = `/api/${DOMAIN}/screenshot/${this._entryId}?v=${shot.version}`;
      const signed = await this._hass.callWS({ type: "auth/sign_path", path, expires: 300 });
      if (this._shotUrlFor !== key) return;
      // the picture shown stays until the next one has loaded
      const next = new Image();
      next.src = signed.path;
      await next.decode().catch(() => undefined);
      if (this._shotUrlFor !== key) return;
      this._shotImg.src = signed.path;
    } catch (_err) {
      if (this._shotUrlFor === key) this._shotUrlFor = null;
    }
  }

  _renderShot() {
    if (!this._built) return;
    const job = this._shotJob;
    const running = this._shotRunning();
    const busy = running || this._shotStarting;
    const shot = this._shot;
    const off = this._screen?.power === "standby";
    const has = Boolean(this._entryId);

    this._showShotPicture(shot);
    this._shotImg.hidden = !shot;
    this._shotPlaceholder.hidden = Boolean(shot);
    if (shot) {
      this._shotFrame.style.aspectRatio = `${shot.preview_width} / ${shot.preview_height}`;
      this._shotImg.alt = `Screenshot of the ${shot.source === "input" ? "input" : "output"}`;
    }

    this._shotProgress.hidden = !busy;
    if (busy) {
      const percent = typeof job?.percent === "number" && running ? Math.min(100, job.percent) : null;
      const indeterminate = percent === null || job?.state === "queued";
      this._shotProgressBar.classList.toggle("indeterminate", indeterminate);
      if (indeterminate) {
        this._shotBar.style.width = "";
        this._shotProgressBar.removeAttribute("aria-valuenow");
      } else {
        this._shotBar.style.width = `${percent}%`;
        this._shotProgressBar.setAttribute("aria-valuenow", String(Math.round(percent)));
      }
      let detail = "Starting";
      if (running && job.state === "queued") detail = "Waiting for the serial port";
      else if (running && job.detail) detail = job.detail;
      this._shotDetail.textContent = detail;
      this._shotCancel.hidden = !running || job.cancellable === false;
    }

    const error = this._shotStartError || (job?.state === "error" ? job.error : null);
    this._shotAlert.hidden = !error;
    if (error) {
      this._shotAlert.title = "No screenshot was taken";
      this._shotAlert.textContent = error;
    }

    const of = this._shotOf();
    this._shotSourceChip.label = of === "input" ? "Input" : "Output";
    for (const [id, item] of Object.entries(this._shotSourceItems)) item.classList.toggle("selected", id === of);

    if (shot) {
      const parts = [
        // the chip already says it when the picture is of the source it shows
        shot.source !== of ? (shot.source === "input" ? "Input" : "Output") : null,
        `${shot.width} × ${shot.height}`,
        shot.hdr ? "HDR" : null,
        this._shotTime(shot.taken),
      ].filter(Boolean);
      this._shotCaption.replaceChildren(
        el("div", { text: parts.join(" · ") }),
        el("div", { class: "where", text: `Full size on the RT4K: ${shot.path}` }),
      );
    } else {
      this._shotCaption.replaceChildren(el("div", { text: "The RT4K saves the full picture on its SD card." }));
    }

    this._shotTake.disabled = !has || off || busy;
    this._shotButton.hidden = !this._narrow || !has;
    this._shotButton.disabled = !has || (off && !busy);
    if (this._shotDialogTake) this._shotDialogTake.disabled = !has || off || busy;
  }

  _renderScreen() {
    const screen = this._screen;
    const power = screen?.power ?? null;
    const note = screen?.note ?? null;
    const detail = screen?.detail || "";
    const menu = power === "on" ? screen?.menu || null : null;
    const tv = this._view === "tv";

    this._title.replaceChildren(...(menu?.title ? this._rich(menu.title) : ["Menu"]));
    this._title.title = menu?.title ? plain(menu.title) : "";
    // a page below the main menu gets a back arrow, as a Settings sub-page
    const subPage = Boolean(menu?.title) && !/main menu$/i.test(plain(menu.title).trim());
    this._backButton.hidden = !subPage;
    this._header.classList.toggle("has-back", subPage);
    this._viewButton.hidden = !menu;
    this._viewButton.path = tv ? ICONS.formatListBulleted : ICONS.monitor;
    this._viewButton.label = tv ? "Show as a list" : "Show as on the TV";

    const alerts = [];
    if (screen?.message && power === "on" && !(tv && menu)) alerts.push(this._messageAlert(screen.message));
    if (menu && note === "busy") {
      alerts.push(el("ha-alert", { "alert-type": "info" }, `The menu updates again when this is done: ${detail}`));
    } else if (menu && note === "error") {
      alerts.push(
        el("ha-alert", { "alert-type": "warning", props: { title: "The menu could not be read" } }, detail),
      );
    }
    this._alerts.replaceChildren(...alerts);

    let body;
    if (!this._entryId) {
      body = el("div");
    } else if (this._error) {
      body = emptyState(ICONS.alertCircleOutline, "Could not follow the RT4K's screen", errorText(this._error), [
        textButton("Try again", () => this._retry()),
      ]);
    } else if (power === "standby") {
      body = emptyState(ICONS.powerStandby, "The RT4K is in standby", "Turn it on to see its menu here.", [
        textButton("Turn on", () => this._userPress("power_on"), { iconPath: ICONS.power }),
      ]);
    } else if (note === "unsupported") {
      body = emptyState(
        ICONS.televisionOff,
        "This firmware does not send its menu",
        `${detail ? `${detail}. ` : ""}The remote's buttons still work.`,
      );
    } else if (!menu && note === "busy") {
      body = emptyState(ICONS.televisionGuide, "Waiting for the RT4K", `The menu shows here when this is done: ${detail}`);
    } else if (!menu && note === "error") {
      body = emptyState(ICONS.alertCircleOutline, "Could not read the menu", `${detail} It tries again in a moment.`);
    } else if (!screen || power === null) {
      body = el("div", { class: "loading" }, el("ha-spinner"));
    } else if (!menu) {
      body = emptyState(ICONS.televisionGuide, "The menu is closed", "Open it to see it here and on the TV.", [
        textButton("Open menu", () => this._userPress("menu"), { iconPath: ICONS.menu }),
      ]);
    } else {
      body = tv ? this._renderTv(screen) : this._renderList(menu);
    }
    this._body.replaceChildren(body);
    this._screenCard.classList.toggle("stale", Boolean(menu && note));

    const parts = (menu && !tv ? menu.footer || [] : []).flatMap((line) => footerParts(line));
    this._footer.hidden = !parts.length;
    this._footer.replaceChildren(...parts.map((part) => this._badge(part)));

    // keep the highlight in view when it moves
    const selected = menu ? menu.rows.find((row) => row.selected) : null;
    const key = selected ? `${menu.title}|${selected.y}|${this._view}` : null;
    if (key && key !== this._lastSelected) {
      const node = this._body.querySelector(".row.selected, .dialog-buttons");
      node?.scrollIntoView({ block: "nearest" });
    }
    this._lastSelected = key;
  }

  _messageAlert(message) {
    const lines = (message.lines || []).map((line) => line.map((span) => span.text).join("").trim()).filter(Boolean);
    const [first = "", ...rest] = lines;
    return el(
      "ha-alert",
      { "alert-type": ALERT_TYPES[message.tone] || "info", props: { title: plain(first) } },
      rest.map((line) => el("div", {}, this._rich(line))),
      message.keyboard ? el("div", { text: "The on-screen keyboard is open." }) : null,
    );
  }

  _renderList(menu) {
    const rows = menu.rows || [];
    // text after the last row that can be chosen is help for the highlighted
    // row: it goes under the list as a hint
    let last = -1;
    rows.forEach((row, index) => {
      if (row.kind === "item" || row.kind === "heading" || row.kind === "buttons") last = index;
    });
    const body = last >= 0 ? rows.slice(0, last + 1) : rows;
    const help = last >= 0 ? rows.slice(last + 1).filter((row) => row.kind === "text" || row.kind === "title") : [];
    const list = el("div", { class: "menu-list", role: "list", "aria-label": plain(menu.title) || "Menu" });
    // a blank line between rows is a divider; next to text or a dialog's buttons, space
    const isRow = (row) => row?.kind === "item" || row?.kind === "heading";
    let section = null;
    body.forEach((row, index) => {
      if (row.kind === "gap") {
        const next = body.slice(index + 1).find((item) => item.kind !== "gap");
        const divides = isRow(body[index - 1]) && isRow(next);
        list.append(divides ? el("div", { class: "divider", role: "separator" }) : el("div", { class: "gap" }));
        section = null;
      } else if (row.kind === "text" || row.kind === "title") {
        const cls = `text rich${row.kind === "title" ? " title" : ""}`;
        list.append(el("p", { class: cls }, this._spans(rowSpans(row))));
      } else if (row.kind === "buttons") {
        list.append(this._dialogButtons(row));
      } else if (row.kind === "heading") {
        section = row.label;
        list.append(this._headingRow(row));
      } else {
        if (!row.child) section = null;
        list.append(this._itemRow(row, section));
      }
    });
    const out = el("div", { class: "menu" }, list);
    if (help.length) {
      out.append(
        el(
          "ha-alert",
          { class: "menu-hint rich", "alert-type": "info" },
          help.map((row) => el("p", {}, this._spans(rowSpans(row)))),
        ),
      );
    }
    return out;
  }

  // A group's name, as a section header
  _headingRow(row) {
    const hasValue = row.value !== undefined && row.value !== null;
    return el(
      "div",
      {
        class: `row heading${row.selected ? " selected" : ""}`,
        role: "listitem",
        "aria-current": row.selected ? "true" : null,
        onclick: () => this._tapRow(row),
      },
      el("span", { class: "content" }, el("span", { class: "headline" }, this._rich(row.label))),
      hasValue ? el("span", { class: "end" }, el("span", { class: "value-text" }, this._rich(row.value))) : null,
    );
  }

  // A row as a Settings row: icon, name, and the value's control
  _itemRow(row, section) {
    const noValue = row.value === undefined || row.value === null;
    const greyed = row.disabled && noValue;
    const look = rowIcon(row.label, section);
    const classes = ["row"];
    if (row.selected) classes.push("selected");
    if (greyed) classes.push("disabled");
    let end = null;
    if (!noValue) end = this._valueControl(row);
    else if (!greyed) end = icon(ICONS.chevronRight, { class: "next", "aria-hidden": "true" });
    return el(
      "div",
      {
        class: classes.join(" "),
        role: "listitem",
        "aria-current": row.selected ? "true" : null,
        onclick: () => this._tapRow(row),
      },
      el("ha-ripple"),
      icon(look.path, { class: "row-icon", style: `background-color: ${look.colour}`, "aria-hidden": "true" }),
      el("span", { class: "content" }, el("span", { class: "headline" }, this._rich(row.label))),
      end,
    );
  }

  _valueControl(row) {
    const name = plain(row.value).trim().toLowerCase();
    let control;
    if (row.action) {
      control = el(
        "ha-button",
        { appearance: "plain", size: "s", ...this._controlEvents(() => this._rowPress(row, "ok")) },
        this._rich(row.value.replace(/^<\s*|\s*>$/g, "")),
      );
    } else if (row.disabled) {
      control = el("span", { class: "value-text" }, this._rich(row.value));
    } else if (Object.hasOwn(SWITCH_VALUES, name)) {
      control = this._switch(row, SWITCH_VALUES[name]);
    } else {
      control = this._stepper(row, NUMBER.test(name));
    }
    return el("span", { class: "end" }, control);
  }

  // A control inside a row acts by itself: the row's own tap and ripple stay out of it
  _controlEvents(action) {
    return {
      onpointerdown: (ev) => ev.stopPropagation(),
      onclick: (ev) => {
        ev.stopPropagation();
        if (ev.detail) ev.currentTarget.blur?.(); // so Enter keeps pressing OK
        action();
      },
    };
  }

  _switch(row, on) {
    return el(
      "button",
      {
        class: "switch",
        type: "button",
        role: "switch",
        "aria-checked": String(on),
        "aria-label": plain(row.label),
        ...this._controlEvents(() => this._toggleRow(row)),
      },
      el("span", { class: "thumb" }),
    );
  }

  _stepper(row, numeric) {
    const name = plain(row.label);
    const step = (path, label, key) =>
      el(
        "button",
        {
          class: "step",
          type: "button",
          title: label,
          "aria-label": `${label}: ${name}`,
          ...this._controlEvents(() => this._rowPress(row, key)),
        },
        icon(path),
        el("ha-ripple"),
      );
    return el(
      "span",
      { class: "stepper", role: "group", "aria-label": name },
      step(numeric ? ICONS.minus : ICONS.chevronLeft, numeric ? "Decrease" : "Previous", "left"),
      el("span", { class: "step-value" }, this._rich(row.value)),
      step(numeric ? ICONS.plus : ICONS.chevronRight, numeric ? "Increase" : "Next", "right"),
    );
  }

  _dialogButtons(row) {
    return el(
      "div",
      { class: "dialog-buttons", role: "listitem" },
      (row.buttons || []).map((button, index) =>
        el(
          "ha-button",
          { appearance: button.selected ? undefined : "plain", onclick: () => this._tapDialogButton(row, index) },
          this._rich(button.text),
        ),
      ),
    );
  }

  // A part of the RT4K's status line as a badge: "Profile: SNES 240p" is the
  // name Profile and the state SNES 240p
  _badge(part) {
    let label = null;
    let content = part;
    let path = ICONS.informationOutline;
    let colour = null;
    const version = /^v(\d+(?:\.\d+)+\S*)$/i.exec(part);
    const named = /^([^:]{1,24}):\s*(.+)$/.exec(part);
    if (version) {
      [label, content, path, colour] = ["Firmware", version[1], ICONS.chip, "var(--blue-grey-color, #607d8b)"];
    } else if (named) {
      [label, content] = [named[1].trim(), named[2].trim()];
      if (/profile/i.test(label)) {
        [path, colour] = [ICONS.fileCogOutline, "var(--orange-color, #ff9800)"];
      } else if (/mode|signal|input/i.test(label)) {
        [path, colour] = /no signal|none/i.test(content)
          ? [ICONS.videoOffOutline, null]
          : [ICONS.videoOutline, "var(--blue-color, #2196f3)"];
      }
    }
    return el(
      "div",
      { class: "badge", role: "listitem", style: colour ? `--badge-color: ${colour}` : null },
      icon(path),
      el(
        "span",
        { class: "badge-info" },
        label ? el("span", { class: "badge-label", text: label }) : null,
        el("span", { class: "badge-content", text: content }),
      ),
    );
  }

  _renderTv(screen) {
    const planes = screen.planes || {};
    const box = el("div", { class: "tv", role: "img", "aria-label": `The RT4K's screen: ${plain(screen.menu?.title)}` });
    const [message, menu] = [planes.message, planes.menu].map((plane) => (plane ? this._planeCanvas(plane) : null));
    const widest = Math.max(1, ...[message, menu].filter(Boolean).map((canvas) => canvas.width));
    const scale = this._tvScale(widest);
    if (message) box.append(el("div", { class: "tv-message" }, this._scaled(message, scale)));
    if (menu) box.append(this._scaled(menu, scale));
    return box;
  }

  // Up to twice the RT4K's size, in whole screen pixels so no line of a glyph is lost
  _tvScale(width) {
    const ratio = window.devicePixelRatio || 1;
    const room = Math.min(this._body.clientWidth || width, width * 2);
    const pixels = Math.floor((room * ratio) / width);
    return pixels >= 1 ? { pixels, ratio } : null;
  }

  _scaled(native, scale) {
    if (!scale) {
      native.style.width = "100%"; // narrower than the RT4K draws: smooth it
      return native;
    }
    const canvas = el("canvas", { width: native.width * scale.pixels, height: native.height * scale.pixels, "aria-hidden": "true" });
    const ctx = canvas.getContext("2d");
    ctx.imageSmoothingEnabled = false;
    ctx.drawImage(native, 0, 0, canvas.width, canvas.height);
    canvas.style.width = `${canvas.width / scale.ratio}px`;
    return canvas;
  }

  // The cells that show something, drawn as the RT4K draws them
  _planeCanvas(plane) {
    const bytes = decodeBase64(plane.data);
    const cells = bytes.length >> 1;
    const { rows, width, stride } = plane;
    const codes = bytes.subarray(0, cells);
    const colours = bytes.subarray(cells);
    const lit = (i) => (codes[i] !== 0 && codes[i] !== 32) || colours[i] >> 6 !== 0;
    let top = rows;
    let bottom = -1;
    let left = width;
    let right = -1;
    for (let y = 0; y < rows; y += 1) {
      for (let x = 0; x < width; x += 1) {
        const i = y * stride + x;
        if (i >= cells || !lit(i)) continue;
        top = Math.min(top, y);
        bottom = Math.max(bottom, y);
        left = Math.min(left, x);
        right = Math.max(right, x);
      }
    }
    if (bottom < 0) return null;
    const columns = right - left + 1;
    const lines = bottom - top + 1;
    const canvas = el("canvas", { width: columns * 8, height: lines * 16, "aria-hidden": "true" });
    const ctx = canvas.getContext("2d");
    ctx.font = "14px monospace";
    ctx.textBaseline = "top";
    for (let y = top; y <= bottom; y += 1) {
      for (let x = left; x <= right; x += 1) {
        const i = y * stride + x;
        const code = codes[i];
        const colour = colours[i];
        const px = (x - left) * 8;
        const py = (y - top) * 16;
        const back = BACKGROUNDS[colour >> 6];
        if (back) {
          ctx.fillStyle = back;
          ctx.fillRect(px, py, 8, 16);
        }
        if (code === 0 || code === 32) continue;
        if (this._font) {
          ctx.drawImage(this._atlas(colour & 0x3f), code * 8, 0, 8, 16, px, py, 8, 16);
        } else if (code > 32 && code !== 127) {
          ctx.fillStyle = `rgb(${colourOf(colour).join(",")})`;
          ctx.fillText(String.fromCharCode(code), px, py + 1, 8);
        }
      }
    }
    return canvas;
  }

  _renderPad() {
    const power = this._screen?.power ?? null;
    const has = Boolean(this._entryId);
    const asleep = power === "standby";
    const powerLabel = power === "on" ? "Turn off" : "Turn on";
    this._powerButton.disabled = !has;
    this._powerButton.label = powerLabel;
    this._powerButton.classList.toggle("on", power === "on");
    this._sidePower.disabled = !has;
    this._sidePower.title = powerLabel;
    this._sidePower.setAttribute("aria-label", powerLabel);
    this._sidePower.classList.toggle("on", power === "on");
    for (const button of [...this._padButtons, ...this._moreButtons]) button.disabled = !has || asleep;
  }
}

if (!customElements.get("rt4k-remote-view")) {
  customElements.define("rt4k-remote-view", Rt4kRemoteView);
}
