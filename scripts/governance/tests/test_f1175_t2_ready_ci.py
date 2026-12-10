"""Feature #1175 T2: the ready-time CI is confirmed, and the race is recovered in a bounded way.

No network: reports are built with `select_ci_verdict` over synthetic runs, the client is a
fake, and the clock and sleep are fake.
"""

from __future__ import annotations

import ast
import copy
import inspect
import sys
from pathlib import Path

import pytest

GOV_DIR = Path(__file__).resolve().parents[1]
if str(GOV_DIR) not in sys.path:
    sys.path.insert(0, str(GOV_DIR))

import dia_gh  # noqa: E402
import dia_release  # noqa: E402
from dia_ci_mode import CI_MODE_JOB, HEAVY_MARKER_STEP  # noqa: E402
from dia_gh import DiaGh, DiaGhError  # noqa: E402

HEAD = "c" * 40
OTHER_HEAD = "d" * 40
CICD = ("CI/CD", ".github/workflows/ci-cd.yml")
INV = ("Lint", ".github/workflows/lint.yml")
CICD_JOBS = dia_gh.REQUIRED_CI_JOBS[CICD][0]
INV_JOBS = dia_gh.REQUIRED_CI_JOBS[INV][0]
CONFIG = {
    "repository": "fixture-owner/fixture-repo",
    "integration_branch": "develop",
    "main_branch": "main",
    "merge_method": "squash",
    "github_project": {"node_id": "PVT_test"},
    "statuses": ["Backlog", "Ready", "In Progress", "Review", "Done"],
}


def ready_ci_state(report):
    # Resolved at call time so a missing function fails the test, not collection.
    return dia_release.ready_ci_state(report)


# --- synthetic runs -> real select_ci_verdict reports -----------------------------------


def _run(run_id, wf, status="completed", conclusion="success", created="2026-11-09T10:00:00Z"):
    name, path = wf
    return {"id": run_id, "name": name, "path": path, "event": "pull_request",
            "head_sha": HEAD, "run_attempt": 1, "status": status, "conclusion": conclusion,
            "created_at": created}


def _job(name, conclusion="success", status="completed", steps=None):
    return {"name": name, "status": status, "conclusion": conclusion, "steps": steps or []}


def _mode_job(conclusion="success", heavy=True, status="completed"):
    steps = [{"name": HEAVY_MARKER_STEP, "conclusion": "success"}] if heavy else []
    return _job(CI_MODE_JOB, conclusion, status, steps)


def _report(cicd, inv):
    """cicd and inv are (run, jobs)."""
    runs, jobs_by_run = [], {}
    for run, jobs in (cicd, inv):
        runs.append(run)
        jobs_by_run[run["id"]] = jobs
    return dia_gh.select_ci_verdict(HEAD, runs, lambda rid, att: jobs_by_run[rid])


def _all(conclusion, names, skip_mode=False):
    jobs = []
    for n in names:
        if n == CI_MODE_JOB:
            jobs.append(_mode_job("skipped" if skip_mode else conclusion, heavy=not skip_mode))
        else:
            jobs.append(_job(n, conclusion))
    return jobs


def _cicd_success():
    return (_run(10, CICD), _all("success", CICD_JOBS))


def _inv_success():
    return (_run(20, INV), _all("success", INV_JOBS))


def _inv_pending():
    return (_run(20, INV, status="in_progress", conclusion=None), _all("in_progress", INV_JOBS))


def _inv_skipped():
    return (_run(20, INV, conclusion="skipped"), _all("skipped", INV_JOBS))


def _cicd_draft_skipped():
    return (_run(10, CICD, conclusion="skipped"), _all("skipped", CICD_JOBS, skip_mode=True))


def _cicd_pending():
    jobs = [_mode_job()] + [_job(n, None, "in_progress") for n in CICD_JOBS if n != CI_MODE_JOB]
    return (_run(10, CICD, status="in_progress", conclusion=None), jobs)


def _cicd_red():
    jobs = [_mode_job()] + [_job(n, "failure" if n == "CI Gate" else "success")
                            for n in CICD_JOBS if n != CI_MODE_JOB]
    return (_run(10, CICD, conclusion="failure"), jobs)


def _cicd_cancelled():
    jobs = [_mode_job("cancelled")] + [_job(n, "cancelled") for n in CICD_JOBS if n != CI_MODE_JOB]
    return (_run(10, CICD, conclusion="cancelled"), jobs)


def _inv_cancelled():
    return (_run(20, INV, conclusion="cancelled"), _all("cancelled", INV_JOBS))


# --- criterion 2: ready_ci_state over reports built with select_ci_verdict -----------------


def test_only_draft_time_skipped_runs_are_not_started():
    state = ready_ci_state(_report(_cicd_draft_skipped(), _inv_skipped()))
    assert state["started"] is False
    assert set(state["workflows"]) == {"CI/CD", "Lint"}
    for wf in state["workflows"].values():
        assert wf["started"] is False
        assert wf["reason"]
    assert "skipped" in state["workflows"]["Lint"]["reason"]
    assert "missing" in state["workflows"]["CI/CD"]["reason"]


def test_a_heavy_run_in_progress_is_started():
    state = ready_ci_state(_report(_cicd_pending(), _inv_pending()))
    assert state["started"] is True
    assert all(wf["started"] for wf in state["workflows"].values())


def test_a_completed_success_is_started():
    state = ready_ci_state(_report(_cicd_success(), _inv_success()))
    assert state["started"] is True


def test_a_completed_red_run_whose_jobs_ran_is_started():
    report = _report(_cicd_red(), _inv_success())
    assert report["workflows"]["CI/CD"]["verdict"] == "failure"
    state = ready_ci_state(report)
    assert state["started"] is True
    assert state["workflows"]["CI/CD"]["started"] is True


def test_a_cancelled_run_is_not_started():
    state = ready_ci_state(_report(_cicd_cancelled(), _inv_cancelled()))
    assert state["started"] is False
    reason = state["workflows"]["Lint"]["reason"]
    assert "cancelled" in reason and "failure" in reason


def test_one_workflow_started_and_the_other_not_names_the_other():
    state = ready_ci_state(_report(_cicd_pending(), _inv_skipped()))
    assert state["started"] is False
    assert state["workflows"]["CI/CD"]["started"] is True
    assert state["workflows"]["Lint"]["started"] is False
    assert "Lint" in state["workflows"]["Lint"]["reason"]


def test_a_job_with_no_conclusion_text_none_is_not_a_start():
    report = _report(_cicd_success(), _inv_success())
    report["workflows"]["Lint"].update(
        verdict="failure", reason="job-not-success: x=None",
        authoritative={"id": 20, "jobs": {"a": "None", "b": "skipped", "c": "cancelled"}})
    state = ready_ci_state(report)
    assert state["workflows"]["Lint"]["started"] is False
    assert state["started"] is False


def test_unreadable_reports_fail_closed():
    report = _report(_cicd_success(), _inv_success())
    report["workflows"]["Lint"].update(
        verdict="failure", reason="ambiguous", authoritative=None)
    assert ready_ci_state(report)["workflows"]["Lint"]["started"] is False
    assert ready_ci_state({})["started"] is False
    assert ready_ci_state({"workflows": {}})["started"] is False
    assert ready_ci_state({"workflows": {"CI/CD": {"verdict": "weird"}}})["started"] is False


def test_ready_ci_state_is_pure():
    report = _report(_cicd_pending(), _inv_skipped())
    before = copy.deepcopy(report)
    ready_ci_state(report)
    assert report == before


# --- criteria 3 and 4: confirm_ready_ci with a fake client and a fake clock ------------------


class FakeWorld:
    """One timeline: the fake clock, the ordered call log and the scripted reports."""

    def __init__(self, reports, heads=None):
        self.t = 0.0
        self.log = []
        self.reports = list(reports)  # consumed one per poll; the last repeats
        self.heads = list(heads or [])

    def clock(self):
        return self.t

    def sleep(self, seconds):
        self.log.append(("sleep", seconds))
        self.t += seconds


class FakeClient:
    def __init__(self, world):
        self.w = world

    def ci_conclusion_report(self, pr):
        self.w.log.append(("report", pr))
        return self.w.reports[0] if len(self.w.reports) == 1 else self.w.reports.pop(0)

    def read_pr(self, pr):
        self.w.log.append(("read_pr", pr))
        head = self.w.heads.pop(0) if self.w.heads else HEAD
        return {"number": pr, "head_sha": head}

    def mark_pr_draft(self, pr):
        self.w.log.append(("draft", pr))

    def mark_pr_ready(self, pr):
        self.w.log.append(("ready", pr))


STARTED = _report(_cicd_pending(), _inv_pending())
LOST = _report(_cicd_draft_skipped(), _inv_skipped())


def _confirm(world, **kw):
    return dia_release.confirm_ready_ci(
        FakeClient(world), 7, sleep=world.sleep, clock=world.clock, **kw)


def _count(world, kind):
    return sum(1 for entry in world.log if entry[0] == kind)


def test_started_on_the_first_poll_makes_no_toggle_and_no_sleep():
    world = FakeWorld([STARTED])
    out = _confirm(world)
    assert out["started"] is True and out["toggles"] == 0
    assert _count(world, "draft") == 0 and _count(world, "ready") == 0
    assert _count(world, "sleep") == 0 and _count(world, "report") == 1


def test_started_during_the_first_window_needs_no_toggle():
    world = FakeWorld([LOST, LOST, STARTED])
    out = _confirm(world)
    assert out["started"] is True and out["toggles"] == 0
    assert _count(world, "draft") == 0
    assert [e for e in world.log if e[0] == "sleep"] == [("sleep", 10.0)] * 2


def test_started_after_one_toggle_calls_draft_then_sleep_gap_then_ready():
    # 10 polls in the first window (all lost), then the first poll of the next window starts.
    world = FakeWorld([LOST] * 10 + [STARTED])
    out = _confirm(world)
    assert out["started"] is True and out["toggles"] == 1
    marks = [e for e in world.log if e[0] in ("draft", "ready") or e == ("sleep", 20.0)]
    assert marks == [("draft", 7), ("sleep", 20.0), ("ready", 7)]
    i = world.log.index(("draft", 7))
    assert world.log[i + 1] == ("sleep", 20.0) and world.log[i + 2] == ("ready", 7)
    assert world.log[i + 3] == ("report", 7)


def test_never_started_stops_after_exactly_toggles_toggles_within_the_bound():
    world = FakeWorld([LOST])
    out = _confirm(world)
    assert out["started"] is False and out["toggles"] == 2
    assert out["head"] == HEAD
    assert set(out["workflows"]) == {"CI/CD", "Lint"}
    assert all(isinstance(reason, str) and reason for reason in out["workflows"].values())
    assert _count(world, "draft") == 2 and _count(world, "ready") == 2
    window_s, poll_s, toggles, gap_s = 90.0, 10.0, 2, 20.0
    bound_s = (toggles + 1) * window_s + toggles * gap_s
    assert bound_s == 310.0
    assert world.t <= bound_s
    assert world.t == 310.0  # the exact worst case: 3 * 90 + 2 * 20
    polls_per_window = int(window_s // poll_s) + 1
    assert (toggles + 1) * polls_per_window == 30
    assert _count(world, "report") == 30
    assert _count(world, "read_pr") == 1 + toggles  # at the start and before each toggle
    assert _count(world, "sleep") <= (toggles + 1) * (polls_per_window - 1) + toggles


@pytest.mark.parametrize(
    "window_s,poll_s,toggles,gap_s",
    [(90.0, 10.0, 2, 20.0), (5.0, 10.0, 1, 3.0), (30.0, 7.0, 3, 1.0), (0.0, 10.0, 2, 20.0),
     (45.0, 45.0, 0, 20.0), (10.0, 3.0, 4, 0.0)],
)
def test_the_bound_holds_for_other_parameters(window_s, poll_s, toggles, gap_s):
    world = FakeWorld([LOST])
    out = _confirm(world, window_s=window_s, poll_s=poll_s, toggles=toggles, gap_s=gap_s)
    assert out["started"] is False and out["toggles"] == toggles
    assert world.t <= (toggles + 1) * window_s + toggles * gap_s
    assert _count(world, "report") <= (toggles + 1) * (int(window_s // poll_s) + 1)
    assert _count(world, "draft") == toggles == _count(world, "ready")


def test_a_clock_that_never_advances_still_terminates():
    world = FakeWorld([LOST])
    out = dia_release.confirm_ready_ci(
        FakeClient(world), 7, sleep=lambda s: world.log.append(("sleep", s)),
        clock=lambda: 0.0)
    assert out["started"] is False and out["toggles"] == 2
    assert _count(world, "report") <= 3 * (int(90.0 // 10.0) + 1)


def test_a_moved_head_stops_before_a_toggle():
    world = FakeWorld([LOST], heads=[HEAD, OTHER_HEAD])
    out = _confirm(world)
    assert out["started"] is False and out["toggles"] == 0
    assert "moved" in out["reason"] and HEAD in out["reason"] and OTHER_HEAD in out["reason"]
    assert _count(world, "draft") == 0 and _count(world, "ready") == 0


def test_a_head_that_moves_after_one_toggle_stops_before_the_second():
    world = FakeWorld([LOST], heads=[HEAD, HEAD, OTHER_HEAD])
    out = _confirm(world)
    assert out["started"] is False and out["toggles"] == 1
    assert _count(world, "draft") == 1 and _count(world, "ready") == 1
    assert "moved" in out["reason"]


def test_zero_toggles_polls_one_window_and_reports():
    world = FakeWorld([LOST])
    out = _confirm(world, toggles=0)
    assert out["started"] is False and out["toggles"] == 0
    assert _count(world, "draft") == 0 and _count(world, "read_pr") == 1


@pytest.mark.parametrize(
    "kw", [{"poll_s": 0}, {"poll_s": -1.0}, {"window_s": -1.0}, {"toggles": -1}, {"gap_s": -1.0}]
)
def test_unbounded_or_negative_parameters_are_refused(kw):
    world = FakeWorld([STARTED])
    with pytest.raises(ValueError):
        _confirm(world, **kw)
    assert world.log == []


def test_confirm_ready_ci_has_the_specified_signature_and_honest_docstring():
    params = inspect.signature(dia_release.confirm_ready_ci).parameters
    assert params["window_s"].default == 90.0 and params["poll_s"].default == 10.0
    assert params["toggles"].default == 2 and params["gap_s"].default == 20.0
    for name in ("window_s", "poll_s", "toggles", "gap_s", "sleep", "clock"):
        assert params[name].kind is inspect.Parameter.KEYWORD_ONLY
    doc = inspect.getdoc(dia_release.confirm_ready_ci)
    for token in ("same-second", "not established", "1072", "1158", "stops and reports"):
        assert token in doc, token


def test_dia_release_still_has_no_dia_gh_import_after_t2():
    tree = ast.parse(Path(inspect.getsourcefile(dia_release)).read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            assert all(a.name != "dia_gh" for a in node.names)
        if isinstance(node, ast.ImportFrom):
            assert node.module != "dia_gh"


# --- criterion 1: DiaGh.mark_pr_draft and the guard ----------------------------------------


class _Done:
    def __init__(self, returncode=0, stderr=""):
        self.returncode, self.stderr, self.stdout = returncode, stderr, ""


def test_mark_pr_draft_runs_gh_pr_ready_undo(monkeypatch):
    seen = {}

    def fake_run(cmd, **kw):
        seen["cmd"], seen["kw"] = cmd, kw
        return _Done()

    monkeypatch.setattr(dia_gh.subprocess, "run", fake_run)
    DiaGh(dict(CONFIG)).mark_pr_draft(7)
    assert seen["cmd"] == ["gh", "pr", "ready", "7", "--repo", CONFIG["repository"], "--undo"]
    assert seen["kw"]["check"] is False


def test_mark_pr_draft_raises_diagh_error_on_failure(monkeypatch):
    monkeypatch.setattr(dia_gh.subprocess, "run", lambda *a, **k: _Done(1, " boom "))
    with pytest.raises(DiaGhError, match="gh pr ready --undo failed: boom"):
        DiaGh(dict(CONFIG)).mark_pr_draft(7)


def test_the_guard_pattern_names_both_toggles():
    import dia_agent_guard

    for name in ("mark_pr_ready", "mark_pr_draft"):
        assert dia_agent_guard.DIA_GH_WRITES.search(f"DiaGh.from_config().{name}(7)"), name
    assert not dia_agent_guard.DIA_GH_WRITES.search("mark_pr_drafts_list(7)")


def test_a_mid_run_cancel_after_ci_mode_succeeded_counts_as_started():
    """#1187: the real cancel shape. CI mode succeeded and later jobs were cancelled, so the CI did
    start (a lost start has only skipped or cancelled jobs); Release still refuses the head."""
    jobs = [_mode_job("success")] + [_job(n, "cancelled") for n in CICD_JOBS if n != CI_MODE_JOB]
    cicd = (_run(10, CICD, conclusion="cancelled"), jobs)
    state = ready_ci_state(_report(cicd, _inv_success()))
    assert state["workflows"]["CI/CD"]["started"] is True
    assert state["started"] is True
