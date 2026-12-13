"""Tests for the .rt4 profile reader and writer."""

from __future__ import annotations

import os

import pytest

import pkgstub  # noqa: F401
from rt4k_hd15.profile import (
    BODY_SIZE,
    CRC_OFFSET,
    FILE_SIZE,
    HEADER_SIZE,
    MAGIC,
    MASK_ID,
    MASK_PATH_OFFSET,
    ProfileError,
    crc16_xmodem,
    edit_profile,
    load_settings_map,
    parse_profile,
    profile_document,
)

MAP = load_settings_map()


def make_profile(body: bytes | None = None) -> bytes:
    body = bytearray(body if body is not None else bytes(BODY_SIZE))
    header = bytearray(HEADER_SIZE)
    header[: len(MAGIC)] = MAGIC
    crc = crc16_xmodem(body)
    header[CRC_OFFSET] = crc & 0xFF
    header[CRC_OFFSET + 1] = crc >> 8
    return bytes(header) + bytes(body)


def test_crc_check_value() -> None:
    # the standard check value of CRC-16/XMODEM
    assert crc16_xmodem(b"123456789") == 0x31C3


def test_parse_and_rebuild() -> None:
    data = make_profile(os.urandom(BODY_SIZE))
    profile = parse_profile(data)
    assert len(data) == FILE_SIZE
    assert profile.crc_ok and profile.size_ok
    assert profile.to_bytes() == data


def test_bad_files() -> None:
    with pytest.raises(ProfileError, match="empty"):
        parse_profile(b"")
    with pytest.raises(ProfileError, match="not a RetroTINK"):
        parse_profile(b"x" * FILE_SIZE)
    broken = bytearray(make_profile())
    broken[HEADER_SIZE + 5] ^= 0xFF
    assert not parse_profile(bytes(broken)).crc_ok


def test_map_is_consistent() -> None:
    assert len(MAP.by_id) == len(MAP.settings)
    assert len({s.key for s in MAP.settings}) == len(MAP.settings)
    assert sum(1 for s in MAP.settings if s.source == "cruller") == 172
    grouped = [sid for group in MAP.groups for sid in group["settings"]]
    assert sorted(grouped) == sorted(s.id for s in MAP.settings if not s.hidden)
    for setting in MAP.settings:
        for off, length in setting.byte_ranges:
            assert 0 <= off and off + length <= BODY_SIZE, setting.key
        if setting.when:
            assert setting.when["id"] in MAP.by_id


def test_list_setting_round_trip() -> None:
    setting = MAP.find("Advanced CRT Effects › Tube › Tube Shape")
    data, changes = edit_profile(MAP, make_profile(), [{"id": setting.id, "value": "Spherical"}])
    profile = parse_profile(data)
    assert profile.crc_ok
    assert profile.body[9652] == 2
    assert MAP.decode(setting, profile.body)[0] == "Spherical"
    assert changes == ["Advanced CRT Effects › Tube › Tube Shape = Spherical"]


def test_number_setting_round_trip() -> None:
    setting = MAP.find("Advanced CRT Effects › Tube › Vertical Bow")
    data, _ = edit_profile(MAP, make_profile(), [{"id": setting.id, "value": 85}])
    body = parse_profile(data).body
    assert MAP.decode(setting, body)[0] == 85
    # 0 stored is the default of 60 (WebCtl schema); 85 is stored as 25
    assert int.from_bytes(body[9656:9658], "little", signed=True) == 25


def test_per_mode_and_per_rate() -> None:
    trim = MAP.find("Scaling/Crop › Top Trim")
    assert trim.per == "mode" and trim.srd is not None
    edits = [
        {"id": trim.id, "value": -12, "element": 2},
        {"id": trim.id, "value": 7, "slot": 4},
    ]
    data, _ = edit_profile(MAP, make_profile(), edits)
    body = parse_profile(data).body
    assert MAP.decode(trim, body, 2)[0] == -12
    assert MAP.decode(trim, body, 1)[0] == 0
    assert MAP.decode(trim, body, 0, 4)[0] == 7
    assert MAP.modes_used(body) == [2]
    assert MAP.slots_used(body) == [4]


def test_only_edited_bytes_change() -> None:
    original = make_profile(os.urandom(BODY_SIZE))
    setting = MAP.find("Black Frame Insertion › Strobe")
    value = setting.options[1][0]
    data, _ = edit_profile(MAP, original, [{"id": setting.id, "value": value}])
    before, after = parse_profile(original).body, parse_profile(data).body
    changed = [k for k in range(BODY_SIZE) if before[k] != after[k]]
    allowed = {o + k for o, n in setting.byte_ranges for k in range(n)}
    assert set(changed) <= allowed
    assert data[:CRC_OFFSET] == original[:CRC_OFFSET]


def test_mask_path() -> None:
    body = bytearray(BODY_SIZE)
    body[MASK_PATH_OFFSET : MASK_PATH_OFFSET + 40] = b"RGB Masks/very long old name.bmp\0garbage"
    data, _ = edit_profile(MAP, make_profile(body), [{"id": MASK_ID, "value": "Mono/A.bmp"}])
    new_body = parse_profile(data).body
    assert MAP.decode(MAP.by_id[MASK_ID], new_body)[0] == "Mono/A.bmp"
    assert not any(new_body[MASK_PATH_OFFSET + 10 : MASK_PATH_OFFSET + 0x210])
    with pytest.raises(ProfileError, match="too long"):
        edit_profile(MAP, make_profile(), [{"id": MASK_ID, "value": "x" * 600}])


def test_style_default_numbers() -> None:
    setting = MAP.find("Bezel Thickness")
    assert setting.zero_means
    assert MAP.decode(setting, bytes(BODY_SIZE))[0] is None
    data, _ = edit_profile(MAP, make_profile(), [{"id": setting.id, "value": 40}])
    body = bytearray(parse_profile(data).body)
    assert MAP.decode(setting, body)[0] == 40
    data, _ = edit_profile(MAP, data, [{"id": setting.id, "value": None}])
    assert MAP.decode(setting, parse_profile(data).body)[0] is None


def test_rejects_bad_values() -> None:
    shape = MAP.find("Advanced CRT Effects › Tube › Tube Shape")
    with pytest.raises(ProfileError, match="not one of"):
        edit_profile(MAP, make_profile(), [{"id": shape.id, "value": "Square"}])
    bow = MAP.find("Advanced CRT Effects › Tube › Vertical Bow")
    with pytest.raises(ProfileError, match="not a number"):
        edit_profile(MAP, make_profile(), [{"id": bow.id, "value": "tall"}])
    with pytest.raises(ProfileError, match="cannot be stored"):
        edit_profile(MAP, make_profile(), [{"id": bow.id, "value": 10**9}])
    short = make_profile()[:-4]
    with pytest.raises(ProfileError, match="layout"):
        edit_profile(MAP, short, [{"id": shape.id, "value": "Flat"}])


def test_document_shape() -> None:
    doc = profile_document(MAP, make_profile())
    assert doc["crc_ok"] and doc["editable"]
    trim = MAP.find("Scaling/Crop › Top Trim")
    assert len(doc["values"][trim.id]) == 128
    assert len(doc["rate_values"][trim.id]) == 32
    assert doc["values"][MASK_ID] == ["", ""]
    schema = MAP.schema()
    assert {s["id"] for s in schema["settings"]} == set(doc["values"])
