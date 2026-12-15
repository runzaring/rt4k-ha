"""Favorite profiles: which paths can be one, their order, and what moves and deletes do."""

from __future__ import annotations

import pytest

import pkgstub  # noqa: F401
from rt4k import favorites as fav


def test_only_loadable_profiles() -> None:
    assert fav.favorite_path("/profile/Consoles/SNES 240p.rt4") == "/profile/Consoles/SNES 240p.rt4"
    assert fav.favorite_path("Consoles//SNES.rt4") == "/profile/Consoles/SNES.rt4"
    assert fav.favorite_path("/PROFILE/a.RT4") == "/PROFILE/a.RT4"
    for bad in ("/profile/readme.txt", "/other/SNES.rt4", "/profile", "/profile/../x.rt4"):
        with pytest.raises(ValueError):
            fav.favorite_path(bad)


def test_add_keeps_order_and_moves() -> None:
    items = fav.add([], "/profile/a.rt4")
    items = fav.add(items, "/profile/b.rt4")
    items = fav.add(items, "/profile/c.rt4")
    assert items == ["/profile/a.rt4", "/profile/b.rt4", "/profile/c.rt4"]
    # starring again changes nothing; with an index it moves
    assert fav.add(items, "/PROFILE/B.RT4") == items
    assert fav.add(items, "/profile/c.rt4", 0) == ["/profile/c.rt4", "/profile/a.rt4", "/profile/b.rt4"]
    assert fav.add(items, "/profile/a.rt4", 99) == ["/profile/b.rt4", "/profile/c.rt4", "/profile/a.rt4"]
    assert fav.remove(items, "/profile/B.rt4") == ["/profile/a.rt4", "/profile/c.rt4"]
    assert fav.contains(items, "/Profile/c.rt4")


def test_limit() -> None:
    items = [f"/profile/{n}.rt4" for n in range(fav.MAX_FAVORITES)]
    with pytest.raises(ValueError):
        fav.add(items, "/profile/one more.rt4")
    # moving one that is there already is fine
    assert fav.add(items, "/profile/5.rt4", 0)[0] == "/profile/5.rt4"


def test_moves_and_deletes_follow() -> None:
    items = ["/profile/Consoles/SNES.rt4", "/profile/Consoles/N64.rt4", "/profile/PC.rt4"]
    # a renamed file
    assert fav.after_move(items, "/profile/PC.rt4", "/profile/DOS.rt4")[2] == "/profile/DOS.rt4"
    # a renamed folder takes its files along
    moved = fav.after_move(items, "/profile/consoles", "/profile/Nintendo")
    assert moved[:2] == ["/profile/Nintendo/SNES.rt4", "/profile/Nintendo/N64.rt4"]
    # out of /profile, or no longer .rt4: not a profile the RT4K can load
    assert fav.after_move(items, "/profile/PC.rt4", "/backup/PC.rt4") == items[:2]
    assert fav.after_move(items, "/profile/PC.rt4", "/profile/PC.old") == items[:2]
    # a file moved onto another favorite: one entry left
    assert fav.after_move(items, "/profile/PC.rt4", "/profile/Consoles/SNES.rt4") == items[:2]
    assert fav.after_delete(items, "/profile/Consoles") == ["/profile/PC.rt4"]
    assert fav.after_delete(items, "/profile/Con") == items
    assert fav.after_delete(items, "/") == []


def test_dropdown_names_and_storage() -> None:
    items = ["/profile/Consoles/SNES 240p.rt4", "/profile/PC.rt4"]
    assert fav.choices(items) == {
        "Consoles/SNES 240p": "/profile/Consoles/SNES 240p.rt4",
        "PC": "/profile/PC.rt4",
    }
    stored = ["/profile/PC.rt4", "/profile/pc.RT4", 7, "/elsewhere/x.rt4", "Consoles/SNES 240p.rt4"]
    assert fav.cleaned(stored) == ["/profile/PC.rt4", "/profile/Consoles/SNES 240p.rt4"]
    assert fav.cleaned(None) == []
