"""How a download is named, in every browser and in the Home Assistant apps.

Browsers read the file name from the Content-Disposition header, RFC 6266's
filename* included. The Home Assistant Android app leaves the name to Android's
URLUtil.guessFileName, which only understands `attachment; filename="..."` with
nothing after it. When the header doesn't match that, Android names the file
after the last part of the address (the download's ID) and, with no extension
there, adds ".bin". So the header has that plain form alone whenever the name
allows it, the panel ends the address with the file's name, and the content
type agrees with the extension, since Android swaps an extension that doesn't.
"""

from __future__ import annotations

import mimetypes
from urllib.parse import quote

FALLBACK_NAME = "download.bin"

# Types a browser could run as a page are never sent as themselves
_ACTIVE_TYPES = frozenset(
    {
        "application/javascript",
        "application/x-javascript",
        "application/xhtml+xml",
        "application/xml",
        "image/svg+xml",
        "text/html",
        "text/javascript",
        "text/xml",
    }
)


def content_type(filename: str | None) -> str:
    """The content type for a file, from its extension."""
    guessed, encoding = mimetypes.guess_type(filename or FALLBACK_NAME, strict=False)
    if guessed is None or encoding is not None or guessed in _ACTIVE_TYPES:
        return "application/octet-stream"
    return guessed


def content_disposition(filename: str | None) -> str:
    """The Content-Disposition header that names a download."""
    name = filename or FALLBACK_NAME
    plain = "".join(c if " " <= c <= "~" and c not in '"\\' else "_" for c in name)
    if plain == name:
        return f'attachment; filename="{name}"'
    return f"attachment; filename=\"{plain}\"; filename*=UTF-8''{quote(name, safe='')}"
