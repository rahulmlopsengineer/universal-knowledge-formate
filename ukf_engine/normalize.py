from __future__ import annotations

import re


_HORIZONTAL = re.compile(r"[\t\u00a0 ]+")
_TOO_MANY_LINES = re.compile(r"\n{3,}")


def normalize_text(value: str) -> str:
    """Normalize layout whitespace without deleting repeated or meaningful lines."""
    value = value.replace("\r\n", "\n").replace("\r", "\n")
    lines = [_HORIZONTAL.sub(" ", line).strip() for line in value.split("\n")]
    return _TOO_MANY_LINES.sub("\n\n", "\n".join(lines)).strip()
