"""Focused W3 tests for dia_implement.py (#292): dependency-frontier
computation, resumable next-task selection, draft-PR reuse, Fast-Fix
high-risk-surface classification, and the per-problem correction budget
(spec §2.4, §2.8, §9, §10, §13.1; AC8-AC11, AC16)."""

from __future__ import annotations

import pytest

from dia_implement import (
    CorrectionBudget,
    ImplementError,
    LifecycleIntegrityError,
    assemble_task_graph,
    check_pre_merge_lifecycle,
    classify_change_surface,
    compute_newly_unblocked,
    feature_is_complete,
    next_task_to_run,
    resolve_draft_pr_action,
    validate_reusable_draft_pr,
)


def _task(number, status, blocked_by=()):
    return {"number": number, "status": status, "blocked_by": list(blocked_by)}


# --- compute_newly_unblocked (AC8: frontier from Review, never from closure,
# multi-dependency, Backlog never auto-promoted) -------------------------------

def test_frontier_promotes_task_with_no_dependencies():
    tasks = [_task(1, "Planning")]
    assert compute_newly_unblocked(tasks) == [1]


def test_frontier_multi_dependency_requires_all_predecessors_satisfied():
    # #3 depends on BOTH #1 (Review -- satisfied) and #2 (Planning -- not yet
    # satisfied). #2 itself has no predecessors of its own, so it is
    # correctly, independently promotable -- but #3 must NOT be, since one
    # of its two predecessors has not reached Review/Done.
    tasks = [
        _task(1, "Review"), _task(2, "Planning"),
        _task(3, "Planning", blocked_by=[1, 2]),
    ]
    result = compute_newly_unblocked(tasks)
    assert 3 not in result  # #3 still blocked on #2
    assert result == [2]   # #2 has no dependencies of its own -- correctly promoted


def test_frontier_multi_dependency_promotes_once_all_satisfied():
    # Both predecessors at Review (the ONLY pre-merge dependency-satisfying
    # status) -> #3 is promoted.
    tasks = [
        _task(1, "Review"), _task(2, "Review"),
        _task(3, "Planning", blocked_by=[1, 2]),
    ]
    assert compute_newly_unblocked(tasks) == [3]


def test_frontier_done_predecessor_does_not_satisfy_pre_merge():
    # Correction 2: `Done` must NOT satisfy a dependency during implementation.
    # (A `Done` task pre-merge is separately a lifecycle-integrity violation
    # caught by check_pre_merge_lifecycle; here we prove compute_newly_unblocked
    # itself does not treat Done as satisfying.)
    tasks = [_task(1, "Done"), _task(2, "Planning", blocked_by=[1])]
    assert compute_newly_unblocked(tasks) == []


def test_frontier_review_satisfies_dependency_closure_not_required():
    # A predecessor in Review (open, unmerged) is sufficient -- closure
    # (Done) is explicitly NOT required.
    tasks = [_task(1, "Review"), _task(2, "Planning", blocked_by=[1])]
    assert compute_newly_unblocked(tasks) == [2]


def test_frontier_backlog_task_never_auto_promoted():
    # A Backlog task (deferred/not admitted) must never be promoted even
    # when its dependencies are fully satisfied.
    tasks = [_task(1, "Review"), _task(2, "Backlog", blocked_by=[1])]
    assert compute_newly_unblocked(tasks) == []


def test_frontier_backlog_predecessor_never_satisfies_dependents():
    tasks = [_task(1, "Backlog"), _task(2, "Planning", blocked_by=[1])]
    assert compute_newly_unblocked(tasks) == []


def test_frontier_already_ready_or_in_progress_or_review_not_reconsidered():
    # Only Planning tasks are promotion candidates -- a task already Ready/
    # In Progress/Review must never be "promoted" again. (Done is excluded
    # deliberately: it must not exist pre-merge — check_pre_merge_lifecycle
    # enforces that separately.)
    tasks = [
        _task(1, "Review"),
        _task(2, "Ready", blocked_by=[1]),
        _task(3, "In Progress", blocked_by=[1]),
        _task(4, "Review", blocked_by=[1]),
    ]
    assert compute_newly_unblocked(tasks) == []


def test_frontier_deterministic_sorted_order():
    tasks = [_task(5, "Planning"), _task(2, "Planning"), _task(9, "Planning")]
    assert compute_newly_unblocked(tasks) == [2, 5, 9]


# --- next_task_to_run (AC10 resumability: resume In Progress, skip Review) ---

def test_next_task_resumes_in_progress_over_new_ready():
    tasks = [_task(1, "Ready"), _task(2, "In Progress")]
    assert next_task_to_run(tasks, "In Progress") == 2


def test_next_task_skips_review_tasks():
    tasks = [_task(1, "Review"), _task(2, "Ready")]
    assert next_task_to_run(tasks, "In Progress") == 2


def test_next_task_all_review_returns_none():
    # When every task is Review, there is nothing to select — the loop is
    # complete and the caller transitions the Feature to Review.
    tasks = [_task(1, "Review"), _task(2, "Review")]
    assert next_task_to_run(tasks, "In Progress") is None


def test_next_task_picks_lowest_numbered_ready_deterministically():
    tasks = [_task(9, "Ready"), _task(2, "Ready"), _task(5, "Ready")]
    assert next_task_to_run(tasks, "In Progress") == 2


def test_next_task_no_tasks_returns_none():
    assert next_task_to_run([], "In Progress") is None


def test_next_task_backlog_never_selected():
    tasks = [_task(1, "Backlog"), _task(2, "Planning")]
    assert next_task_to_run(tasks, "In Progress") is None


def test_next_task_blocked_feature_halts_all_selection():
    # A pending scope-change/human decision (Feature Blocked) must halt
    # further task selection entirely, even with Ready tasks present --
    # this is what prevents any further mutation while scope-changing work
    # is pending human approval.
    tasks = [_task(1, "Ready"), _task(2, "In Progress")]
    assert next_task_to_run(tasks, "Blocked") is None


# --- resolve_draft_pr_action (draft PR reused, never duplicated) -------------

def test_resolve_draft_pr_action_creates_when_absent():
    assert resolve_draft_pr_action(None) == "create"


def test_resolve_draft_pr_action_reuses_when_present():
    assert resolve_draft_pr_action(296) == "reuse"


# --- classify_change_surface (Fast-Fix conversion trigger: automatic on a
# guarded/shared surface, per spec §11) ---------------------------------------

@pytest.mark.parametrize("path", [
    "scripts/governance/dia_gh.py",
    "shared/auth/middleware.py",
    "shared/llm/orchestrator.py",
    "services/accounts-service/main.py",
    "services/orders-service/routes/dependencies.py",
    "db/migrations/0099_add_column.sql",
])
def test_classify_change_surface_detects_high_risk_paths(path):
    assert classify_change_surface([path]) == "high-risk"


@pytest.mark.parametrize("path", [
    "frontend/src/components/Button.tsx",
    "services/gateway-service/main.py",
    "Docs/features/def-8/PRD.md",
    "README.md",
])
def test_classify_change_surface_standard_for_ordinary_paths(path):
    assert classify_change_surface([path]) == "standard"


def test_classify_change_surface_empty_is_standard():
    assert classify_change_surface([]) == "standard"


def test_classify_change_surface_any_match_among_many_triggers_high_risk():
    paths = ["frontend/src/App.tsx", "README.md", "scripts/governance/dia_gh.py"]
    assert classify_change_surface(paths) == "high-risk"


def test_classify_change_surface_normalizes_windows_separators():
    assert classify_change_surface(["scripts\\governance\\dia_gh.py"]) == "high-risk"



# --- CorrectionBudget (AC9: <=2 consecutive attempts per DISTINCT problem) ---

def test_correction_budget_allows_first_two_attempts():
    b = CorrectionBudget()
    assert b.may_attempt("problem-A") is True
    b.record_attempt("problem-A")
    assert b.may_attempt("problem-A") is True
    b.record_attempt("problem-A")


def test_correction_budget_exhausted_after_two_attempts():
    b = CorrectionBudget()
    b.record_attempt("problem-A")
    b.record_attempt("problem-A")
    assert b.exhausted("problem-A") is True
    assert b.may_attempt("problem-A") is False


def test_correction_budget_not_exhausted_after_one_attempt():
    b = CorrectionBudget()
    b.record_attempt("problem-A")
    assert b.exhausted("problem-A") is False
    assert b.may_attempt("problem-A") is True


def test_correction_budget_is_per_problem_not_global():
    # A distinct problem must have its own independent budget -- exhausting
    # problem A must never affect problem B.
    b = CorrectionBudget()
    b.record_attempt("problem-A")
    b.record_attempt("problem-A")
    assert b.exhausted("problem-A") is True
    assert b.may_attempt("problem-B") is True
    assert b.exhausted("problem-B") is False


def test_correction_budget_unattempted_problem_not_exhausted():
    b = CorrectionBudget()
    assert b.exhausted("never-attempted") is False
    assert b.may_attempt("never-attempted") is True


# ===========================================================================
# Real production-path integration tests (correction 4): drive the actual
# assemble_task_graph / validate_reusable_draft_pr production functions
# through a fake DiaGh BOUNDARY. Only the GitHub transport RESULTS are faked —
# the W3 contracts under test (Status source, edge-join, validation,
# lifecycle, PR-reuse safety) run for real.
# ===========================================================================

STATUSES = ["Backlog", "Planning", "Ready", "In Progress", "Review", "Blocked", "Ready to Merge", "Done"]


class FakeDiaGh:
    """Fakes ONLY the DiaGh GitHub-transport methods that assemble_task_graph
    and validate_reusable_draft_pr consume — nothing about the W3 decision
    logic itself is stubbed. `list_sub_issue_states` deliberately returns an
    issue OPEN/CLOSED `state` that DIFFERS from the workflow Status served by
    `read_field_value`, so a test can prove the two are never confused."""

    def __init__(self, *, subs, status_values, edges,
                 integration_branch="develop", pr=None, statuses=None):
        self.config = {"statuses": list(statuses if statuses is not None else STATUSES)}
        self.integration_branch = integration_branch
        self._subs = subs
        self._status_values = status_values
        self._edges = edges
        self._pr = pr
        self.read_field_value_fields = []
        self.read_field_value_numbers = []

    def list_sub_issue_states(self, feature_number):
        return [dict(s) for s in self._subs]

    def read_field_value(self, number, field_name):
        self.read_field_value_fields.append(field_name)
        self.read_field_value_numbers.append(number)
        return self._status_values.get(number)  # None => unset

    def read_dependency_edges(self, feature_number):
        return [list(e) for e in self._edges]

    def read_pr(self, pr_number):
        return dict(self._pr)


def _subs(*numbers, state="OPEN"):
    # state is OPEN/CLOSED (issue lifecycle) — NOT the workflow Status.
    return [{"number": n, "title": f"task {n}", "state": state, "parent_number": 289} for n in numbers]


# --- assemble_task_graph: Status source & edge join --------------------------

def test_assemble_reads_status_via_read_field_value_not_issue_state():
    # Every sub-issue is CLOSED at the issue level, but their workflow Status
    # is Review/Planning. The assembled snapshot must carry the workflow
    # Status from read_field_value (with field_name "Status"), NEVER the
    # OPEN/CLOSED issue state.
    client = FakeDiaGh(
        subs=_subs(291, 292, state="CLOSED"),
        status_values={291: "Review", 292: "Planning"},
        edges=[],
    )
    tasks = assemble_task_graph(client, 289)
    assert {t["number"]: t["status"] for t in tasks} == {291: "Review", 292: "Planning"}
    assert set(client.read_field_value_fields) == {"Status"}  # read as a Project field
    assert sorted(client.read_field_value_numbers) == [291, 292]  # once per task
    # and crucially: no assembled status is an issue-state value
    assert all(t["status"] not in ("OPEN", "CLOSED") for t in tasks)


def test_assemble_joins_dependency_edges_into_blocked_by():
    client = FakeDiaGh(
        subs=_subs(290, 291, 292),
        status_values={290: "Review", 291: "Review", 292: "Planning"},
        edges=[[292, 290], [292, 291]],  # #292 blocked_by 290 and 291
    )
    tasks = assemble_task_graph(client, 289)
    by_number = {t["number"]: t["blocked_by"] for t in tasks}
    assert by_number[292] == [290, 291]
    assert by_number[290] == []
    assert by_number[291] == []


def test_assemble_end_to_end_review_unblocks_dependent():
    # Full production path: assemble the real snapshot, then compute the
    # frontier -- a predecessor at Review unblocks its Planning dependent.
    client = FakeDiaGh(
        subs=_subs(290, 291),
        status_values={290: "Review", 291: "Planning"},
        edges=[[291, 290]],
    )
    tasks = assemble_task_graph(client, 289)
    check_pre_merge_lifecycle(tasks)  # no Done -> ok
    assert compute_newly_unblocked(tasks) == [291]


def test_assemble_missing_status_fails_closed():
    client = FakeDiaGh(
        subs=_subs(291, 292),
        status_values={291: "Review"},  # 292 missing -> read_field_value returns None
        edges=[],
    )
    with pytest.raises(ImplementError, match="unset"):
        assemble_task_graph(client, 289)


def test_assemble_unknown_status_fails_closed():
    client = FakeDiaGh(
        subs=_subs(291),
        status_values={291: "Frobnicated"},  # not one of the 8 configured statuses
        edges=[],
    )
    with pytest.raises(ImplementError, match="unknown Status"):
        assemble_task_graph(client, 289)


def test_assemble_duplicate_task_numbers_fails_closed():
    client = FakeDiaGh(
        subs=_subs(291, 291),  # duplicate native sub-issue number
        status_values={291: "Review"},
        edges=[],
    )
    with pytest.raises(ImplementError, match="duplicate task numbers"):
        assemble_task_graph(client, 289)


def test_assemble_foreign_blocked_endpoint_fails_closed():
    client = FakeDiaGh(
        subs=_subs(291, 292),
        status_values={291: "Review", 292: "Planning"},
        edges=[[999, 291]],  # 'blocked' side #999 is not a task of this Feature
    )
    with pytest.raises(ImplementError, match="outside Feature"):
        assemble_task_graph(client, 289)


def test_assemble_foreign_blocking_endpoint_fails_closed():
    client = FakeDiaGh(
        subs=_subs(291, 292),
        status_values={291: "Review", 292: "Planning"},
        edges=[[292, 999]],  # 'blocking' side #999 is not a task of this Feature
    )
    with pytest.raises(ImplementError, match="outside Feature"):
        assemble_task_graph(client, 289)


# --- check_pre_merge_lifecycle (correction 2: Done is a violation) -----------

def test_pre_merge_lifecycle_ok_when_no_done():
    tasks = [_task(1, "Review"), _task(2, "In Progress"), _task(3, "Planning")]
    check_pre_merge_lifecycle(tasks)  # no raise


def test_pre_merge_lifecycle_done_predecessor_triggers_integrity_error():
    tasks = [_task(1, "Done"), _task(2, "Planning", blocked_by=[1])]
    with pytest.raises(LifecycleIntegrityError, match="Done"):
        check_pre_merge_lifecycle(tasks)


def test_assemble_then_lifecycle_check_catches_premature_done():
    # A task Done pre-merge, discovered through the real assembly path.
    client = FakeDiaGh(
        subs=_subs(290, 291),
        status_values={290: "Done", 291: "Review"},
        edges=[],
    )
    tasks = assemble_task_graph(client, 289)  # Done is a valid Status value -> assembles fine
    with pytest.raises(LifecycleIntegrityError):
        check_pre_merge_lifecycle(tasks)  # but is a pre-merge lifecycle violation


# --- feature_is_complete (correction 2: all-Review only) ---------------------

def test_feature_complete_only_when_all_review():
    assert feature_is_complete([_task(1, "Review"), _task(2, "Review")]) is True


def test_feature_not_complete_with_a_done_task():
    # Review-or-Done is NOT accepted -- a Done task does not count as complete.
    assert feature_is_complete([_task(1, "Review"), _task(2, "Done")]) is False


def test_feature_not_complete_with_non_review_task():
    assert feature_is_complete([_task(1, "Review"), _task(2, "In Progress")]) is False


def test_feature_not_complete_when_empty():
    assert feature_is_complete([]) is False


# --- validate_reusable_draft_pr (correction 3: safe reuse) -------------------

def _pr(*, state="OPEN", is_draft=True, merged=False, base_ref="develop", number=296):
    return {"number": number, "state": state, "is_draft": is_draft,
            "merged": merged, "head_sha": "abc123", "base_ref": base_ref}


def _client_with_pr(pr):
    return FakeDiaGh(subs=[], status_values={}, edges=[], pr=pr)


def test_validate_pr_reuses_open_draft_unmerged_integration_base():
    client = _client_with_pr(_pr())
    result = validate_reusable_draft_pr(client, 296)
    assert result["number"] == 296


def test_validate_pr_rejects_closed():
    client = _client_with_pr(_pr(state="CLOSED"))
    with pytest.raises(ImplementError, match="not OPEN"):
        validate_reusable_draft_pr(client, 296)


def test_validate_pr_reuses_a_non_draft_pr():
    # #798 (PRD C6): r5 Verify marks the PR ready, and implement still resumes on it.
    client = _client_with_pr(_pr(is_draft=False))
    assert validate_reusable_draft_pr(client, 296)["number"] == 296


def test_validate_pr_rejects_merged():
    client = _client_with_pr(_pr(state="MERGED", merged=True))
    with pytest.raises(ImplementError, match="not OPEN|merged"):
        validate_reusable_draft_pr(client, 296)


def test_validate_pr_rejects_wrong_base():
    client = _client_with_pr(_pr(base_ref="main"))
    with pytest.raises(ImplementError, match="base"):
        validate_reusable_draft_pr(client, 296)


def test_validate_pr_rejects_wrong_base_even_if_open_and_draft():
    # A non-main but still non-integration base is also rejected.
    client = _client_with_pr(_pr(base_ref="some-feature-branch"))
    with pytest.raises(ImplementError, match="base"):
        validate_reusable_draft_pr(client, 296)
