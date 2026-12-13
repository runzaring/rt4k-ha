"""Download names: what browsers and the Home Assistant Android app make of them."""

from __future__ import annotations

import re
from urllib.parse import quote, unquote

import pkgstub  # noqa: F401
import pytest

from rt4k_hd15.download import content_disposition, content_type

# Android's MimeTypeMap, for the types these tests meet
_EXT_TO_TYPE = {"png": "image/png", "zip": "application/zip", "txt": "text/plain", "bin": None}
_TYPE_TO_EXT = {"image/png": "png", "application/zip": "zip", "text/plain": "txt"}
_ANDROID_CD = re.compile(r'attachment;\s*filename\s*=\s*("?)([^"]*)\1\s*$', re.IGNORECASE)


def android_guess_file_name(url: str, disposition: str | None, mimetype: str | None) -> str:
    """android.webkit.URLUtil.guessFileName, as the Home Assistant Android app calls it."""
    filename = None
    if disposition is not None:
        match = _ANDROID_CD.search(disposition)
        if match:
            filename = match.group(2).rsplit("/", 1)[-1]
    if filename is None:
        decoded = unquote(url)
        query = decoded.find("?")
        if query > 0:
            decoded = decoded[:query]
        if not decoded.endswith("/"):
            filename = decoded.rsplit("/", 1)[-1]
    if not filename:
        filename = "downloadfile"
    extension = None
    dot = filename.find(".")
    if dot < 0:
        if mimetype is not None and mimetype in _TYPE_TO_EXT:
            extension = "." + _TYPE_TO_EXT[mimetype]
        if extension is None:
            extension = ".bin"
        return filename + extension
    if mimetype is not None:
        from_ext = _EXT_TO_TYPE.get(filename[filename.rfind(".") + 1 :].lower())
        if from_ext is not None and from_ext != mimetype:
            extension = _TYPE_TO_EXT.get(mimetype)
            extension = "." + extension if extension else None
    if extension is None:
        extension = filename[dot:]
    return filename[:dot] + extension


def panel_url(job_id: str, name: str) -> str:
    """The address the panel opens: rt4k-files-panel.js _saveDownload."""
    tail = re.sub(r"[^\w .()-]", "_", name)
    return (
        f"https://ha.example/api/rt4k_hd15/download/{job_id}/{quote(tail, safe='()')}"
        "?entry_id=abc&authSig=xyz"
    )


JOB = "0f6c2d9e8b7a4c1d9e2f3a4b5c6d7e8f"


def test_old_header_gave_android_the_job_id() -> None:
    """What 0.4.0 did: the header ended in filename*, so Android used the address."""
    old = "attachment; filename=\"SNES 240p.rt4\"; filename*=UTF-8''SNES%20240p.rt4"
    url = f"https://ha.example/api/rt4k_hd15/download/{JOB}?entry_id=abc&authSig=xyz"
    assert android_guess_file_name(url, old, "application/octet-stream") == f"{JOB}.bin"


@pytest.mark.parametrize(
    "name",
    [
        "SNES 240p.rt4",
        "MENU.rt4",
        "N64 (Smooth).rt4",
        "Genesis 1.5x.rt4",
        "Pokémon Stadium.rt4",
        'say "hi".rt4',
        "snap 0.png",
        "Consoles.zip",
        "notes.txt",
        "rt4kup.bin",
    ],
)
def test_android_keeps_the_name(name: str) -> None:
    """The header or, failing that, the address gives Android the real name."""
    got = android_guess_file_name(
        panel_url(JOB, name), content_disposition(name), content_type(name)
    )
    expected = name if '"' not in name else name.replace('"', "_")
    assert got == expected


def test_plain_header_when_the_name_allows() -> None:
    assert content_disposition("SNES 240p.rt4") == 'attachment; filename="SNES 240p.rt4"'
    assert content_disposition("N64 (Smooth) [JP].rt4") == (
        'attachment; filename="N64 (Smooth) [JP].rt4"'
    )
    assert content_disposition(None) == 'attachment; filename="download.bin"'


def test_header_for_other_names() -> None:
    assert content_disposition("Pokémon.rt4") == (
        "attachment; filename=\"Pok_mon.rt4\"; filename*=UTF-8''Pok%C3%A9mon.rt4"
    )
    assert content_disposition('a"b\\c.rt4') == (
        "attachment; filename=\"a_b_c.rt4\"; filename*=UTF-8''a%22b%5Cc.rt4"
    )


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("SNES 240p.rt4", "application/octet-stream"),
        ("Consoles.zip", "application/zip"),
        ("snap 0.png", "image/png"),
        ("notes.txt", "text/plain"),
        ("rt4kup.bin", "application/octet-stream"),
        ("page.html", "application/octet-stream"),
        ("logo.svg", "application/octet-stream"),
        ("backup.tar.gz", "application/octet-stream"),
        (None, "application/octet-stream"),
    ],
)
def test_content_type(name: str | None, expected: str) -> None:
    assert content_type(name) == expected
