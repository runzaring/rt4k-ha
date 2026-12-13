"""Import the integration's pure-Python modules without its Home Assistant __init__."""

from __future__ import annotations

from pathlib import Path
import sys
import types

PKG_DIR = Path(__file__).resolve().parents[1] / "custom_components" / "rt4k_hd15"

if "rt4k_hd15" not in sys.modules:
    _pkg = types.ModuleType("rt4k_hd15")
    _pkg.__path__ = [str(PKG_DIR)]  # type: ignore[attr-defined]
    sys.modules["rt4k_hd15"] = _pkg
