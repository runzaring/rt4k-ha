"""The RT4K's remote buttons, inputs and output resolutions, and its replies about them.

No Home Assistant imports: the client, the entities and the tests share this.

What each part rests on:

- Remote buttons are the RT4K's ``remote <key>`` commands as RetroTINK's wiki
  lists them, answered ``Serial Remote: <key>``. The aliases are the names
  hass-RT4K (MIT) uses, so automations written for it keep working.
- ``prof get`` answers ``prof loaded=1 dir=/profile file=DV1/MENU.rt4``, and the
  file name may hold spaces (recorded from an RT4K Pro on firmware 1.99.21).
- A bare ``input`` reads the active input, ``input=0 HDMI ic=2 model=0`` (same
  recording); ``input <n>`` selects one. The numbers are the ones a profile
  keeps for its input; the names are the RT4K menu's. Only HDMI, RCA YPbPr,
  SCART RGBS and HD15 YPbPr have been seen in replies so far.
- A bare ``output`` answers ``output sel=0 live=0 model=0`` (same recording).
  ``sel`` is taken to be the Output Resolution number a profile keeps (0 is
  4K60, the RT4K's default). ``output <n>`` selects one; the remote's
  resolution buttons are the fallback for the modes they cover.
- ``/profile/prof.map`` holds the profiles of the remote's number buttons: 13
  slots of 1040 bytes, each a NUL-terminated path under /profile, slot N-1 for
  button N (retrotink-skill's notes, confirmed there on a 4K CE).
"""

from __future__ import annotations

from dataclasses import dataclass
import re

ON = "on"
STANDBY = "standby"

# Pseudo-buttons that turn the RT4K on (``pwr on``) and off (``remote pwr`` while on)
POWER_ON = "power_on"
POWER_OFF = "power_off"

REMOTE_KEYS: tuple[str, ...] = (
    "pwr",
    "menu",
    "up",
    "down",
    "left",
    "right",
    "ok",
    "back",
    "diag",
    "stat",
    "input",
    "output",
    "scaler",
    "sfx",
    "adc",
    "col",
    "aud",
    "prof",
    *(f"prof{number}" for number in range(1, 13)),
    "gain",
    "phase",
    "pause",
    "safe",
    "genlock",
    "buffer",
    "res4k",
    "res1080p",
    "res1440p",
    "res480p",
    *(f"res{number}" for number in range(1, 5)),
    *(f"aux{number}" for number in range(1, 9)),
)
_KEY_SET = frozenset(REMOTE_KEYS)

KEY_ALIASES: dict[str, str] = {
    "power": "pwr",
    "enter": "ok",
    "diagnostics": "diag",
    "statistics": "stat",
    "cropping": "scaler",
    "processing": "sfx",
    "effects": "sfx",
    "color": "col",
    "audio": "aud",
    "profiles": "prof",
    **{f"profile{number}": f"prof{number}" for number in range(1, 13)},
    "auto_gain": "gain",
    "auto_phase": "phase",
    "safe_mode": "safe",
    "gen_lock": "genlock",
    "triple_buffer": "buffer",
    "4k": "res4k",
    "1080p": "res1080p",
    "1440p": "res1440p",
    "480p": "res480p",
    **{f"custom{number}": f"res{number}" for number in range(1, 5)},
    "auto_crop_vertical": "aux1",
    "auto_crop_4_3": "aux2",
    "auto_crop_16_9": "aux3",
}
_POWER_WORDS = {
    "power_on": POWER_ON,
    "pwr_on": POWER_ON,
    "on": POWER_ON,
    "power_off": POWER_OFF,
    "pwr_off": POWER_OFF,
    "off": POWER_OFF,
}


def resolve_key(text: str) -> str:
    """The RT4K's own name for a remote button, or POWER_ON / POWER_OFF.

    Takes 'menu', 'MENU', 'remote menu', 'enter' (hass-RT4K's name for ok),
    '4K', 'power_on'... Raises ValueError for anything else.
    """
    word = " ".join(str(text).strip().lower().split())
    if word.startswith("remote "):
        word = word[len("remote ") :].strip()
    word = word.replace("-", "_").replace(" ", "_")
    if word in _POWER_WORDS:
        return _POWER_WORDS[word]
    key = KEY_ALIASES.get(word, word)
    if key not in _KEY_SET:
        raise ValueError(f"'{text}' is not a RetroTINK remote button")
    return key


# ---------------------------------------------------------------- inputs

INPUTS: dict[int, str] = {
    0: "HDMI",
    3: "Front CVBS",
    4: "Front YC",
    7: "RCA YPbPr",
    8: "RCA RGsB",
    9: "RCA CVBS",
    12: "SCART RGBS",
    13: "SCART RGsB",
    14: "SCART YPbPr",
    15: "SCART CVBS-20",
    16: "SCART CVBS-G",
    17: "SCART YC",
    20: "HD15 RGBHV",
    21: "HD15 RGBS",
    22: "HD15 RGsB",
    23: "HD15 YPbPr",
    24: "HD15 CVBS-H",
    25: "HD15 CVBS-G",
    26: "HD15 YC",
    27: "HD15 YC-Enh",
}
_ENHANCED_YC = 27


def input_options(model: str | None) -> dict[int, str]:
    """The inputs a model has: Enhanced Y/C is the 4K Pro's, and the 6X CE has no HDMI."""
    model = (model or "").upper()
    options = dict(INPUTS)
    if model in ("RT4KCE", "RT6XCE"):
        options.pop(_ENHANCED_YC)
    if model == "RT6XCE":
        options.pop(0)
    return options


def input_name(number: int) -> str:
    """A name for an input number, known or not."""
    return INPUTS.get(number, f"Input {number}")


# ---------------------------------------------------------------- outputs

OUTPUTS: dict[int, str] = {
    0: "4K60",
    1: "4K50",
    2: "1080p60",
    3: "1080p50",
    4: "1440p60",
    5: "1440p50",
    6: "1080p100",
    7: "1440p100",
    8: "1080p120",
    9: "1440p120",
    13: "480p60",
    69: "Custom 1",
    70: "Custom 2",
    71: "Custom 3",
    72: "Custom 4",
}
# The remote's resolution buttons and the modes they pick
OUTPUT_KEYS: dict[int, str] = {
    0: "res4k",
    2: "res1080p",
    4: "res1440p",
    13: "res480p",
    69: "res1",
    70: "res2",
    71: "res3",
    72: "res4",
}


def output_options(model: str | None) -> dict[int, str]:
    """The output resolutions a model offers: the 6X stops at 1440p60 and has 6 custom slots."""
    model = (model or "").upper()
    if not model.startswith("RT6X"):
        return dict(OUTPUTS)
    kept = (2, 3, 4, 5, 13, 69, 70, 71, 72)
    options = {number: name for number, name in OUTPUTS.items() if number in kept}
    options[73] = "Custom 5"
    options[74] = "Custom 6"
    return options


def output_name(number: int) -> str:
    """A name for an output number, known or not."""
    if number == 73:
        return "Custom 5"
    if number == 74:
        return "Custom 6"
    return OUTPUTS.get(number, f"Output mode {number}")


# ---------------------------------------------------------------- replies

_FIELD_RE = re.compile(r"(\w+)=(\S*)")
_INPUT_RE = re.compile(r"\binput=(\d+)")


def _number(text: str | None) -> int | None:
    try:
        return int(text) if text is not None else None
    except ValueError:
        return None


def _clean_path(path: str) -> str:
    parts = [part for part in path.replace("\\", "/").split("/") if part and part != "."]
    return "/" + "/".join(parts)


@dataclass(frozen=True)
class ProfileState:
    """What ``prof get`` says: whether a profile is loaded, and its path on the card."""

    loaded: bool
    path: str | None

    @property
    def name(self) -> str | None:
        """The file name without its folder and .rt4."""
        if not self.path:
            return None
        name = self.path.rsplit("/", 1)[-1]
        return name[:-4] if name.lower().endswith(".rt4") else name


@dataclass(frozen=True)
class InputState:
    """What a bare ``input`` says."""

    number: int
    name: str | None = None
    chip: int | None = None
    model: int | None = None


@dataclass(frozen=True)
class OutputState:
    """What a bare ``output`` says."""

    selected: int
    live: int | None = None
    model: int | None = None


def parse_profile(line: str) -> ProfileState | None:
    """'prof loaded=1 dir=/profile file=DV1/MENU.rt4' (the file name runs to the end)."""
    if not line.startswith("prof loaded="):
        return None
    head, found, file = line.partition(" file=")
    fields = dict(_FIELD_RE.findall(head))
    loaded = fields.get("loaded", "0") not in ("0", "")
    file = file.strip() if found else ""
    if not file:
        return ProfileState(loaded=loaded, path=None)
    if file.startswith("/"):
        return ProfileState(loaded=loaded, path=_clean_path(file))
    folder = fields.get("dir") or "/profile"
    return ProfileState(loaded=loaded, path=_clean_path(f"{folder}/{file}"))


def parse_input(line: str) -> InputState | None:
    """'input=0 HDMI ic=2 model=0': the number, the name up to the first field, the fields."""
    match = _INPUT_RE.search(line)
    if match is None:
        return None
    rest = line[match.end() :]
    words: list[str] = []
    for word in rest.split():
        if "=" in word:
            break
        words.append(word)
    fields = dict(_FIELD_RE.findall(rest))
    return InputState(
        number=int(match.group(1)),
        name=" ".join(words) or None,
        chip=_number(fields.get("ic")),
        model=_number(fields.get("model")),
    )


def parse_output(line: str) -> OutputState | None:
    """'output sel=0 live=0 model=0'."""
    if not line.startswith("output"):
        return None
    fields = dict(_FIELD_RE.findall(line))
    selected = _number(fields.get("sel"))
    if selected is None:
        return None
    return OutputState(
        selected=selected, live=_number(fields.get("live")), model=_number(fields.get("model"))
    )


_REFUSAL_RE = re.compile(r"\b(?:err|error|fail|failed|invalid|bad|usage|unknown|need)\b", re.I)


def is_refusal(line: str) -> bool:
    """A reply that turns a command down, such as 'input err: need a number'."""
    return bool(_REFUSAL_RE.search(line))


# ---------------------------------------------------------------- state


@dataclass(frozen=True)
class LiveState:
    """What the entities show: power, and with the RT4K on, its profile, input and output.

    power is ON, STANDBY or None (not known). The input and the output are the
    names the rt4k ESPHome component's Input and Output resolution selects show.
    A part that is not known is None.
    """

    power: str | None
    profile: ProfileState | None = None
    input: str | None = None
    output: str | None = None
    # the profile picker's list as (name, card path), when it has been read
    profiles: tuple[tuple[str, str], ...] | None = None


def input_number(name: str) -> int | None:
    """The number `input <n>` takes for an input's name ('HDMI' is 0); None if unknown."""
    wanted = " ".join(name.split()).lower()
    for number, known in INPUTS.items():
        if known.lower() == wanted:
            return number
    match = re.fullmatch(r"input (\d+)", wanted)
    return int(match.group(1)) if match else None


def component_profile(text: str | None) -> ProfileState | None:
    """The component's Loaded profile, a path under /profile ('DV1/MENU.rt4'), as a state.

    An empty text means no profile is loaded; None means it is not known.
    """
    if text is None:
        return None
    text = text.strip()
    if not text:
        return ProfileState(loaded=False, path=None)
    path = text if text.startswith("/") else f"{PROFILE_ROOT}/{text}"
    return ProfileState(loaded=True, path=_clean_path(path))


PROFILE_ROOT = "/profile"
BUTTON_MAP = "/profile/prof.map"
BUTTON_SLOT = 1040
BUTTONS = 12


def profile_label(path: str, folder: str = PROFILE_ROOT) -> str:
    """A profile's path from folder on, without .rt4 ('DV1/MENU' for /profile/DV1/MENU.rt4).

    A profile outside the folder keeps its full path.
    """
    folder = _clean_path(folder).rstrip("/")
    prefix = f"{folder}/"
    if path.lower().startswith(prefix.lower()):
        relative = path[len(prefix) :]
        return relative[:-4] if relative.lower().endswith(".rt4") else relative
    return path


def parse_button_map(data: bytes) -> dict[int, str]:
    """The profile of each remote number button that has one: {1: '/profile/SNES.rt4', ...}."""
    buttons: dict[int, str] = {}
    for index in range(BUTTONS):
        slot = data[index * BUTTON_SLOT : (index + 1) * BUTTON_SLOT]
        if not slot:
            break
        relative = slot.split(b"\0", 1)[0].decode("utf-8", errors="replace").strip()
        if relative and relative.lower().endswith(".rt4"):
            buttons[index + 1] = _clean_path(f"{PROFILE_ROOT}/{relative}")
    return buttons


def button_choices(buttons: dict[int, str]) -> tuple[tuple[str, str], ...]:
    """'3: Consoles/SNES 240p' for each assigned button, in button order."""
    return tuple(
        (f"{number}: {profile_label(path)}", path) for number, path in sorted(buttons.items())
    )


def folder_choices(paths: list[str] | tuple[str, ...], folder: str) -> tuple[tuple[str, str], ...]:
    """Each profile named by its path from folder on, sorted by that name."""
    named = {}
    for path in paths:
        named.setdefault(profile_label(path, folder), path)
    return tuple(sorted(named.items(), key=lambda item: item[0].lower()))


def profile_choices(
    entries: tuple[tuple[str, str], ...] | None, current: str | None
) -> dict[str, str]:
    """Picker names to card paths. The loaded profile is always one of them.

    When the list does not have it, it is added under its path from /profile on
    (or its full path, if that name is taken).
    """
    choices: dict[str, str] = {}
    for label, path in entries or ():
        choices.setdefault(label, path)
    if current and current.lower() not in {path.lower() for path in choices.values()}:
        label = profile_label(current)
        choices[current if label in choices else label] = current
    return choices
