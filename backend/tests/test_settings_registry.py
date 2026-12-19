"""Registry check (Master PRD F-03-T02, carried by F-03-T01; REQ-SET-004; PRD req. 6; AC6).

The automated test fails when the code reads a setting key that is not in the registry, and when a
registry entry is inconsistent. Each check is shown failing on a deliberately broken in-memory
catalogue, and passing on the real one.
"""

import dataclasses
import importlib
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

APP = Path(__file__).resolve().parents[1] / "app"


def _mod(name: str) -> ModuleType:
    try:
        return importlib.import_module(name)
    except ModuleNotFoundError as exc:  # reported as a failed assertion, not a collection error
        pytest.fail(f"{name} is missing ({exc})")


def _registry() -> ModuleType:
    return _mod("app.modules.settings.registry")


def _catalogue() -> dict[str, Any]:
    return dict(_mod("app.modules.settings.catalogue").CATALOGUE)


def _entry(**changes: Any) -> Any:
    base = dict(
        key="test.sample", area="security", label="Sample", help="Invented", scope="organisation",
        type="int", default=5, minimum=1, maximum=10,
    )  # fmt: skip
    base.update(changes)
    return _registry().SettingDef(**base)


def _problems(entries: dict[str, Any]) -> list[str]:
    return list(_registry().check_catalogue(entries))


# --- The real code and catalogue ----------------------------------------------------------------


def test_every_key_the_code_reads_is_in_the_registry():
    used = _registry().scan_setting_keys(APP)
    assert len(used) >= 12, f"the scan found too few get_setting calls: {sorted(used)}"
    assert "security.lockout_attempts" in used and "backup.keep_sets" in used
    missing = sorted(set(used) - set(_catalogue()))
    assert missing == [], f"get_setting keys not in the registry: {missing}"


def test_the_real_catalogue_is_consistent():
    assert _problems(_catalogue()) == []


def test_the_stub_is_gone():
    assert not (APP / "core" / "settings_stub.py").exists()
    hits = [p for p in APP.rglob("*.py") if "settings_stub" in p.read_text(encoding="utf-8")]
    assert hits == [], f"still importing the stub: {hits}"


# --- Each check on a broken catalogue -------------------------------------------------------------


def test_scan_fails_on_a_key_not_in_the_registry(tmp_path):
    (tmp_path / "pkg").mkdir()
    (tmp_path / "pkg" / "uses.py").write_text(
        "from x import get_setting\n"
        "a = get_setting('security.lockout_attempts')\n"
        'b = get_setting(\n    "never.declared.anywhere", organisation_id=1\n)\n',
        encoding="utf-8",
    )
    used = _registry().scan_setting_keys(tmp_path)
    assert set(used) == {"security.lockout_attempts", "never.declared.anywhere"}
    assert sorted(set(used) - set(_catalogue())) == ["never.declared.anywhere"]


@pytest.mark.parametrize(
    ("name", "changes"),
    [
        ("default above its maximum", {"default": 11}),
        ("default below its minimum", {"default": 0}),
        ("default of the wrong type", {"default": "five"}),
        ("choice default not among the choices", {"type": "choice", "default": "c", "choices": ("a", "b"),
                                                  "minimum": None, "maximum": None}),
        ("choice without choices", {"type": "choice", "default": "a", "choices": None,
                                    "minimum": None, "maximum": None}),
        ("unknown area", {"area": "astrology"}),
        ("unknown scope", {"scope": "department"}),
        ("unknown type", {"type": "colour"}),
        ("unknown permission", {"permission": "admin.settings.everything"}),
        ("role scope without role_combine", {"scope": "role"}),
        ("role_combine outside role scope", {"role_combine": "max"}),
        ("built secret", {"type": "secret", "default": None, "minimum": None, "maximum": None,
                          "nullable": True, "stage": "built"}),
        ("later stage without its feature", {"stage": "later", "feature": None}),
        ("unknown stage", {"stage": "someday"}),
        ("null default without nullable", {"default": None}),
    ],
)  # fmt: skip
def test_check_fails_on_a_broken_entry(name, changes):
    broken = _catalogue()
    entry = _entry(**changes)
    broken[entry.key] = entry
    problems = _problems(broken)
    assert problems, f"{name}: the registry check did not fail"
    assert all("test.sample" in p for p in problems), problems


def test_check_fails_when_the_dict_key_and_the_entry_key_differ():
    broken = _catalogue()
    broken["test.other"] = _entry()
    assert _problems(broken)


def test_a_consistent_test_entry_passes():
    entries = _catalogue()
    entries["test.sample"] = _entry()
    entries["test.role"] = _entry(key="test.role", scope="role", role_combine="max")
    entries["test.secret"] = _entry(
        key="test.secret", type="secret", default=None, minimum=None, maximum=None,
        nullable=True, stage="later", feature="F-24",
    )  # fmt: skip
    assert _problems(entries) == []


def test_entries_are_frozen():
    entry = _entry()
    with pytest.raises(dataclasses.FrozenInstanceError):
        entry.default = 6


# --- Product Owner decision 7760574233: a setting read without an organisation ------------------


def _installation_check(entries: dict[str, Any], unscoped: dict[str, list[str]]) -> list[str]:
    check = getattr(_registry(), "check_installation_reads", None)
    assert callable(check), "registry.check_installation_reads is missing"
    return list(check(entries, unscoped))


def _scan_unscoped(root: Path) -> dict[str, list[str]]:
    scan = getattr(_registry(), "scan_unscoped_reads", None)
    assert callable(scan), "registry.scan_unscoped_reads is missing"
    return dict(scan(root))


def _has_flag() -> bool:
    return "installation_only" in {f.name for f in dataclasses.fields(_registry().SettingDef)}


def test_the_code_reads_installation_settings_without_an_organisation():
    unscoped = _scan_unscoped(APP)
    for key in ("security.sign_in_attempts_per_minute", "backup.keep_sets", "security.password_min_length"):
        assert key in unscoped, f"{key} is no longer read without an organisation: {sorted(unscoped)}"
    assert "security.lockout_attempts" not in unscoped
    assert _installation_check(_catalogue(), unscoped) == []


def test_scan_finds_reads_without_an_organisation(tmp_path):
    (tmp_path / "pkg").mkdir()
    (tmp_path / "pkg" / "uses.py").write_text(
        "from x import get_setting\n"
        "a = get_setting('security.lockout_attempts', organisation_id=org, db=db)\n"
        "b = get_setting('backup.keep_sets')\n"
        "c = get_setting(\n    'files.link_minutes', organisation_id=None\n)\n"
        "d = service.get_setting('files.max_upload_mb', db=db)\n",
        encoding="utf-8",
    )
    assert set(_scan_unscoped(tmp_path)) == {"backup.keep_sets", "files.link_minutes", "files.max_upload_mb"}


def test_check_fails_when_a_setting_read_without_an_organisation_is_changeable():
    assert _has_flag(), "SettingDef has no installation_only flag"
    broken = _catalogue()
    key = "security.password_min_length"
    broken[key] = dataclasses.replace(broken[key], installation_only=False)
    problems = _installation_check(broken, {key: ["cli.py:29"]})
    assert problems and all(key in p for p in problems), problems
    assert _installation_check(broken, {"never.declared": ["x.py:1"]}), "an undeclared unscoped read passes"


def test_check_fails_on_an_installation_entry_outside_organisation_scope_or_not_built():
    assert _has_flag(), "SettingDef has no installation_only flag"
    for changes in (
        {"installation_only": True, "scope": "branch"},
        {"installation_only": True, "stage": "later", "feature": "F-23"},
    ):
        broken = _catalogue()
        entry = _entry(**changes)
        broken[entry.key] = entry
        problems = _problems(broken)
        assert problems and all("test.sample" in p for p in problems), (changes, problems)


# --- Decimal values (Verify R1) ------------------------------------------------------------------


def _decimal_entry() -> Any:
    return _entry(type="decimal", default="0", minimum=0, maximum=100)


@pytest.mark.parametrize(
    ("value", "stored"),
    [(12.5, "12.5"), (0.1, "0.1"), (100.0, "100.0"), (7, "7"), ("12.25", "12.25")],
)
def test_a_decimal_setting_accepts_a_json_number_without_binary_error(value, stored):
    assert _registry().validate_value(_decimal_entry(), value) == stored


@pytest.mark.parametrize("value", [100.5, -0.5])
def test_a_decimal_json_number_outside_the_range_is_refused(value):
    with pytest.raises(_registry().InvalidValue):
        _registry().validate_value(_decimal_entry(), value)


@pytest.mark.parametrize("value", [True, False, float("nan"), float("inf"), float("-inf")])
def test_a_decimal_setting_refuses_bool_nan_and_infinity(value):
    with pytest.raises(_registry().InvalidValue):
        _registry().validate_value(_decimal_entry(), value)


# --- The first branch-scoped entry (F-10-T1; PRD #62 req. 15) ------------------------------------


def test_a_branch_scoped_setting_takes_the_branch_value_else_the_organisation_value_else_the_default(
    db, world, set_setting
):
    """``journeys.enabled`` is declared for the organisation with a per-branch override."""
    assert "journeys.enabled" in _catalogue(), "journeys.enabled is not declared"
    assert _catalogue()["journeys.enabled"].scope == "branch"
    from app.modules.settings.service import get_setting

    org = world.organisation.id
    a1, a2 = world.branches

    def value(branch) -> bool:
        return get_setting("journeys.enabled", organisation_id=org, branch_id=branch.id, db=db)

    assert (value(a1), value(a2)) == (True, True)  # the default
    set_setting("journeys.enabled", False, organisation_id=org)
    assert (value(a1), value(a2)) == (False, False)  # the organisation value
    set_setting("journeys.enabled", True, organisation_id=org, branch_id=a2.id)
    assert (value(a1), value(a2)) == (False, True)  # the branch override
