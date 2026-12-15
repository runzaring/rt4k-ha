"""Favorite profiles: .rt4 files under /profile, in the order they were put in.

No Home Assistant imports: the manager keeps the list in Home Assistant's
storage, and the tests use these functions directly. Paths compare without
regard to case, as names do on the RT4K's SD card.
"""

from __future__ import annotations

from .client import normalize_path
from .control import PROFILE_ROOT, profile_label

MAX_FAVORITES = 100


def _key(path: str) -> str:
    return path.lower()


def is_loadable(path: str) -> bool:
    """A profile the RT4K can load: a .rt4 file inside /profile."""
    low = path.lower()
    return low.startswith(f"{PROFILE_ROOT}/") and low.endswith(".rt4")


def favorite_path(path: str) -> str:
    """A clean path for a favorite; a path without a leading slash is taken from /profile.

    Raises ValueError for anything the RT4K cannot load as a profile.
    """
    raw = str(path).strip()
    clean = normalize_path(raw if raw.startswith("/") else f"{PROFILE_ROOT}/{raw}")
    if not is_loadable(clean):
        raise ValueError("A favorite is a .rt4 profile inside the /profile folder")
    return clean


def contains(favorites: list[str], path: str) -> bool:
    """Whether path is one of the favorites."""
    key = _key(path)
    return any(_key(item) == key for item in favorites)


def _unique(paths: list[str]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for path in paths:
        key = _key(path)
        if key not in seen:
            seen.add(key)
            out.append(path)
    return out


def add(favorites: list[str], path: str, index: int | None = None) -> list[str]:
    """The list with path in it: at index when given (moving it there), else where it is or last."""
    path = favorite_path(path)
    key = _key(path)
    current = next((i for i, item in enumerate(favorites) if _key(item) == key), None)
    if current is not None and index is None:
        return list(favorites)
    rest = [item for item in favorites if _key(item) != key]
    if current is None and len(rest) >= MAX_FAVORITES:
        raise ValueError(f"There are {MAX_FAVORITES} favorites already; remove one first")
    position = len(rest) if index is None else max(0, min(len(rest), index))
    rest.insert(position, path)
    return rest


def remove(favorites: list[str], path: str) -> list[str]:
    """The list without path."""
    key = _key(path)
    return [item for item in favorites if _key(item) != key]


def after_move(favorites: list[str], source: str, target: str) -> list[str]:
    """The list after a file or folder moved from source to target.

    A favorite that is no longer a loadable profile afterward (moved out of
    /profile, or renamed to something other than .rt4) leaves the list.
    """
    source_key = _key(source.rstrip("/") or "/")
    target = target.rstrip("/") or "/"
    out: list[str] = []
    for item in favorites:
        key = _key(item)
        if key == source_key:
            item = target
        elif key.startswith(f"{source_key}/"):
            item = target + item[len(source_key) :]
        if is_loadable(item):
            out.append(item)
    return _unique(out)


def after_delete(favorites: list[str], path: str) -> list[str]:
    """The list after a file or folder (with everything in it) was deleted."""
    key = _key(path.rstrip("/") or "/")
    if key == "/":
        return []
    return [
        item for item in favorites if _key(item) != key and not _key(item).startswith(f"{key}/")
    ]


def choices(favorites: list[str]) -> dict[str, str]:
    """Dropdown names to paths: 'Consoles/SNES 240p' for /profile/Consoles/SNES 240p.rt4."""
    out: dict[str, str] = {}
    for path in favorites:
        out.setdefault(profile_label(path), path)
    return out


def cleaned(stored: object) -> list[str]:
    """The list as kept in storage, with anything unusable left out."""
    if not isinstance(stored, list):
        return []
    out: list[str] = []
    for item in stored:
        try:
            out.append(favorite_path(item))
        except (TypeError, ValueError):
            continue
    return _unique(out)[:MAX_FAVORITES]
