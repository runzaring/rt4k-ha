"""The simulated RT4K's on-screen menu: pages, a cursor, values, messages, and the planes they draw.

Modeled on screenshots of real menus: the main menu on firmware 1.96.0 (Cruller's
README) and Scaling/Crop Setup on 1.99.14 (DonutShop's README). The rest of the
pages, the dialog and the help text are made up. The glyph codes for the box,
the tree branches and the registered sign are this simulation's own; a real
RT4K's are whatever its font says, which is why the integration draws them from
the font it reads.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
import time
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from fake_rt4k import FakeRT4K

ROWS, STRIDE, WIDTH = 32, 64, 40
CELLS = ROWS * STRIDE
MSG_ROWS, MSG_COLS = 4, 32

BOX, BRANCH, END, BAR, REGISTERED = 0x80, 0x81, 0x82, 0x83, 0xAE
GLYPHS = {BOX: "□", BRANCH: "├", END: "└", BAR: "│", REGISTERED: "®"}

WHITE, GREY, BLACK = 0x3F, 0x2A, 0x00
GREEN, DARK_GREEN, RED, BLUE, CYAN, YELLOW = 0x0C, 0x08, 0x30, 0x03, 0x0F, 0x3C
LIGHT = 0x40  # background mode 1

MESSAGE_SECONDS = 3.0


@dataclass
class Setting:
    """A value the menu shows, and what Left and Right do to it."""

    values: list[str]
    index: int = 0
    wrap: bool = True
    read_only: bool = False
    colours: dict[str, int] = field(default_factory=dict)
    colour: int = GREEN

    @property
    def text(self) -> str:
        return self.values[self.index]

    def step(self, delta: int) -> bool:
        if self.read_only:
            return False
        n = len(self.values)
        index = (self.index + delta) % n if self.wrap else max(0, min(n - 1, self.index + delta))
        changed = index != self.index
        self.index = index
        return changed

    def value_colour(self) -> int:
        return self.colours.get(self.text, GREY if self.read_only else self.colour)


def numbers(low: int, high: int, start: int = 0) -> Setting:
    values = [f"{n:+d}" for n in range(low, high + 1)]
    return Setting(values, index=values.index(f"{start:+d}"), wrap=False)


ON_OFF = {"Off": RED, "On": GREEN}


@dataclass
class Line:
    """A row of a page."""

    kind: str  # entry, heading, gap, text
    label: str = ""
    marker: int | None = None
    setting: Setting | None = None
    bound: Callable[[], str] | None = None  # a value read from the simulated unit
    on_step: Callable[[int], None] | None = None  # Left/Right on a bound value
    opens: str | None = None  # a page
    action: Callable[[], None] | None = None
    help: str | None = None

    @property
    def selectable(self) -> bool:
        return self.kind == "entry"


@dataclass
class Page:
    title: str
    lines: list[Line]
    help: str | None = None
    buttons: list[str] | None = None  # a dialog's
    cursor: int = 0
    choice: int = 0


def entry(label: str, marker: int | None = BOX, **kwargs: object) -> Line:
    return Line("entry", label, marker, **kwargs)  # type: ignore[arg-type]


GAP = Line("gap")


class FakeMenu:
    """What a real unit draws on screen, driven by the remote's buttons."""

    def __init__(self, unit: FakeRT4K) -> None:
        self.unit = unit
        self.open = False
        self.stack: list[Page] = []
        self.message: tuple[list[str], int, float] | None = None
        self.last_message: tuple[list[str], int] | None = None
        self.pages = self._pages()

    # -- the pages

    def _pages(self) -> dict[str, Page]:
        unit = self.unit
        from rt4k_hd15.control import input_name, input_options, output_name, output_options

        def step_input(delta: int) -> None:
            options = input_options(unit.model)
            i = options.index(unit.input_number) if unit.input_number in options else 0
            unit.input_number = options[(i + delta) % len(options)]

        def step_output(delta: int) -> None:
            options = output_options(unit.model)
            i = options.index(unit.output_mode) if unit.output_mode in options else 0
            unit.output_mode = options[(i + delta) % len(options)]

        def say(*lines: str, colour: int = GREEN) -> Callable[[], None]:
            return lambda: self.show_message(list(lines), colour)

        model = {"RT4KPRO": "4K Pro", "RT4KCE": "4K CE", "RT6XPRO": "6X Pro"}.get(unit.model, "4K")
        main = Page(
            f"RetroTINK-{model} Main Menu",
            [
                entry(
                    "Input Source",
                    bound=lambda: input_name(unit.input_number),
                    on_step=step_input,
                    help="Press {Enter} to choose your input source - the port your "
                    "console is plugged into.",
                ),
                entry(
                    f"HDMI{chr(REGISTERED)} Output",
                    bound=lambda: output_name(unit.output_mode),
                    on_step=step_output,
                    help="Press {Left} or {Right} to choose the output resolution.",
                ),
                GAP,
                entry("Browse Starter Profiles", action=say("Starter Profiles", "Not simulated")),
                entry("Manage Profiles", action=say("Manage Profiles", "Not simulated")),
                entry("Save Current Profile", opens="save"),
                GAP,
                entry("Scaling Controls", opens="scaling"),
                entry(
                    "Aspect Ratio",
                    BRANCH,
                    setting=Setting(["4:3", "16:9", "8:7", "Auto"]),
                ),
                entry("Scaling Mode", BRANCH, setting=Setting(["Auto Fill", "Integer", "Fit"])),
                entry("Vertical Pan", END, setting=Setting(["N/A"], read_only=True)),
                GAP,
                entry("Advanced Settings", opens="advanced"),
            ],
            help="Press {Enter} to open, {Left} or {Right} to change a value.",
        )
        scaling = Page(
            "Scaling/Crop Setup",
            [
                Line("heading", "Input Crop", BOX),
                entry("Top Trim", BRANCH, setting=numbers(-32, 32, 5)),
                entry("Bottom Trim", BRANCH, setting=numbers(-32, 32)),
                entry("Left Trim", BRANCH, setting=numbers(-32, 32)),
                entry("Right Trim", BRANCH, setting=numbers(-32, 32)),
                entry("Vert. Pre-Scale", BRANCH, setting=Setting(["Off", "On"], colours=ON_OFF)),
                entry("RoTATE (Beta)", END, setting=Setting(["Off", "On"], colours=ON_OFF)),
                GAP,
                Line("heading", "Auto Crop", BOX),
                entry("Vertical Only", BRANCH, setting=Setting(["<Start>"]),
                      action=say("Auto Crop", "Vertical: done")),
                entry("Full Crop to 4:3", BRANCH, setting=Setting(["<Start>"]),
                      action=say("Auto Crop", "4:3: done")),
                entry("Full Crop to 16:9", END, setting=Setting(["<Start>"]),
                      action=say("Auto Crop", "16:9: done")),
                GAP,
                Line("heading", "Scaler", BOX),
                entry("Aspect Correction", BRANCH, setting=Setting(["1:1 (N/A)"], read_only=True)),
                entry("Scaling Mode", BRANCH, setting=Setting(["Auto Fill", "Integer", "Fit"])),
                entry("Vert. Factor", BRANCH,
                      setting=Setting(["0.264x 8196->2160"], read_only=True)),
                entry("Hori. Factor", BRANCH, setting=Setting(["0.260x 100->26"], read_only=True)),
                entry("Buffer Length", BRANCH,
                      setting=Setting(["Min. Lag (2.1 ms)", "Full Frame"])),
                entry("Blank Res. Change", END, setting=Setting(["On", "Off"], colours=ON_OFF)),
                GAP,
                Line("heading", "Masking Color:", BOX),
                entry("Red", BRANCH, setting=Setting([str(n) for n in range(32)], colour=RED)),
                entry("Green", BRANCH, setting=Setting([str(n) for n in range(32)])),
                entry("Blue", BRANCH, setting=Setting([str(n) for n in range(32)], index=31,
                      colour=BLUE)),
                entry("Show", END, setting=Setting(["Cropping Only", "Always"])),
            ],
        )
        advanced = Page(
            "Advanced Settings",
            [
                entry("Input", action=say("Input", "Not simulated", colour=YELLOW)),
                entry("Output", action=say("Output", "Not simulated", colour=YELLOW)),
                entry("Scaling/Crop", opens="scaling"),
                entry("Processing", action=say("Processing", "Not simulated", colour=YELLOW)),
                entry("Audio", action=say("Audio", "Not simulated", colour=YELLOW)),
                entry("OSD/Firmware", action=say("OSD/Firmware", "Not simulated", colour=YELLOW)),
            ],
        )
        save = Page(
            "Save Current Profile",
            [Line("text", "Save the settings now in use as a profile?")],
            buttons=["Cancel", "Save"],
        )
        return {"main": main, "scaling": scaling, "advanced": advanced, "save": save}

    # -- messages

    def show_message(self, lines: list[str], colour: int = GREEN) -> None:
        self.message = (lines, colour, time.monotonic() + MESSAGE_SECONDS)
        self.last_message = (lines, colour)

    def message_shown(self) -> tuple[list[str], int] | None:
        if self.message is None:
            return None
        lines, colour, until = self.message
        if time.monotonic() > until:
            self.message = None
            return None
        return lines, colour

    # -- the remote

    def press(self, key: str) -> None:
        if key == "menu":
            if self.open:
                self.open = False
            else:
                self.open = True
                self.stack = [self.pages["main"]]
            return
        if not self.open:
            return
        page = self.stack[-1]
        if page.buttons:
            self._press_dialog(page, key)
            return
        lines = page.lines
        selectable = [i for i, line in enumerate(lines) if line.selectable]
        if not selectable:
            if key == "back":
                self._back()
            return
        if page.cursor not in selectable:
            page.cursor = selectable[0]
        line = lines[page.cursor]
        if key in ("up", "down"):
            position = selectable.index(page.cursor) + (1 if key == "down" else -1)
            page.cursor = selectable[max(0, min(len(selectable) - 1, position))]
        elif key in ("left", "right"):
            delta = 1 if key == "right" else -1
            if line.on_step is not None:
                line.on_step(delta)
            elif line.setting is not None:
                line.setting.step(delta)
        elif key == "ok":
            if line.opens:
                target = self.pages[line.opens]
                first = [i for i, entry_ in enumerate(target.lines) if entry_.selectable]
                target.cursor, target.choice = (first[0] if first else 0), 0
                self.stack.append(target)
            elif line.action is not None:
                line.action()
        elif key == "back":
            self._back()

    def _press_dialog(self, page: Page, key: str) -> None:
        assert page.buttons is not None
        if key in ("left", "right"):
            delta = 1 if key == "right" else -1
            page.choice = max(0, min(len(page.buttons) - 1, page.choice + delta))
        elif key == "ok":
            if page.buttons[page.choice] == "Save":
                self.show_message(["Profile Saved"], GREEN)
            self._back()
        elif key == "back":
            self._back()

    def _back(self) -> None:
        self.stack.pop()
        if not self.stack:
            self.open = False

    # -- drawing

    def menu_plane(self) -> bytes:
        """The menu plane: 2048 codes, then 2048 colors."""
        codes = bytearray(CELLS)
        colours = bytearray(CELLS)
        if not self.open:
            # a closed menu leaves the last message's copy at the top left
            if self.last_message is not None:
                self._draw_message(codes, colours, *self.last_message)
            return bytes(codes + colours)
        page = self.stack[-1]
        rows = self._page_rows(page)
        first = max(0, ROWS - len(rows))
        for i, cells in enumerate(rows[: ROWS]):
            y = first + i
            for x, (code, colour) in enumerate(cells[:WIDTH]):
                codes[y * STRIDE + x] = code
                colours[y * STRIDE + x] = colour
        return bytes(codes + colours)

    def message_plane(self) -> bytes:
        codes = bytearray(CELLS)
        colours = bytearray(CELLS)
        shown = self.message_shown()
        if shown is not None:
            self._draw_message(codes, colours, *shown)
        return bytes(codes + colours)

    @staticmethod
    def _draw_message(codes: bytearray, colours: bytearray, lines: list[str], colour: int) -> None:
        for y, text in enumerate(lines[:MSG_ROWS]):
            for x, char in enumerate(f" {text} "[:MSG_COLS]):
                codes[y * STRIDE + x] = ord(char) if ord(char) < 256 else 0x3F
                colours[y * STRIDE + x] = colour

    def _page_rows(self, page: Page) -> list[list[tuple[int, int]]]:
        """The page as rows of (code, color), top to bottom."""
        out: list[list[tuple[int, int]]] = []

        def blank() -> list[tuple[int, int]]:
            return [(0, 0)] * WIDTH

        def put(row: list[tuple[int, int]], x: int, text: str, colour: int) -> None:
            for i, char in enumerate(text):
                if 0 <= x + i < WIDTH:
                    row[x + i] = (ord(char), colour)

        title = blank()
        put(title, 0, page.title, WHITE)
        out += [title, blank()]
        cursor_line = page.lines[page.cursor] if page.lines and not page.buttons else None
        for i, line in enumerate(page.lines):
            row = blank()
            if line.kind == "gap":
                out.append(row)
                continue
            if line.kind == "text":
                for part in _wrap(line.label, 34):
                    text_row = blank()
                    put(text_row, 1, part, WHITE)
                    out.append(text_row)
                continue
            selected = line.selectable and i == page.cursor and not page.buttons
            if line.marker is not None:
                row[1] = (line.marker, WHITE)
            label = line.label + (":" if (line.setting or line.bound) and not
                                  line.label.endswith(":") else "")
            put(row, 3, label, BLACK if selected else WHITE)
            value = None
            colour = GREEN
            if line.bound is not None:
                value = line.bound()
            elif line.setting is not None:
                value = line.setting.text
                colour = line.setting.value_colour()
            if value is not None:
                if selected and colour == GREEN:
                    colour = DARK_GREEN
                put(row, 22, value, colour)
            if selected:
                row = [(code, LIGHT | (colour_ & 0x3F)) for code, colour_ in row]
            out.append(row)
        if page.buttons:
            out.append(blank())
            row = blank()
            x = 1
            for i, name in enumerate(page.buttons):
                text = f"[{name}]"
                put(row, x, text, WHITE)
                if i == page.choice:
                    for j in range(len(text)):
                        row[x + j] = (row[x + j][0], LIGHT | BLACK)
                x += len(text) + 2
            out.append(row)
        help_text = (cursor_line.help if cursor_line is not None else None) or page.help
        if help_text:
            out.append(blank())
            for part in _wrap(help_text, 34):
                row = blank()
                x = 1
                for word in part.split(" "):
                    keyword = word.startswith("{") and word.rstrip(".,").endswith("}")
                    clean = word.replace("{", "").replace("}", "")
                    put(row, x, clean, CYAN if keyword else WHITE)
                    x += len(clean) + 1
                out.append(row)
        out.append(blank())
        out.append(blank())
        for text in (
            f"Profile: {self._profile_name()}",
            f"v{self.unit.firmware}, Mode: No Signal",
        ):
            row = [(32, LIGHT | BLACK)] * WIDTH
            put(row, 0, text, LIGHT | BLACK)
            out.append(row)
        return out

    def _profile_name(self) -> str:
        path = self.unit.loaded_profile
        if not path:
            return "None Loaded"
        name = path.rsplit("/", 1)[-1]
        return name[:-4] if name.lower().endswith(".rt4") else name


def _wrap(text: str, width: int) -> list[str]:
    lines: list[str] = []
    current = ""
    for word in text.split(" "):
        clean = word.replace("{", "").replace("}", "")
        shown = current.replace("{", "").replace("}", "")
        if current and len(shown) + 1 + len(clean) > width:
            lines.append(current)
            current = word
        else:
            current = f"{current} {word}" if current else word
    if current:
        lines.append(current)
    return lines


def build_font() -> bytes:
    """A font in the RT4K's layout: byte gy * 256 + code, lowest bit leftmost.

    Drawn from GNU Unifont (SIL OFL 1.1) when Pillow and the font are there, so the
    panel's TV view of the simulated unit looks right; otherwise a stand-in pattern.
    """
    try:
        from PIL import Image, ImageDraw, ImageFont

        font = ImageFont.truetype("/usr/share/fonts/opentype/unifont/unifont.otf", 16)
    except (ImportError, OSError):
        return bytes(((code * 7) ^ (gy * 13)) & 0xFF for gy in range(16) for code in range(256))
    data = bytearray(4096)
    for code in range(256):
        char = GLYPHS.get(code) or (chr(code) if 32 < code < 127 else None)
        if char is None:
            continue
        image = Image.new("1", (8, 16), 0)
        ImageDraw.Draw(image).text((0, 0), char, font=font, fill=1)
        for gy in range(16):
            bits = 0
            for gx in range(8):
                if image.getpixel((gx, gy)):
                    bits |= 1 << gx
            data[gy * 256 + code] = bits
    return bytes(data)
