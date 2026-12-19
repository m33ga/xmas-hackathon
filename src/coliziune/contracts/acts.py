"""Act codes (contract 1): short codes for codes and the Constitution, `{type}-{year}-{number}` otherwise."""

import re
from typing import Annotated

from pydantic import AfterValidator

ACT_CODES: dict[str, str] = {
    "cp": "Codul penal",
    "cpp": "Codul de procedură penală",
    "cc": "Codul contravențional",
    "cf": "Codul fiscal",
    "const": "Constituția Republicii Moldova",
}
"""Short act code -> official title. New codes are added here."""

NUMBERED_ACT_RE = re.compile(r"(?P<type>[a-z]+)-(?P<year>\d{4})-(?P<number>[1-9]\d*)")
"""`{type}-{year}-{number}`, for example `lege-2024-1` or `hp-2023-48`."""


def is_act_id(value: str) -> bool:
    """True when `value` is a known short code or a well formed numbered act id."""
    return value in ACT_CODES or NUMBERED_ACT_RE.fullmatch(value) is not None


def numbered_act_id(act_type: str, year: int, number: int | str) -> str:
    """Build `{type}-{year}-{number}`, for example `numbered_act_id("lege", 2024, 1) == "lege-2024-1"`."""
    value = f"{act_type.strip().lower()}-{year}-{str(number).strip()}"
    if NUMBERED_ACT_RE.fullmatch(value) is None:
        raise ValueError(f"not a valid numbered act id: {value!r}")
    return value


def validate_act_id(value: str) -> str:
    """Return `value` unchanged, or raise ValueError when it is not a valid act id."""
    if not is_act_id(value):
        raise ValueError(f"unknown act code or malformed act id: {value!r}")
    return value


ActId = Annotated[str, AfterValidator(validate_act_id)]
"""A validated act id for use in Pydantic models."""
