"""C5 (#318) — release-safety corrections for CI triggering and CI aggregation.

Two defects are pinned here.

Defect 1: both workflows triggered only on ``pull_request: branches: [main]``,
but the lean workflow mandates Feature PRs target the integration branch and
``dia_gh.create_draft_pr`` refuses a ``main`` base — so no lean-workflow Feature
PR ever received CI at all. PR CI must run for every pull request, while pushes
(and therefore deployment) stay restricted to ``main``.

Defect 2: ``DiaGh.ci_conclusion`` aggregated whatever happened to be in
``statusCheckRollup`` and returned ``"success"`` when nothing was failing. On a
PR whose only check was CodeRabbit, that produced a green release gate with zero
GitHub Actions runs. ``ci_conclusion`` must now require the intended workflows to
have *completed successfully at the PR's exact current head SHA*, and fail closed
on every other case — missing, pending, failed, or green-but-stale.

No network: the ``gh`` transport is stubbed at ``dia_gh.subprocess.run``.
"""

from __future__ import annotations

import json
import re
import types
from pathlib import Path

import dia_gh
import pytest
import yaml
from dia_gh import DiaGh

ROOT = Path(__file__).resolve().parents[3]
CI_ROOT = Path(__file__).resolve().parent / "fixtures" / "ci"  # the reference CI workflows (DIA's, copied)
CI_ROOT = Path(__file__).resolve().parent / "fixtures" / "ci"  # the reference CI workflows (DIA's, copied)
WORKFLOWS = CI_ROOT / ".github" / "workflows"
CI_WORKFLOW_FILES = ("ci-cd.yml", "lint.yml")

HEAD = "a" * 40
STALE = "b" * 40

CONFIG = {
    "repository": "example-org/example-repo",
    "integration_branch": "develop",
    "main_branch": "main",
    "merge_method": "squash",
    "github_project": {"node_id": "PVT_test"},
    "statuses": ["Backlog", "Ready", "In Progress", "Review", "Done"],
}


def client() -> DiaGh:
    return DiaGh(dict(CONFIG))


def _completed(stdout: str):
    return types.SimpleNamespace(stdout=stdout, stderr="", returncode=0)


GENUINE_PATHS = {
    "CI/CD": ".github/workflows/ci-cd.yml",
    "Lint": ".github/workflows/lint.yml",
}


_RUN_IDS = iter(range(100, 10_000))


def _run(
    name: str,
    *,
    head_sha: str = HEAD,
    status: str = "completed",
    conclusion="success",
    path: str | None = None,
):
    # #710 A11a: a run carries its immutable `id`, `created_at`, `event` and
    # current `run_attempt`; its jobs are served per attempt by `_stub_gh`.
    run_id = next(_RUN_IDS)
    return {
        "id": run_id,
        "name": name,
        "path": GENUINE_PATHS.get(name, "") if path is None else path,
        "event": "pull_request",
        "head_sha": head_sha,
        "status": status,
        "conclusion": conclusion,
        "run_number": 1,
        "run_attempt": 1,
        "created_at": f"2026-07-21T00:00:{run_id % 60:02d}Z",
    }


def _jobs_for(run: dict) -> list[dict]:
    """The latest attempt's jobs for a stub run: every required job carries the
    run's own status and conclusion; a CI/CD run is heavy (#710 A11a)."""
    status, conclusion = run["status"], run["conclusion"]
    jobs = []
    for (name, _path), (required, _heavy) in dia_gh.REQUIRED_CI_JOBS.items():
        if name != run["name"]:
            continue
        for job_name in required:
            job = {"name": job_name, "status": status, "conclusion": conclusion}
            if job_name == "CI mode":
                job = {"name": job_name, "status": "completed", "conclusion": "success"}
                job["steps"] = [{"name": "CI mode: heavy", "conclusion": "success"}]
            jobs.append(job)
    return jobs


def _stub_gh(monkeypatch, *, head: str = HEAD, runs, rollup=None):
    """Stub the `gh` seam: PR view answers the head SHA (plus any legacy
    rollup), the Actions runs API answers `runs`, and the jobs API answers each
    run's latest attempt."""
    calls: list[list[str]] = []
    by_id = {r["id"]: r for r in runs}

    def fake_run(argv, *a, **k):
        calls.append(list(argv))
        joined = " ".join(argv)
        if "pr" in argv and "view" in argv:
            payload = {"headRefOid": head, "statusCheckRollup": rollup or []}
            return _completed(json.dumps(payload))
        jobs = re.search(r"actions/runs/(\d+)/attempts/(\d+)/jobs", joined)
        if jobs:
            return _completed(json.dumps({"jobs": _jobs_for(by_id[int(jobs.group(1))])}))
        if "actions/runs" in joined:
            return _completed(json.dumps({"workflow_runs": runs}))
        raise AssertionError(f"unexpected gh call: {joined}")

    monkeypatch.setattr(dia_gh.subprocess, "run", fake_run)
    return calls


# --- Defect 2: ci_conclusion must require real workflow success ---------------


def test_c5_required_workflow_names_are_a_named_module_constant():
    # The requirement must be inspectable, not buried in a literal.
    assert set(dia_gh.REQUIRED_CI_WORKFLOWS) == {"CI/CD", "Lint"}


def test_c5_coderabbit_only_is_not_success(monkeypatch):
    # PR #325's real shape: the only check is a passing third-party review bot
    # and there are zero GitHub Actions runs.
    rollup = [{"name": "CodeRabbit", "state": "SUCCESS", "conclusion": "SUCCESS"}]
    _stub_gh(monkeypatch, runs=[], rollup=rollup)
    assert client().ci_conclusion(325) != "success"


def test_c5_missing_lint_is_not_success(monkeypatch):
    _stub_gh(monkeypatch, runs=[_run("CI/CD")])
    assert client().ci_conclusion(325) != "success"


def test_c5_missing_ci_cd_is_not_success(monkeypatch):
    _stub_gh(monkeypatch, runs=[_run("Lint")])
    assert client().ci_conclusion(325) != "success"


@pytest.mark.parametrize(
    "status,conclusion",
    [
        ("queued", None),
        ("in_progress", None),
        ("completed", "failure"),
        ("completed", "cancelled"),
        ("completed", "timed_out"),
    ],
)
def test_c5_pending_or_failed_required_workflow_blocks_release(monkeypatch, status, conclusion):
    runs = [_run("CI/CD"), _run("Lint", status=status, conclusion=conclusion)]
    _stub_gh(monkeypatch, runs=runs)
    assert client().ci_conclusion(325) != "success"


def test_c5_both_required_workflows_green_at_head_is_success(monkeypatch):
    _stub_gh(monkeypatch, runs=[_run("CI/CD"), _run("Lint")])
    assert client().ci_conclusion(325) == "success"


def test_c5_green_runs_at_a_stale_head_sha_are_not_success(monkeypatch):
    # Same two green runs as the test above — only the head SHA differs. A
    # stale green is the subtle false-green, so it is checked explicitly.
    runs = [_run("CI/CD", head_sha=STALE), _run("Lint", head_sha=STALE)]
    _stub_gh(monkeypatch, head=HEAD, runs=runs)
    assert client().ci_conclusion(325) != "success"


def test_c5_ci_conclusion_queries_actions_runs_for_the_pr_head(monkeypatch):
    calls = _stub_gh(monkeypatch, runs=[_run("CI/CD"), _run("Lint")])
    client().ci_conclusion(325)
    api_calls = [" ".join(c) for c in calls if "actions/runs" in " ".join(c)]
    assert api_calls, f"no Actions runs query was made: {calls}"
    assert any(f"head_sha={HEAD}" in c for c in api_calls), api_calls


def test_c5_return_vocabulary_is_unchanged(monkeypatch):
    # dia_release only special-cases "success"; the other values must stay in
    # the documented vocabulary so its behaviour is unchanged.
    allowed = {"success", "failure", "pending", "none"}
    cases = [
        [],
        [_run("CI/CD")],
        [_run("CI/CD"), _run("Lint", status="queued", conclusion=None)],
        [_run("CI/CD"), _run("Lint", conclusion="failure")],
        [_run("CI/CD"), _run("Lint")],
    ]
    for runs in cases:
        _stub_gh(monkeypatch, runs=runs)
        assert client().ci_conclusion(325) in allowed


# --- Defect 1: workflows must actually trigger on integration-branch PRs ------


def _workflow_on(filename: str) -> dict:
    doc = yaml.safe_load((WORKFLOWS / filename).read_text(encoding="utf-8"))
    # PyYAML resolves the bare key `on` to the boolean True (YAML 1.1).
    trigger = doc.get("on", doc.get(True))
    assert isinstance(trigger, dict), f"{filename}: unexpected `on:` shape {trigger!r}"
    return trigger


@pytest.mark.parametrize("filename", CI_WORKFLOW_FILES)
def test_c5_pull_request_trigger_is_not_restricted_to_main(filename):
    trigger = _workflow_on(filename)
    assert "pull_request" in trigger, f"{filename}: no pull_request trigger"
    pr = trigger["pull_request"] or {}
    branches = pr.get("branches") if isinstance(pr, dict) else None
    assert not branches, (
        f"{filename}: pull_request is restricted to {branches!r}; lean-workflow Feature PRs "
        f"target the integration branch and would never get CI."
    )
    # `branches-ignore` is the other half of the same restriction: an exclusion
    # list could re-break integration-branch PRs just as effectively.
    ignored = pr.get("branches-ignore") if isinstance(pr, dict) else None
    assert not ignored, f"{filename}: pull_request excludes branches {ignored!r}"


@pytest.mark.parametrize("filename", CI_WORKFLOW_FILES)
def test_c5_push_trigger_is_main_plus_the_aq4_integration_sentinel_only(filename):
    # Deployment must not be loosened. #710 AQ4 adds exactly one push branch,
    # the integration branch, as the drift sentinel; the list stays closed, and
    # deployment stays main-only through the deploy guard pinned below.
    trigger = _workflow_on(filename)
    assert "push" in trigger, f"{filename}: no push trigger"
    push = trigger["push"] or {}
    assert isinstance(push, dict), f"{filename}: push trigger has no branch filter"
    assert push.get("branches") == [
        "main",
        "develop",
    ], f"{filename}: push branches = {push.get('branches')!r}"


def test_c5_b1_deploy_job_guard_is_pinned():
    """C5-B1. The `push: branches: [main]` filter is NOT what stops a deploy.

    `jobs.deploy` SSHes into the production host and runs `git reset --hard` +
    `docker compose up`. Before C5, `pull_request` was main-only, so the job's
    own `if:` was defence in depth. Now that the workflow fires on EVERY pull
    request, that single `if:` (plus `needs: ci`) is the only barrier between an
    arbitrary PR event and production — and until this test, nothing anywhere
    referenced it: it could be deleted with the whole suite still green.
    """
    doc = yaml.safe_load((WORKFLOWS / "ci-cd.yml").read_text(encoding="utf-8"))
    deploy = doc["jobs"]["deploy"]

    condition = deploy.get("if") or ""
    assert (
        "github.ref == 'refs/heads/main'" in condition
    ), f"deploy job no longer pinned to refs/heads/main: if = {condition!r}"
    assert (
        "github.event_name == 'push'" in condition
    ), f"deploy job no longer restricted to push events: if = {condition!r}"

    needs = deploy.get("needs")
    needs = [needs] if isinstance(needs, str) else list(needs or [])
    assert "ci" in needs, f"deploy job no longer needs the CI gate: needs = {needs!r}"
    # #710 DD14: the corpus moved into `coverage`, so deploy must need it too.
    assert "coverage" in needs, f"deploy job does not need the corpus job: needs = {needs!r}"


def test_c5_b1_non_vacuity_the_asserted_deploy_job_actually_exists():
    # If `jobs.deploy` were renamed, the pin above must not silently evaporate.
    doc = yaml.safe_load((WORKFLOWS / "ci-cd.yml").read_text(encoding="utf-8"))
    assert "deploy" in doc["jobs"], "ci-cd.yml has no `deploy` job; update the C5-B1 pin"


# --- C5-N1: required workflows are identified by path, not by name alone -----


def test_c5_n1_required_workflow_paths_are_a_named_module_constant():
    assert set(dia_gh.REQUIRED_CI_WORKFLOW_PATHS.values()) == {
        ".github/workflows/ci-cd.yml",
        ".github/workflows/lint.yml",
    }


def test_c5_n1_impostor_workflow_with_the_right_name_is_not_success(monkeypatch):
    # A run carrying "Lint" but defined in another workflow file, at
    # the correct head SHA. `name` is attacker/author-controlled and is not a
    # stable identity key in this repo (Dependabot runs already carry arbitrary
    # names), so identity is the workflow's path.
    runs = [
        _run("CI/CD"),
        _run("Lint", path=".github/workflows/evil.yml"),
    ]
    _stub_gh(monkeypatch, runs=runs)
    assert client().ci_conclusion(325) != "success"


def test_c5_n1_both_impostors_are_not_success(monkeypatch):
    runs = [
        _run("CI/CD", path=".github/workflows/evil.yml"),
        _run("Lint", path=".github/workflows/evil.yml"),
    ]
    _stub_gh(monkeypatch, runs=runs)
    assert client().ci_conclusion(325) != "success"


def test_c5_n1_a_run_missing_its_path_is_not_success(monkeypatch):
    # Fail closed on a payload that omits `path` rather than treating an absent
    # field as a match.
    runs = [_run("CI/CD"), _run("Lint", path="")]
    _stub_gh(monkeypatch, runs=runs)
    assert client().ci_conclusion(325) != "success"


def test_c5_n1_declared_paths_match_the_real_workflow_files_and_their_names():
    # Non-vacuity: the constant must describe workflows that actually exist and
    # actually declare the required `name:` values.
    for name, path in dia_gh.REQUIRED_CI_WORKFLOW_PATHS.items():
        wf = CI_ROOT / path
        assert wf.is_file(), f"required workflow {path} does not exist"
        assert yaml.safe_load(wf.read_text(encoding="utf-8"))["name"] == name
