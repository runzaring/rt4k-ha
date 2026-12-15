"""Tests for the remote buttons, inputs, outputs and the replies about them."""

from __future__ import annotations

from pathlib import Path

import pytest

import pkgstub  # noqa: F401
from rt4k.client import clean_line
from rt4k.control import (
    BUTTON_SLOT,
    INPUTS,
    OUTPUT_KEYS,
    OUTPUTS,
    POWER_OFF,
    POWER_ON,
    REMOTE_KEYS,
    InputState,
    OutputState,
    ProfileState,
    button_choices,
    component_profile,
    folder_choices,
    input_number,
    input_options,
    is_refusal,
    output_options,
    parse_button_map,
    parse_input,
    parse_output,
    parse_profile,
    profile_choices,
    profile_label,
    resolve_key,
)

PARTY_LINE_FIXTURES = Path("/tmp/rt4k/repos/JudoChinX_party-line/tests/fixtures")


def test_remote_keys() -> None:
    """The 52 buttons of RetroTINK's list, AUX5 and AUX6 included."""
    assert len(REMOTE_KEYS) == len(set(REMOTE_KEYS)) == 52
    assert {"menu", "pwr", "prof12", "res4", "aux5", "aux6", "aux8", "safe"} <= set(REMOTE_KEYS)


@pytest.mark.parametrize(
    ("given", "key"),
    [
        ("menu", "menu"),
        ("MENU", "menu"),
        ("  remote   down ", "down"),
        ("enter", "ok"),
        ("4K", "res4k"),
        ("1080p", "res1080p"),
        ("profile3", "prof3"),
        ("custom2", "res2"),
        ("auto_crop_4_3", "aux2"),
        ("auto-crop-16-9", "aux3"),
        ("safe_mode", "safe"),
        ("power", "pwr"),
        ("pwr", "pwr"),
        ("power_on", POWER_ON),
        ("pwr on", POWER_ON),
        ("power_off", POWER_OFF),
    ],
)
def test_resolve_key(given: str, key: str) -> None:
    assert resolve_key(given) == key


@pytest.mark.parametrize("given", ["", "jump", "prof13", "res5", "aux9", "remote", "rm /"])
def test_resolve_key_refuses(given: str) -> None:
    with pytest.raises(ValueError):
        resolve_key(given)


def test_input_names_match_the_replies_seen() -> None:
    """The four inputs seen in replies so far carry the RT4K's own names."""
    seen = {
        "input=0 HDMI ic=2 model=0": (0, "HDMI"),
        "input=23 HD15 YPbPr ic=1 model=0": (23, "HD15 YPbPr"),
        "input=12 SCART RGBS": (12, "SCART RGBS"),
        "input=7 RCA YPbPr ic=0": (7, "RCA YPbPr"),
    }
    for line, (number, name) in seen.items():
        state = parse_input(line)
        assert state is not None and state.number == number and state.name == name
        assert INPUTS[number] == name


def test_input_options_by_model() -> None:
    assert len(input_options("RT4KPRO")) == 20
    assert 27 in input_options("RT4KPRO")
    assert 27 not in input_options("RT4KCE") and 0 in input_options("RT4KCE")
    assert 0 not in input_options("RT6XCE") and 3 in input_options("RT6XCE")
    assert input_options(None) == INPUTS


def test_output_options_by_model() -> None:
    assert output_options("RT4KPRO") == OUTPUTS
    assert OUTPUTS[0] == "4K60" and OUTPUTS[13] == "480p60" and OUTPUTS[69] == "Custom 1"
    six = output_options("RT6XCE")
    assert 0 not in six and 1 not in six and six[73] == "Custom 5" and six[74] == "Custom 6"
    assert set(OUTPUT_KEYS) <= set(OUTPUTS)


def test_parse_profile() -> None:
    assert parse_profile("prof loaded=1 dir=/profile file=DV1/MENU.rt4") == ProfileState(
        True, "/profile/DV1/MENU.rt4"
    )
    spaced = parse_profile("prof loaded=1 dir=/profile file=_CRT Emulation/JVC D200.rt4")
    assert spaced == ProfileState(True, "/profile/_CRT Emulation/JVC D200.rt4")
    assert spaced.name == "JVC D200"
    assert parse_profile("prof loaded=0 dir=/profile file=") == ProfileState(False, None)
    assert parse_profile("prof loaded=1 file=/profile/x.rt4").path == "/profile/x.rt4"
    assert parse_profile("prof load ok") is None


def test_parse_input_and_output() -> None:
    assert parse_input("input=0 ic=2 model=0") == InputState(0, None, 2, 0)
    assert parse_input("input err: need a number") is None
    assert parse_output("output sel=0 live=0 model=0") == OutputState(0, 0, 0)
    assert parse_output("output sel=13") == OutputState(13, None, None)
    assert parse_output("output err: no mode 77") is None
    assert parse_output("input=0 HDMI") is None


def test_refusals() -> None:
    assert is_refusal("input err: need a number")
    assert is_refusal("output: bad mode")
    assert not is_refusal("input=12 SCART RGBS ic=1 model=0")
    assert not is_refusal("output sel=2 live=2 model=0")


@pytest.mark.skipif(not PARTY_LINE_FIXTURES.exists(), reason="party-line captures not present")
def test_real_captures_parse() -> None:
    """Replies recorded from an RT4K Pro on firmware 1.99.21 (party-line's fixtures)."""

    def line(name: str) -> str:
        raw = (PARTY_LINE_FIXTURES / name).read_bytes().splitlines()[0]
        text = clean_line(raw)
        assert text is not None
        return text

    assert parse_profile(line("text02-prof.raw")) == ProfileState(True, "/profile/DV1/MENU.rt4")
    assert parse_input(line("text03-input.raw")) == InputState(0, "HDMI", 2, 0)
    assert parse_output(line("text04-output.raw")) == OutputState(0, 0, 0)


def _button_map(buttons: dict[int, str], slots: int = 13) -> bytes:
    data = bytearray(slots * BUTTON_SLOT)
    for number, relative in buttons.items():
        raw = relative.encode()
        data[(number - 1) * BUTTON_SLOT : (number - 1) * BUTTON_SLOT + len(raw)] = raw
    return bytes(data)


def test_button_map() -> None:
    data = _button_map({1: "SNES.rt4", 3: "SVS/S1_NES.rt4", 5: "notes.txt", 12: "DV1/MENU.rt4"})
    buttons = parse_button_map(data)
    assert buttons == {
        1: "/profile/SNES.rt4",
        3: "/profile/SVS/S1_NES.rt4",
        12: "/profile/DV1/MENU.rt4",
    }
    assert button_choices(buttons) == (
        ("1: SNES", "/profile/SNES.rt4"),
        ("3: SVS/S1_NES", "/profile/SVS/S1_NES.rt4"),
        ("12: DV1/MENU", "/profile/DV1/MENU.rt4"),
    )
    assert parse_button_map(b"") == {}
    assert parse_button_map(_button_map({2: "a.rt4"}, slots=2)) == {2: "/profile/a.rt4"}


def test_profile_labels_and_choices() -> None:
    assert profile_label("/profile/DV1/MENU.rt4") == "DV1/MENU"
    assert profile_label("/profile/Fav/SNES.rt4", "/profile/Fav") == "SNES"
    assert profile_label("/profile/SNES.rt4", "/profile/Fav") == "/profile/SNES.rt4"
    listed = folder_choices(["/profile/Fav/b.rt4", "/profile/Fav/A.rt4"], "/profile/Fav")
    assert listed == (("A", "/profile/Fav/A.rt4"), ("b", "/profile/Fav/b.rt4"))
    # the loaded profile is added when the list does not have it
    choices = profile_choices(listed, "/profile/DV1/MENU.rt4")
    assert list(choices) == ["A", "b", "DV1/MENU"]
    assert profile_choices(listed, "/profile/fav/a.rt4") == dict(listed)
    # ...under its full path when its short name is taken
    clash = profile_choices((("A", "/profile/Fav/A.rt4"),), "/profile/A.rt4")
    assert clash == {"A": "/profile/Fav/A.rt4", "/profile/A.rt4": "/profile/A.rt4"}
    assert profile_choices(None, None) == {}


def test_input_number() -> None:
    """The number `input <n>` takes, from the name the component's Input select shows."""
    assert input_number("HDMI") == 0
    assert input_number("hd15  ypbpr") == 23
    assert input_number(INPUTS[3]) == 3
    assert input_number("Input 31") == 31
    assert input_number("Laserdisc") is None


def test_component_profile() -> None:
    """The component's Loaded profile, a path under /profile, as the entities show it."""
    assert component_profile("DV1/MENU.rt4") == ProfileState(loaded=True, path="/profile/DV1/MENU.rt4")
    assert component_profile("/profile/SNES.rt4") == ProfileState(
        loaded=True, path="/profile/SNES.rt4"
    )
    assert component_profile("") == ProfileState(loaded=False, path=None)
    assert component_profile("  ") == ProfileState(loaded=False, path=None)
    assert component_profile(None) is None
