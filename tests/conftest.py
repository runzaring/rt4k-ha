"""Shared test setup.

The test_*.py files at this level run with any Python 3.13+ and pytest: they
import the integration's own modules through pkgstub, without Home Assistant.
The test_ha_*.py files need a Home Assistant 2026.12 environment with
pytest-homeassistant-custom-component, and skip themselves elsewhere. Run them
on their own, with Home Assistant imported first:

    python -c "import homeassistant, sys, pytest; sys.exit(pytest.main(sys.argv[1:]))" \
        -p no:cacheprovider test_ha_*.py
"""

from __future__ import annotations

from pathlib import Path
import sys

# the repository root, last, so Home Assistant finds custom_components/rt4k
# without the repository's esphome/ folder hiding an installed esphome package
_ROOT = str(Path(__file__).resolve().parents[1])
if _ROOT not in sys.path:
    sys.path.append(_ROOT)
