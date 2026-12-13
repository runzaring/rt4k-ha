"""Constants for the RetroTINK integration (domain rt4k_hd15)."""

from __future__ import annotations

from typing import Final

DOMAIN: Final = "rt4k_hd15"
NAME: Final = "RetroTINK"

CONF_TRANSFER_BAUD: Final = "transfer_baud"
CONF_RESTORE_BAUD: Final = "restore_baud"
CONF_IDLE_CLOSE: Final = "idle_close"
CONF_SKIP_CHECK: Final = "skip_check"
CONF_PROFILE_SOURCE: Final = "profile_source"
CONF_PROFILE_FOLDER: Final = "profile_folder"
CONF_PROFILE_SUBFOLDERS: Final = "profile_subfolders"
CONF_POLL_INTERVAL: Final = "poll_interval"
CONF_FIRMWARE_CHANNEL: Final = "firmware_channel"
CONF_SCREENSHOT_SOURCE: Final = "screenshot_source"

DEFAULT_TRANSFER_BAUD: Final = 115200
DEFAULT_RESTORE_BAUD: Final = True
DEFAULT_IDLE_CLOSE: Final = 20
# the profile picker offers the remote's number buttons, or a folder's profiles
SOURCE_BUTTONS: Final = "buttons"
SOURCE_FOLDER: Final = "folder"
DEFAULT_PROFILE_SOURCE: Final = SOURCE_BUTTONS
DEFAULT_PROFILE_FOLDER: Final = "/profile"
DEFAULT_PROFILE_SUBFOLDERS: Final = False
DEFAULT_POLL_INTERVAL: Final = 30
# RetroTINK's two firmware pages: experimental builds, and release builds
CHANNEL_EXPERIMENTAL: Final = "experimental"
CHANNEL_RELEASE: Final = "release"
FIRMWARE_CHANNELS: Final = (CHANNEL_EXPERIMENTAL, CHANNEL_RELEASE)
DEFAULT_FIRMWARE_CHANNEL: Final = CHANNEL_EXPERIMENTAL
# A screenshot is of the RT4K's output (what the TV shows) or its input (what it is sent)
SHOT_OUTPUT: Final = "output"
SHOT_INPUT: Final = "input"
SHOT_SOURCES: Final = (SHOT_OUTPUT, SHOT_INPUT)
DEFAULT_SCREENSHOT_SOURCE: Final = SHOT_OUTPUT

# The profile picker's list: read again this often, and kept to this size
PROFILE_LIST_SECONDS: Final = 10 * 60
MAX_LISTED_PROFILES: Final = 500
MAX_PROFILE_DEPTH: Final = 4

PANEL_URL: Final = "rt4k-files"
PANEL_TITLE: Final = "RetroTINK"
PANEL_ICON: Final = "mdi:rabbit"
PANEL_ELEMENT: Final = "rt4k-files-panel"
STATIC_URL: Final = "/rt4k_hd15_static"

DOWNLOAD_URL: Final = "/api/rt4k_hd15/download/{job_id}"
SCREENSHOT_URL: Final = "/api/rt4k_hd15/screenshot/{entry_id}"
UPLOAD_URL: Final = "/api/rt4k_hd15/upload"

MAX_UPLOAD_BYTES: Final = 256 * 1024 * 1024
MAX_DOWNLOAD_BYTES: Final = 256 * 1024 * 1024
KEEP_RESULTS_SECONDS: Final = 15 * 60
DATA_FIRMWARE_INDEX: Final = f"{DOMAIN}_firmware_index"
MAX_KEPT_JOBS: Final = 30

MODEL_NAMES: Final = {
    "RT4KPRO": "RetroTINK 4K Pro",
    "RT4KCE": "RetroTINK 4K CE",
    "RT6XPRO": "RetroTINK 6X Pro",
    "RT6XCE": "RetroTINK 6X CE",
}
