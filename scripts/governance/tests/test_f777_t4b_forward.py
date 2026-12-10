"""#777 T4b (task #789) — the r4 forward path, then activation (PF-6b, the F- tests).

Tech Spec #777 @ 40683b42, § "T4 and T4b — the r4 switch", § "Micro is routable (A5), in T4b"
and the forward-path disposition table (F- rows); kernel A2 (K3, K4, K6), A5, A8, A9, A11, A12:

* `dia_r4` forward rules (pure): `k3_gate`, `fa_required`, `stale`, `close_required`.
* Wiring, read at the call under `dia_r4.R4_SWITCH`: `assert_correction_permitted` takes the K3
  branch (no rounds, never AMBER); `resolve_next_action` has no separate High-Risk architecture
  stop and skips Final Acceptance when `fa_required` is False; `dia_release.assert_release_preflight`
  follows the same FA matrix; `validate_workflow.py` stays valid with the switch on.
* Micro (A5): the pure path/type allowlist and the `micro` subcommand live in `dia_ci_select`,
  Micro-eligible paths map to the always clause, and `dia_gh.micro_merge_ready` (beside
  `select_ci_verdict`) gives the merge-readiness verdict. There is no `dia_micro.py`.
* K4: `dia_gh.REQUIRED_CI_JOBS["CI/CD"]` requires the configured K4 job (`required_ci.k4_job`) as a heavy job.
* The one operating page `skills/_shared/r4-operating-mode.md`, with its TL section (exactly four
  A12 invocation points), and one pointer line each in three files.
* AC10: `R4_SWITCH` is `True` in `dia_r4.py`'s source at the final head.

Pure functions, in-memory fakes and `tmp_path` trees only: no git repository, no subprocess,
no network, no clock. Missing forward functions fail through `pytest.fail`, never on import.
"""

from __future__ import annotations

import ast
import builtins
import importlib
import inspect
import json
import re
import sys
from pathlib import Path

import pytest

GOV_DIR = Path(__file__).resolve().parents[1]
ROOT = GOV_DIR.parents[1]
sys.path.insert(0, str(GOV_DIR))

import dia_ci_select as cs  # noqa: E402
import dia_config  # noqa: E402
import dia_definition as dd  # noqa: E402
import dia_gh  # noqa: E402
import dia_implement as di  # noqa: E402
import dia_release as dr  # noqa: E402
from dia_ci_mode import CI_MODE_JOB, marker_step  # noqa: E402
from dia_markers import build_marker  # noqa: E402

FEATURE = 777
INTEGRATION = "develop"
HEAD = "f" * 40
OTHER_HEAD = "e" * 40
TL_RECORD = 6100000003
HUMAN_DECISION = 6100000004
OPERATING_PAGE = ROOT / "skills" / "_shared" / "r4-operating-mode.md"
KERNEL = "dia-engineering-workflow-kernel.md"
POINTER_FILES = (
    ROOT / "skills" / "_shared" / "proportionality.md",
    ROOT / "skills" / "feature-status" / "SKILL.md",
    ROOT / "Docs" / "governance" / "chatgpt-playbooks" / "review-planning.md",
)


# ---------------------------------------------------------------------------
# Lazy access to the forward functions (#798: the r4 switch is deleted; these are the only path).
# ---------------------------------------------------------------------------


def _r4():
    return importlib.import_module("dia_r4")


def _need(module, name: str):
    fn = getattr(module, name, None)
    if not callable(fn):
        pytest.fail(
            f"{module.__name__}.{name} does not exist: the r4 forward rule is not implemented"
        )
    return fn


def _call(fn, *args, **kwargs):
    """Call `fn`; an unknown keyword (the wiring is absent) fails the test, not the run."""
    try:
        return fn(*args, **kwargs)
    except TypeError as exc:
        if "unexpected keyword" not in str(exc) and "positional argument" not in str(exc):
            raise
        message = f"{fn.__qualname__} does not take the r4 inputs {sorted(kwargs)}: {exc}"
    pytest.fail(message)


def _refused(call) -> bool:
    try:
        call()
    except di.ImplementError:
        return True
    return False


def _attempt(result):
    """The attempt a permitted correction reserves; AMBER is never a K3 outcome."""
    assert not isinstance(result, str) or "amber" not in result.lower(), result
    if isinstance(result, dict):
        assert not result.get("amber"), f"the K3 branch returned AMBER: {result}"
        return result.get("attempt")
    return result


# ---------------------------------------------------------------------------
# AC2 — K3: attempts 1-2 ordinary, 3 needs a TL record, 4+ needs a human decision; per problem.
# ---------------------------------------------------------------------------


def test_f_k3_attempt_1_and_2_are_permitted_without_any_record():
    k3 = _need(_r4(), "k3_gate")
    for attempt in (1, 2):
        assert not _refused(lambda a=attempt: k3(a)), f"attempt {attempt} must be ordinary"


def test_f_k3_attempt_3_needs_a_tl_record():
    k3 = _need(_r4(), "k3_gate")
    assert _refused(lambda: k3(3)), "a third attempt without a TL record must be refused"
    assert _refused(lambda: k3(3, tl_record=True)), "a bool is not a TL record comment id"
    assert not _refused(lambda: k3(3, tl_record=TL_RECORD)), "attempt 3 with a TL record proceeds"


def test_f_k3_attempt_4_or_later_needs_a_human_decision():
    k3 = _need(_r4(), "k3_gate")
    for attempt in (4, 5):
        assert _refused(lambda a=attempt: k3(a)), f"attempt {attempt} without a decision"
        assert _refused(
            lambda a=attempt: k3(a, tl_record=TL_RECORD)
        ), f"a TL record does not authorise attempt {attempt}; only a human decision does"
        assert not _refused(
            lambda a=attempt: k3(a, human_decision=HUMAN_DECISION)
        ), f"attempt {attempt} with a human decision proceeds"


def test_f_k3_never_amber():
    k3 = _need(_r4(), "k3_gate")
    for attempt, kwargs in (
        (1, {}),
        (2, {}),
        (3, {"tl_record": TL_RECORD}),
        (4, {"human_decision": HUMAN_DECISION}),
    ):
        _attempt(k3(attempt, **kwargs))


def _record(consumed=0, problem=None):
    return {"state": "active", "correctionProblemId": problem, "correctionAttempts": consumed}


def test_f_k3_wiring_assert_correction_permitted_takes_the_k3_branch(monkeypatch):
    permit = di.assert_correction_permitted
    assert _attempt(_call(permit, _record(), problem_id="p")) == 1
    assert _attempt(_call(permit, _record(1, "p"), problem_id="p")) == 2
    # Attempt 3 of the same problem: the TL record is required, then sufficient.
    assert _refused(lambda: _call(permit, _record(2, "p"), problem_id="p"))
    third = _call(permit, _record(2, "p"), problem_id="p", tl_record=TL_RECORD)
    assert _attempt(third) == 3
    # Attempt 4: only a human decision opens it.
    assert _refused(lambda: _call(permit, _record(3, "p"), problem_id="p", tl_record=TL_RECORD))
    fourth = _call(permit, _record(3, "p"), problem_id="p", human_decision=HUMAN_DECISION)
    assert _attempt(fourth) == 4


def test_f_k3_is_per_problem(monkeypatch):
    permit = di.assert_correction_permitted
    spent = _record(3, "p")
    assert _refused(lambda: _call(permit, spent, problem_id="p", tl_record=TL_RECORD))
    assert _attempt(_call(permit, spent, problem_id="q")) == 1, "a new problem starts at 1"


def test_f_correcting_records_k3_pair(monkeypatch):
    rec = di.apply_reservation_transition(_record(1, "p"), "correcting", problem_id="p")
    assert (rec["correctionProblemId"], rec["correctionAttempts"]) == ("p", 2)


# ---------------------------------------------------------------------------
# AC3 — the FA matrix: rule, resolver and release preflight. AC4 — the combined stop.
# ---------------------------------------------------------------------------


def test_f_fa_required_matrix():
    fa = _need(_r4(), "fa_required")
    assert fa(True, 1) is True, "High-Risk always needs FA"
    assert fa(True, 4) is True
    assert fa(False, 2) is True, "a multi-task Normal Feature needs FA"
    assert fa(False, 1) is False, "a single-task Normal Feature has no FA"


def _snapshot(*, tasks=1, high_risk=False, **over):
    snap = {
        "feature": FEATURE,
        "prd_present": True,
        "spec_present": True,
        "arch_approved": True,
        "task_plan_present": True,
        "planning_gate": "accepted",
        "package_changed": False,
        "tasks": [{"number": 800 + i, "status": "Review"} for i in range(tasks)],
        "verification_done": True,
        "final_acceptance": None,
        "head": HEAD,
        "ci": "success",
        # r5 (#798, PRD C6): Verify marks the PR ready before acceptance and release.
        "pr": {"is_draft": False, "base": INTEGRATION},
        "merged": False,
    }
    if high_risk is not None:
        snap["high_risk"] = high_risk
    snap.update(over)
    return snap


def _is_fa(action) -> bool:
    return action["kind"] == "chatgpt-review" and "Final acceptance" in action["text"]


def test_f_no_fa_normal_single_resolver_reaches_ci_and_merge_authorization(monkeypatch):
    action = di.resolve_next_action(_snapshot(tasks=1, high_risk=False))
    assert action["kind"] == "human-decision" and "Authorize merge" in action["text"], action
    pending = di.resolve_next_action(_snapshot(tasks=1, high_risk=False, ci="pending"))
    assert pending["kind"] == "blocked" and "Required CI" in pending["text"], pending


def test_f_fa_high_risk_and_normal_multi_resolver(monkeypatch):
    assert _is_fa(di.resolve_next_action(_snapshot(tasks=1, high_risk=True)))
    assert _is_fa(di.resolve_next_action(_snapshot(tasks=2, high_risk=False)))


def test_f_fa_absent_high_risk_fails_closed_to_fa(monkeypatch):
    assert _is_fa(di.resolve_next_action(_snapshot(tasks=1, high_risk=None)))


def test_f_micro_no_resolver():
    """Micro carries no Feature artifacts and no dia-mode marker: the resolver has no Micro path."""
    assert "micro" not in {m.lower() for m in dd.DIA_MODES}
    assert "micro" not in inspect.getsource(di.resolve_next_action).lower()
    assert not (GOV_DIR / "dia_micro.py").exists(), "re-plan S2/S5: there is no dia_micro.py"


def test_f_no_separate_arch_stop(monkeypatch):
    pre_plan = _snapshot(high_risk=True, arch_approved=False, task_plan_present=False)
    action = di.resolve_next_action(pre_plan)
    assert "architecture" not in action["text"].lower(), action
    assert action["kind"] == "claude-command" and "Plan tasks" in action["text"], action
    planned = _snapshot(high_risk=True, arch_approved=False, planning_gate="missing")
    action = di.resolve_next_action(planned)
    assert action["kind"] == "chatgpt-review" and "Review planning" in action["text"], action


VERIFIED = "a1b2c3d4" * 5
RECORD = f"Docs/features/{FEATURE}/verification.md"


def _preflight(**over):
    kwargs = {
        "pr": {
            "number": 790,
            "state": "OPEN",
            "is_draft": True,
            "merged": False,
            "head_sha": HEAD,
            "base_ref": INTEGRATION,
            "mergeable": "MERGEABLE",
        },
        "ci_conclusion": "success",
        "acceptance_review": None,
        "feature_status": "Review",
        "main_branch": "main",
        "integration_branch": INTEGRATION,
        "feature": FEATURE,
        "verified_revision": VERIFIED,
        "changed_since_verified": [RECORD],
    }
    kwargs.update(over)
    return _call(dr.assert_release_preflight, **kwargs)


def _release_refused(**over) -> bool:
    try:
        _preflight(**over)
    except dr.ReleaseError:
        return True
    return False


def test_f_no_fa_normal_single_release_preflight(monkeypatch):
    assert not _release_refused(fa_required=False), "single-task Normal releases without FA"
    assert _release_refused(fa_required=False, ci_conclusion="failure"), "CI is still required"
    assert _release_refused(fa_required=False, changed_since_verified=["x.py"]), "NR-6 still holds"


def test_f_fa_release_preflight_requires_fa_when_required(monkeypatch):
    assert _release_refused(fa_required=True), "High-Risk / multi-task Normal need the FA"
    assert _release_refused(), "an unsupplied flag fails closed to FA required"


def test_f_fa_release_preflight_unknown_flag_fails_closed(monkeypatch):
    """PO 6056049979 condition 4: only an explicit False disables FA."""
    for value in (None, 0, "", "false", "False", [], 0.0):
        assert _release_refused(fa_required=value), f"fa_required={value!r} must keep FA"


def test_f_fa_required_missing_or_unknown_risk_inputs_fail_closed():
    fa = _need(_r4(), "fa_required")
    for risk in (None, "normal", "", 0, "false"):
        assert fa(risk, 1) is True, f"unknown risk {risk!r} keeps FA"
    for count in (None, "1", 1.0, True, 0, -1):
        assert fa(False, count) is True, f"unknown task count {count!r} keeps FA"


# ---------------------------------------------------------------------------
# AC5 — mechanical staleness (A8 / D4) and close-integration activation (A11 / A9.1).
# ---------------------------------------------------------------------------


def test_f_stale_same_service():
    stale = _need(_r4(), "stale")
    a = ["services/orders-service/routes/x.py"]
    b = ["services/orders-service/tests/unit/test_y.py"]
    assert stale(a, b) is True and stale(b, a) is True


def test_f_stale_shared():
    stale = _need(_r4(), "stale")
    assert stale(["shared/auth/rbac.py"], ["services/pricing-engine/main.py"]) is True
    assert stale(["Docs/guide.md"], ["shared/llm/x.py"]) is True


def test_f_not_stale_disjoint():
    stale = _need(_r4(), "stale")
    assert stale(["services/orders-service/a.py"], ["services/pricing-engine/b.py"]) is False
    assert stale(["services/admin/a.py"], ["services/orders-service/b.py"]) is False
    # D4 has no judgement term: no other overlap makes a task stale.
    assert stale(["scripts/governance/dia_r4.py"], ["scripts/governance/dia_r4.py"]) is False
    assert stale(["platform_tests/test_a.py"], ["platform_tests/test_a.py"]) is False
    assert stale(["db/migrations/0100_a.sql"], ["db/migrations/0101_b.sql"]) is False


def _close(**over):
    close_required = _need(_r4(), "close_required")
    kwargs = {
        "high_risk": False,
        "ran_parallel": False,
        "changed_services": [],
        "journeys_listed": False,
        "proof_plan_names_heavy": False,
    }
    kwargs.update(over)
    return close_required(**kwargs)


def test_f_close_high_risk():
    assert _close(high_risk=True) is True


def test_f_close_parallel():
    assert _close(ran_parallel=True) is True


def test_f_close_normal_marked():
    assert _close(changed_services=["orders-service"]) is True
    assert _close(journeys_listed=True) is True
    assert _close(proof_plan_names_heavy=True) is True


def test_f_close_normal_none():
    assert _close() is False


def _tree(root: Path, files: dict) -> Path:
    for rel, text in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    return root


MARKED = "import pytest\n\npytestmark = pytest.mark.integration\n\n\ndef test_x():\n    pass\n"
MARKED_LIST = "import pytest\n\npytestmark = [pytest.mark.asyncio, pytest.mark.integration]\n"
DECORATED = "import pytest\n\n\n@pytest.mark.integration\ndef test_db():\n    pass\n"
PLAIN = "def test_unit():\n    assert 1 + 1 == 2\n"


def test_f_close_normal_marked_services(tmp_path):
    marked = _need(cs, "marked_services")
    root = _tree(
        tmp_path,
        {
            "services/alpha/tests/test_db.py": MARKED,
            "services/beta/tests/test_unit.py": PLAIN,
            "services/beta/helpers.py": "INTEGRATION = 'integration'\n",
            "services/gamma/tests/integration/test_pg.py": DECORATED,
            "services/delta/tests/test_list.py": MARKED_LIST,
            "services/epsilon/main.py": "x = 1\n",
        },
    )
    changed = [f"services/{s}/main.py" for s in ("alpha", "beta", "gamma", "delta", "epsilon")]
    assert sorted(marked(changed, root=root)) == ["alpha", "delta", "gamma"]
    assert list(marked(["services/beta/main.py"], root=root)) == []


def test_f_platform_tests_not_trigger(tmp_path):
    marked = _need(cs, "marked_services")
    root = _tree(
        tmp_path,
        {
            "platform_tests/test_pg_contract.py": MARKED,
            "services/beta/tests/test_unit.py": PLAIN,
        },
    )
    changed = ["platform_tests/test_pg_contract.py", "platform_tests/conftest.py"]
    services = list(marked(changed, root=root))
    assert services == [], "platform_tests/ is never an activation trigger"
    assert _close(changed_services=services) is False


# ---------------------------------------------------------------------------
# AC6 — Micro (A5): the pure allowlist, the CI mapping, the subcommand and merge readiness.
# ---------------------------------------------------------------------------

MICRO_ELIGIBLE = (
    "frontend/src/index.css",
    "frontend/src/features/ingest/styles/panel.scss",
    "frontend/src/assets/logo.png",
    "frontend/src/assets/hero.jpg",
    "frontend/public/favicon.ico",
    "frontend/src/assets/fonts/inter.woff2",
    "README.md",
    "Docs/user-guide.md",
    "Docs/howto/setup.md",
    "frontend/README.md",
)

MICRO_EXCLUDED = (
    # the excluded documentation trees and files
    "skills/implement/SKILL.md",
    "skills/_shared/r4-operating-mode.md",
    "CLAUDE.md",
    ".claude/settings.json",
    ".claude/notes.md",
    "Docs/governance/dia-engineering-workflow-kernel.md",
    "Docs/authority/principles.md",
    "Docs/features/777/PRD.md",
    "Docs/roadmaps/release1-state.md",
    "Docs/Architecture.summary.md",
    "Docs/invariants.md",
    "Docs/glossary.md",
    "Docs/codebase-state.md",
    # code, of any language
    "services/orders-service/main.py",
    "frontend/src/App.tsx",
    "frontend/src/main.ts",
    "frontend/src/legacy.js",
    "scripts/build.sh",
    "scripts/verify-local-env.ps1",
    # configuration and manifests
    "pyproject.toml",
    "frontend/tsconfig.json",
    ".env.example",
    "infra/docker/docker-compose.yml",
    "frontend/package.json",
    "frontend/package-lock.json",
    "requirements.txt",
    "infra/docker/Dockerfile",
    # migrations and schemas
    "db/migrations/0100_add_table.sql",
    "frontend/src/schema.graphql",
    "prompts/reasoner.system.v1.json",
    # CI files and the governance tree
    ".github/workflows/ci-cd.yml",
    ".github/dependabot.yml",
    "scripts/governance/dia_r4.py",
    "scripts/governance/README.md",
    # an allowlisted type inside an excluded tree, or outside a named asset directory
    "skills/_shared/style.css",
    "Docs/governance/diagram.png",
    "scripts/governance/logo.png",
    "services/orders-service/static/logo.png",
    # traversal never reaches the allowlist
    "frontend/src/assets/../../main.ts",
    "frontend/public/../../CLAUDE.md",
)


def _micro(changed) -> dict:
    result = _need(cs, "micro")(list(changed))
    assert isinstance(result, dict) and isinstance(result.get("micro"), bool), result
    return result


def test_f_micro_allow():
    for path in MICRO_ELIGIBLE:
        assert _micro([path])["micro"] is True, f"{path} is A5-eligible"
    assert _micro(MICRO_ELIGIBLE)["micro"] is True


def test_f_micro_refuse():
    for path in MICRO_EXCLUDED:
        result = _micro([path])
        assert result["micro"] is False, f"{path} is an A5 exclusion"
        assert path in result.get("refused", []), result
    mixed = _micro(["frontend/src/index.css", "frontend/src/App.tsx"])
    assert mixed["micro"] is False and mixed.get("refused") == ["frontend/src/App.tsx"], mixed
    assert _micro([])["micro"] is False, "an empty diff is never Micro (fail closed)"


def test_f_micro_no_content_analysis(monkeypatch):
    def _no_io(*_a, **_k):
        raise AssertionError("the Micro check must decide by path and type alone")

    monkeypatch.setattr(builtins, "open", _no_io)
    monkeypatch.setattr(Path, "read_text", _no_io)
    monkeypatch.setattr(Path, "read_bytes", _no_io)
    monkeypatch.setattr(Path, "open", _no_io)
    # The paths need not exist: eligibility is never read from content.
    assert _micro(["frontend/src/does-not-exist.css", "Docs/missing-guide.md"])["micro"] is True
    assert _micro(["frontend/src/does-not-exist.tsx"])["micro"] is False


def test_f_micro_ci_standard(tmp_path):
    """A5 / A11: Micro is "standard checks" — a `*.css`-only push selects no Python service.
    #798 (PRD C1): every `frontend/**` path, Micro or not, runs the frontend suite."""
    _tree(tmp_path, {"services/alpha/tests/test_a.py": PLAIN})
    for path in ("frontend/src/index.css", "frontend/src/assets/logo.png", "frontend/public/a.ico"):
        assert cs.classify(path) == "frontend", path
    sel = cs.select(["frontend/src/index.css"], root=tmp_path)
    assert sel["full"] is False and sel["services"] == [], sel
    assert sel["frontend"] is True and sel["corpus"] is False, sel
    assert sel["reasons"] == {"frontend/src/index.css": "frontend"}
    # A non-Micro frontend path no longer fails closed: it runs the frontend suite.
    assert cs.classify("frontend/src/App.tsx") == "frontend"


def _run_micro_cli(monkeypatch, capsys, changed):
    _need(cs, "micro")
    monkeypatch.delenv("GITHUB_OUTPUT", raising=False)
    monkeypatch.setattr(cs, "changed_paths", lambda *_a, **_k: changed)
    try:
        code = cs.main(["micro", "--after", HEAD, "--base", f"origin/{INTEGRATION}"])
    except SystemExit as exc:  # argparse: no `micro` subcommand
        pytest.fail(f"dia_ci_select has no `micro` subcommand (exit {exc.code})")
    return code, json.loads(capsys.readouterr().out)


def test_f_micro_subcommand(monkeypatch, capsys):
    code, doc = _run_micro_cli(monkeypatch, capsys, ["frontend/src/index.css"])
    assert code == 0 and doc["micro"] is True, doc
    assert doc["head"] == HEAD, "the evidence carries the head it was computed at"
    code, doc = _run_micro_cli(monkeypatch, capsys, ["frontend/src/index.css", "CLAUDE.md"])
    assert code != 0 and doc["micro"] is False, doc
    code, doc = _run_micro_cli(monkeypatch, capsys, None)
    assert code != 0 and doc["micro"] is False, "a git failure is never Micro"


_RCI = dia_config.section("required_ci")  # the reference configuration's synthetic CI
_WF = {w["name"]: w for w in _RCI["workflows"]}
CI_CD = ("CI/CD", _WF["CI/CD"]["path"])
LINT = ("Lint", _WF["Lint"]["path"])
A4 = (_RCI["push_run"]["name"], _RCI["push_run"]["path"])
K4_JOB = _RCI["k4_job"]
LINT_JOBS = tuple(_WF["Lint"]["required_jobs"])
DOC_GATE = _WF["CI/CD"]["required_jobs"][1]


def _job(name, conclusion="success", steps=None):
    job = {"name": name, "status": "completed", "conclusion": conclusion}
    if steps is not None:
        job["steps"] = steps
    return job


def _run(run_id, workflow, *, event="pull_request", head=HEAD, conclusion="success"):
    name, path = workflow
    return {
        "id": run_id,
        "run_attempt": 1,
        "name": name,
        "path": path,
        "event": event,
        "head_sha": head,
        "status": "completed",
        "conclusion": conclusion,
        "created_at": f"2026-10-08T10:00:{run_id % 60:02d}Z",
    }


def _economy_world():
    """An economy-mode Micro PR head: heavy jobs skipped, every other required job green."""
    runs = [_run(11, CI_CD), _run(12, LINT), _run(13, A4, event="push")]
    jobs = {
        11: [
            _job(CI_MODE_JOB, steps=[{"name": marker_step("economy"), "conclusion": "success"}]),
            _job(DOC_GATE),
            _job("CI Gate", "skipped"),
            _job("Coverage ratchet", "skipped"),
            _job(K4_JOB, "skipped"),
        ],
        12: [_job(name) for name in LINT_JOBS],
        13: [_job("Push select"), _job("Push suites")],
    }
    return runs, jobs


def _ready(runs, jobs, changed=("frontend/src/index.css",), head=HEAD, check=None) -> bool:
    """PO 6056049979 (Option B): the caller injects `dia_ci_select.micro` evidence computed over
    the PR-head diff and bound to that head; `dia_gh` imports nothing new."""
    verdict = _need(dia_gh, "micro_merge_ready")
    if check is None:
        check = _need(cs, "micro")(list(changed), head=head)
    result = verdict(head, check, runs, lambda run_id, _attempt: jobs[run_id])
    if isinstance(result, dict):
        return result.get("ready") is True
    return result is True


def test_f_micro_merge_ready_beside_select_ci_verdict():
    fn = _need(dia_gh, "micro_merge_ready")
    assert fn.__module__ == "dia_gh" and not hasattr(dia_gh.DiaGh, "micro_merge_ready")
    runs, jobs = _economy_world()
    assert _ready(runs, jobs) is True, "Micro check + non-heavy required jobs + A4 green"


def test_f_micro_merge_ready_refuses_a_red_or_absent_required_job():
    runs, jobs = _economy_world()
    jobs[12][0] = _job(LINT_JOBS[0], "failure")
    assert _ready(runs, jobs) is False, "a red required job"
    runs, jobs = _economy_world()
    jobs[11] = [j for j in jobs[11] if j["name"] != DOC_GATE]
    assert _ready(runs, jobs) is False, "an absent required job"
    runs, jobs = _economy_world()
    runs = [r for r in runs if r["name"] != "Lint"]
    assert _ready(runs, jobs) is False, "an absent required workflow run"
    runs, jobs = _economy_world()
    jobs[12][1] = {"name": LINT_JOBS[1], "status": "in_progress", "conclusion": None}
    assert _ready(runs, jobs) is False, "an unfinished required job"


def test_f_micro_merge_ready_refuses_a_red_or_absent_a4_run():
    runs, jobs = _economy_world()
    assert _ready([r for r in runs if r["name"] != A4[0]], jobs) is False, "no A4 run"
    runs, jobs = _economy_world()
    runs[2]["conclusion"] = "failure"
    jobs[13] = [_job("Push select"), _job("Push suites", "failure")]
    assert _ready(runs, jobs) is False, "a red A4 run"
    runs, jobs = _economy_world()
    runs[2]["head_sha"] = OTHER_HEAD
    assert _ready(runs, jobs) is False, "an A4 run at another head is not proof"


def test_f_micro_merge_ready_requires_the_micro_check():
    runs, jobs = _economy_world()
    assert _ready(runs, jobs, changed=("frontend/src/App.tsx",)) is False
    assert _ready(runs, jobs, changed=()) is False


def test_f_micro_merge_ready_refuses_missing_malformed_stale_or_failing_evidence():
    """PO 6056049979 condition 3: no arbitrary caller-supplied approval bypasses A5."""
    runs, jobs = _economy_world()
    good = cs.micro(["frontend/src/index.css"], head=HEAD)
    assert good == {"micro": True, "refused": [], "head": HEAD}
    assert _ready(runs, jobs, check=good) is True
    for bad, why in (
        ([], "missing (empty)"),
        ("micro", "malformed: not a mapping"),
        ({"micro": True}, "malformed: no head, no refused list"),
        ({"micro": "true", "refused": [], "head": HEAD}, "malformed: micro is not True"),
        ({"micro": True, "refused": ["CLAUDE.md"], "head": HEAD}, "inconsistent: refused paths"),
        (cs.micro(["frontend/src/index.css"], head=OTHER_HEAD), "stale: computed at another head"),
        (cs.micro(["frontend/src/index.css"]), "unbound: no head"),
        (cs.micro(["CLAUDE.md"], head=HEAD), "failing: not Micro-eligible"),
    ):
        assert _ready(runs, jobs, check=bad) is False, why
    verdict = _need(dia_gh, "micro_merge_ready")
    assert verdict(HEAD, None, runs, lambda run_id, _a: jobs[run_id])["ready"] is False, "missing"


# ---------------------------------------------------------------------------
# AC7 — Fast-Fix retired (history readable) and claims never decide.
# ---------------------------------------------------------------------------

FAST_FIX_BODY = "Fast-Fix Feature\n\n" + build_marker("dia-mode", {"v": 1, "mode": "fast-fix"})


def test_f_fastfix_write_refused(monkeypatch):
    with pytest.raises(dd.DefinitionError, match="retired"):
        dd.build_dia_mode_block("fast-fix")


def test_f_fastfix_history_readable(monkeypatch):
    """PO item 15 (#798): the marker is still READ, so history stays readable; it gets no
    route of its own."""
    mode = dd.extract_dia_mode(FAST_FIX_BODY)
    assert mode == {"v": 1, "mode": "fast-fix"}
    assert not hasattr(di, "is_fast_fix_mode")


CLAIMS_BLOCK = build_marker(
    "dia-claims",
    {
        "v": 1,
        "paths": ["services/orders-service/x.py"],
        "contracts": [],
        "resources": [],
        "artifacts": [],
    },
)


def test_f_no_r4_decision_reads_claims(monkeypatch):
    r4 = _r4()
    for name in ("k3_gate", "fa_required", "stale", "close_required"):
        _need(r4, name)
    assert not hasattr(r4, "R4_SWITCH") and not hasattr(r4, "refuse_legacy")
    plain = _snapshot(tasks=1, high_risk=False)
    claimed = _snapshot(
        tasks=1,
        high_risk=False,
        tasks_claims=CLAIMS_BLOCK,
        claims={"paths": ["services/orders-service/x.py"]},
    )
    claimed["tasks"] = [{**t, "body": CLAIMS_BLOCK, "claims": {"v": 1}} for t in claimed["tasks"]]
    assert di.resolve_next_action(plain) == di.resolve_next_action(claimed)
    assert di.resolve_next_action(plain)["kind"] == "human-decision"
    tree = ast.parse((GOV_DIR / "dia_r4.py").read_text(encoding="utf-8"))
    identifiers = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)}
    identifiers |= {n.attr for n in ast.walk(tree) if isinstance(n, ast.Attribute)}
    identifiers |= {
        a.name for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) for a in n.names
    }
    modules = {n.module for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)}
    modules |= {a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
    assert "dia_impact" not in modules
    assert not [i for i in identifiers if "claim" in i.lower()], identifiers


# ---------------------------------------------------------------------------
# AC9 — K4: exactly one REQUIRED_CI_JOBS widening; validate_workflow stays valid.
# ---------------------------------------------------------------------------

def test_f_k4_required_job():
    """The configured CI/CD workflow requires its K4 job and treats it as heavy; no workflow
    is added or removed, and the lint workflow's jobs are unchanged."""
    assert set(dia_gh.REQUIRED_CI_JOBS) == {CI_CD, LINT}, "no workflow is added or removed"
    required, heavy = dia_gh.REQUIRED_CI_JOBS[CI_CD]
    assert len(required) == len(set(required)) and len(heavy) == len(set(heavy))
    assert K4_JOB in required and K4_JOB in heavy
    assert dia_gh.REQUIRED_CI_JOBS[LINT] == (LINT_JOBS, ()), "the lint workflow is unchanged"


def test_f_validate_workflow_valid(monkeypatch):
    import validate_workflow as vw

    failures = vw.run_checks()
    assert failures == [], failures


# ---------------------------------------------------------------------------
# AC8 — static checks on the one operating page and the three pointer lines.
# ---------------------------------------------------------------------------

HEADING = re.compile(r"^(#{1,6})\s+(.*)$")
NUMBERED = re.compile(r"^\s*\d+[.)]\s+\S")


def _page() -> str:
    if not OPERATING_PAGE.is_file():
        pytest.fail(f"{OPERATING_PAGE.relative_to(ROOT).as_posix()} does not exist")
    return OPERATING_PAGE.read_text(encoding="utf-8")


def _section(text: str, title: str) -> str:
    """The body under the first heading whose title matches `title`, up to the next heading of
    the same or a higher level."""
    lines, out, level = text.splitlines(), [], None
    for line in lines:
        match = HEADING.match(line)
        if level is None:
            if match and re.search(title, match.group(2), re.I):
                level = len(match.group(1))
            continue
        if match and len(match.group(1)) <= level:
            break
        out.append(line)
    if level is None:
        pytest.fail(f"the operating page has no section headed /{title}/")
    return "\n".join(out)


def _invocation_points(section: str) -> int:
    """Count the numbered items of the list that follows the 'invocation point(s)' line."""
    lines = section.splitlines()
    start = next(
        (i for i, ln in enumerate(lines) if re.search(r"invocation point", ln, re.I)), None
    )
    if start is None:
        return 0
    count, started = 0, False
    for line in lines[start + 1 :]:
        if NUMBERED.match(line):
            count, started = count + 1, True
        elif not line.strip() or (started and line[:1].isspace()):
            continue
        else:
            break
    return count


def _assert_exactly_four(section: str) -> None:
    points = _invocation_points(section)
    assert points == 4, f"the TL section must list exactly four A12 invocation points, got {points}"


def test_f_operating_text_cites_the_kernel_and_the_calls():
    text = _page()
    assert KERNEL in text
    for call in ("k3_gate", "fa_required", "stale", "close_required", "micro_merge_ready"):
        assert call in text, call
    assert "dia_ci_select" in text and "micro" in text


def _negated_line(text: str, phrase: str) -> bool:
    return any(
        re.search(phrase, ln, re.I) and re.search(r"\b(no|not|never|without)\b", ln, re.I)
        for ln in text.splitlines()
    )


def test_f_proof_inventory_not_required():
    text = _page()
    assert _negated_line(text, r"proof inventory"), "no Estimate proof inventory under r4"


def test_f_verify_r4_close():
    text = _page()
    assert _negated_line(text, r"traceability"), "no full Verify traceability under r4"
    assert re.search(r"per-AC checklist", text, re.I)
    assert "dia_ci_select close" in text or "dia_ci_select.py close" in text


def test_f_triage_waiver_only():
    text = _page()
    for word in ("fixed", "carried", "noted", "accepted", "waiver"):
        assert re.search(rf"\b{word}\b", text, re.I), word


def test_f_operating_text_k2_delta():
    text = _page()
    assert re.search(r"\bK2\b", text) and re.search(r"delta re-review", text, re.I)
    assert re.search(r"\bK3\b", text) and re.search(r"\bK4\b", text)


def test_f_brief_has_correction_question():
    assert re.search(r"does this change do more than fix the named finding", _page(), re.I)


def test_f_route_micro_or_normal():
    text = _page()
    assert re.search(r"fast-fix", text, re.I) and re.search(r"\bMicro\b", text)
    assert re.search(r"\bNormal\b", text)
    assert re.search(r"human merge", text, re.I), "Micro ends in one explicit human merge action"


def test_f_tl_four_points():
    section = _section(_page(), r"technical lead")
    assert re.search(r"\bA12\b", section) and re.search(r"exactly four", section, re.I)
    _assert_exactly_four(section)
    assert re.search(r"fresh[- ]context", section, re.I)
    assert re.search(r"never writes code|does not write code|writes no code", section, re.I)
    assert re.search(r"may never", section, re.I), "the prohibited TL powers are stated"
    assert re.search(r"throughput", section, re.I), "the brief never carries throughput directives"
    assert re.search(r"one (short )?comment", section, re.I), "the one-comment record"


def test_f_tl_fifth_point_is_refused():
    """The count is not vacuous: a TL section with a fifth invocation point fails the check."""
    five = "Invocation points (exactly four):\n" + "".join(f"{i}. point {i}\n" for i in range(1, 6))
    four = "Invocation points (exactly four):\n" + "".join(f"{i}. point {i}\n" for i in range(1, 5))
    _assert_exactly_four(four)
    with pytest.raises(AssertionError):
        _assert_exactly_four(five)


def test_f_pointer_lines():
    for path in POINTER_FILES:
        text = path.read_text(encoding="utf-8")
        lines = [ln for ln in text.splitlines() if "r4-operating-mode.md" in ln]
        assert (
            len(lines) == 1
        ), f"{path.relative_to(ROOT).as_posix()}: one pointer line, got {lines}"


# ---------------------------------------------------------------------------
# AC10 — activation is the last commit: the source constant, not the runtime value.
# ---------------------------------------------------------------------------
