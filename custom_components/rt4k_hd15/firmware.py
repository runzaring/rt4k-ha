"""RetroTINK firmware: the firmware pages, their packages, and what goes on the card.

RetroTINK lists its builds on two pages of the same layout, one for
experimental builds and one for release builds: a "Version <v> (<date>)"
heading, a Download link to a zip, the zip's CRC-32 and SHA-256, and a
"Changelog:" list. This module reads such a page, turns each changelog into
Markdown for Home Assistant's release notes, and picks the files of a package
that the RT4K needs.

The install itself (upload, then ``fwup check`` and ``fwup go``) follows what
Cruller and retrotink-skill do; see the project's serial reference.

No Home Assistant imports, so it can be tested on its own.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from html.parser import HTMLParser
import io
import os
import re
from urllib.parse import urljoin, urlsplit
import zipfile

from .client import parse_version

DEFAULT_FIRMWARE_PAGE_URL = "https://retrotink-llc.github.io/firmware/4k-experimental.html"
DEFAULT_RELEASE_PAGE_URL = "https://retrotink-llc.github.io/firmware/4k.html"
# For development only: point Home Assistant at local copies of the pages.
FIRMWARE_PAGE_URL = os.environ.get("RT4K_HD15_FIRMWARE_PAGE") or DEFAULT_FIRMWARE_PAGE_URL
RELEASE_PAGE_URL = os.environ.get("RT4K_HD15_RELEASE_PAGE") or DEFAULT_RELEASE_PAGE_URL
RAW_BASE_URL = "https://raw.githubusercontent.com/RetroTINK-LLC/firmware/main/"

# Oldest build Home Assistant will install on request: the serial installer was
# first seen working on 1.87.0 (Cruller), and an older build may not have it,
# which would leave the RT4K unable to update itself over serial again.
MIN_INSTALL_VERSION = (1, 87, 0)

MAX_PAGE_BYTES = 8 * 1024 * 1024
MAX_PACKAGE_BYTES = 64 * 1024 * 1024
MAX_PACKAGE_FILES = 64
UPDATER_NAME = "rt4kup.bin"

# One bitstream per model in every package (retrotink-skill, Cruller); the 6X CE
# would take an rt6xce_ file if a package ever had one, else the 6X file.
_BITSTREAMS = {
    "4k": ("rt4k_",),
    "4kce": ("rt4kce_",),
    "6x": ("rt6x_",),
    "6xce": ("rt6xce_", "rt6x_"),
}

_HEADING_RE = re.compile(r"^Version\s+(\d[0-9A-Za-z.\-]*)\s*(?:\(([^)]*)\))?\s*$")
_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_SHA_RE = re.compile(r"SHA-?256:?\s*([0-9a-fA-F]{64})\b")
_CRC_RE = re.compile(r"CRC-?32:?\s*([0-9a-fA-F]{8})\b")
_WS_RE = re.compile(r"[ \t\n\r\f]+")
_MD_SPECIAL_RE = re.compile(r"([\\`*_\[\]<~])")
_URL_RE = re.compile(r"(https?://[^\s<>\"'`]+[^\s<>\"'`.,;:!?)\]])")
_BLOCK_START_RE = re.compile(r"^([#>+=|-])|^(\d+)([.)])")
_VERSION_IN_BINARY_RE = re.compile(rb"[\x20-\x7e]+")
_STAGED_VERSION_RE = re.compile(r"\d+(?:\.\d+){2,}[A-Za-z]?")


class FirmwareError(Exception):
    """The page or a package is not what it should be."""


def page_url(channel: str) -> str:
    """The page of a channel: 'release', or anything else for the experimental page."""
    return RELEASE_PAGE_URL if channel == "release" else FIRMWARE_PAGE_URL


# ---------------------------------------------------------------- versions


def version_tuple(version: str | None) -> tuple[int, ...]:
    """'1.99.28' -> (1, 99, 28), without trailing zeros, so 1.99.28.0 equals 1.99.28."""
    parts = list(parse_version(version))
    while parts and parts[-1] == 0:
        parts.pop()
    return tuple(parts)


def same_version(first: str | None, second: str | None) -> bool:
    """Whether two version strings name the same build."""
    if not first or not second:
        return False
    if first.strip().lower() == second.strip().lower():
        return True
    return bool(version_tuple(first)) and version_tuple(first) == version_tuple(second)


def is_newer(candidate: str, installed: str) -> bool:
    """Whether candidate is a later build than installed, compared number by number."""
    new, old = version_tuple(candidate), version_tuple(installed)
    if new and old:
        return new > old
    return candidate.strip().lower() != installed.strip().lower()


# ---------------------------------------------------------------- the page


@dataclass(frozen=True, slots=True)
class FirmwareRelease:
    """One build on the firmware page."""

    version: str
    date: str | None
    url: str
    sha256: str
    crc32: str | None
    notes: str
    items: tuple[str, ...] = field(default=())
    anchor: str | None = None

    @property
    def heading(self) -> str:
        """'1.99.28 (2026-12-09)'."""
        return f"{self.version} ({self.date})" if self.date else self.version


@dataclass(slots=True)
class _Node:
    tag: str
    attrs: dict[str, str]
    children: list[_Node | str] = field(default_factory=list)


_VOID = {"br", "hr", "img", "input", "meta", "link", "wbr", "source", "area", "col", "base"}
_BLOCK = {
    "p",
    "div",
    "section",
    "article",
    "blockquote",
    "pre",
    "table",
    "thead",
    "tbody",
    "tr",
    "td",
    "th",
    "dl",
    "dt",
    "dd",
    "figure",
    "details",
    "summary",
    "h1",
    "h2",
    "h3",
    "h4",
    "h5",
    "h6",
}
_HEADINGS = {"h1", "h2", "h3", "h4", "h5", "h6"}
_SKIP = {"script", "style", "template", "noscript", "head", "title", "svg", "button", "form"}


class _TreeBuilder(HTMLParser):
    """A small, forgiving DOM: enough for headings, paragraphs, lists and links."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.root = _Node("root", {})
        self._stack: list[_Node] = [self.root]

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        node = _Node(tag, {key: value or "" for key, value in attrs})
        if tag in ("li", "p") or tag in _HEADINGS:
            self._close_open(tag)
        self._stack[-1].children.append(node)
        if tag not in _VOID:
            self._stack.append(node)

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self._stack[-1].children.append(_Node(tag, {key: value or "" for key, value in attrs}))

    def handle_endtag(self, tag: str) -> None:
        for index in range(len(self._stack) - 1, 0, -1):
            if self._stack[index].tag == tag:
                del self._stack[index:]
                return

    def handle_data(self, data: str) -> None:
        self._stack[-1].children.append(data)

    def _close_open(self, tag: str) -> None:
        """An unclosed <p> or <li> ends where the next one starts (HTML's own rule)."""
        closers = {"p"} if tag != "li" else {"p", "li"}
        if tag in _HEADINGS:
            closers = {"p"}
        for index in range(len(self._stack) - 1, 0, -1):
            current = self._stack[index].tag
            if current in ("ul", "ol", "div", "section", "body", "td"):
                return
            if current in closers:
                del self._stack[index:]
                return


def _text(node: _Node | str) -> str:
    if isinstance(node, str):
        return node
    if node.tag in _SKIP:
        return ""
    if node.tag == "br":
        return "\n"
    return "".join(_text(child) for child in node.children)


def _clean(text: str) -> str:
    return _WS_RE.sub(" ", text).strip()


def _escape(text: str) -> str:
    """Escape Markdown's special characters, but not inside bare links (GFM links them as typed)."""
    parts = _URL_RE.split(text)
    return "".join(
        part if index % 2 else _MD_SPECIAL_RE.sub(r"\\\1", part) for index, part in enumerate(parts)
    )


def _escape_block_start(line: str) -> str:
    match = _BLOCK_START_RE.match(line)
    if match is None:
        return line
    if match.group(1) is not None:
        return "\\" + line
    digits = match.group(2)
    return f"{digits}\\{line[len(digits):]}"


class _Markdown:
    """Turns a changelog's HTML into Markdown and into plain-text items."""

    def __init__(self, base_url: str) -> None:
        self.base_url = base_url

    def inline(self, node: _Node | str) -> str:
        if isinstance(node, str):
            # source line breaks are only spaces; <br> is the one real break
            return _escape(_WS_RE.sub(" ", node))
        tag = node.tag
        if tag in _SKIP or tag == "img":
            return ""
        if tag == "br":
            return "\n"
        if tag == "code":
            code = _clean(_text(node))
            if not code:
                return ""
            fence = "``" if "`" in code else "`"
            pad = " " if fence == "``" else ""
            return f"{fence}{pad}{code}{pad}{fence}"
        inner = "".join(self.inline(child) for child in node.children)
        if tag in ("strong", "b"):
            return f"**{inner.strip()}**" if inner.strip() else ""
        if tag in ("em", "i"):
            return f"*{inner.strip()}*" if inner.strip() else ""
        if tag in ("del", "s", "strike"):
            return f"~~{inner.strip()}~~" if inner.strip() else ""
        if tag == "a":
            href = node.attrs.get("href", "").strip()
            label = _clean(inner)
            if href and not href.startswith(("#", "javascript:", "data:")):
                href = urljoin(self.base_url, href)
                if not label or _clean(_text(node)) == href:
                    return f"<{href}>"
                return f"[{label}]({href})"
            return inner
        return inner

    def blocks(self, children: list[_Node | str]) -> list[str]:
        """Lines of Markdown for a run of nodes; blocks separated by blank lines."""
        out: list[list[str]] = []
        inline: list[str] = []

        def flush() -> None:
            text = "".join(inline)
            inline.clear()
            lines = [_clean(part) for part in text.split("\n")]
            lines = [_escape_block_start(line) for line in lines if line]
            if lines:
                # a <br> inside a paragraph: Markdown's hard break (two trailing spaces)
                out.append([line + "  " for line in lines[:-1]] + lines[-1:])

        for child in children:
            if isinstance(child, str) or (child.tag not in _BLOCK and child.tag not in ("ul", "ol", "hr")):
                inline.append(self.inline(child))
                continue
            flush()
            if child.tag in _SKIP:
                continue
            if child.tag in ("ul", "ol"):
                lines = self.list(child)
            elif child.tag == "hr":
                lines = []
            elif child.tag in _HEADINGS:
                title = _clean(self.inline(_Node("span", {}, child.children)))
                lines = [f"**{title}**"] if title else []
            elif child.tag == "pre":
                code = _text(child).strip("\n")
                lines = ["```", *code.split("\n"), "```"] if code.strip() else []
            else:
                lines = self.blocks(child.children)
            if lines:
                out.append(lines)
        flush()
        joined: list[str] = []
        for block in out:
            if joined:
                joined.append("")
            joined.extend(block)
        return joined

    def list(self, node: _Node) -> list[str]:
        ordered = node.tag == "ol"
        try:
            number = int(node.attrs.get("start", "1"))
        except ValueError:
            number = 1
        lines: list[str] = []
        for child in node.children:
            if isinstance(child, str) or child.tag != "li":
                continue
            marker = f"{number}." if ordered else "-"
            number += 1
            body = [line for line in self.blocks(child.children)]
            # a tight list: no blank lines inside an item
            body = [line for line in body if line != ""]
            if not body:
                continue
            pad = " " * (len(marker) + 1)
            lines.append(f"{marker} {body[0]}")
            lines.extend(f"{pad}{line}" for line in body[1:])
        return lines

    def items(self, children: list[_Node | str]) -> list[str]:
        """Plain text of each top-level list item (or paragraph), for short summaries."""
        found: list[str] = []
        for child in children:
            if isinstance(child, str):
                text = _clean(child)
                if text:
                    found.append(text)
                continue
            if child.tag in ("ul", "ol"):
                for item in child.children:
                    if isinstance(item, _Node) and item.tag == "li":
                        # the item's own text, without its nested lists
                        own = [c for c in item.children if not (isinstance(c, _Node) and c.tag in ("ul", "ol"))]
                        text = _clean("".join(_text(c) for c in own))
                        if text:
                            found.append(text)
            elif child.tag not in _SKIP:
                text = _clean(_text(child))
                if text:
                    found.append(text)
        return found


def _flatten(node: _Node) -> list[_Node | str]:
    """The page's nodes in document order, with each heading kept whole.

    Headings and their following siblings can sit in any wrapper (a <section>,
    a theme's <div>), so the page is read as one run of blocks.
    """
    out: list[_Node | str] = []
    for child in node.children:
        if isinstance(child, str):
            out.append(child)
        elif child.tag in _HEADINGS or child.tag in ("ul", "ol", "p", "pre", "table", "hr", "blockquote"):
            out.append(child)
        elif child.tag in _SKIP:
            continue
        elif child.tag in ("div", "section", "article", "main", "body", "html", "header", "footer"):
            out.extend(_flatten(child))
        else:
            out.append(child)
    return out


def _first_zip_link(nodes: list[_Node | str], base_url: str) -> str | None:
    pending: list[_Node | str] = list(nodes)
    while pending:
        node = pending.pop(0)
        if isinstance(node, str):
            continue
        if node.tag == "a":
            href = node.attrs.get("href", "").strip()
            if href and urlsplit(href).path.lower().endswith(".zip"):
                return urljoin(base_url, href)
        pending[0:0] = node.children
    return None


def parse_firmware_page(page: str, base_url: str = FIRMWARE_PAGE_URL) -> list[FirmwareRelease]:
    """Every build on the page, newest first as the page lists them.

    A build without a zip link or a SHA-256 is left out: nothing could be
    checked against it.
    """
    builder = _TreeBuilder()
    builder.feed(page)
    builder.close()
    nodes = _flatten(builder.root)
    markdown = _Markdown(base_url)

    releases: list[FirmwareRelease] = []
    seen: set[str] = set()
    starts = [
        index
        for index, node in enumerate(nodes)
        if isinstance(node, _Node) and node.tag == "h2"
    ]
    for position, start in enumerate(starts):
        heading = nodes[start]
        assert isinstance(heading, _Node)
        match = _HEADING_RE.match(_clean(_text(heading)))
        if match is None:
            continue
        version = match.group(1)
        date = (match.group(2) or "").strip()
        end = starts[position + 1] if position + 1 < len(starts) else len(nodes)
        section = nodes[start + 1 : end]

        changelog_at = None
        for index, node in enumerate(section):
            if (
                isinstance(node, _Node)
                and node.tag in _HEADINGS | {"p"}
                and _clean(_text(node)).lower().rstrip(":").strip() in ("changelog", "changes", "change log")
            ):
                changelog_at = index
                break
        head = section if changelog_at is None else section[:changelog_at]
        body = [] if changelog_at is None else section[changelog_at + 1 :]

        url = _first_zip_link(head, base_url) or _first_zip_link(section, base_url)
        head_text = " ".join(_clean(_text(node)) for node in head)
        sha = _SHA_RE.search(head_text) or _SHA_RE.search(" ".join(_text(n) for n in section))
        crc = _CRC_RE.search(head_text)
        if url is None or sha is None or version in seen:
            continue
        seen.add(version)
        releases.append(
            FirmwareRelease(
                version=version,
                date=date if _DATE_RE.match(date) else None,
                url=url,
                sha256=sha.group(1).lower(),
                crc32=crc.group(1).upper() if crc else None,
                notes="\n".join(markdown.blocks(body)).strip(),
                items=tuple(markdown.items(body)),
                anchor=heading.attrs.get("id") or None,
            )
        )
    return releases


def latest_release(releases: list[FirmwareRelease]) -> FirmwareRelease | None:
    """The newest build on the page: the highest version number.

    The page lists builds newest first, so this is normally the first one; going
    by the number keeps it right if a build is ever listed out of order. Of two
    builds with the same number, the one listed first wins.
    """
    newest: FirmwareRelease | None = None
    for release in releases:
        if newest is None or version_tuple(release.version) > version_tuple(newest.version):
            newest = release
    return newest


def find_release(releases: list[FirmwareRelease], version: str) -> FirmwareRelease | None:
    """The build with this version, if the page has it."""
    for release in releases:
        if same_version(release.version, version):
            return release
    return None


def releases_since(
    releases: list[FirmwareRelease], installed: str | None, target: str | None = None
) -> list[FirmwareRelease]:
    """Builds newer than installed, up to and including target, newest first."""
    if target is not None:
        found = find_release(releases, target)
        if found is None:
            return []
        start = releases.index(found)
    else:
        start = 0
    chosen: list[FirmwareRelease] = []
    for release in releases[start:]:
        if installed and (same_version(release.version, installed) or not is_newer(release.version, installed)):
            break
        chosen.append(release)
        if not installed:
            break
    return chosen


def release_notes(
    releases: list[FirmwareRelease],
    installed: str | None,
    target: str | None = None,
    *,
    limit: int = 20,
    page_url: str = FIRMWARE_PAGE_URL,
) -> str | None:
    """Markdown of every changelog between installed and target, newest first."""
    chosen = releases_since(releases, installed, target)
    if not chosen:
        found = find_release(releases, target) if target else latest_release(releases)
        chosen = [found] if found else []
    if not chosen:
        return None
    parts: list[str] = []
    for release in chosen[:limit]:
        notes = release.notes or "No changelog was given for this build."
        parts.append(f"### {release.heading}\n\n{notes}")
    if len(chosen) > limit:
        rest = len(chosen) - limit
        parts.append(
            f"{rest} older {'build is' if rest == 1 else 'builds are'} also newer than the "
            f"installed firmware. Their changelogs are on [RetroTINK's firmware page]({page_url})."
        )
    return "\n\n".join(parts)


def release_summary(release: FirmwareRelease | None, *, limit: int = 255) -> str | None:
    """A plain-text start of a changelog that fits Home Assistant's 255 characters."""
    if release is None or not release.items:
        return None
    text = ""
    for item in release.items:
        candidate = f"{text} {item}".strip() if text else item
        if not candidate.endswith((".", "!", "?", ":")):
            candidate += "."
        if len(candidate) > limit:
            break
        text = candidate
    if not text:
        first = release.items[0]
        cut = first[: limit - 1].rsplit(" ", 1)[0].rstrip(",;:")
        text = cut + "…"
    return text


def raw_url(url: str) -> str | None:
    """The raw.githubusercontent.com address of a jsDelivr link to RetroTINK's repository."""
    match = re.search(r"cdn\.jsdelivr\.net/gh/retrotink-llc/firmware@main/(.+)$", url, re.IGNORECASE)
    if match is None:
        return None
    return RAW_BASE_URL + match.group(1)


def download_urls(release: FirmwareRelease) -> list[str]:
    """Where to fetch a build from: the page's link, then GitHub itself for jsDelivr links."""
    urls = [release.url]
    fallback = raw_url(release.url)
    if fallback and fallback not in urls:
        urls.append(fallback)
    return urls


# ---------------------------------------------------------------- packages


@dataclass(frozen=True, slots=True)
class PackageFile:
    """A file of a firmware package and where it goes on the card."""

    name: str
    data: bytes

    @property
    def card_path(self) -> str:
        """Absolute path on the SD card: packages are extracted to the card's root."""
        return "/" + self.name

    @property
    def size(self) -> int:
        """Bytes."""
        return len(self.data)


@dataclass(frozen=True, slots=True)
class FirmwarePlan:
    """What an install puts on the card, in order."""

    files: tuple[PackageFile, ...]
    folders: tuple[str, ...]
    skipped: tuple[str, ...]
    staged_version: str | None

    @property
    def total(self) -> int:
        """Bytes to upload."""
        return sum(item.size for item in self.files)


def model_key(model: str | None) -> str | None:
    """'RT4KPRO' -> '4k', 'RT4KCE' -> '4kce', 'RT6XPRO' -> '6x', 'RT6XCE' -> '6xce'."""
    if not model:
        return None
    flat = re.sub(r"[^A-Z0-9]", "", model.upper())
    if "6X" in flat:
        return "6xce" if "CE" in flat else "6x"
    if "4K" in flat:
        return "4kce" if "CE" in flat else "4k"
    return None


def staged_version(updater: bytes) -> str | None:
    """The version rt4kup.bin installs: its first 'x.y.z' text (as retrotink-skill reads it)."""
    for match in _VERSION_IN_BINARY_RE.finditer(updater):
        text = match.group().decode("ascii")
        if _STAGED_VERSION_RE.fullmatch(text):
            return text
    return None


def _safe_name(name: str) -> str | None:
    """A zip member's path as it goes on the card, or None to leave it out."""
    if "\\" in name or "\x00" in name or name.startswith("/") or re.match(r"^[A-Za-z]:", name):
        raise FirmwareError(f"The package has a file with an unsafe name: {name!r}")
    parts = [part for part in name.split("/") if part not in ("", ".")]
    if any(part == ".." for part in parts):
        raise FirmwareError(f"The package has a file with an unsafe name: {name!r}")
    if not parts or parts[0] == "__MACOSX" or any(part.startswith(".") for part in parts):
        return None  # folders, macOS leftovers and hidden files (the RT4K ignores them)
    return "/".join(parts)


def read_package(data: bytes) -> list[PackageFile]:
    """Every file in a firmware zip, checked against the zip's own CRCs."""
    try:
        archive = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile as err:
        raise FirmwareError("The download is not a zip file") from err
    with archive:
        members = [info for info in archive.infolist() if not info.is_dir()]
        if len(members) > MAX_PACKAGE_FILES:
            raise FirmwareError(f"The package has {len(members)} files; that is too many")
        if sum(info.file_size for info in members) > MAX_PACKAGE_BYTES:
            raise FirmwareError("The package unpacks to more than 64 MB")
        files: list[PackageFile] = []
        names: set[str] = set()
        for info in members:
            name = _safe_name(info.filename)
            if name is None:
                continue
            if name.lower() in names:
                raise FirmwareError(f"The package has {name} twice")
            names.add(name.lower())
            try:
                content = archive.read(info)
            except (zipfile.BadZipFile, NotImplementedError, OSError) as err:
                raise FirmwareError(f"Cannot unpack {name}: {err}") from err
            files.append(PackageFile(name=name, data=content))
    if not any(item.name.lower() == UPDATER_NAME for item in files):
        raise FirmwareError("The package has no rt4kup.bin at its top level")
    return files


def plan_install(files: list[PackageFile], model: str | None) -> FirmwarePlan:
    """The files for this model, folders first and rt4kup.bin last.

    Like extracting the zip to the card, but without the other models'
    bitstreams (.rbf files), which only cost transfer time. A model this
    integration does not know gets every bitstream, as the manual install does.
    rt4kup.bin goes last because it names the bitstream to install: until it
    arrives, the card still holds a complete older set.
    """
    key = model_key(model)
    bitstreams = [item for item in files if item.name.lower().endswith(".rbf")]
    keep_bitstreams = bitstreams
    if key is not None and bitstreams:
        keep_bitstreams = []
        for prefix in _BITSTREAMS[key]:
            keep_bitstreams = [
                item for item in bitstreams if item.name.rsplit("/", 1)[-1].lower().startswith(prefix)
            ]
            if keep_bitstreams:
                break
        if not keep_bitstreams:
            raise FirmwareError(
                f"The package has no firmware image for this RT4K ({model}); it has "
                + ", ".join(item.name for item in bitstreams)
            )
    keep = {id(item) for item in keep_bitstreams}
    chosen = [item for item in files if not item.name.lower().endswith(".rbf") or id(item) in keep]
    skipped = tuple(item.name for item in bitstreams if id(item) not in keep)
    chosen.sort(key=lambda item: (item.name.lower() == UPDATER_NAME, item.name.count("/"), item.name.lower()))
    folders: list[str] = []
    for item in chosen:
        parts = item.name.split("/")[:-1]
        for depth in range(1, len(parts) + 1):
            folder = "/" + "/".join(parts[:depth])
            if folder not in folders:
                folders.append(folder)
    updater = next(item for item in chosen if item.name.lower() == UPDATER_NAME)
    return FirmwarePlan(
        files=tuple(chosen),
        folders=tuple(sorted(folders, key=lambda f: (f.count("/"), f))),
        skipped=skipped,
        staged_version=staged_version(updater.data),
    )

