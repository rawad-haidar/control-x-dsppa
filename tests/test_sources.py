"""Unit tests for source resolution and leave-source safety (no HA needed).

Run with:  python3 -m pytest tests  (or: python3 tests/test_sources.py)
"""

from __future__ import annotations

import importlib.util
import pathlib
import sys

CONST = pathlib.Path(__file__).resolve().parents[1] / "custom_components" / "dsppa_am8328" / "const.py"
_spec = importlib.util.spec_from_file_location("dsppa_const", CONST)
const = importlib.util.module_from_spec(_spec)
sys.modules["dsppa_const"] = const
_spec.loader.exec_module(const)

ALIASES = {0x81: "SD/USB", 0x41: "DVD", 0x51: "AUX1", 0x52: "AUX2"}


def test_resolve_from_aliases_and_fallbacks():
    assert const.resolve_source_name("AUX1", ALIASES) == 0x51
    assert const.resolve_source_name("aux1", ALIASES) == 0x51
    # Empty alias table (amp did not answer at start-up): standard table.
    assert const.resolve_source_name("AUX1", {}) == 0x51
    # Renamed in the app: the standard name still works.
    assert const.resolve_source_name("AUX1", {0x51: "Server"}) == 0x51
    assert const.resolve_source_name("Internet music", {}) == 0xB1
    assert const.resolve_source_name(0x52, {}) == 0x52
    assert const.resolve_source_name("Nope", ALIASES) is None


def test_line_in_values():
    assert const.line_in_source_values(ALIASES) == {0x51}
    assert const.line_in_source_values({}) == {0x51}


def test_leave_source_never_collides_with_line_in():
    assert const.safe_leave_source(0x51, ALIASES) == 0x52  # AUX1 is Gym's VLC
    assert const.safe_leave_source(0x41, ALIASES) == 0x41  # DVD is fine
    assert const.safe_leave_source(0xB1, ALIASES) == 0x52  # never DLNA
    assert const.safe_leave_source(0xC3, ALIASES) == 0x52  # never radio
    assert const.safe_leave_source(None, {}) == 0x52
    assert const.DEFAULT_LEAVE_SOURCE not in const.line_in_source_values(ALIASES)


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
