"""Turkish number parsing (shared).

Turkish thousand separator is the dot (`1.300` = one thousand three
hundred), decimal separator the comma (`1,3`). A naive float parse is
wrong by a factor of a thousand. Rule: a dot followed by exactly three
digits at a number boundary is a thousands separator (dots stripped);
commas are decimals; both may combine (`1.300,5` = 1300.5).
"""

from __future__ import annotations

import re

_TR_NUMBER = re.compile(r"^[+-]?[\d.,]+$")


def parse_tr_number(raw: str) -> float | None:
    """Parse a Turkish-formatted number to float.

    Args:
        raw: Number string (e.g. "1.300", "1,3", "1.300,5", "±12" stripped first).

    Returns:
        Float value, or None when unparseable.
    """
    s = (raw or "").strip()
    if s.startswith("+/-"):
        s = s[3:].strip()
    s = s.lstrip("±+-").strip()
    if not s or not _TR_NUMBER.match(s):
        return None
    if "," in s:
        parts = s.split(",")
        if len(parts) > 2:
            # Multiple commas: English-style thousands ("14,184,650").
            return _to_float("".join(parts).replace(".", ""))
        whole, _, frac = s.rpartition(",")
        return _to_float(whole.replace(".", "") + "." + frac)
    if "." in s:
        parts = s.split(".")
        if len(parts) > 1 and all(len(p) == 3 for p in parts[1:]) and len(parts[0]) <= 3:
            # "0.975" is an English-style decimal, not the thousands
            # separator ("1.300" is). A leading zero group is never a
            # thousands group.
            if parts[0] == "0":
                return _to_float(s)
            return _to_float("".join(parts))
        return _to_float(s)
    return _to_float(s)


def _to_float(s: str) -> float | None:
    try:
        return float(s)
    except ValueError:
        return None
