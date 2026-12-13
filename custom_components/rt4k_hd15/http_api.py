"""HTTP endpoints for moving file bytes between the browser and Home Assistant.

Transfers to and from the RT4K run as jobs; these views only hand bytes over:
the upload view takes the browser's files and queues upload jobs, the
download view returns the bytes a finished download job collected, and the
screenshot view returns the small copy of the last screenshot (or of the one
being read, as far as it has come).
"""

from __future__ import annotations

from http import HTTPStatus
import logging
from typing import Any

from aiohttp import BodyPartReader, web

from homeassistant.components.http import KEY_HASS, KEY_HASS_USER, HomeAssistantView
from homeassistant.core import HomeAssistant, callback

from .client import RT4KError, join_path, normalize_path
from .const import DOWNLOAD_URL, MAX_UPLOAD_BYTES, SCREENSHOT_URL, UPLOAD_URL
from .download import content_disposition, content_type
from .websocket_api import get_manager

_LOGGER = logging.getLogger(__name__)


def _require_admin(request: web.Request) -> None:
    user = request.get(KEY_HASS_USER)
    if user is None or not user.is_admin:
        raise web.HTTPForbidden


class RT4KDownloadView(HomeAssistantView):
    """Bytes of a finished download job.

    The address may end with the file's name: the Android app names the file
    from there when it can't read the header (see download.py).
    """

    url = DOWNLOAD_URL
    extra_urls = [DOWNLOAD_URL + "/{filename}"]
    name = "api:rt4k_hd15:download"
    requires_auth = True

    async def get(
        self, request: web.Request, job_id: str, filename: str | None = None
    ) -> web.Response:
        """Return the file, named by the job (the name in the address is only a hint)."""
        _require_admin(request)
        hass: HomeAssistant = request.app[KEY_HASS]
        try:
            manager = get_manager(hass, request.query.get("entry_id"))
        except ValueError as err:
            return self.json_message(str(err), HTTPStatus.NOT_FOUND)
        job = manager.get_job(job_id)
        if job is None or job.kind != "download":
            return self.json_message("No such download", HTTPStatus.NOT_FOUND)
        if job.result is None:
            if job.state == "done":
                return self.json_message("The download has expired", HTTPStatus.GONE)
            return self.json_message("The download is not finished", HTTPStatus.CONFLICT)
        return web.Response(
            body=job.result,
            content_type=content_type(job.filename),
            headers={
                "Content-Disposition": content_disposition(job.filename),
                "Cache-Control": "no-store",
                "X-Content-Type-Options": "nosniff",
            },
        )


class RT4KScreenshotView(HomeAssistantView):
    """The small copy of an RT4K's screenshot, for the panel (signed paths work)."""

    url = SCREENSHOT_URL
    name = "api:rt4k_hd15:screenshot"
    requires_auth = True

    async def get(self, request: web.Request, entry_id: str) -> web.Response:
        """The PNG; the address's query (a version number) only keeps caches apart."""
        _require_admin(request)
        hass: HomeAssistant = request.app[KEY_HASS]
        try:
            manager = get_manager(hass, entry_id)
        except ValueError as err:
            return self.json_message(str(err), HTTPStatus.NOT_FOUND)
        shot = manager.shot_partial or manager.screenshot
        if shot is None:
            return self.json_message("No screenshot yet", HTTPStatus.NOT_FOUND)
        return web.Response(
            body=shot.png,
            content_type="image/png",
            headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"},
        )


class RT4KUploadView(HomeAssistantView):
    """Take files from the browser and queue uploads to the RT4K."""

    url = UPLOAD_URL
    name = "api:rt4k_hd15:upload"
    requires_auth = True

    async def post(self, request: web.Request) -> web.Response:
        """Multipart form: entry_id, folder, overwrite, then per file a name field and the file."""
        _require_admin(request)
        hass: HomeAssistant = request.app[KEY_HASS]
        fields: dict[str, str] = {}
        files: list[tuple[str, bytes]] = []
        total = 0
        # A "name" field names the file part that follows it. Clients encode the
        # filename parameter of a part in different ways, a form field is plain UTF-8.
        next_name: str | None = None
        try:
            reader = await request.multipart()
            while (part := await reader.next()) is not None:
                if not isinstance(part, BodyPartReader):
                    continue
                if part.filename is None:
                    value = (await part.read(decode=True)).decode("utf-8")
                    if part.name == "name":
                        next_name = value
                    else:
                        fields[part.name or ""] = value
                    continue
                chunks = bytearray()
                while chunk := await part.read_chunk(256 * 1024):
                    chunks += chunk
                    total += len(chunk)
                    if total > MAX_UPLOAD_BYTES:
                        return self.json_message(
                            "Upload is larger than 256 MB", HTTPStatus.REQUEST_ENTITY_TOO_LARGE
                        )
                files.append((next_name or part.filename, bytes(chunks)))
                next_name = None
        except (ValueError, UnicodeDecodeError) as err:
            return self.json_message(f"Bad upload: {err}", HTTPStatus.BAD_REQUEST)
        if not files:
            return self.json_message("No files in the upload", HTTPStatus.BAD_REQUEST)
        try:
            manager = get_manager(hass, fields.get("entry_id") or None)
            folder = normalize_path(fields.get("folder", "/"))
            overwrite = fields.get("overwrite", "false").lower() in ("1", "true", "yes", "on")
            jobs: list[dict[str, Any]] = []
            for name, data in files:
                # browsers send a bare name; drop any folder part defensively
                clean = name.replace("\\", "/").rsplit("/", 1)[-1]
                job = manager.async_start_upload(
                    join_path(folder, clean), data, overwrite=overwrite
                )
                jobs.append({"job_id": job.id, "path": job.path})
        except (ValueError, RT4KError) as err:
            return self.json_message(str(err), HTTPStatus.BAD_REQUEST)
        return self.json({"jobs": jobs})


@callback
def async_register_views(hass: HomeAssistant) -> None:
    """Register the views."""
    hass.http.register_view(RT4KDownloadView())
    hass.http.register_view(RT4KScreenshotView())
    hass.http.register_view(RT4KUploadView())
