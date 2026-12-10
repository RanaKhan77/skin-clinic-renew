"""#798 T2 (PRD C6, C8; tech spec §2) — the CI trigger policy, row by row.

Remote CI is mandatory only when the PR becomes ready and on every later change to it:

* ``ci-cd.yml``: ``CI mode`` and ``Docs Gate`` run only when the event is
  not a pull request, the PR is non-draft, or it carries ``ci-full`` (the Doc Gate
  stays pull-request-only); every heavy job already needs ``CI mode``.
* ``lint.yml``: the PR types of ``ci-cd.yml``, and the same condition on all four
  jobs.
* ``dia_ci_mode.heavy_marker`` reads a ``CI mode`` job concluded ``skipped`` as not proof
  (``False``), so ``select_ci_verdict`` ignores a skipped draft run and a head with no
  heavy run is ``missing``, which is ``failure``.

Each row of the tech spec §2 "Behaviour by event" table is one test: the jobs an event
starts are evaluated from the parsed workflow conditions (the ``test_f710_t11_workflows``
evaluator), the CI mode from ``dia_ci_mode.decide``, and the release verdict from
``dia_gh.select_ci_verdict`` / ``micro_merge_ready`` over synthetic runs whose job
listings are exactly what those conditions start. Static only: no Actions run.
"""

from __future__ import annotations

import itertools
import sys
from pathlib import Path

import pytest
import yaml

GOV_DIR = Path(__file__).resolve().parents[1]
ROOT = GOV_DIR.parents[1]
CI_ROOT = Path(__file__).resolve().parent / "fixtures" / "ci"  # the reference CI workflows (DIA's, copied)
CI_ROOT = Path(__file__).resolve().parent / "fixtures" / "ci"  # the reference CI workflows (DIA's, copied)
if str(GOV_DIR) not in sys.path:
    sys.path.insert(0, str(GOV_DIR))

import dia_ci_mode  # noqa: E402
import dia_gh  # noqa: E402
from test_f710_t11_workflows import _ctx, _on, _startable  # noqa: E402

WORKFLOWS = CI_ROOT / ".github" / "workflows"
HEAD = "a" * 40
CI = ("CI/CD", ".github/workflows/ci-cd.yml")
LINT = ("Lint", ".github/workflows/lint.yml")
FULL = "ci-full"
DOCS = ["Docs/a.md"]
PR_REF = "refs/pull/7/merge"


def _doc(path):
    return yaml.safe_load((CI_ROOT / path).read_text(encoding="utf-8"))


def _event_ctx(event, action, *, draft, labels, added=None, mode="heavy"):
    ref = PR_REF if event == "pull_request" else "refs/heads/main"
    return _ctx(event, action, ref, mode, label=added or "", draft=draft, labels=labels)


def _started(path, ctx):
    doc = _doc(path)
    return {doc["jobs"][key].get("name", key) for key in _startable(doc, ctx)}


def _pr_jobs(path):
    """Every job a non-draft PR event can start in this workflow (mode heavy)."""
    return _started(path, _event_ctx("pull_request", "synchronize", draft=False, labels=[]))


def _job(name, conclusion, steps=()):
    return {"name": name, "status": "completed", "conclusion": conclusion, "steps": list(steps)}


def _listing(path, ctx, mode):
    """The jobs API listing of one attempt: started jobs succeed, the rest are skipped;
    a started reusable-workflow job reports its callee's jobs as `<caller> / <callee>`."""
    doc = _doc(path)
    started = set(_startable(doc, ctx))
    out = []
    for key, job in doc["jobs"].items():
        name = job.get("name", key)
        if key in started and "uses" in job:
            called = _doc(job["uses"][2:])
            out += [_job(f"{name} / {sub['name']}", "success") for sub in called["jobs"].values()]
        elif key in started and name == dia_ci_mode.CI_MODE_JOB:
            marker = dia_ci_mode.marker_step(mode)
            steps = [
                {"name": s, "conclusion": "success" if s == marker else "skipped"}
                for s in dia_ci_mode.MARKER_STEPS
            ]
            out.append(_job(name, "success", steps))
        else:
            out.append(_job(name, "success" if key in started else "skipped"))
    return out


class _Runs:
    """Synthetic runs at one head, each with the listing its event's conditions start."""

    def __init__(self):
        self.runs, self.jobs = [], {}

    def add(self, workflow, ctx, mode="heavy", *, event="pull_request", head=HEAD):
        run_id = len(self.runs) + 1
        name, path = workflow
        self.runs.append(
            {
                "id": run_id,
                "name": name,
                "path": path,
                "event": event,
                "head_sha": head,
                "status": "completed",
                "conclusion": "success",
                "created_at": f"2026-10-10T10:{run_id:02d}:00Z",
                "run_attempt": 1,
            }
        )
        self.jobs[(run_id, 1)] = _listing(path, ctx, mode)
        return run_id

    def event(self, ctx, mode, **kw):
        """One event delivers one run of each subscribed workflow."""
        return self.add(CI, ctx, mode, **kw), self.add(LINT, ctx, **kw)

    def read_jobs(self, run_id, attempt):
        return self.jobs[(run_id, attempt)]

    def verdict(self):
        return dia_gh.select_ci_verdict(HEAD, self.runs, self.read_jobs)


def _mode(event, action, draft, labels, added=None, delta=DOCS, prior=False):
    return dia_ci_mode.decide(event, action, draft, labels, added, delta, prior)


# --------------------------------------------------------------- heavy_marker


def test_heavy_marker_reads_a_skipped_ci_mode_job_as_not_proof():
    assert dia_ci_mode.heavy_marker([_job(dia_ci_mode.CI_MODE_JOB, "skipped")]) is False


@pytest.mark.parametrize("conclusion", ["failure", "cancelled", None])
def test_heavy_marker_still_reads_an_unsuccessful_ci_mode_job_as_unknown(conclusion):
    assert dia_ci_mode.heavy_marker([_job(dia_ci_mode.CI_MODE_JOB, conclusion)]) is None
    assert dia_ci_mode.heavy_marker([]) is None


# ------------------------------------------------------------ the conditions


@pytest.mark.parametrize("path", [CI[1], LINT[1]])
def test_both_workflows_subscribe_to_the_same_pr_types(path):
    types = tuple(_on(_doc(path))["pull_request"]["types"])
    assert types == ("opened", "synchronize", "reopened", "ready_for_review", "labeled")


def test_the_condition_gates_exactly_the_two_cheap_ci_cd_jobs_and_every_lint_job():
    draft = _event_ctx("pull_request", "synchronize", draft=True, labels=[])
    assert _started(CI[1], draft) == set() and _started(LINT[1], draft) == set()
    assert {"CI mode", "Docs Gate"} <= _pr_jobs(CI[1])
    assert len(_pr_jobs(LINT[1])) == 4


# ------------------------------------------------- the event table (tech spec §2)


@pytest.mark.parametrize("branch", ["main", "develop"])
def test_row1_a_push_is_heavy_and_runs_invariants_but_is_not_a_pr_run(branch):
    ctx = _ctx("push", None, f"refs/heads/{branch}", "heavy")
    assert _mode("push", None, None, None, delta=None) == "heavy"
    assert {"CI mode", "CI Gate", "Coverage ratchet"} <= _started(CI[1], ctx)
    assert _started(LINT[1], ctx) == _pr_jobs(LINT[1]) - {"Docs updated"}
    runs = _Runs()
    runs.event(ctx, "heavy", event="push")
    assert runs.verdict()["conclusion"] == "none"


@pytest.mark.parametrize("action", ["opened", "synchronize", "reopened"])
def test_row2_a_draft_pr_runs_nothing_and_its_skipped_run_is_never_proof(action):
    ctx = _event_ctx("pull_request", action, draft=True, labels=[])
    assert _started(CI[1], ctx) == set() and _started(LINT[1], ctx) == set()
    runs = _Runs()
    ci_run, _lint_run = runs.event(ctx, "heavy")
    got = runs.verdict()
    assert got["conclusion"] == "failure"
    assert got["workflows"]["CI/CD"]["verdict"] == "missing"
    assert got["workflows"]["CI/CD"]["ignored"] == [ci_run]
    lint = got["workflows"]["Lint"]
    assert lint["verdict"] == "failure" and lint["reason"].startswith("job-not-success")


def test_row2_a_skipped_draft_run_never_buys_rule_3():
    ctx = _event_ctx("pull_request", "synchronize", draft=True, labels=[])
    runs = _Runs()
    runs.add(CI, ctx)
    got = dia_ci_mode.heavy_success_at_head(
        runs.runs,
        runs.read_jobs,
        head_sha=HEAD,
        current_run_id=999,
        workflow_path=CI[1],
        workflow_name=CI[0],
    )
    assert got is False


@pytest.mark.parametrize(
    "action,added",
    [("opened", None), ("synchronize", None), ("reopened", None), ("labeled", FULL)],
)
def test_row3_a_draft_pr_labelled_dia_ci_full_is_heavy_and_releasable(action, added):
    mode = _mode("pull_request", action, True, [FULL], added)
    assert mode == "heavy"
    ctx = _event_ctx("pull_request", action, draft=True, labels=[FULL], added=added)
    assert _started(CI[1], ctx) == _pr_jobs(CI[1])
    assert _started(LINT[1], ctx) == _pr_jobs(LINT[1])
    runs = _Runs()
    runs.event(ctx, mode)
    assert runs.verdict()["conclusion"] == "success"


@pytest.mark.parametrize("labels", [[], [FULL]])
def test_row4_ready_for_review_is_heavy_or_noop_over_existing_heavy_proof(labels):
    ctx = _event_ctx("pull_request", "ready_for_review", draft=False, labels=labels)
    assert _mode("pull_request", "ready_for_review", False, labels) == "heavy"
    assert _started(LINT[1], ctx) == _pr_jobs(LINT[1])
    runs = _Runs()
    runs.event(ctx, "heavy")
    assert runs.verdict()["conclusion"] == "success"
    # A heavy proof already at the head: the noop run is ignored, the heavy one decides.
    mode = _mode("pull_request", "ready_for_review", False, labels, prior=True)
    assert mode == "noop"
    proof = _Runs()
    labelled = _event_ctx("pull_request", "labeled", draft=True, labels=[FULL], added=FULL)
    heavy_run = proof.add(CI, labelled)
    noop_run, _ = proof.event(ctx, mode)
    got = proof.verdict()
    assert got["conclusion"] == "success"
    assert got["workflows"]["CI/CD"]["authoritative"]["id"] == heavy_run
    assert got["workflows"]["CI/CD"]["ignored"] == [noop_run]


def test_row5_every_change_to_a_ready_pr_is_re_proven():
    for labels, delta in itertools.product(([], [FULL]), (DOCS, ["services/x/a.py"])):
        assert _mode("pull_request", "synchronize", False, labels, delta=delta) == "heavy"
    ctx = _event_ctx("pull_request", "synchronize", draft=False, labels=[])
    assert _started(CI[1], ctx) == _pr_jobs(CI[1])
    assert _started(LINT[1], ctx) == _pr_jobs(LINT[1])
    runs = _Runs()
    runs.event(ctx, "heavy")
    assert runs.verdict()["conclusion"] == "success"


def test_row6_another_label_on_a_ready_pr_is_noop_for_ci_cd_and_full_for_invariants():
    mode = _mode("pull_request", "labeled", False, ["x"], "x")
    assert mode == "noop"
    ctx = _event_ctx("pull_request", "labeled", draft=False, labels=["x"], added="x", mode=mode)
    assert _started(CI[1], ctx) == {"CI mode", "Docs Gate"}
    assert _started(LINT[1], ctx) == _pr_jobs(LINT[1])
    runs = _Runs()
    runs.event(_event_ctx("pull_request", "synchronize", draft=False, labels=[]), "heavy")
    runs.event(ctx, mode)
    got = runs.verdict()
    assert got["conclusion"] == "success"
    assert got["workflows"]["CI/CD"]["authoritative"]["id"] == 1


def test_row7_another_label_on_a_draft_pr_runs_nothing_and_fails_as_row2():
    ctx = _event_ctx("pull_request", "labeled", draft=True, labels=["x"], added="x")
    assert _started(CI[1], ctx) == set() and _started(LINT[1], ctx) == set()
    runs = _Runs()
    runs.event(ctx, "noop")
    got = runs.verdict()
    assert got["conclusion"] == "failure"
    assert got["workflows"]["CI/CD"]["verdict"] == "missing"


@pytest.mark.parametrize("path", [CI[1], LINT[1]])
def test_row8_converted_to_draft_and_unlabeled_are_not_subscribed(path):
    types = _on(_doc(path))["pull_request"]["types"]
    assert "converted_to_draft" not in types and "unlabeled" not in types


def _a4_push(runs):
    run_id = len(runs.runs) + 1
    name, path, event = dia_gh.A4_RUN
    runs.runs.append(
        {
            "id": run_id,
            "name": name,
            "path": path,
            "event": event,
            "head_sha": HEAD,
            "status": "completed",
            "conclusion": "success",
            "created_at": f"2026-10-10T10:{run_id:02d}:00Z",
            "run_attempt": 1,
        }
    )


MICRO_CHECK = {"head": HEAD, "micro": True, "refused": []}


def test_row9_a_draft_micro_pr_is_refused_on_its_skipped_jobs():
    runs = _Runs()
    _a4_push(runs)
    runs.event(_event_ctx("pull_request", "opened", draft=True, labels=[]), "heavy")
    got = dia_gh.micro_merge_ready(HEAD, MICRO_CHECK, runs.runs, runs.read_jobs)
    assert got["ready"] is False
    for name in ("CI/CD", "Lint"):
        assert any(r.startswith(f"{name}: job-not-success") for r in got["reasons"]), got


def test_row10_the_same_micro_head_passes_once_ready_and_green():
    runs = _Runs()
    _a4_push(runs)
    runs.event(_event_ctx("pull_request", "opened", draft=True, labels=[]), "heavy")
    ready = _event_ctx("pull_request", "ready_for_review", draft=False, labels=[])
    mode = _mode("pull_request", "ready_for_review", False, [], delta=["Docs/a.md"])
    assert {"CI mode", "Docs Gate"} <= _started(CI[1], ready)
    runs.event(ready, mode)
    got = dia_gh.micro_merge_ready(HEAD, MICRO_CHECK, runs.runs, runs.read_jobs)
    assert got == {"ready": True, "reasons": []}


# ------------------------------------------------------------- no silent skip


def _required():
    for (name, path), (required, _heavy) in dia_gh.REQUIRED_CI_JOBS.items():
        for job in required:
            yield name, path, job


@pytest.mark.parametrize("workflow,path,job", list(_required()))
def test_every_skipped_required_check_resolves_to_failure(workflow, path, job):
    runs = _Runs()
    runs.event(_event_ctx("pull_request", "synchronize", draft=False, labels=[]), "heavy")
    assert runs.verdict()["conclusion"] == "success", "the control is green"
    run_id = next(r["id"] for r in runs.runs if r["path"] == path)
    listing = runs.jobs[(run_id, 1)]
    hits = [j for j in listing if j["name"] == job]
    assert len(hits) == 1, job
    hits[0]["conclusion"] = "skipped"
    assert runs.verdict()["conclusion"] == "failure", (workflow, job)
