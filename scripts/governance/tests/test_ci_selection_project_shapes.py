"""The CI selector and the review-staleness rule on projects that are not services-shaped.

A Laravel monolith (one component, PHP tests) and a React/Node project (a frontend
component under ``src/``, a server, a nested shared package) are each loaded through their
own configuration (``tests/fixtures/config/{laravel,react}-config.json``) in a subprocess
with ``DIA_WORKFLOW_CONFIG``, so the engine reads nothing from the suite's reference
configuration. Each shape must: select the right component and its configured command,
fail closed on an unknown path (every component's ``full`` command), detect integration
tests without Python, apply the Micro allowlist to the project's own asset directories, and
keep ``fan_out`` (CI selection and review staleness) distinct from ``fan_out_also`` (CI
selection only), including for a nested path. ``ci_selection_config_problems`` is the
validator ``validate_workflow`` calls.
"""

from __future__ import annotations

import copy
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

GOV_DIR = Path(__file__).resolve().parents[1]
CONFIGS = GOV_DIR / "tests" / "fixtures" / "config"
sys.path.insert(0, str(GOV_DIR))

import dia_ci_select  # noqa: E402

DRIVER = r"""
import json, sys
import dia_ci_select as cs, dia_r4
root, call, payload = sys.argv[1], sys.argv[2], json.loads(sys.argv[3])
if call == "select":
    out = cs.select(payload, root=root)
elif call == "close":
    out = cs.close(payload, root=root)
elif call == "classify":
    out = [cs.classify(p) for p in payload]
elif call == "micro":
    out = [cs.micro_ok(p) for p in payload]
elif call == "marked":
    out = cs.marked_services(payload, root=root)
elif call == "stale":
    out = dia_r4.stale(payload[0], payload[1])
elif call == "problems":
    import dia_config
    out = cs.ci_selection_config_problems(dia_config.load_config())
print(json.dumps(out))
"""


def _run(config: str, call: str, payload, root: Path):
    env = {**os.environ, "DIA_WORKFLOW_CONFIG": str(CONFIGS / config), "PYTHONPATH": str(GOV_DIR)}
    done = subprocess.run(
        [sys.executable, "-c", DRIVER, str(root), call, json.dumps(payload)],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


def _write(root: Path, rel: str, text: str) -> None:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _commands(sel: dict) -> dict:
    return {c["component"]: (c["kind"], c["command"]) for c in sel["commands"]}


@pytest.fixture()
def laravel(tmp_path):
    _write(tmp_path, "tests/Unit/PlainTest.php", "<?php\nclass PlainTest {}\n")
    return tmp_path


@pytest.fixture()
def react(tmp_path):
    _write(tmp_path, "src/App.test.tsx", "test('x', () => {})\n")
    _write(tmp_path, "server/test/users.test.ts", "test('y', () => {})\n")
    return tmp_path


# ------------------------------------------------------------------ (a) selection


def test_laravel_code_change_selects_app_and_its_focused_command(laravel):
    sel = _run("laravel-config.json", "select", ["app/Http/Controllers/UserController.php"], laravel)
    assert sel["full"] is False and sel["frontend"] is False and sel["corpus"] is True
    assert [c["name"] for c in sel["components"]] == ["app"]
    assert sel["components"][0]["status"] == "tests"
    assert sel["components"][0]["commands"] == {
        "focused": "php artisan test tests",
        "full": "php artisan test",
        "integration": "php artisan test --group=integration",
    }
    assert _commands(sel) == {"app": ("focused", "php artisan test tests")}


def test_react_server_change_selects_only_server_and_web_change_only_the_frontend(react):
    sel = _run("react-config.json", "select", ["server/src/routes/users.ts"], react)
    assert [c["name"] for c in sel["components"]] == ["server"] and sel["frontend"] is False
    assert _commands(sel) == {"server": ("focused", "npm --prefix server test -- server/test")}
    sel = _run("react-config.json", "select", ["src/components/Button.tsx"], react)
    assert sel["components"] == [] and sel["frontend"] is True
    assert _commands(sel) == {"web": ("focused", "npx vitest run src")}
    assert sel["reasons"] == {"src/components/Button.tsx": "frontend"}


# ----------------------------------------------------------- (b) fail closed


@pytest.mark.parametrize("path", ["docker/Dockerfile", "Makefile", "artisan", ".github/ci.yml"])
def test_laravel_unknown_path_fails_closed_to_every_full_command(laravel, path):
    sel = _run("laravel-config.json", "select", ["app/Models/User.php", path], laravel)
    assert sel["full"] is True and sel["reasons"][path] == "fail-closed"
    assert _commands(sel) == {"app": ("full", "php artisan test")}


@pytest.mark.parametrize("changed", [None, []])
def test_an_empty_or_undeterminable_diff_fails_closed(react, changed):
    sel = _run("react-config.json", "select", changed, react)
    assert sel["full"] is True and sel["frontend"] is True
    assert _commands(sel) == {
        "server": ("full", "npm --prefix server test"),
        "web": ("full", "npm run test:web"),
    }


def test_a_path_under_no_component_is_never_silently_dropped(react):
    sel = _run("react-config.json", "select", ["scripts/deploy.sh"], react)
    assert sel["full"] is True and sel["reasons"] == {"scripts/deploy.sh": "fail-closed"}


def test_no_service_or_frontend_directory_is_assumed(laravel):
    """Laravel has no ``services/`` or ``frontend/`` layout: those paths are unknown."""
    got = _run("laravel-config.json", "classify", ["services/a/x.php", "frontend/src/x.ts"], laravel)
    assert got == ["fail-closed", "fail-closed"]


# ---------------------------------------------- (c) integration detection, no Python


def test_laravel_integration_tests_are_found_by_group_annotation(tmp_path):
    _write(tmp_path, "tests/Feature/CheckoutTest.php", "<?php\n/** @group integration */\nclass A {}\n")
    _write(tmp_path, "tests/Unit/PlainTest.php", "<?php\nclass B {}\n")
    changed = ["app/Models/Order.php"]
    assert _run("laravel-config.json", "marked", changed, tmp_path) == ["app"]
    close = _run("laravel-config.json", "close", changed, tmp_path)
    assert close["suites"]["app"]["command"] == "php artisan test --group=integration"
    assert _commands(close) == {"app": ("integration", "php artisan test --group=integration")}


def test_laravel_without_the_annotation_has_no_integration_trigger(laravel):
    assert _run("laravel-config.json", "marked", ["app/Models/Order.php"], laravel) == []


def test_react_integration_tests_are_found_by_file_glob_and_pattern(react):
    _write(react, "server/test/db.integration.test.ts", "describe('db', () => {})\n")
    assert _run("react-config.json", "marked", ["server/src/db.ts"], react) == ["server"]
    # an unchanged component is never reported, and a non-matching file name never counts
    assert _run("react-config.json", "marked", ["src/main.tsx"], react) == []
    _write(react, "src/helpers.ts", "describe('not a test file', () => {})\n")
    assert _run("react-config.json", "marked", ["src/main.tsx"], react) == []
    _write(react, "src/Cart.integration.test.ts", "describe('cart', () => {})\n")
    assert _run("react-config.json", "marked", ["src/main.tsx"], react) == ["web"]


# --------------------------------------------------------------- (d) Micro


@pytest.mark.parametrize(
    "path, ok",
    [
        ("public/images/logo.png", True),
        ("resources/images/hero.jpg", True),
        ("resources/css/app.css", True),
        ("README.md", True),
        ("public/index.php", False),
        ("resources/views/home.blade.php", False),
        ("Docs/features/7/PRD.md", False),
        ("public/../.env", False),
        ("frontend/public/a.png", False),
        ("src/assets/logo.png", False),
    ],
)
def test_laravel_micro_uses_the_projects_own_asset_dirs(laravel, path, ok):
    assert _run("laravel-config.json", "micro", [path], laravel) == [ok]


@pytest.mark.parametrize(
    "path, ok",
    [
        ("public/favicon.ico", True),
        ("src/assets/logo.svg", True),
        ("src/styles/app.css", True),
        ("src/App.tsx", False),
        ("server/index.ts", False),
        ("public/images/x.php", False),
        ("resources/images/hero.jpg", False),
        ("skills/x/SKILL.md", False),
    ],
)
def test_react_micro_uses_the_projects_own_asset_dirs(react, path, ok):
    assert _run("react-config.json", "micro", [path], react) == [ok]


# ------------------------------------------- (e) fan_out vs fan_out_also; staleness


def test_laravel_fan_out_and_fan_out_also(laravel):
    got = _run("laravel-config.json", "classify", ["composer.json", "composer.lock"], laravel)
    assert got == ["fan-out", "fan-out"], "CI selection reads fan_out and fan_out_also"
    # staleness reads fan_out only: composer.json yes, composer.lock (fan_out_also) no
    assert _run("laravel-config.json", "stale", [["composer.json"], ["app/a.php"]], laravel) is True
    assert _run("laravel-config.json", "stale", [["composer.lock"], ["composer.lock"]], laravel) is False
    # a configured component is one unit for staleness
    assert _run("laravel-config.json", "stale", [["routes/web.php"], ["app/a.php"]], laravel) is True


def test_react_nested_fan_out_path_selects_everything_and_makes_reviews_stale(react):
    sel = _run("react-config.json", "select", ["packages/shared/src/util.ts"], react)
    assert sel["full"] is False and sel["reasons"] == {"packages/shared/src/util.ts": "fan-out"}
    assert [c["name"] for c in sel["components"]] == ["server"] and sel["frontend"] is True
    assert set(_commands(sel)) == {"server", "web"}, "web opts into fan-out (selected_by_fan_out)"
    stale = lambda a, b: _run("react-config.json", "stale", [a, b], react)  # noqa: E731
    assert stale(["packages/shared/src/util.ts"], ["server/a.ts"]) is True
    assert stale(["server/a.ts"], ["packages/shared/index.ts"]) is True
    assert stale(["packages/shared-extras/x.ts"], ["server/a.ts"]) is False, "a `/` boundary"


def test_react_fan_out_also_is_ci_selection_only(react):
    path = "packages/config/eslint.json"
    sel = _run("react-config.json", "select", [path], react)
    assert sel["reasons"] == {path: "fan-out"} and {c["name"] for c in sel["components"]} == {"server"}
    assert _run("react-config.json", "stale", [[path], ["server/a.ts"]], react) is False
    assert _run("react-config.json", "stale", [["package.json"], ["server/a.ts"]], react) is True


def test_react_two_changes_in_different_components_are_not_stale(react):
    assert _run("react-config.json", "stale", [["src/App.tsx"], ["server/a.ts"]], react) is False
    assert _run("react-config.json", "stale", [["src/a.ts"], ["src/b.ts"]], react) is True
    assert _run("react-config.json", "stale", [["tsconfig.base.json"], ["src/b.ts"]], react) is False, (
        "fan_out_files select every component in CI only"
    )
    assert _run("react-config.json", "classify", ["tsconfig.base.json"], react) == ["fan-out"]


# ------------------------------- overlapping paths: fan-out outranks component ownership


def _agree(config, root, path, other="Docs/x.md"):
    """CI selection and review staleness must treat one path the same way: it is fan-out in
    both, or in neither (`other` lies under no component and no fan-out prefix)."""
    fan_out = _run(config, "classify", [path], root) == ["fan-out"]
    assert _run(config, "stale", [[path], [other]], root) is fan_out, path
    return fan_out


def test_laravel_fan_out_nested_under_the_component_is_fan_out(laravel):
    # `config/` is both a component path and a fan_out prefix
    assert _run("laravel-config.json", "classify", ["config/app.php"], laravel) == ["fan-out"]
    sel = _run("laravel-config.json", "select", ["config/app.php"], laravel)
    assert sel["reasons"] == {"config/app.php": "fan-out"} and sel["corpus"] is True
    assert [c["name"] for c in sel["components"]] == ["app"]
    assert _agree("laravel-config.json", laravel, "config/app.php") is True
    assert _agree("laravel-config.json", laravel, "app/a.php") is False  # plain component path
    assert _run("laravel-config.json", "classify", ["app/a.php"], laravel) == ["service"]
    # fan_out_also is CI selection only: fan-out for CI, not for staleness
    assert _run("laravel-config.json", "classify", ["composer.lock"], laravel) == ["fan-out"]
    assert _run("laravel-config.json", "stale", [["composer.lock"], ["Docs/x.md"]], laravel) is False


def _react_variant(tmp_path, web_selected_by_fan_out):
    cfg = json.loads((CONFIGS / "react-config.json").read_text(encoding="utf-8"))
    sel = cfg["ci_selection"]
    sel["fan_out"] += ["server/shared/", "src/shared/"]
    sel["fan_out_also"] += ["server/generated/"]
    web = sel["components"][0]
    if web_selected_by_fan_out:
        web["selected_by_fan_out"] = True
    else:
        web.pop("selected_by_fan_out", None)
    path = tmp_path / f"react-{web_selected_by_fan_out}.json"
    path.write_text(json.dumps(cfg), encoding="utf-8")
    return str(path)


@pytest.mark.parametrize("web_opts_in", [True, False])
def test_react_nested_fan_out_under_components_follows_the_fan_out_rule(react, tmp_path, web_opts_in):
    cfg = _react_variant(tmp_path, web_opts_in)
    for path in ("server/shared/util.ts", "src/shared/util.ts"):
        assert _run(cfg, "classify", [path], react) == ["fan-out"]
        assert _agree(cfg, react, path) is True
        sel = _run(cfg, "select", [path], react)
        assert sel["reasons"] == {path: "fan-out"} and sel["full"] is False
        assert [c["name"] for c in sel["components"]] == ["server"]
        assert {c["reasons"][0] for c in sel["components"]} == {"fan-out"}
        # frontend components are selected by fan-out only when they opt in
        assert sel["frontend"] is web_opts_in
        assert ("web" in _commands(sel)) is web_opts_in
    # siblings of the nested path stay ordinary component changes
    assert _run(cfg, "classify", ["server/a.ts", "src/App.tsx"], react) == ["service", "frontend"]
    only_web = _run(cfg, "select", ["src/App.tsx"], react)
    assert only_web["frontend"] is True and only_web["components"] == []
    assert _agree(cfg, react, "server/a.ts") is False and _agree(cfg, react, "src/App.tsx") is False
    # fan_out_also nested under a component: CI selection only, staleness unaffected
    assert _run(cfg, "classify", ["server/generated/x.ts"], react) == ["fan-out"]
    assert _run(cfg, "stale", [["server/generated/x.ts"], ["Docs/x.md"]], react) is False


# ---------------------------------------------------- the shared helper


def test_prefix_normalisation_and_nested_matching():
    import dia_config

    assert dia_config.norm_prefix("shared/") == "shared" == dia_config.norm_prefix("shared/**")
    assert dia_config.norm_prefix("a\\b/") == "a/b" and dia_config.norm_prefix("./x/") == "x"
    assert dia_config.norm_prefix(None) == "" and dia_config.prefixes(["", "a/", 3]) == ["a"]
    assert dia_config.under("packages/shared/x.ts", ["packages/shared/"])
    assert dia_config.under("packages/shared", ["packages/shared"])
    assert dia_config.under("composer.json", ["composer.json"])
    assert not dia_config.under("packages/shared-x/y", ["packages/shared"])
    assert not dia_config.under("packages/other", ["packages/shared/"])


def test_a_missing_ci_selection_section_is_an_explicit_error_only_in_dia_r4(tmp_path):
    cfg = tmp_path / "no-ci-selection.json"
    base = json.loads((CONFIGS / "laravel-config.json").read_text("utf-8"))
    del base["ci_selection"]
    cfg.write_text(json.dumps(base), encoding="utf-8")
    env = {**os.environ, "DIA_WORKFLOW_CONFIG": str(cfg), "PYTHONPATH": str(GOV_DIR)}
    code = "import dia_r4\ntry:\n    dia_r4.stale(['a'], ['b'])\nexcept RuntimeError as e:\n    print(e)\n"
    done = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True)
    assert "no `ci_selection` section" in done.stdout, done.stdout + done.stderr
    # ...and an empty section is present, so staleness is decided (nothing fans out)
    base["ci_selection"] = {}
    cfg.write_text(json.dumps(base), encoding="utf-8")
    code = "import dia_r4\nprint(dia_r4.stale(['a'], ['b']))\n"
    done = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True)
    assert done.stdout.strip() == "False", done.stdout + done.stderr


# ------------------------------------------- ci_selection_config_problems


def _cfg(**sel) -> dict:
    base = json.loads((CONFIGS / "react-config.json").read_text(encoding="utf-8"))
    base["ci_selection"].update(sel)
    return base


def test_the_shipped_template_and_every_fixture_config_are_valid():
    for name in ("laravel-config.json", "react-config.json", "reference-config.json"):
        cfg = json.loads((CONFIGS / name).read_text(encoding="utf-8"))
        assert dia_ci_select.ci_selection_config_problems(cfg) == [], name
    template = json.loads((GOV_DIR / "dia-workflow-config.json").read_text(encoding="utf-8"))
    assert dia_ci_select.ci_selection_config_problems(template) == []
    assert template["ci_selection"]["components"] == []
    assert template["ci_selection"]["component_roots"] == []
    assert template["ci_selection"]["fan_out"] == template["ci_selection"]["fan_out_also"] == []
    assert template["ci_selection"]["integration"]["pattern"] == ""


@pytest.mark.parametrize(
    "mutation, expect",
    [
        (lambda s: s.__setitem__("components", "web"), "components: must be a list"),
        (lambda s: s["components"].append({"name": "web", "paths": ["x/"]}), "duplicate"),
        (lambda s: s["components"].append({"name": "", "paths": ["x/"]}), "name"),
        (lambda s: s["components"].append({"name": "e", "paths": []}), "paths: must not be empty"),
        (lambda s: s["components"].append({"name": "e", "paths": [""]}), "paths"),
        (lambda s: s["components"].append({"name": "e", "paths": ["x/"], "commands": {"full": 1}}), "commands"),
        (lambda s: s["components"].append({"name": "e", "paths": ["x/"], "frontend": "yes"}), "frontend"),
        (lambda s: s["components"].append({"name": "e", "paths": ["src/lib/"]}), "overlaps"),
        (lambda s: s.__setitem__("fan_out", "shared/"), "fan_out"),
        (lambda s: s.__setitem__("fan_out_also", [1]), "fan_out_also"),
        (lambda s: s.__setitem__("component_roots", [None]), "component_roots"),
        (lambda s: s["integration"].__setitem__("pattern", "(unclosed"), "does not compile"),
        (lambda s: s["integration"].__setitem__("file_globs", "x"), "file_globs"),
        (lambda s: s.__setitem__("integration", []), "integration"),
    ],
)
def test_ci_selection_config_problems_reports_each_defect(mutation, expect):
    cfg = _cfg()
    mutation(cfg["ci_selection"])
    problems = dia_ci_select.ci_selection_config_problems(cfg)
    assert any(expect in p for p in problems), problems


def test_ci_selection_config_problems_missing_or_malformed_section():
    assert dia_ci_select.ci_selection_config_problems({}) == ["ci_selection: section is missing"]
    assert dia_ci_select.ci_selection_config_problems({"ci_selection": []}) == [
        "ci_selection: must be an object"
    ]
    # the same path claimed twice by different components is reported, not silently resolved
    cfg = _cfg(components=[{"name": "a", "paths": ["x/"]}, {"name": "b", "paths": ["x"]}])
    assert any("overlaps" in p for p in dia_ci_select.ci_selection_config_problems(cfg))


# ----------------------------- the per-Feature records exclusion follows feature_docs_dir


def test_micro_excludes_per_feature_records_from_feature_docs_dir(tmp_path):
    for name in ("laravel-config.json", "reference-config.json"):
        cfg = json.loads((CONFIGS / name).read_text(encoding="utf-8"))
        assert "Docs/features/" not in cfg["ci_selection"]["micro"]["excluded"], name
    shipped = json.loads((GOV_DIR / "dia-workflow-config.json").read_text(encoding="utf-8"))
    assert "Docs/features/" not in shipped["ci_selection"]["micro"]["excluded"]

    cfg = json.loads((CONFIGS / "laravel-config.json").read_text(encoding="utf-8"))
    cfg["feature_docs_dir"] = "work/records"
    path = tmp_path / "records-config.json"
    path.write_text(json.dumps(cfg), encoding="utf-8")
    paths = ["work/records/7/PRD.md", "work/records/7/evidence/x.md", "Docs/features/7/PRD.md"]
    assert _run(str(path), "micro", paths, tmp_path) == [False, False, True]
    # the default folder keeps its exclusion (derived from the default `feature_docs_dir`)
    assert _run("laravel-config.json", "micro", paths, tmp_path) == [True, True, False]
