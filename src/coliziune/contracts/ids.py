"""Provision ids and version ids (contract 1).

A provision id is `md/{act}/{unit}[/{unit}...]` with units `art-{n}`, `alin-{n}`, `lit-{x}`, `pct-{n}`.
A superscript is written `-{n}` after the number: art. 106¹ is `art-106-1`, alin. (1¹) is `alin-1-1`.
A version id is `{provision_id}@{valid_from}`, for example `md/cp/art-326/alin-1@2024-01-25`.

Never build ids by hand: use `ProvisionId.parse`, `provision_id(...)` and `version_id(...)`.
"""

import re
from dataclasses import dataclass
from datetime import date
from typing import Annotated, Literal, NamedTuple, get_args

from pydantic import AfterValidator

from coliziune.contracts.acts import validate_act_id

UnitKind = Literal["art", "alin", "lit", "pct"]
UNIT_KINDS: tuple[UnitKind, ...] = get_args(UnitKind)

JURISDICTION = "md"

_NUMBER = r"[1-9]\d*(?:-[1-9]\d*)?"
_LETTER = r"[a-z]+(?:-[1-9]\d*)?"
UNIT_VALUE_RE: dict[UnitKind, re.Pattern[str]] = {
    "art": re.compile(_NUMBER),
    "alin": re.compile(_NUMBER),
    "pct": re.compile(_NUMBER),
    "lit": re.compile(_LETTER),
}
"""Allowed unit values per kind, already in id form (`106-1`, `b`)."""

UNIT_RE = re.compile(rf"(?:art|alin|pct)-{_NUMBER}|lit-{_LETTER}")
"""One unit segment, for example `art-106-1` or `lit-b`."""

PROVISION_ID_RE = re.compile(
    rf"md/(?P<act>[a-z]+(?:-\d{{4}}-[1-9]\d*)?)(?P<units>(?:/(?:{UNIT_RE.pattern}))+)"
)
"""Shape of a provision id. `ProvisionId.parse` also checks the act code and the unit order."""

VERSION_ID_RE = re.compile(
    rf"(?P<provision_id>{PROVISION_ID_RE.pattern})@(?P<valid_from>\d{{4}}-\d{{2}}-\d{{2}})"
)
"""Shape of a version id: a provision id, `@`, an ISO date."""

_SUPERSCRIPT_DIGITS = str.maketrans("⁰¹²³⁴⁵⁶⁷⁸⁹", "0123456789")
_SUPERSCRIPT_RUN_RE = re.compile(r"[⁰¹²³⁴⁵⁶⁷⁸⁹]+")


class Unit(NamedTuple):
    """One level of a provision id, for example `Unit("art", "106-1")`."""

    kind: UnitKind
    value: str

    def __str__(self) -> str:
        return f"{self.kind}-{self.value}"


def normalize_unit_value(kind: UnitKind, raw: str | int) -> str:
    """Turn a value as written in a law into id form.

    `"106¹"`, `"106^1"` and `"106-1"` all become `"106-1"`; `"(1¹)"` becomes `"1-1"`; `"b)"` becomes `"b"`.
    """
    text = str(raw).strip().lower().strip("()").strip()
    text = _SUPERSCRIPT_RUN_RE.sub(lambda m: "-" + m.group().translate(_SUPERSCRIPT_DIGITS), text)
    text = text.replace("^", "-").replace(" ", "")
    if UNIT_VALUE_RE[kind].fullmatch(text) is None:
        raise ValueError(f"invalid value for {kind}: {raw!r}")
    return text


@dataclass(frozen=True, slots=True)
class ProvisionId:
    """A parsed provision id. `str(pid)` gives the canonical form."""

    act: str
    units: tuple[Unit, ...]

    def __post_init__(self) -> None:
        validate_act_id(self.act)
        if not self.units:
            raise ValueError("a provision id needs at least one unit")
        kinds = [unit.kind for unit in self.units]
        if len(set(kinds)) != len(kinds):
            raise ValueError(f"repeated unit kind in {kinds}")
        if "art" in kinds and kinds[0] != "art":
            raise ValueError("art must be the first unit")
        for unit in self.units:
            if unit.kind not in UNIT_KINDS or UNIT_VALUE_RE[unit.kind].fullmatch(unit.value) is None:
                raise ValueError(f"invalid unit {unit!r}")

    @classmethod
    def parse(cls, value: str) -> "ProvisionId":
        """Parse a canonical id such as `md/cp/art-106-1/alin-2`; raise ValueError otherwise."""
        match = PROVISION_ID_RE.fullmatch(value)
        if match is None:
            raise ValueError(f"malformed provision id: {value!r}")
        units = tuple(_parse_unit(segment) for segment in match["units"].strip("/").split("/"))
        return cls(act=match["act"], units=units)

    def __str__(self) -> str:
        return "/".join([JURISDICTION, self.act, *(str(unit) for unit in self.units)])

    @property
    def parent(self) -> "ProvisionId | None":
        """The enclosing provision, or None for a top-level unit."""
        if len(self.units) == 1:
            return None
        return ProvisionId(self.act, self.units[:-1])

    @property
    def leaf(self) -> Unit:
        """The innermost unit."""
        return self.units[-1]

    def child(self, kind: UnitKind, value: str | int) -> "ProvisionId":
        """The id of a unit inside this one, for example `pid.child("lit", "b)")`."""
        return ProvisionId(self.act, (*self.units, Unit(kind, normalize_unit_value(kind, value))))

    def version(self, valid_from: date) -> str:
        """The version id of this provision valid from `valid_from`."""
        return version_id(self, valid_from)


def _parse_unit(segment: str) -> Unit:
    kind, _, value = segment.partition("-")
    if kind not in UNIT_KINDS:
        raise ValueError(f"unknown unit kind: {segment!r}")
    return Unit(kind, value)  # type: ignore[arg-type]


def provision_id(
    act: str,
    *,
    art: str | int | None = None,
    alin: str | int | None = None,
    pct: str | int | None = None,
    lit: str | int | None = None,
) -> ProvisionId:
    """Build an id from citation parts, outermost first: art, alin, pct, lit.

    `provision_id("cp", art="106¹", alin="(2)")` is `md/cp/art-106-1/alin-2`.
    For other orders (a `lit` holding a `pct`), use `ProvisionId.child`.
    """
    parts: list[tuple[UnitKind, str | int | None]] = [
        ("art", art),
        ("alin", alin),
        ("pct", pct),
        ("lit", lit),
    ]
    units = tuple(Unit(kind, normalize_unit_value(kind, raw)) for kind, raw in parts if raw is not None)
    return ProvisionId(act, units)


def is_provision_id(value: str) -> bool:
    """True when `value` is a valid canonical provision id."""
    try:
        ProvisionId.parse(value)
    except ValueError:
        return False
    return True


def version_id(provision: ProvisionId | str, valid_from: date) -> str:
    """`{provision_id}@{YYYY-MM-DD}`."""
    pid = provision if isinstance(provision, ProvisionId) else ProvisionId.parse(provision)
    return f"{pid}@{valid_from.isoformat()}"


def parse_version_id(value: str) -> tuple[ProvisionId, date]:
    """Split a version id into its provision id and valid-from date; raise ValueError when malformed."""
    match = VERSION_ID_RE.fullmatch(value)
    if match is None:
        raise ValueError(f"malformed version id: {value!r}")
    return ProvisionId.parse(match["provision_id"]), date.fromisoformat(match["valid_from"])


def _validate_provision_id(value: str) -> str:
    return str(ProvisionId.parse(value))


def _validate_version_id(value: str) -> str:
    parse_version_id(value)
    return value


ProvisionIdStr = Annotated[str, AfterValidator(_validate_provision_id)]
"""A canonical provision id string, validated, for use in Pydantic models."""

VersionIdStr = Annotated[str, AfterValidator(_validate_version_id)]
"""A version id string, validated, for use in Pydantic models."""
