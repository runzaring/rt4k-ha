"""Tests for the firmware page reader, package handling and the fwup commands."""

from __future__ import annotations

import asyncio
import io
import os
from pathlib import Path
import zipfile

import pytest

import pkgstub  # noqa: F401
from fake_rt4k import FakeRT4K
from rt4k_hd15.client import (
    RT4KClient,
    RT4KCommandError,
    RT4KTimeout,
    RT4KUnsupported,
    _ends_fwup_check,
    _is_fwup_line,
)
from rt4k_hd15.firmware import (
    MIN_INSTALL_VERSION,
    FirmwareError,
    download_urls,
    find_release,
    is_newer,
    latest_release,
    model_key,
    parse_firmware_page,
    plan_install,
    raw_url,
    read_package,
    release_notes,
    release_summary,
    releases_since,
    same_version,
    staged_version,
    version_tuple,
)
from sim_link import SimLink

BASE = "https://retrotink-llc.github.io/firmware/4k-experimental.html"
SHA_A = "A" * 64
SHA_B = "b" * 64
SHA_C = "c" * 64

# Laid out as GitHub Pages renders RetroTINK's page (kramdown, GFM), with made-up builds.
PAGE = f"""<!doctype html>
<html lang="en-US"><head><meta charset="utf-8"><title>Firmware</title>
<script>var x = "<h2>Version 9.9.9 (2030-01-01)</h2>";</script></head>
<body><div class="wrapper"><section>
<div id="title"><h1><a href="/firmware/">RetroTINK Firmware Repository</a></h1><hr></div>
<h1 align="center">RetroTINK-4K / 6X Experimental Firmware</h1>
<h2 id="the-firmware">THE FIRMWARE CONTAINED IN THIS DIRECTORY IS PRE-RELEASE.</h2>
<h2 id="instructions">Instructions</h2>
<ol><li>Power off your RetroTINK-4K and remove the SD card.</li></ol>

<h2 id="version-210-2027-02-03">Version 2.1.0 (2027-02-03)</h2>

<h3 id="download"><a href="https://cdn.jsdelivr.net/gh/retrotink-llc/firmware@main/RetroTINK-4K/Experimental/rt4k_2100.zip">Download</a></h3>
<p>CRC-32: <code class="language-plaintext highlighter-rouge">E4DC4C7F</code><br />
SHA-256: <code class="language-plaintext highlighter-rouge">{SHA_A}</code></p>

<h3 id="changelog">Changelog:</h3>
<ul>
  <li>Added <strong>Spatial Soft</strong> masks for <em>aperture grille</em> CRTs</li>
  <li>Fixed rt4k_config.txt parsing, see <a href="https://example.com/notes">the notes</a> and https://github.com/Example/Main_Thing/issues
    <ul>
      <li>Nested detail with <code>baud 115200</code></li>
    </ul>
  </li>
  <li>- a line that starts like a list
 - AUX1 - vertical trim only</li>
  <li>1080p -&gt; 1440p120 &lt;works&gt; now ~40 s *fast*</li>
</ul>

<p><br /></p>

<h2 id="version-209-2027-01-20">Version 2.0.9 (2027-01-20)</h2>

<h3 id="download-1"><a href="RetroTINK-4K/Experimental/rt4k_2090.zip">Download</a></h3>
<p>CRC-32: <code>12345678</code><br />
SHA-256: <code>{SHA_B}</code></p>

<h3 id="changelog-1">Changelog:</h3>
<ul>
  <li>Second build</li>
</ul>

<h2 id="version-208-2027-01-10">Version 2.0.8 (2027-01-10)</h2>
<h3 id="download-2"><a href="https://example.com/rt4k_2080.zip">Download</a></h3>
<p>No checksum given for this one.</p>

<h2 id="version-207-2027-01-01">Version 2.0.7 (2027-01-01)</h2>
<h3><a href="https://github.com/RetroTINK-LLC/firmware/raw/abc/RetroTINK-4K/Experimental/rt4k_2070.zip">Download</a></h3>
<p>SHA-256: <code>{SHA_C}</code></p>
<h3>Changelog:</h3>
<ol><li>Numbered item</li><li>Another</li></ol>
</section></div></body></html>
"""


def test_reads_builds_in_page_order() -> None:
    releases = parse_firmware_page(PAGE, BASE)
    assert [r.version for r in releases] == ["2.1.0", "2.0.9", "2.0.7"]  # 2.0.8 has no SHA-256
    newest = releases[0]
    assert newest.date == "2027-02-03"
    assert newest.sha256 == "a" * 64
    assert newest.crc32 == "E4DC4C7F"
    assert newest.anchor == "version-210-2027-02-03"
    assert newest.url.startswith("https://cdn.jsdelivr.net/gh/retrotink-llc/firmware@main/")
    # a relative link is resolved against the page
    assert releases[1].url == (
        "https://retrotink-llc.github.io/firmware/RetroTINK-4K/Experimental/rt4k_2090.zip"
    )
    assert releases[1].crc32 == "12345678"
    assert releases[2].crc32 is None
    assert latest_release(releases) is newest


def test_changelog_markdown() -> None:
    notes = parse_firmware_page(PAGE, BASE)[0].notes
    lines = notes.split("\n")
    assert lines[0] == "- Added **Spatial Soft** masks for *aperture grille* CRTs"
    assert lines[1] == (
        "- Fixed rt4k\\_config.txt parsing, see [the notes](https://example.com/notes) "
        "and https://github.com/Example/Main_Thing/issues"
    )
    assert lines[2] == "  - Nested detail with `baud 115200`"
    # source line breaks are spaces, as in a browser; a leading "-" is not a new list
    assert lines[3] == "- \\- a line that starts like a list - AUX1 - vertical trim only"
    assert lines[4] == "- 1080p -> 1440p120 \\<works> now \\~40 s \\*fast\\*"
    assert len(lines) == 5
    assert parse_firmware_page(PAGE, BASE)[2].notes == "1. Numbered item\n2. Another"


def test_summary_items_and_limits() -> None:
    releases = parse_firmware_page(PAGE, BASE)
    assert releases[0].items[0] == "Added Spatial Soft masks for aperture grille CRTs"
    summary = release_summary(releases[0])
    assert summary is not None and len(summary) <= 255
    assert summary.startswith("Added Spatial Soft masks for aperture grille CRTs.")
    long = releases[0].__class__(
        version="1", date=None, url="u", sha256="s", crc32=None, notes="", items=("word " * 100,)
    )
    cut = release_summary(long)
    assert cut is not None and len(cut) <= 255 and cut.endswith("…")


def test_notes_between_installed_and_latest() -> None:
    releases = parse_firmware_page(PAGE, BASE)
    assert [r.version for r in releases_since(releases, "2.0.7")] == ["2.1.0", "2.0.9"]
    notes = release_notes(releases, "2.0.7", "2.1.0")
    assert notes is not None
    assert notes.index("### 2.1.0 (2027-02-03)") < notes.index("### 2.0.9 (2027-01-20)")
    assert "Numbered item" not in notes
    # up to date: the installed build's own changelog
    assert release_notes(releases, "2.1.0").startswith("### 2.1.0 (2027-02-03)")
    # unknown installed version: only the newest
    assert "2.0.9" not in release_notes(releases, None)
    # a limit names what was left out
    clipped = release_notes(releases, "1.0.0", limit=1, page_url=BASE)
    assert "### 2.0.9" not in clipped and "2 older builds are also newer" in clipped


def test_newest_is_the_highest_number() -> None:
    releases = parse_firmware_page(PAGE, BASE)
    shuffled = [releases[1], releases[0], releases[2]]
    assert latest_release(shuffled).version == "2.1.0"
    assert latest_release([]) is None


def test_page_without_builds() -> None:
    assert parse_firmware_page("<html><body><h2>Nothing here</h2></body></html>") == []
    assert parse_firmware_page("") == []


def test_versions() -> None:
    assert version_tuple("1.99.28") == (1, 99, 28)
    assert same_version("1.99.28", "1.99.28.0")
    assert not same_version("1.99.28", "1.99.26")
    assert not same_version(None, "1.0")
    assert is_newer("1.99.28", "1.99.26")
    assert is_newer("1.99.28", "1.9.6")  # numbers, not text
    assert not is_newer("1.9.6", "1.75.0")
    assert not is_newer("1.99.28", "1.99.28")
    assert MIN_INSTALL_VERSION == (1, 87, 0)


def test_download_urls() -> None:
    release = parse_firmware_page(PAGE, BASE)[0]
    assert download_urls(release) == [
        release.url,
        "https://raw.githubusercontent.com/RetroTINK-LLC/firmware/main/"
        "RetroTINK-4K/Experimental/rt4k_2100.zip",
    ]
    assert raw_url("https://github.com/RetroTINK-LLC/firmware/raw/abc/x.zip") is None
    assert find_release(parse_firmware_page(PAGE, BASE), "2.0.9.0").version == "2.0.9"


REAL_PAGE = os.environ.get("RT4K_FIRMWARE_PAGE_HTML")


@pytest.mark.skipif(not REAL_PAGE, reason="set RT4K_FIRMWARE_PAGE_HTML to a saved copy of the page")
def test_real_page() -> None:
    """A saved or rendered copy of RetroTINK's experimental firmware page."""
    releases = parse_firmware_page(Path(REAL_PAGE).read_text(encoding="utf-8"), BASE)
    assert len(releases) > 100
    assert all(len(r.sha256) == 64 and r.url.endswith(".zip") for r in releases)
    assert all(r.notes for r in releases[:20])
    versions = [version_tuple(r.version) for r in releases[:20]]
    assert versions == sorted(versions, reverse=True)


# ---------------------------------------------------------------- packages


def make_zip(files: dict[str, bytes]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, data in files.items():
            archive.writestr(name, data)
    return buffer.getvalue()


UPDATER = b"\x00\x01RT4K Pro FW Image\x00\x9f1.99.30\x00\xff" + os.urandom(2000)
PACKAGE = {
    "rt4k_199300.rbf": os.urandom(5000),
    "rt4kce_199300.rbf": os.urandom(3000),
    "rt6x_199300.rbf": os.urandom(2900),
    "rt4kup.bin": UPDATER,
    "extras/readme.txt": b"hello",
    "__MACOSX/._rt4kup.bin": b"junk",
    ".DS_Store": b"junk",
}


def test_staged_version() -> None:
    assert staged_version(UPDATER) == "1.99.30"
    assert staged_version(b"\x00no version here 1.2\x00") is None


def test_plan_for_each_model() -> None:
    files = read_package(make_zip(PACKAGE))
    assert sorted(f.name for f in files) == [
        "extras/readme.txt",
        "rt4k_199300.rbf",
        "rt4kce_199300.rbf",
        "rt4kup.bin",
        "rt6x_199300.rbf",
    ]
    pro = plan_install(files, "RT4KPRO")
    assert [f.name for f in pro.files] == ["rt4k_199300.rbf", "extras/readme.txt", "rt4kup.bin"]
    assert pro.files[-1].card_path == "/rt4kup.bin"
    assert pro.folders == ("/extras",)
    assert set(pro.skipped) == {"rt4kce_199300.rbf", "rt6x_199300.rbf"}
    assert pro.staged_version == "1.99.30"
    assert pro.total == 5000 + 5 + len(UPDATER)
    assert [f.name for f in plan_install(files, "RT4KCE").files][0] == "rt4kce_199300.rbf"
    # the 6X CE takes the 6X file when the package has no CE-specific one
    assert [f.name for f in plan_install(files, "RT6XCE").files][0] == "rt6x_199300.rbf"
    # a model this integration does not know gets every bitstream, like a manual install
    unknown = plan_install(files, "RT9000")
    assert len([f for f in unknown.files if f.name.endswith(".rbf")]) == 3
    assert unknown.files[-1].name == "rt4kup.bin"
    assert model_key("RT4KPRO") == "4k" and model_key("RT4K_CE") == "4kce"
    assert model_key("RT6XPRO") == "6x" and model_key(None) is None


def test_bad_packages() -> None:
    with pytest.raises(FirmwareError, match="not a zip"):
        read_package(b"not a zip at all")
    with pytest.raises(FirmwareError, match="no rt4kup.bin"):
        read_package(make_zip({"rt4k_1.rbf": b"x"}))
    with pytest.raises(FirmwareError, match="unsafe"):
        read_package(make_zip({"rt4kup.bin": b"x", "../evil.bin": b"x"}))
    with pytest.raises(FirmwareError, match="unsafe"):
        read_package(make_zip({"rt4kup.bin": b"x", "/abs.bin": b"x"}))
    only_ce = read_package(make_zip({"rt4kup.bin": UPDATER, "rt4kce_199300.rbf": b"x"}))
    with pytest.raises(FirmwareError, match="no firmware image for this RT4K"):
        plan_install(only_ce, "RT4KPRO")


# ---------------------------------------------------------------- fwup


async def make(**kwargs) -> tuple[RT4KClient, FakeRT4K]:
    fake = FakeRT4K(firmware="1.99.28", **kwargs)
    link = SimLink(fake, baudrate=9600)
    client = RT4KClient(link)
    link.attach(client)
    fake.start()
    return client, fake


async def stage(client: RT4KClient) -> None:
    """Copy the package to the card as an install does."""
    plan = plan_install(read_package(make_zip(PACKAGE)), "RT4KPRO")
    for folder in plan.folders:
        await client.mkdir(folder)
    for item in plan.files:
        await client.put_file(item.card_path, item.data)


async def test_fwup_check_and_go() -> None:
    client, fake = await make(flash_seconds=0.3)
    try:
        await stage(client)
        assert "/rt4kce_199300.rbf" not in fake.files
        version, token = await client.firmware_check()
        assert version == "1.99.30"
        assert token == fake.fwup_token
        reply = await client.firmware_go(token)
        assert "flashing" in reply
        await asyncio.sleep(0.5)
        info = await client.query_version()
        assert info.firmware == "1.99.30"
        assert fake.installs == ["1.99.30"]
    finally:
        await fake.stop()


async def test_fwup_check_waits_for_its_answer() -> None:
    """The RT4K reads both files before it answers, and may say something else first."""
    client, fake = await make(fwup_check_note="Reading /rt4kup.bin", fwup_check_seconds=3.0)
    try:
        await stage(client)
        # what 0.3.0 did, and how it failed on a real RT4K: it stopped listening
        # two seconds after the first line
        with pytest.raises(RT4KTimeout, match="did not finish.*Reading /rt4kup.bin"):
            await client.command(
                "fwup check",
                until=lambda line: line.startswith("fwup"),
                first=20.0,
                idle=2.0,
                total=30.0,
                strict=True,
            )
        await asyncio.sleep(1.5)  # its late answer, which the next command drops
        version, token = await client.firmware_check()
        assert version == "1.99.30"
        assert token == fake.fwup_token
    finally:
        await fake.stop()


async def test_fwup_check_gives_up() -> None:
    client, fake = await make(fwup_check_note="Reading /rt4kup.bin", fwup_check_seconds=2.0)
    try:
        await stage(client)
        with pytest.raises(RT4KTimeout, match="did not finish checking.*Reading /rt4kup.bin"):
            await client.firmware_check(timeout=1.0)
        await asyncio.sleep(1.5)
    finally:
        await fake.stop()
    client, fake = await make(fwup_check_seconds=2.0)
    try:
        await stage(client)
        with pytest.raises(RT4KTimeout, match="did not answer 'fwup check'"):
            await client.firmware_check(timeout=1.0)
        await asyncio.sleep(1.5)
    finally:
        await fake.stop()


async def test_fwup_go_without_an_answer() -> None:
    """It restarts straight after fwup go, so its line can be lost: that is not a failure."""
    client, fake = await make(flash_seconds=0.3, fwup_go_silent=True)
    try:
        await stage(client)
        _version, token = await client.firmware_check()
        assert await client.firmware_go(token, timeout=1.0) is None
        await asyncio.sleep(0.5)
        info = await client.query_version()
        assert info.firmware == "1.99.30"
    finally:
        await fake.stop()


def test_fwup_lines() -> None:
    assert _ends_fwup_check("fwup ok version=1.99.28 token=AB12")
    assert _ends_fwup_check("[FW] fwup ok version=1.99.28 token=AB12")
    assert _ends_fwup_check("fwup: ok version=1.99.28 token=AB12")
    assert _ends_fwup_check("fwup fail: no valid /rt4kup.bin")
    assert _ends_fwup_check("fwup err=2 NOSUCH")
    assert not _ends_fwup_check("fwup: checking /rt4k_199280.rbf")
    assert not _ends_fwup_check("Reading /rt4kup.bin")
    assert not _ends_fwup_check("Serial Remote: menu")
    assert _is_fwup_line("[FW] fwup: flashing")
    assert not _is_fwup_line("ver")


async def test_fwup_refusals() -> None:
    client, fake = await make()
    try:
        with pytest.raises(RT4KCommandError, match="refused"):
            await client.firmware_check()  # nothing on the card yet
        fake.add_file("/rt4kup.bin", UPDATER)
        with pytest.raises(RT4KCommandError, match="no bitstream"):
            await client.firmware_check()  # rt4kup.bin without its bitstream
        with pytest.raises(RT4KCommandError, match="did not start"):
            await client.firmware_go("DEADBEEF")
        with pytest.raises(ValueError):
            await client.firmware_go("not hex")
    finally:
        await fake.stop()
    client, fake = await make(supports_fwup=False)
    try:
        with pytest.raises(RT4KUnsupported):
            await client.firmware_check()
    finally:
        await fake.stop()
