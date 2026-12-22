"""The settings registry (F-03-T01, T02; REQ-SET-001, REQ-SET-004; tech spec #19 req. 1, 6).

Every setting is declared once, in ``catalogue.py``, as a ``SettingDef``: key, area (a Master PRD
§11 area), label and help, scope, type, default, allowed range or choices, the permission that
changes it, and whether its feature is built yet (``stage``). Values set by the clinic live in
``setting_value`` rows; a value that is not set uses the default declared here.

``check_catalogue`` and ``scan_setting_keys`` are the registry check: the tests fail on an
inconsistent entry and on a key read through ``get_setting`` that is not declared.

A setting read without an organisation (the per-address sign-in limit, the backup job, the
bootstrap command's password rule) is ``installation_only``: it is shown read-only on Admin ›
Settings ("Set by the server installation") and cannot be changed per organisation, because an
organisation value would be silently ignored (Product Owner decision 7760574233).
``scan_unscoped_reads`` and ``check_installation_reads`` make the registry check fail when such a
setting is changeable.
"""

import ast
import re
from collections.abc import Collection, Iterable, Mapping
from dataclasses import dataclass
from datetime import time
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

from app.core.permissions import PERMISSIONS

# (code, title) in Master PRD §11 order: one tab each on Admin › Settings.
AREAS: tuple[tuple[str, str], ...] = (
    ("organisation", "Organisation and print"),
    ("numbering", "Numbering"),
    ("security", "Security"),
    ("registration", "Registration"),
    ("appointments", "Appointments"),
    ("consultation", "Consultation"),
    ("procedures", "Procedures and packages"),
    ("followups", "Follow-ups"),
    ("pharmacy", "Pharmacy and stock"),
    ("billing", "Billing and payments"),
    ("messages", "Messages"),
    ("locations", "Outside locations"),
    ("reports", "Reports and data"),
    ("migration", "Migration"),
)
AREA_CODES = tuple(code for code, _ in AREAS)

SCOPES = ("organisation", "branch", "role", "user")
# ``list`` holds several strings (for example the export formats); ``secret`` is stored encrypted
# once F-24 builds encryption, and until then cannot be stored at all (inv#7). ``master_ref`` (F-11) holds
# the id of a row of the master named by ``master``, of the same organisation and active when it is saved
# (checked by the service, which has the database).
TYPES = ("bool", "int", "decimal", "text", "choice", "list", "time", "secret", "master_ref")
# The largest id (PostgreSQL ``bigint`` primary keys).
MAX_ID = 2**63 - 1
STAGES = ("built", "later")
ROLE_COMBINE = ("max", "min")

MANAGE = "admin.settings.manage"
DEFAULT_TEXT_LENGTH = 2000
_TIME = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")
_FEATURE = re.compile(r"^F-\d\d$")


@dataclass(frozen=True)
class SettingDef:
    key: str
    area: str
    label: str
    help: str
    scope: str
    type: str
    default: Any
    minimum: Any = None
    maximum: Any = None
    choices: tuple[str, ...] | None = None
    nullable: bool = False
    max_length: int | None = None
    permission: str = MANAGE
    stage: str = "built"
    feature: str | None = None  # the feature that builds a Later-stage setting, for example "F-11"
    role_combine: str | None = None  # role scope: "max" = the highest value is the most generous
    # Read without an organisation (server-wide): shown read-only, never stored per organisation.
    installation_only: bool = False
    # For type ``master_ref``: the key of the master whose row the value names (F-11).
    master: str | None = None

    @property
    def secret(self) -> bool:
        return self.type == "secret"


class InvalidValue(ValueError):
    """A value of the wrong type, outside the range or not among the choices."""


def _number(value: Any, kind: str) -> int | Decimal:
    if kind == "int":
        if isinstance(value, bool) or not isinstance(value, int):
            raise InvalidValue("Enter a whole number.")
        return value
    # A JSON number arrives as float: converting through its shortest text form keeps 12.5 as
    # Decimal("12.5"), with no binary error (Verify R1). NaN and infinity are refused below.
    if isinstance(value, bool) or not isinstance(value, (int, float, str, Decimal)):
        raise InvalidValue("Enter a number.")
    try:
        number = Decimal(str(value).strip())
    except InvalidOperation as exc:
        raise InvalidValue("Enter a number.") from exc
    if not number.is_finite():
        raise InvalidValue("Enter a number.")
    return number


def validate_value(defn: SettingDef, value: Any) -> Any:
    """Return ``value`` in its stored form (JSON), or raise ``InvalidValue``."""
    if value is None:
        if defn.nullable:
            return None
        raise InvalidValue("A value is required.")
    kind = defn.type
    if kind == "bool":
        if not isinstance(value, bool):
            raise InvalidValue("Choose on or off.")
        return value
    if kind in ("int", "decimal"):
        number = _number(value, kind)
        if defn.minimum is not None and number < defn.minimum:
            raise InvalidValue(f"The lowest allowed value is {defn.minimum}.")
        if defn.maximum is not None and number > defn.maximum:
            raise InvalidValue(f"The highest allowed value is {defn.maximum}.")
        return number if kind == "int" else str(number)
    if kind == "text":
        if not isinstance(value, str):
            raise InvalidValue("Enter text.")
        if len(value) > (defn.max_length or DEFAULT_TEXT_LENGTH):
            raise InvalidValue("The text is too long.")
        return value
    if kind == "choice":
        if not isinstance(value, str) or value not in (defn.choices or ()):
            raise InvalidValue(f"Choose one of: {', '.join(defn.choices or ())}.")
        return value
    if kind == "list":
        if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
            raise InvalidValue("Choose a list of values.")
        if len(set(value)) != len(value):
            raise InvalidValue("A value is chosen twice.")
        if defn.choices is not None and not set(value) <= set(defn.choices):
            raise InvalidValue(f"Choose from: {', '.join(defn.choices)}.")
        return list(value)
    if kind == "time":
        if not isinstance(value, str) or not _TIME.match(value):
            raise InvalidValue("Enter a time as HH:MM.")
        return value
    if kind == "master_ref":
        if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= MAX_ID:
            raise InvalidValue("Choose a value from the list.")
        return value
    raise InvalidValue("This setting cannot be stored yet.")  # secret, or an unknown type


def from_stored(defn: SettingDef, stored: Any) -> Any:
    """The Python value of a stored (JSON) value: decimals come back as ``Decimal``."""
    if stored is None:
        return None
    if defn.type == "decimal":
        return Decimal(str(stored))
    if defn.type == "list":
        return list(stored)
    return stored


def to_json(defn: SettingDef, value: Any) -> Any:
    """A value as the API returns it (decimals as text, so no precision is lost)."""
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, time):
        return value.strftime("%H:%M")
    return value


# --- The registry check (REQ-SET-004) -------------------------------------------------------------


def _entry_problems(
    name: str, defn: SettingDef, permissions: Mapping[str, Any], masters: Collection[str]
) -> list[str]:
    problems: list[str] = []
    if defn.key != name:
        problems.append(f"{name}: declared under another key ({defn.key})")
    if not _KEY.match(name):
        problems.append(f"{name}: a key is lower-case words joined by dots")
    if defn.area not in AREA_CODES:
        problems.append(f"{name}: unknown area {defn.area!r}")
    if defn.scope not in SCOPES:
        problems.append(f"{name}: unknown scope {defn.scope!r}")
    if defn.type not in TYPES:
        problems.append(f"{name}: unknown type {defn.type!r}")
    if defn.permission not in permissions:
        problems.append(f"{name}: unknown permission {defn.permission!r}")
    if defn.stage not in STAGES:
        problems.append(f"{name}: unknown stage {defn.stage!r}")
    if defn.stage == "later" and not _FEATURE.match(defn.feature or ""):
        problems.append(f"{name}: a Later-stage setting names the feature that builds it")
    if defn.scope == "role" and defn.role_combine not in ROLE_COMBINE:
        problems.append(f"{name}: a role-scoped setting says which value is the most generous")
    if defn.scope != "role" and defn.role_combine is not None:
        problems.append(f"{name}: role_combine is only for role-scoped settings")
    if defn.secret and defn.stage == "built":
        problems.append(f"{name}: a secret setting cannot be built before encryption exists (F-24)")
    if defn.installation_only and defn.scope != "organisation":
        problems.append(f"{name}: an installation setting is read for the whole server (organisation scope)")
    if defn.installation_only and defn.stage != "built":
        problems.append(f"{name}: an installation setting is read by built code (stage built)")
    if defn.type in ("choice",) and not defn.choices:
        problems.append(f"{name}: a choice setting lists its choices")
    if defn.type == "master_ref" and defn.master not in masters:
        problems.append(f"{name}: a master_ref setting names a declared master (not {defn.master!r})")
    if defn.type != "master_ref" and defn.master is not None:
        problems.append(f"{name}: only a master_ref setting names a master")
    if defn.type in TYPES and not defn.secret:
        try:
            validate_value(defn, to_json(defn, defn.default))
        except InvalidValue as exc:
            problems.append(f"{name}: the default {defn.default!r} is not allowed ({exc})")
    elif defn.secret and defn.default is not None:
        problems.append(f"{name}: a secret setting has no default")
    return problems


def check_catalogue(
    entries: Mapping[str, SettingDef],
    permissions: Mapping[str, Any] = PERMISSIONS,
    masters: Collection[str] | None = None,
) -> list[str]:
    """Every inconsistency in ``entries``; an empty list when the catalogue is sound. ``masters`` are the
    declared master keys a ``master_ref`` setting may name (by default the masters catalogue's)."""
    if masters is None:
        # Imported here: the masters catalogue reads settings, so it is loaded after this module.
        from app.modules.masters.catalogue import MASTERS

        masters = set(MASTERS)
    problems: list[str] = []
    for name, defn in entries.items():
        problems.extend(_entry_problems(name, defn, permissions, masters))
    return problems


# A key is lower-case words joined by dots, for example ``security.lockout_attempts``.
KEY_PATTERN = r"[a-z][a-z0-9_]*(?:\.[a-z0-9_]+)+"
_KEY = re.compile(rf"^{KEY_PATTERN}$")
# Any string literal passed first to get_setting, key-shaped or not.
_GET_SETTING = re.compile(r"""\bget_setting\(\s*(['"])([^'"]+)\1""")


def scan_setting_keys(root: Path, files: Iterable[Path] | None = None) -> dict[str, list[str]]:
    """Every literal key read through ``get_setting`` under ``root``, with where it is read."""
    found: dict[str, list[str]] = {}
    for path in sorted(files if files is not None else root.rglob("*.py")):
        text = path.read_text(encoding="utf-8")
        for match in _GET_SETTING.finditer(text):
            line = text.count("\n", 0, match.start()) + 1
            found.setdefault(match.group(2), []).append(f"{path.relative_to(root)}:{line}")
    return found


def _is_get_setting(func: ast.expr) -> bool:
    return (isinstance(func, ast.Name) and func.id == "get_setting") or (
        isinstance(func, ast.Attribute) and func.attr == "get_setting"
    )


def _without_organisation(call: ast.Call) -> bool:
    for kw in call.keywords:
        if kw.arg == "organisation_id":
            return isinstance(kw.value, ast.Constant) and kw.value.value is None
        if kw.arg is None:  # **kwargs: cannot tell, treat as scoped
            return False
    return True


def scan_unscoped_reads(root: Path, files: Iterable[Path] | None = None) -> dict[str, list[str]]:
    """Every literal key read through ``get_setting`` without an organisation under ``root``."""
    found: dict[str, list[str]] = {}
    for path in sorted(files if files is not None else root.rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if not (isinstance(node, ast.Call) and _is_get_setting(node.func) and node.args):
                continue
            first = node.args[0]
            if (
                isinstance(first, ast.Constant)
                and isinstance(first.value, str)
                and _without_organisation(node)
            ):
                found.setdefault(first.value, []).append(f"{path.relative_to(root)}:{node.lineno}")
    return found


def check_installation_reads(
    entries: Mapping[str, SettingDef], unscoped: Mapping[str, Iterable[str]]
) -> list[str]:
    """Problems where a setting read without an organisation could be changed per organisation."""
    problems: list[str] = []
    for key, where in sorted(unscoped.items()):
        defn = entries.get(key)
        places = ", ".join(where)
        if defn is None:
            problems.append(f"{key}: read without an organisation ({places}) but not in the registry")
        elif not defn.installation_only:
            problems.append(
                f"{key}: read without an organisation ({places}), so it must be installation_only "
                "(an organisation value would be ignored)"
            )
    return problems
