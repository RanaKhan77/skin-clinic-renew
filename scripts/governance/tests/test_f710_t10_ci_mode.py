"""#710 T3 / absorbed T10 (A11, AR10, AR7 rule 3, AR14) — the CI mode decision.

`dia_ci_mode.decide(event, action, draft, labels, label_added, delta_paths,
heavy_success_at_head)` is pure and returns `heavy`, `economy` or `noop` by the
seven ordered rules of Tech Spec A11:

1. `push` or `workflow_dispatch` -> heavy;
2. a `labeled` event -> noop unless the added label is `ci-full`;
3. `heavy_success_at_head` -> noop;
4. not draft, or the PR carries `ci-full` -> heavy;
5. the delta touches the CI-sensitive set -> heavy;
6. the delta cannot be computed -> heavy;
7. otherwise -> economy.

The CI-sensitive set is closed (AR10) and self-protecting (Y-SP):
`dia_ci_mode.py` holds the exemption list, so editing it forces heavy.
`heavy_success_at_head` excludes the current run (a re-run of a heavy run
re-evaluates as heavy) and a lookup failure reads as False (heavy).

Frozen JSON stands in for every Actions response. Real git in temporary
directories for the delta. No network, GitHub or clock.
"""

from __future__ import annotations

import ast
import importlib
import importlib.util
import itertools
import json
import subprocess
import sys
import types
from pathlib import Path

import pytest

GOV_DIR = Path(__file__).resolve().parents[1]
ROOT = GOV_DIR.parents[1]
if str(GOV_DIR) not in sys.path:
    sys.path.insert(0, str(GOV_DIR))

HEAD = "a" * 40
CI_PATH = ".github/workflows/ci-cd.yml"
CI_NAME = "CI/CD"


def _mode():
    """The module under test, imported lazily so its absence is a per-test failure."""
    assert importlib.util.find_spec("dia_ci_mode") is not None, (
        "scripts/governance/dia_ci_mode.py does not exist: the CI mode decision (A11) is "
        "not implemented"
    )
    return importlib.import_module("dia_ci_mode")


# ---------------------------------------------------------------------------
# AC1 — the decide truth table (Y4, Y5)
# ---------------------------------------------------------------------------

EVENTS = ("push", "workflow_dispatch", "pull_request", "schedule")
ACTIONS = (None, "opened", "synchronize", "reopened", "ready_for_review", "labeled", "edited")
DRAFTS = (True, False, None)
LABEL_SETS = ((), ("ci-full",), ("qualification-noise",))
ADDED = (None, "ci-full", "qualification-noise")
DELTAS = (
    None,
    (),
    ("Docs/features/710/notes.md",),
    ("services/orders-service/main.py", "shared/llm/x.py"),
    (".github/workflows/ci-cd.yml",),
    ("Docs/x.md", "requirements.txt"),
)
PRIOR = (True, False)

KNOWN_PR_ACTIONS = {"opened", "synchronize", "reopened", "ready_for_review", "labeled"}
SENSITIVE_IN_DELTAS = {".github/workflows/ci-cd.yml", "requirements.txt"}


def _oracle(event, action, draft, labels, label_added, delta, prior):
    """An independent restatement of the seven rules, for the truth table."""
    if event in ("push", "workflow_dispatch"):
        return "heavy"
    if event != "pull_request" or action not in KNOWN_PR_ACTIONS:
        return "heavy"
    if action == "labeled" and label_added != "ci-full":
        return "noop"
    if prior is True:
        return "noop"
    if not isinstance(draft, bool):
        return "heavy"
    if draft is False or "ci-full" in labels:
        return "heavy"
    if delta is None or len(delta) == 0:
        return "heavy"
    if any(p in SENSITIVE_IN_DELTAS for p in delta):
        return "heavy"
    return "economy"


def test_ac1_decide_truth_table_over_every_row():
    decide = _mode().decide
    rows = 0
    for event, action, draft, labels, added, delta, prior in itertools.product(
        EVENTS, ACTIONS, DRAFTS, LABEL_SETS, ADDED, DELTAS, PRIOR
    ):
        got = decide(event, action, draft, list(labels), added, delta, prior)
        want = _oracle(event, action, draft, labels, added, delta, prior)
        assert got == want, (event, action, draft, labels, added, delta, prior, got)
        rows += 1
    assert rows == 4 * 7 * 3 * 3 * 3 * 6 * 2


def test_ac1_decide_returns_only_the_closed_mode_vocabulary():
    dm = _mode()
    assert dm.MODES == ("heavy", "economy", "noop")
    assert dm.MARKER_STEPS == ("CI mode: heavy", "CI mode: economy", "CI mode: noop")
    assert dm.CI_MODE_JOB == "CI mode"
    assert dm.FULL_CI_LABEL == "ci-full"


def test_y4_ordinary_draft_integration_with_a_non_sensitive_delta_is_economy():
    decide = _mode().decide
    delta = ["services/orders-service/routes/x.py", "Docs/features/710/tech-spec.md"]
    assert decide("pull_request", "synchronize", True, [], None, delta, False) == "economy"


@pytest.mark.parametrize(
    "path",
    [
        ".github/workflows/ci-cd.yml",
        ".github/actions/setup-test-postgres/action.yml",
        "requirements.txt",
        "services/orders-service/requirements-dev.txt",
        "pyproject.toml",
        "services/orders-service/tests/conftest.py",
        "platform_tests/conftest.py",
        "scripts/governance/tests/conftest.py",
        "setup.cfg",
        "pytest.ini",
        "frontend/package.json",
        "frontend/package-lock.json",
        "frontend/tsconfig.app.json",
        "eslint.config.js",
        ".importlinter",
        ".semgrep/dia-rules.yml",
        "scripts/lint.sh",
        "infra/docker/docker-compose.yml",
        "services/gateway-service/Dockerfile",
        "services/gateway-service/Dockerfile.dev",
    ],
)
def test_y5_a_delta_touching_the_ci_sensitive_set_is_heavy(path):
    decide = _mode().decide
    assert decide("pull_request", "synchronize", True, [], None, ["Docs/a.md", path], False) == (
        "heavy"
    )


def test_rule3_ready_for_review_at_a_head_with_heavy_proof_is_noop():
    decide = _mode().decide
    assert (
        decide("pull_request", "ready_for_review", False, [], None, ["Docs/a.md"], True) == "noop"
    )


def test_rule2_a_noise_label_never_starts_heavy_even_on_a_ready_pr():
    decide = _mode().decide
    for added in (None, "qualification-noise", "CI-FULL", "ci-full "):
        assert decide("pull_request", "labeled", False, ["ci-full"], added, None, False) == (
            "noop"
        )


def test_rule4_the_label_persists_so_every_later_head_runs_heavy():
    decide = _mode().decide
    assert decide(
        "pull_request", "synchronize", True, ["ci-full"], None, ["Docs/a.md"], False
    ) == ("heavy")


def test_decide_fails_toward_proof_on_malformed_inputs():
    decide = _mode().decide
    # A non-bool prior-success value never buys a noop.
    assert decide("pull_request", "synchronize", True, [], None, ["Docs/a.md"], "yes") == (
        "economy"
    )
    # Malformed labels or delta entries fail toward heavy.
    assert decide("pull_request", "synchronize", True, None, None, ["Docs/a.md"], False) == (
        "heavy"
    )
    assert decide("pull_request", "synchronize", True, [], None, [None], False) == "heavy"
    assert decide("pull_request", "synchronize", True, [], None, "Docs/a.md", False) == "heavy"


# ---------------------------------------------------------------------------
# AC2 — Y-SP: the self-protecting CI-sensitive set and the closed exemption list
# ---------------------------------------------------------------------------

SELF_PROTECTING = [
    "scripts/governance/dia_ci_mode.py",
    "scripts/governance/dia_gh.py",
    "scripts/governance/dia_release.py",
    "scripts/governance/dia-workflow-config.json",
    "scripts/governance/dia_validate.py",
    "scripts/governance/dia_rerun.py",
    "scripts/governance/a_brand_new_module.py",
    ".github/workflows/lint.yml",
    ".github/CODEOWNERS",
    "skills/verify/SKILL.md",
    "skills/_shared/proportionality.md",
    ".importlinter",
]


@pytest.mark.parametrize("path", SELF_PROTECTING)
def test_y_sp_self_protecting_paths_force_heavy(path):
    dm = _mode()
    assert dm.is_ci_sensitive(path) is True
    assert dm.decide("pull_request", "synchronize", True, [], None, [path], False) == "heavy"


def test_y_sp_the_exemption_list_is_the_closed_a11_set():
    assert _mode().CI_EXEMPT_PATHS == ("scripts/governance/dia_profile.py",)


@pytest.mark.parametrize(
    "path",
    [
        "scripts/governance/dia_profile.py",
        "scripts/governance/tests/test_dia_gh.py",
        "scripts/governance/tests/fixtures/f710/actions/y_ar8_1.json",
        "services/orders-service/main.py",
        "shared/llm/orchestrator.py",
        "frontend/src/app.tsx",
        "Docs/features/710/tech-spec.md",
        "prompts/x.json",
        "db/migrations/001.sql",
        "platform_tests/test_x.py",
        "scripts/governance/README.md",
    ],
)
def test_y_sp_exempt_modules_and_ordinary_tests_give_economy(path):
    dm = _mode()
    assert dm.is_ci_sensitive(path) is False
    assert dm.decide("pull_request", "synchronize", True, [], None, [path], False) == "economy"


def test_y_sp_an_edit_to_the_exemption_list_forces_heavy():
    dm = _mode()
    # The list lives in dia_ci_mode.py itself, so an edit to it is an edit to
    # a self-protecting module.
    src = (GOV_DIR / "dia_ci_mode.py").read_text(encoding="utf-8")
    assert "CI_EXEMPT_PATHS" in src
    assert dm.decide(
        "pull_request", "synchronize", True, [], None, ["scripts/governance/dia_ci_mode.py"], False
    ) == ("heavy")


@pytest.mark.parametrize("path", ["", "/etc/passwd", "../outside.py", "scripts\\lint.sh"])
def test_y_sp_unrecognisable_or_windows_paths_fail_toward_heavy(path):
    assert _mode().is_ci_sensitive(path) is True


# ---------------------------------------------------------------------------
# AC3 — heavy_success_at_head excludes the current run (AR14); a failed
# lookup reads as False (heavy)
# ---------------------------------------------------------------------------


def _run(run_id, *, created, status="completed", conclusion="success", attempt=1, **kw):
    run = {
        "id": run_id,
        "name": CI_NAME,
        "path": CI_PATH,
        "event": "pull_request",
        "head_sha": HEAD,
        "status": status,
        "conclusion": conclusion,
        "created_at": created,
        "run_attempt": attempt,
    }
    run.update(kw)
    return run


def _jobs(marker, mode_conclusion="success"):
    steps = [{"name": "Decide CI mode", "conclusion": "success"}]
    for m in ("heavy", "economy", "noop"):
        steps.append(
            {"name": f"CI mode: {m}", "conclusion": "success" if m == marker else "skipped"}
        )
    return [
        {"name": "CI mode", "status": "completed", "conclusion": mode_conclusion, "steps": steps},
        {"name": "Docs Gate", "status": "completed", "conclusion": "success"},
        {
            "name": "CI Gate",
            "status": "completed",
            "conclusion": "success" if marker == "heavy" else "skipped",
        },
        {
            "name": "Coverage ratchet",
            "status": "completed",
            "conclusion": "success" if marker == "heavy" else "skipped",
        },
    ]


def _reader(table):
    def read_jobs(run_id, attempt):
        return table[(run_id, attempt)]

    return read_jobs


def _hs(runs, table, current=999):
    return _mode().heavy_success_at_head(
        runs,
        _reader(table),
        head_sha=HEAD,
        current_run_id=current,
        workflow_path=CI_PATH,
        workflow_name=CI_NAME,
    )


def test_ac3_a_different_completed_heavy_success_is_prior_proof():
    runs = [_run(400, created="2026-09-29T10:00:00Z")]
    assert _hs(runs, {(400, 1): _jobs("heavy")}) is True


def test_ac3_a_rerun_of_a_heavy_run_excludes_its_own_earlier_attempt():
    # Run 500 attempt 1 was heavy and succeeded; attempt 2 is running now, as run 500.
    runs = [_run(500, created="2026-09-29T10:00:00Z", attempt=2, status="in_progress")]
    assert _hs(runs, {(500, 2): _jobs("heavy")}, current=500) is False
    assert _hs(runs, {(500, 2): _jobs("heavy")}, current="500") is False
    dm = _mode()
    # ... so the re-run re-evaluates heavy (the label or ready state still holds).
    assert dm.decide(
        "pull_request", "labeled", True, ["ci-full"], "ci-full", [], False
    ) == ("heavy")


def test_ac3_economy_and_noop_runs_are_never_prior_proof():
    runs = [
        _run(401, created="2026-09-29T10:00:00Z"),
        _run(402, created="2026-09-29T10:01:00Z"),
    ]
    assert _hs(runs, {(401, 1): _jobs("economy"), (402, 1): _jobs("noop")}) is False


def test_ac3_a_newer_distinct_heavy_failure_supersedes_an_older_success():
    runs = [
        _run(400, created="2026-09-29T10:00:00Z"),
        _run(401, created="2026-09-29T10:05:00Z", conclusion="failure"),
    ]
    assert _hs(runs, {(400, 1): _jobs("heavy"), (401, 1): _jobs("heavy")}) is False


def test_ac3_a_failed_ci_mode_run_is_proof_bearing_and_failed():
    runs = [
        _run(400, created="2026-09-29T10:00:00Z"),
        _run(401, created="2026-09-29T10:05:00Z", conclusion="failure"),
    ]
    table = {(400, 1): _jobs("heavy"), (401, 1): _jobs(None, mode_conclusion="failure")}
    assert _hs(runs, table) is False


@pytest.mark.parametrize(
    "override",
    [
        {"head_sha": "b" * 40},
        {"path": ".github/workflows/impostor.yml"},
        {"name": "Not CI/CD"},
        {"event": "push"},
    ],
)
def test_ac3_only_same_workflow_pull_request_runs_at_this_head_count(override):
    runs = [_run(400, created="2026-09-29T10:00:00Z", **override)]
    assert _hs(runs, {(400, 1): _jobs("heavy")}) is False


def test_ac3_a_partial_rerun_attempt_is_never_prior_proof():
    # A "re-run failed jobs" attempt re-runs CI mode (heavy) and the failed job,
    # and its run concludes success, but the attempt no longer lists every
    # required job (here the Docs Gate). A11a reads that attempt
    # as failure (missing job), so rule 3 must not read it as proof.
    runs = [_run(400, created="2026-09-29T10:00:00Z", attempt=2)]
    partial = [j for j in _jobs("heavy") if j["name"] in ("CI mode", "CI Gate")]
    assert _hs(runs, {(400, 2): partial}) is False
    # Any re-run attempt of the newest run is conservatively not prior proof.
    assert _hs(runs, {(400, 2): _jobs("heavy")}) is False


def test_ac3_ambiguous_ordering_or_a_read_failure_is_false():
    runs = [
        _run(400, created="2026-09-29T10:05:00Z"),
        _run(401, created="2026-09-29T10:00:00Z"),
    ]
    assert _hs(runs, {(400, 1): _jobs("heavy"), (401, 1): _jobs("heavy")}) is False
    assert _hs([_run(400, created="")], {(400, 1): _jobs("heavy")}) is False
    assert _hs([_run(400, created="2026-09-29T10:00:00Z")], {}) is False


def _event_file(tmp_path, payload):
    path = tmp_path / "event.json"
    path.write_text(json.dumps(payload), encoding="utf-8")
    return path


def _pr_payload(action, *, draft=True, labels=(), label=None, head=HEAD, base="b" * 40, **extra):
    payload = {
        "action": action,
        "pull_request": {
            "number": 7,
            "draft": draft,
            "labels": [{"name": n} for n in labels],
            "head": {"sha": head},
            "base": {"sha": base},
        },
    }
    if label is not None:
        payload["label"] = {"name": label}
    payload.update(extra)
    return payload


def _env(tmp_path, event, payload, **extra):
    env = {
        "GITHUB_EVENT_NAME": event,
        "GITHUB_EVENT_PATH": str(_event_file(tmp_path, payload)),
        "GITHUB_OUTPUT": str(tmp_path / "out.txt"),
        "GITHUB_RUN_ID": "999",
        "GITHUB_REPOSITORY": "fixture-owner/fixture-repo",
        "GITHUB_WORKFLOW": CI_NAME,
        "GITHUB_WORKFLOW_REF": f"fixture-owner/fixture-repo/{CI_PATH}@refs/pull/7/merge",
    }
    env.update(extra)
    return env


def _output(tmp_path):
    return (tmp_path / "out.txt").read_text(encoding="utf-8")


def test_ac3_a_failed_actions_lookup_goes_heavy(tmp_path, monkeypatch):
    dm = _mode()

    def failing_run(argv, *a, **k):
        if argv[:2] == ["gh", "api"]:
            return types.SimpleNamespace(returncode=1, stdout="", stderr="HTTP 502")
        if argv[0] == "git":
            return types.SimpleNamespace(returncode=128, stdout="", stderr="bad object")
        raise AssertionError(f"unexpected call {argv}")

    monkeypatch.setattr(dm.subprocess, "run", failing_run)
    # A ready (non-draft) PR: with no readable prior proof, rule 4 says heavy.
    payload = _pr_payload("ready_for_review", draft=False)
    assert dm.main([], _env(tmp_path, "pull_request", payload)) == 0
    assert _output(tmp_path) == "mode=heavy\n"


def test_ac3_the_cli_reads_prior_proof_through_the_actions_api(tmp_path, monkeypatch):
    dm = _mode()
    calls = []
    runs = [_run(400, created="2026-09-29T10:00:00Z")]
    jobs = {"jobs": _jobs("heavy")}

    def fake_run(argv, *a, **k):
        if argv[0] == "git":
            # No checkout here: the delta is uncomputable, which never matters
            # once rule 3 has decided.
            return types.SimpleNamespace(returncode=128, stdout="", stderr="bad object")
        calls.append(argv)
        joined = " ".join(argv)
        assert argv[:4] == ["gh", "api", "--method", "GET"], argv
        if "/jobs" in joined:
            assert "actions/runs/400/attempts/1/jobs" in joined
            return types.SimpleNamespace(returncode=0, stdout=json.dumps(jobs), stderr="")
        if "actions/runs?" in joined:
            assert f"head_sha={HEAD}" in joined
            return types.SimpleNamespace(
                returncode=0, stdout=json.dumps({"workflow_runs": runs}), stderr=""
            )
        raise AssertionError(f"unexpected call {argv}")

    monkeypatch.setattr(dm.subprocess, "run", fake_run)
    payload = _pr_payload("ready_for_review", draft=False)
    assert dm.main([], _env(tmp_path, "pull_request", payload)) == 0
    assert _output(tmp_path) == "mode=noop\n"
    assert all(c[:4] == ["gh", "api", "--method", "GET"] for c in calls)


def test_cli_push_is_heavy_without_any_lookup(tmp_path, monkeypatch):
    dm = _mode()

    def no_calls(argv, *a, **k):
        raise AssertionError(f"push needs no lookup: {argv}")

    monkeypatch.setattr(dm.subprocess, "run", no_calls)
    assert dm.main([], _env(tmp_path, "push", {"ref": "refs/heads/main"})) == 0
    assert _output(tmp_path) == "mode=heavy\n"


def test_cli_without_github_output_fails_closed(tmp_path):
    dm = _mode()
    env = _env(tmp_path, "push", {})
    del env["GITHUB_OUTPUT"]
    assert dm.main([], env) != 0


# ---------------------------------------------------------------------------
# AC4 — an unknown delta is heavy; the delta is computed from real git; the
# module imports the standard library only
# ---------------------------------------------------------------------------


def _git(repo, *args):
    return subprocess.run(
        ["git", *args], cwd=repo, capture_output=True, text=True, check=True
    ).stdout.strip()


def _commit(repo, files, message):
    for rel, text in files.items():
        path = repo / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", message)
    return _git(repo, "rev-parse", "HEAD")


@pytest.fixture()
def repo(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    _git(root, "init", "-q")
    base = _commit(root, {"Docs/a.md": "a\n", "scripts/lint.sh": "echo\n"}, "base")
    return root, base


_REAL_RUN = subprocess.run


def _no_prior_lookup(dm, monkeypatch):
    def fake_run(argv, *a, **k):
        if argv[:2] == ["gh", "api"]:
            return types.SimpleNamespace(
                returncode=0, stdout=json.dumps({"workflow_runs": []}), stderr=""
            )
        return _REAL_RUN(argv, *a, **k)

    monkeypatch.setattr(dm.subprocess, "run", fake_run)


def test_ac4_synchronize_delta_is_before_to_after(repo, tmp_path, monkeypatch):
    root, base = repo
    dm = _mode()
    _no_prior_lookup(dm, monkeypatch)
    docs = _commit(root, {"Docs/b.md": "b\n"}, "docs only")
    payload = _pr_payload("synchronize", head=docs, before=base, after=docs)
    monkeypatch.chdir(root)
    assert dm.main([], _env(tmp_path, "pull_request", payload)) == 0
    assert _output(tmp_path) == "mode=economy\n"

    sensitive = _commit(root, {"scripts/lint.sh": "echo 2\n"}, "lint")
    (tmp_path / "out.txt").unlink()
    payload = _pr_payload("synchronize", head=sensitive, before=docs, after=sensitive)
    assert dm.main([], _env(tmp_path, "pull_request", payload)) == 0
    assert _output(tmp_path) == "mode=heavy\n"


def test_ac4_opened_delta_is_base_three_dot_head(repo, tmp_path, monkeypatch):
    root, base = repo
    dm = _mode()
    _no_prior_lookup(dm, monkeypatch)
    head = _commit(root, {"services/x/main.py": "x = 1\n"}, "product")
    monkeypatch.chdir(root)
    payload = _pr_payload("opened", head=head, base=base)
    assert dm.main([], _env(tmp_path, "pull_request", payload)) == 0
    assert _output(tmp_path) == "mode=economy\n"


def test_ac4_a_rename_out_of_the_sensitive_set_is_heavy(repo, tmp_path, monkeypatch):
    root, base = repo
    dm = _mode()
    _no_prior_lookup(dm, monkeypatch)
    _git(root, "mv", "scripts/lint.sh", "Docs/lint.sh")
    _git(root, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "mv")
    head = _git(root, "rev-parse", "HEAD")
    monkeypatch.chdir(root)
    payload = _pr_payload("synchronize", head=head, before=base, after=head)
    assert dm.main([], _env(tmp_path, "pull_request", payload)) == 0
    assert _output(tmp_path) == "mode=heavy\n"


@pytest.mark.parametrize("before", ["0" * 40, "f" * 40, "not-a-sha", None])
def test_ac4_an_uncomputable_delta_is_heavy(repo, tmp_path, monkeypatch, before):
    root, _base = repo
    dm = _mode()
    _no_prior_lookup(dm, monkeypatch)
    head = _commit(root, {"Docs/c.md": "c\n"}, "docs")
    monkeypatch.chdir(root)
    payload = _pr_payload("synchronize", head=head, before=before, after=head)
    assert dm.main([], _env(tmp_path, "pull_request", payload)) == 0
    assert _output(tmp_path) == "mode=heavy\n"


def test_ac4_the_module_imports_the_standard_library_only():
    _mode()
    tree = ast.parse((GOV_DIR / "dia_ci_mode.py").read_text(encoding="utf-8"))
    imported = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            assert node.level == 0, "no relative import"
            imported.add((node.module or "").split(".")[0])
    assert imported, "the scan found no imports at all"
    # `dia_config` (the workflow config loader) is the one sibling import
    allowed = set(sys.stdlib_module_names) | {"dia_config"}
    assert imported <= allowed, imported - allowed
