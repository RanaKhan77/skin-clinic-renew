"""Portability (round 2, W5b): explicit unsupported-Python behaviour, the configurable
per-Feature records folder, and configuration validation for an adopter."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

GOV = Path(__file__).resolve().parents[1]
ROOT = GOV.parents[1]
sys.path.insert(0, str(GOV))

import dia_config  # noqa: E402
import validate_workflow as vw  # noqa: E402

REFERENCE = GOV / "tests" / "fixtures" / "config" / "reference-config.json"


# ---- unsupported Python: explicit, fail safe ------------------------------------------------


@pytest.mark.parametrize("version", [(3, 9, 18), (3, 10, 12), (2, 7, 18)])
def test_require_python_raises_for_unsupported(version):
    with pytest.raises(RuntimeError, match=r"requires Python 3\.11"):
        dia_config.require_python(version=version)


@pytest.mark.parametrize("version", [(3, 11, 0), (3, 12, 4), (3, 14, 0)])
def test_require_python_passes_for_supported(version):
    dia_config.require_python(version=version)


def _run_patched(script: Path, stdin: str = "", args=(), env=None, cwd=None):
    """Run a script as __main__ under an interpreter that reports Python 3.9."""
    code = (
        "import sys, runpy;"
        "sys.version_info = (3, 9, 18, 'final', 0);"
        "runpy.run_path(sys.argv[1], run_name='__main__')"
    )
    return subprocess.run(
        [sys.executable, "-c", code, str(script), *args],
        input=stdin,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=60,
        env=env,
        cwd=cwd,
    )


def _subagent(command: str) -> str:
    return json.dumps(
        {
            "hook_event_name": "PreToolUse",
            "tool_name": "Bash",
            "tool_input": {"command": command},
            "agent_id": "agent-1",
        }
    )


def test_guard_still_denies_and_says_so_on_python_39(tmp_path):
    env = dict(os.environ, CLAUDE_PROJECT_DIR=str(tmp_path))
    proc = _run_patched(GOV / "dia_agent_guard.py", _subagent("git push origin HEAD"), env=env)
    assert proc.returncode == 0, proc.stderr
    out = json.loads(proc.stdout)["hookSpecificOutput"]
    assert out["permissionDecision"] == "deny"
    assert "older than the supported 3.11" in proc.stderr


def test_guard_is_silent_about_the_version_on_a_supported_python(tmp_path):
    env = dict(os.environ, CLAUDE_PROJECT_DIR=str(tmp_path))
    proc = subprocess.run(
        [sys.executable, str(GOV / "dia_agent_guard.py")],
        input=_subagent("git status"),
        capture_output=True,
        text=True,
        env=env,
        timeout=60,
    )
    assert proc.returncode == 0 and "older than" not in proc.stderr


def test_guard_source_has_no_py311_only_construct():
    src = (GOV / "dia_agent_guard.py").read_text(encoding="utf-8")
    assert "datetime.UTC" not in src and "import UTC" not in src
    assert "from __future__ import annotations" in src


def test_hook_command_fails_safe_with_exit_2():
    settings = json.loads((ROOT / ".claude" / "settings.json").read_text(encoding="utf-8"))
    cmd = settings["hooks"]["PreToolUse"][0]["hooks"][0]["command"]
    assert "py -3" in cmd and "python3" in cmd and "dia_agent_guard.py" in cmd
    assert "exit 2" in cmd
    assert ">&2" in cmd  # an explicit message on stderr, not a silent pass
    assert cmd.index("python3") < cmd.index("exit 2")
    assert "2>/dev/null" not in cmd.split("||", 1)[1]


def test_validate_workflow_exits_nonzero_with_explicit_message_on_old_python():
    proc = _run_patched(GOV / "validate_workflow.py")
    assert proc.returncode != 0
    assert "requires Python 3.11" in proc.stderr


def test_install_skills_exits_nonzero_before_writing_on_old_python():
    proc = _run_patched(GOV / "install_skills.py")
    assert proc.returncode != 0
    assert "requires Python 3.11" in proc.stderr


# ---- feature_docs_dir -----------------------------------------------------------------------


def _git(repo: Path, *args: str) -> None:
    subprocess.run(
        ["git", "-c", "user.email=t@example.invalid", "-c", "user.name=t", *args],
        cwd=repo,
        check=True,
        capture_output=True,
    )


def test_dia_lock_reads_the_spec_from_the_configured_feature_docs_dir(tmp_path):
    repo = tmp_path / "repo"
    (repo / "records" / "7").mkdir(parents=True)
    (repo / "records" / "7" / "tech-spec.md").write_text(
        '```dia-concurrency\n{"v":1,"maxParallelTasks":2}\n```\n', encoding="utf-8"
    )
    subprocess.run(["git", "init", "-q", str(repo)], check=True, capture_output=True)
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "spec")
    sha = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=repo, capture_output=True, text=True, check=True
    ).stdout.strip()

    cfg = json.loads(REFERENCE.read_text(encoding="utf-8"))
    cfg["feature_docs_dir"] = "records/"
    cfg_path = tmp_path / "cfg.json"
    cfg_path.write_text(json.dumps(cfg), encoding="utf-8")
    code = (
        "import sys; sys.path.insert(0, sys.argv[1]); import dia_lock, dia_config;"
        "print(dia_config.feature_docs_dir());"
        "print(dia_lock.read_authorized_limit(sys.argv[2], feature=7, spec_sha=sys.argv[3]))"
    )
    args = [sys.executable, "-c", code, str(GOV), str(repo), sha]
    env = dict(os.environ, DIA_WORKFLOW_CONFIG=str(cfg_path))
    proc = subprocess.run(args, capture_output=True, text=True, env=env, timeout=60)
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout.split() == ["records", "2"]
    # the default folder is not consulted: the spec is absent under Docs/features
    env2 = dict(os.environ, DIA_WORKFLOW_CONFIG=str(REFERENCE))
    proc2 = subprocess.run(args, capture_output=True, text=True, env=env2, timeout=60)
    assert proc2.returncode != 0
    assert "absent at the approved spec revision" in proc2.stderr


def test_engine_modules_name_no_hardcoded_feature_docs_path():
    for name in ("dia_lock.py", "dia_implement.py", "validate_workflow.py", "install_skills.py"):
        src = (GOV / name).read_text(encoding="utf-8")
        assert 'f"Docs/features' not in src and '"Docs/features/' not in src, name


# ---- configuration validation ---------------------------------------------------------------


def _write_docs(root: Path, config: dict) -> None:
    for rel in (config.get("canonical_documents") or {}).get("paths", []):
        target = root / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(f"# {Path(rel).stem}\n\nNeutral adopter document.\n", encoding="utf-8")


def _package_copy(tmp_path: Path, config: dict) -> Path:
    """A copy of the package with the adopter's config and the adopter's own neutral documents."""
    pkg = tmp_path / "pkg"
    for name in ("scripts", "skills", ".claude", ".cursor", "Docs"):
        src = ROOT / name
        if src.exists():
            shutil.copytree(src, pkg / name, ignore=shutil.ignore_patterns("__pycache__", "tests"))
    _write_docs(pkg, config)
    (pkg / "scripts" / "governance" / "dia-workflow-config.json").write_text(
        json.dumps(config), encoding="utf-8"
    )
    return pkg


def _adopter_config() -> dict:
    cfg = json.loads((GOV / "dia-workflow-config.json").read_text(encoding="utf-8"))
    cfg.update(
        repository="acme/shop",
        human_owner_github_logins=["acme-po"],
        high_risk_paths=["scripts/governance/", "app/Http/Middleware/"],
    )
    cfg["github_project"] = {"title": "Shop", "number": 3, "node_id": "PVT_acme"}
    cfg["required_ci"] = {
        "workflows": [
            {
                "name": "CI",
                "path": ".github/workflows/ci.yml",
                "required_jobs": ["test"],
                "heavy_jobs": [],
            }
        ],
        "push_run": None,
        "no_ci": {"enabled": False},
    }
    cfg["ci_selection"] = {
        "base_remote": "origin",
        "components": [
            {
                "name": "app",
                "paths": ["app/"],
                "tests": ["tests/"],
                "commands": {"focused": "php artisan test {tests}", "full": "php artisan test"},
            }
        ],
    }
    return cfg


def _validate(pkg: Path, *flags: str) -> subprocess.CompletedProcess:
    env = {k: v for k, v in os.environ.items() if k != "DIA_WORKFLOW_CONFIG"}
    return subprocess.run(
        [sys.executable, str(pkg / "scripts" / "governance" / "validate_workflow.py"), *flags],
        capture_output=True,
        text=True,
        env=env,
        cwd=pkg,
        timeout=120,
    )


def test_a_populated_adopter_config_validates_without_any_dia_document(tmp_path):
    pkg = _package_copy(tmp_path, _adopter_config())
    proc = _validate(pkg, "--adopter")
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert "PASSED" in proc.stdout


def test_the_shipped_template_is_unpopulated_in_adopter_mode_only(tmp_path):
    cfg = json.loads((GOV / "dia-workflow-config.json").read_text(encoding="utf-8"))
    pkg = _package_copy(tmp_path, cfg)
    default = _validate(pkg)
    assert default.returncode == 0, default.stdout + default.stderr
    adopter = _validate(pkg, "--adopter")
    assert adopter.returncode != 0
    assert "unpopulated placeholder" in adopter.stdout
    assert "owner/repo" in adopter.stdout


def test_broken_configs_fail_with_the_specific_reason(tmp_path):
    root = tmp_path / "root"
    _write_docs(root, _adopter_config())
    assert vw.config_problems(_adopter_config(), root) == []

    def set_(key, value):
        return lambda c: c.__setitem__(key, value)

    cases = [
        (set_("repository", "not-a-repo"), "repository must be 'owner/name'"),
        (set_("integration_branch", ""), "integration_branch must be a non-empty string"),
        (set_("human_owner_github_logins", []), "human_owner_github_logins must be a non-empty"),
        (set_("statuses", ["Backlog", "Done"]), "statuses must be exactly"),
        (set_("github_project", {"title": "x"}), "github_project.node_id"),
        (set_("high_risk_paths", ["app/"]), "must include the governance folder"),
        (
            lambda c: c["canonical_documents"]["paths"].append("Docs/absent.md"),
            "'Docs/absent.md' does not exist",
        ),
        (
            lambda c: c["required_ci"].update(
                workflows=[{"name": "CI", "path": ".github/workflows/ci.yml"}],
                no_ci={"enabled": True, "approved": "PR 1"},
            ),
            "no_ci.enabled must not be set together",
        ),
        (
            lambda c: c["required_ci"].update(no_ci={"enabled": True, "approved": ""}),
            "no_ci.approved",
        ),
        (
            lambda c: c["ci_selection"]["components"].append({"name": "", "paths": []}),
            "components[1].name must be a non-empty string",
        ),
        (
            lambda c: c["ci_selection"]["components"][0].update(paths="app/"),
            "components[0].paths must be a non-empty list",
        ),
    ]
    for mutate, expected in cases:
        cfg = _adopter_config()
        mutate(cfg)
        text = "\n".join(vw.config_problems(cfg, root))
        assert expected in text, (expected, text)


def test_governance_path_may_be_covered_by_a_parent_prefix(tmp_path):
    cfg = _adopter_config()
    _write_docs(tmp_path, cfg)
    cfg["high_risk_paths"] = ["scripts/"]
    assert vw.config_problems(cfg, tmp_path) == []


# ---- adopter: unresolved `?` placeholders, and the CI / no-CI decision -------------------------


def _no_ci_adopter_config() -> dict:
    cfg = _adopter_config()
    cfg["required_ci"] = {
        "workflows": [],
        "push_run": None,
        "no_ci": {"enabled": True, "approved": "https://example.invalid/d/1", "checks": ["tests"]},
    }
    return cfg


def _adopter_problems(cfg: dict, tmp_path: Path) -> str:
    root = tmp_path / "root"
    _write_docs(root, cfg)
    return "\n".join(vw.config_problems(cfg, root, adopter=True))


def test_adopter_accepts_a_ci_config_and_an_explicit_no_ci_config(tmp_path):
    assert _adopter_problems(_adopter_config(), tmp_path) == ""
    assert _adopter_problems(_no_ci_adopter_config(), tmp_path) == ""


def test_adopter_rejects_an_undecided_ci_configuration_but_default_mode_accepts(tmp_path):
    cfg = _adopter_config()
    cfg["required_ci"] = {"workflows": [], "push_run": None, "no_ci": {"enabled": False}}
    text = _adopter_problems(cfg, tmp_path)
    assert "decide CI or no-CI" in text and "required_ci.no_ci.enabled" in text
    assert vw.config_problems(cfg, tmp_path / "root") == []  # non-adopter: shape only
    pkg = _package_copy(tmp_path, cfg)
    proc = _validate(pkg, "--adopter")
    assert proc.returncode != 0 and "decide CI or no-CI" in proc.stdout


@pytest.mark.parametrize(
    "mutate, where",
    [
        (lambda c: c["github_project"].update(title="?"), "github_project.title"),
        (lambda c: c["github_project"].update(node_id="?"), "github_project.node_id"),
        (
            lambda c: c["ci_selection"]["components"][0]["commands"].update(focused="?"),
            "components[0].commands.focused",
        ),
        (lambda c: c["ci_selection"]["components"][0].update(tests=["tests/", "?"]), "tests[1]"),
        (lambda c: c["ci_selection"].update(fan_out=["?"]), "fan_out[0]"),
        (lambda c: c["required_ci"]["workflows"][0].update(name="?"), "workflows[0].name"),
    ],
)
def test_adopter_rejects_unresolved_question_mark_placeholders(tmp_path, mutate, where):
    cfg = _adopter_config()
    mutate(cfg)
    text = _adopter_problems(cfg, tmp_path)
    assert "unpopulated placeholder" in text and where in text and "'?'" in text, text
    # only an exact `?` is a placeholder: prose containing one is not
    cfg = _adopter_config()
    cfg["github_project"]["title"] = "What is this?"
    assert "unpopulated placeholder" not in _adopter_problems(cfg, tmp_path)
