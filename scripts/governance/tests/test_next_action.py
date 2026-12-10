"""T7 (#305) — lifecycle next-action resolver.

Behavior-exercising tests for dia_implement.resolve_next_action: exactly one of
five kinds per lifecycle state, with the corrected precedence rules (stale
final acceptance -> live-head review not blocked; changed planning package ->
planning re-review not blocked; genuine corruption -> blocked). Maps AC1-AC4.
AC5 (feature-status is read-only) is covered by test_dia_skills_static /
the skill contract.

Feature #443 (NR-8) replaced the three planning gates with one: the
requirements, the design and the task plan are ONE package, resolved once the
task plan exists and bound to `planning_package_id`. The three gate fields and
their three review commands are gone with them; the precedence of everything
else is unchanged, and the frozen pre-change observations below are updated
only where that one collapse moved them.
"""

import copy
import sys
from pathlib import Path


sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import dia_implement as di  # noqa: E402


def _snap(**kw):
    base = {
        "corruption": None,
        "scope_blocked": False,
        "prd_present": True,
        "spec_present": True,
        "arch_approved": True,
        "task_plan_present": True,
        "planning_gate": "accepted",
        "package_changed": False,
        "tasks": [],
        "feature_status": "In Progress",
        "verification_done": True,
        "final_acceptance": None,  # None | "changes-requested" | {"boundHead","currentHead"}
        "ci": "green",
        # r5 (#798, PRD C6): Verify marks the PR ready, so a non-draft PR is the
        # normal pre-merge state.
        "pr": {"is_draft": False, "base": "develop"},
        "merged": False,
        "closure_complete": False,
        "head": "HEADSHA",
    }
    base.update(kw)
    return base


def _valid(res):
    return res["kind"] in di.NEXT_ACTION_KINDS and isinstance(res.get("text"), str)


# --- AC1: every state yields exactly one valid kind ------------------------
def test_ac1_all_probed_states_return_a_valid_single_kind():
    states = [
        _snap(corruption="child Done pre-merge"),
        _snap(scope_blocked=True),
        _snap(prd_present=False),
        _snap(prd_present=True, spec_present=False),
        _snap(planning_gate="changes-requested"),
        _snap(task_plan_present=False),
        _snap(tasks=[{"number": 1, "status": "Ready", "blocked_by": []}], verification_done=False),
        _snap(package_changed=True),
        _snap(final_acceptance="changes-requested"),
        _snap(final_acceptance={"boundHead": "OLD", "currentHead": "HEADSHA"}),
        _snap(ci="pending", final_acceptance={"boundHead": "HEADSHA", "currentHead": "HEADSHA"}),
        _snap(ci="failed", final_acceptance={"boundHead": "HEADSHA", "currentHead": "HEADSHA"}),
        _snap(
            pr={"is_draft": True, "base": "develop"},
            final_acceptance={"boundHead": "HEADSHA", "currentHead": "HEADSHA"},
        ),
        _snap(final_acceptance={"boundHead": "HEADSHA", "currentHead": "HEADSHA"}),
        _snap(merged=True, closure_complete=False),
        _snap(merged=True, closure_complete=True),
    ]
    for s in states:
        assert _valid(di.resolve_next_action(s))


# --- AC3: genuine corruption -> blocked ------------------------------------
def test_ac3_corruption_is_blocked():
    assert di.resolve_next_action(_snap(corruption="status vs OPEN mismatch"))["kind"] == "blocked"


# --- AC3: a merely changed package -> planning re-review (not blocked) -----
def test_ac3_changed_package_is_review_not_blocked():
    res = di.resolve_next_action(_snap(package_changed=True))
    assert res["kind"] == "chatgpt-review"
    assert "review planning" in res["text"].lower()


# --- AC2: stale final-acceptance -> live-head review (NOT blocked) ----------
def test_ac2_stale_final_acceptance_is_live_head_review():
    res = di.resolve_next_action(
        _snap(final_acceptance={"boundHead": "OLD", "currentHead": "NEW"}, head="NEW")
    )
    assert res["kind"] == "chatgpt-review"
    assert res["kind"] != "blocked"
    assert "final acceptance" in res["text"].lower()


# --- CI branches are single, deterministic ---------------------------------
def test_ci_pending_is_blocked_wait():
    res = di.resolve_next_action(
        _snap(ci="pending", final_acceptance={"boundHead": "HEADSHA", "currentHead": "HEADSHA"})
    )
    assert res["kind"] == "blocked"


def test_ci_failed_is_a_correction_command():
    res = di.resolve_next_action(
        _snap(ci="failed", final_acceptance={"boundHead": "HEADSHA", "currentHead": "HEADSHA"})
    )
    assert res["kind"] == "claude-command"


# --- release + done --------------------------------------------------------
def test_release_ready_is_human_authorization():
    res = di.resolve_next_action(
        _snap(final_acceptance={"boundHead": "HEADSHA", "currentHead": "HEADSHA"})
    )
    assert res["kind"] == "human-decision"


def test_done_is_complete():
    res = di.resolve_next_action(_snap(merged=True, closure_complete=True))
    assert res["kind"] == "complete"


# --- AC4: emitted chatgpt-review carries a revision ------------------------
def test_ac4_review_carries_revision():
    res = di.resolve_next_action(
        _snap(planning_gate="stale", planning_package_id="PACKAGEID")
    )
    assert res["kind"] == "chatgpt-review"
    assert res.get("revision") == "PACKAGEID"


# --- M7 production boundary: real DiaGh->snapshot->resolver assembly --------
_STATUSES = [
    "Backlog",
    "Planning",
    "Ready",
    "In Progress",
    "Review",
    "Blocked",
    "Ready to Merge",
    "Done",
]


class _FakeClient:
    def __init__(self, task_status, feature_status="In Progress", pr=None):
        self.config = {"statuses": _STATUSES}
        self._ts = task_status
        self._fs = feature_status
        self._pr = pr

    def list_sub_issue_states(self, f):
        return [{"number": n} for n in self._ts]

    def read_field_value(self, n, field):
        return self._ts[n] if n in self._ts else self._fs

    def read_dependency_edges(self, f):
        return []

    def find_feature_pr(self, head):
        return 314 if self._pr else None

    def read_pr(self, num):
        return self._pr


def test_m7_boundary_corruption_done_task_is_blocked():
    # a Done child pre-merge is a lifecycle violation -> corruption -> blocked
    client = _FakeClient({1: "Done"})
    snap = di.build_status_snapshot(client, 305, "feature/x")
    assert snap["corruption"]
    assert di.resolve_next_action(snap)["kind"] == "blocked"


# --- #315 / T1: merge-aware pre-merge lifecycle validation -----------------
# The pre-merge lifecycle assertion is only meaningful while the Feature PR has
# not landed. Post-merge every child task is Done by design (release owns that
# transition), so applying it there reported the normal terminal state as
# corruption and starved the resolver's completion branch.

_ALL_GATES = {
    "prd_present": True,
    "spec_present": True,
    "arch_approved": True,
    "task_plan_present": True,
    "planning_gate": "accepted",
    "verification_done": True,
    "closure_complete": True,
}


def _merged_pr(merged):
    return {
        "is_draft": False,
        "base_ref": "develop",
        "merged": merged,
        "head_sha": "H",
    }


def test_m7_boundary_post_merge_done_tasks_are_complete():
    """T-1 (PRD req 3, 4): a merged PR with every child Done is the normal
    terminal state — not corruption — and the real DiaGh->snapshot->resolver
    boundary must answer with the exact completion string."""
    client = _FakeClient(
        {1: "Done", 2: "Done", 3: "Done"},
        feature_status="Done",
        pr=_merged_pr(True),
    )
    snap = di.build_status_snapshot(client, 315, "feature/x", gates=_ALL_GATES)

    assert snap["merged"] is True
    assert snap["corruption"] is None  # asserted independently of the resolver

    res = di.resolve_next_action(snap)
    assert res["kind"] == "complete"
    assert res["text"] == "Feature complete — no workflow action remains."


def test_m7_boundary_post_merge_open_closure_is_release():
    """T-10 (PRD req 8c): the OTHER post-merge outcome, through the same real
    DiaGh->snapshot->resolver boundary. T-1 pins the closure-complete answer;
    this pins the closure-incomplete one, so the merged branch is proven to
    return exactly the two existing post-merge actions and nothing else."""
    client = _FakeClient(
        {1: "Done", 2: "Done", 3: "Done"},
        feature_status="Done",
        pr=_merged_pr(True),
    )
    gates = dict(_ALL_GATES)
    gates["closure_complete"] = False
    snap = di.build_status_snapshot(client, 315, "feature/x", gates=gates)

    assert snap["merged"] is True
    assert snap["corruption"] is None

    res = di.resolve_next_action(snap)
    assert res == {
        "kind": "claude-command",
        "text": "Release Feature #315 (finish post-merge closure)",
    }


def test_m7_boundary_done_tasks_unmerged_pr_still_blocked():
    """T-2 (PRD req 2, 5): the SAME Done-child state with a present-but-
    unmerged PR is still a genuine pre-merge lifecycle violation."""
    client = _FakeClient(
        {1: "Done", 2: "Done", 3: "Done"},
        feature_status="In Progress",
        pr=_merged_pr(False),
    )
    snap = di.build_status_snapshot(client, 315, "feature/x", gates=_ALL_GATES)

    assert snap["merged"] is False
    assert snap["corruption"]
    assert "pre-merge lifecycle violation" in snap["corruption"]

    res = di.resolve_next_action(snap)
    assert res["kind"] == "blocked"


class _MutatingClientError(AssertionError):
    """Raised if build_status_snapshot touches any mutating client method."""


class _ReadOnlyProbeClient(_FakeClient):
    """Records the read methods used and fails loudly on any mutating one."""

    _MUTATORS = (
        "set_status",
        "set_field_by_name",
        "set_item_status",
        "set_labels",
        "create_issue",
        "comment_on_issue",
        "close_issue",
        "link_sub_issues",
        "link_blocked_by",
        "create_draft_pr",
        "mark_pr_ready",
        "squash_merge",
    )

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.calls = []

    def __getattr__(self, name):  # only reached for undefined attributes
        if name in self._MUTATORS:
            raise _MutatingClientError(f"build_status_snapshot called mutator {name!r}")
        raise AttributeError(name)

    def list_sub_issue_states(self, f):
        self.calls.append("list_sub_issue_states")
        return super().list_sub_issue_states(f)

    def read_field_value(self, n, field):
        self.calls.append("read_field_value")
        return super().read_field_value(n, field)

    def read_dependency_edges(self, f):
        self.calls.append("read_dependency_edges")
        return super().read_dependency_edges(f)

    def find_feature_pr(self, head):
        self.calls.append("find_feature_pr")
        return super().find_feature_pr(head)

    def read_pr(self, num):
        self.calls.append("read_pr")
        return super().read_pr(num)


def test_build_status_snapshot_is_read_only():
    """T-4 (PRD req 7): the snapshot builder only reads. Any mutating call
    raises, and the observed call set is exactly the five read methods."""
    client = _ReadOnlyProbeClient({1: "Done"}, feature_status="Done", pr=_merged_pr(True))
    di.build_status_snapshot(client, 315, "feature/x", gates=_ALL_GATES)
    assert set(client.calls) == {
        "list_sub_issue_states",
        "read_field_value",
        "read_dependency_edges",
        "find_feature_pr",
        "read_pr",
    }
    # and the probe genuinely trips: touching any mutator raises, so a future
    # mutating call inside build_status_snapshot cannot pass this test silently
    for mutator in _ReadOnlyProbeClient._MUTATORS:
        try:
            getattr(client, mutator)
        except _MutatingClientError:
            continue
        raise AssertionError(f"probe failed to guard mutator {mutator!r}")


class _UnreadablePrClient(_FakeClient):
    """Transport failure on the PR read path (tech spec S2)."""

    class Boom(RuntimeError):
        pass

    def __init__(self, *a, fail_on="read_pr", **kw):
        super().__init__(*a, **kw)
        self._fail_on = fail_on

    def find_feature_pr(self, head):
        if self._fail_on == "find_feature_pr":
            raise self.Boom("gh pr list failed")
        return 314

    def read_pr(self, num):
        raise self.Boom("gh pr view failed")


def test_build_status_snapshot_propagates_unreadable_pr():
    """T-6 (tech spec S2): an unreadable PR is NOT a blocked snapshot — the
    transport error propagates and resolution stops, so no next action (and in
    particular no 'complete') can be produced from an unverified merge state."""
    for fail_on in ("read_pr", "find_feature_pr"):
        client = _UnreadablePrClient({1: "Done"}, feature_status="Done", fail_on=fail_on)
        try:
            di.build_status_snapshot(client, 315, "feature/x", gates=_ALL_GATES)
        except _UnreadablePrClient.Boom:
            continue  # correct: propagated, no snapshot returned
        raise AssertionError(f"build_status_snapshot swallowed the {fail_on} failure")


# --- #315 / T1: merged-state precedence (scope-change A) -------------------
# Three fixtures pin the moved block to exactly one position:
#   T-7 merged=True + LOWER-priority conditions  -> merged must win
#   T-8 merged=False                             -> nothing changes
#   T-9 merged=True + HIGHER-priority conditions -> merged must NOT win
# T-7 alone is behavioral RED before the move; T-8/T-9 are green guards both
# before and after it (task-plan S1).

_DONE_TASKS = [
    {"number": 1, "status": "Done", "blocked_by": []},
    {"number": 2, "status": "Done", "blocked_by": []},
]
_COMPLETE_TEXT = "Feature complete — no workflow action remains."


def test_merged_short_circuits_premerge_frontier():
    """T-7 (PRD req 8c, 8d): once merged is confirmed, every LOWER-priority
    pre-merge branch is short-circuited and only the two post-merge outcomes
    may be returned."""
    lower_priority = [
        ("implement frontier", {"tasks": _DONE_TASKS}),
        ("verification", {"verification_done": False}),
        ("stale final acceptance", {"final_acceptance": None}),
        ("final acceptance changes-requested", {"final_acceptance": "changes-requested"}),
        ("CI pending", {"ci": "pending"}),
        ("CI failed", {"ci": "failed"}),
        ("still-draft PR", {"pr": {"is_draft": True, "base": "develop"}}),
        ("wrong-base PR", {"pr": {"is_draft": False, "base": "main"}}),
        (
            "release authorization",
            {"final_acceptance": {"boundHead": "HEADSHA", "currentHead": "HEADSHA"}},
        ),
    ]
    for label, extra in lower_priority:
        done = di.resolve_next_action(_snap(merged=True, closure_complete=True, **extra))
        assert done["kind"] == "complete", f"{label}: got {done}"
        assert done["text"] == _COMPLETE_TEXT, f"{label}: got {done}"

        open_closure = di.resolve_next_action(_snap(merged=True, closure_complete=False, **extra))
        assert open_closure["kind"] == "claude-command", f"{label}: got {open_closure}"
        assert (
            open_closure["text"] == "Release Feature #305 (finish post-merge closure)"
        ), f"{label}: got {open_closure}"


# PRD req 8e / AC12 demands each merged=False snapshot resolve to EXACTLY the
# action it did before the change — not merely the same kind. Several kinds are
# ambiguous (`claude-command` alone covers Implement / Verify / Plan tasks /
# Apply suggestions / Correct CI), so a kind-only assertion would still pass if
# two same-kind pre-merge branches were transposed.
#
# Every expected value below was MECHANICALLY EXTRACTED by loading
# resolve_next_action from the pre-change branch point 26bca683 and recording its
# complete return dict. They are frozen observations of the OLD behavior, not
# restatements of intent, and none was adjusted to fit the new code.
_FROZEN_PREMERGE = [
    (
        "corruption",
        {"corruption": "drift"},
        "blocked",
        "Inconsistent state — resolve before proceeding: drift",
        None,
    ),
    (
        "scope_blocked",
        {"scope_blocked": True},
        "human-decision",
        "A scope decision is required for #305 (see scope-change table)",
        None,
    ),
    (
        "prd_missing",
        {"prd_present": False},
        "claude-command",
        "Define feature (no PRD yet for #305)",
        None,
    ),
    (
        "spec_missing",
        {"spec_present": False},
        "claude-command",
        "Write tech spec for #305",
        None,
    ),
    (
        "planning_gate_missing",
        {"planning_gate": "missing"},
        "chatgpt-review",
        "Review planning for #305",
        None,
    ),
    (
        "planning_gate_stale",
        {"planning_gate": "stale", "planning_package_id": "PACKAGEID"},
        "chatgpt-review",
        "Review planning for #305",
        "PACKAGEID",
    ),
    (
        "planning_gate_changes_requested",
        {"planning_gate": "changes-requested"},
        "human-decision",
        "Post a dia-decision reply for the Review planning on #305",
        None,
    ),
    (
        "planning_gate_accepted_not_applied",
        {"planning_gate": "accepted-not-applied"},
        "claude-command",
        "Apply the accepted Review planning suggestions for #305",
        None,
    ),
    (
        "task_plan_missing",
        {"task_plan_present": False},
        "claude-command",
        "Plan tasks for #305",
        None,
    ),
    (
        "package_changed",
        {"package_changed": True, "planning_package_id": "PACKAGEID"},
        "chatgpt-review",
        "Review planning for #305",
        "PACKAGEID",
    ),
    (
        "implement_frontier",
        {
            "tasks": [
                {"number": 1, "status": "Done", "blocked_by": []},
                {"number": 2, "status": "Done", "blocked_by": []},
            ]
        },
        "claude-command",
        "Implement Feature #305",
        None,
    ),
    (
        "implement_frontier_mixed",
        {
            "tasks": [
                {"number": 1, "status": "Review", "blocked_by": []},
                {"number": 2, "status": "In Progress", "blocked_by": []},
            ]
        },
        "claude-command",
        "Implement Feature #305",
        None,
    ),
    (
        "verification",
        {
            "verification_done": False,
            "tasks": [{"number": 1, "status": "Review", "blocked_by": []}],
        },
        "claude-command",
        "Verify Feature #305",
        None,
    ),
    (
        "final_acceptance_changes_requested",
        {"final_acceptance": "changes-requested"},
        "claude-command",
        "Correct the flagged work, then re-run acceptance for #305",
        None,
    ),
    (
        "final_acceptance_absent",
        {"final_acceptance": None},
        "chatgpt-review",
        "Final acceptance review for #305",
        "HEADSHA",
    ),
    (
        "final_acceptance_stale_head",
        {"final_acceptance": {"boundHead": "OLD", "currentHead": "HEADSHA"}},
        "chatgpt-review",
        "Final acceptance review for #305",
        "HEADSHA",
    ),
    (
        "ci_pending",
        {"ci": "pending", "final_acceptance": {"boundHead": "HEADSHA", "currentHead": "HEADSHA"}},
        "blocked",
        "Required CI in progress on HEADSHA — waiting",
        None,
    ),
    (
        "ci_failed",
        {"ci": "failed", "final_acceptance": {"boundHead": "HEADSHA", "currentHead": "HEADSHA"}},
        "claude-command",
        "Correct the CI failure on #305, then re-run acceptance",
        None,
    ),
    (
        "still_draft_pr",
        {
            "final_acceptance": {"boundHead": "HEADSHA", "currentHead": "HEADSHA"},
            "pr": {"is_draft": True, "base": "develop"},
        },
        "claude-command",
        "Release Feature #305 (marks the still-draft PR ready and stops as pending; "
        "the exact-head CI then runs)",
        None,
    ),
    (
        "wrong_base_pr",
        {
            "final_acceptance": {"boundHead": "HEADSHA", "currentHead": "HEADSHA"},
            "pr": {"is_draft": False, "base": "main"},
        },
        "blocked",
        "PR for #305 is missing or does not target the integration branch — unsafe before "
        "authorization",
        None,
    ),
    (
        "release_authorization",
        {"final_acceptance": {"boundHead": "HEADSHA", "currentHead": "HEADSHA"}},
        "human-decision",
        "Authorize merge, then Release Feature #305",
        None,
    ),
]


def test_premerge_precedence_unchanged():
    """T-8 (PRD req 8e / AC12): every merged=False snapshot resolves to EXACTLY
    the action it did before the change — kind, full text, and revision.

    Pre-merge invariance guard. It deliberately CANNOT detect a block placed
    too high (merged=False skips the block wherever it sits); the upper
    boundary is T-9's job."""
    for name, extra, kind, text, revision in _FROZEN_PREMERGE:
        snap = _snap(**extra)
        assert snap["merged"] is False, name
        res = di.resolve_next_action(snap)
        expected = {"kind": kind, "text": text}
        if revision is not None:
            expected["revision"] = revision
        assert res == expected, f"{name}: got {res!r}, frozen pre-change value {expected!r}"


def test_merged_does_not_outrank_corruption_or_planning_gates():
    """T-9 (PRD req 8a): a confirmed merge NEVER outranks corruption, a pending
    scope decision, or any planning gate. This is the UPPER boundary — it fails
    if the merged block is placed above the accepted task-plan gate."""
    higher_priority = [
        ({"corruption": "drift"}, "blocked"),
        ({"scope_blocked": True}, "human-decision"),
        ({"prd_present": False}, "claude-command"),
        ({"spec_present": False}, "claude-command"),
        ({"task_plan_present": False}, "claude-command"),
        ({"package_changed": True}, "chatgpt-review"),
        ({"planning_gate": "missing"}, "chatgpt-review"),
        ({"planning_gate": "stale"}, "chatgpt-review"),
        ({"planning_gate": "changes-requested"}, "human-decision"),
        ({"planning_gate": "accepted-not-applied"}, "claude-command"),
    ]
    for extra, expected in higher_priority:
        snap = _snap(merged=True, closure_complete=True, **extra)
        res = di.resolve_next_action(snap)
        assert res["kind"] == expected, f"{extra}: got {res}"
        # the merged short circuit must never swallow a higher-priority gate
        assert res["text"] != _COMPLETE_TEXT, f"{extra}: got {res}"


def test_m7_boundary_ready_frontier_is_implement():
    client = _FakeClient(
        {1: "Ready"},
        pr={
            "is_draft": True,
            "base_ref": "develop",
            "merged": False,
            "head_sha": "H",
        },
    )
    snap = di.build_status_snapshot(
        client,
        305,
        "feature/x",
        gates={
            "prd_present": True,
            "spec_present": True,
            "arch_approved": True,
            "task_plan_present": True,
            "planning_gate": "accepted",
            "verification_done": False,
        },
    )
    res = di.resolve_next_action(snap)
    assert res["kind"] == "claude-command" and "Implement" in res["text"]


# --- previously-uncovered resolver branches --------------------------------
def test_verification_branch_reached():
    s = _snap(tasks=[{"number": 1, "status": "Review", "blocked_by": []}], verification_done=False)
    res = di.resolve_next_action(s)
    assert res["kind"] == "claude-command" and "Verify" in res["text"]


def test_accepted_not_applied_gate_is_apply_command():
    res = di.resolve_next_action(_snap(planning_gate="accepted-not-applied"))
    assert res["kind"] == "claude-command" and "Apply" in res["text"]


# --- AC1 strengthened: correct KIND per state (not just validity) ----------
def test_ac1_correct_kind_per_state():
    cases = [
        (_snap(corruption="x"), "blocked"),
        (_snap(scope_blocked=True), "human-decision"),
        (_snap(prd_present=False), "claude-command"),
        (_snap(planning_gate="changes-requested"), "human-decision"),
        (_snap(package_changed=True), "chatgpt-review"),
        (
            _snap(
                ci="pending", final_acceptance={"boundHead": "HEADSHA", "currentHead": "HEADSHA"}
            ),
            "blocked",
        ),
        (
            _snap(final_acceptance={"boundHead": "HEADSHA", "currentHead": "HEADSHA"}),
            "human-decision",
        ),
        (_snap(merged=True, closure_complete=True), "complete"),
    ]
    for snap, expected in cases:
        assert di.resolve_next_action(snap)["kind"] == expected


# ===========================================================================
# Feature #501 — the Fast-Fix lane inside the ONE resolver
#
# The Fast-Fix contract (spec §2.8, §11) is: no PRD, no tech spec, no task
# plan, no planning review, no child tasks and no Verify phase. Before this
# Feature the resolver reasoned from artifact ABSENCE, so every Fast-Fix state
# returned `Define feature (no PRD yet)` — and because the implement frontier
# was guarded by a non-empty task graph, `Implement Feature #N` could not be
# produced for a Fast-Fix at any point in its life.
#
# The mode arrives in the snapshot like every other gate field (`dia_mode`);
# the resolver never discovers it. #798 retires the Fast-Fix lane: a historical
# marker is still read, gets no route of its own, and corruption, a scope
# decision and purity still hold for it.
# ===========================================================================

#: The exact validated Fast-Fix marker shape the single mode parser yields.
#: Written literally here so this file keeps its no-transport style.
FAST_FIX_MODE = {"v": 1, "mode": "fast-fix"}
RELEASE_DERIVED_MODE = {"v": 1, "mode": "release-derived"}


def _ff(**kw):
    """A recorded Fast-Fix snapshot in its REAL shape: the marker present, and
    none of the artifacts the lane never produces. `feature-status` would
    assemble exactly these gate values for such a Feature — every artifact
    predicate false, no planning review, an empty task graph."""
    base = _snap(
        dia_mode=FAST_FIX_MODE,
        prd_present=False,
        spec_present=False,
        task_plan_present=False,
        planning_gate="missing",
        package_changed=False,
        tasks=[],
        verification_done=False,
        final_acceptance=None,
    )
    base.update(kw)
    return base


# --- corruption and the scope decision still OUTRANK the lane --------------
def test_f501_corruption_outranks_the_fast_fix_lane():
    res = di.resolve_next_action(
        _ff(
            feature_status="In Progress",
            corruption="child Done pre-merge",
            tasks=[{"number": 1, "status": "Done", "blocked_by": []}],
        )
    )
    assert res["kind"] == "blocked"
    assert "child Done pre-merge" in res["text"]


def test_f501_a_pending_scope_decision_outranks_the_fast_fix_lane():
    res = di.resolve_next_action(
        _ff(
            feature_status="In Progress",
            scope_blocked=True,
            tasks=[{"number": 1, "status": "Ready", "blocked_by": []}],
        )
    )
    assert res["kind"] == "human-decision"
    assert "scope decision" in res["text"]


# --- requirement: Standard and Release-derived routing UNCHANGED -----------
def _std(**kw):
    """An ordinary Standard/High-Risk snapshot: no mode marker at all."""
    return _snap(dia_mode=None, **kw)


def _rd(**kw):
    """A Release-derived snapshot: no Feature-local PRD by design (#431)."""
    base = _snap(dia_mode=RELEASE_DERIVED_MODE, prd_present=False)
    base.update(kw)
    return base


def test_f501_standard_lane_routing_is_unchanged():
    cases = [
        (_std(prd_present=False), "Define feature (no PRD yet for #305)"),
        (_std(spec_present=False), "Write tech spec for #305"),
        (_std(task_plan_present=False), "Plan tasks for #305"),
        (
            _std(tasks=[{"number": 1, "status": "Ready", "blocked_by": []}]),
            "Implement Feature #305",
        ),
        (
            _std(
                tasks=[{"number": 1, "status": "Review", "blocked_by": []}],
                verification_done=False,
            ),
            "Verify Feature #305",
        ),
    ]
    for snap, expected in cases:
        assert di.resolve_next_action(snap)["text"] == expected, snap


def test_f501_release_derived_drafting_branches_are_unchanged():
    assert di.resolve_next_action(_rd(spec_present=False))["text"] == (
        "Define feature --release-derived for #305 (no derived profile yet)"
    )
    # ... and with the profile present it never asks for a Feature-local PRD.
    assert di.resolve_next_action(_rd(task_plan_present=False))["text"] == "Plan tasks for #305"
    assert "PRD" not in di.resolve_next_action(_rd())["text"]


def test_f501_a_non_fast_fix_empty_task_graph_still_falls_through_unchanged():
    """The alternative implement route must be reachable ONLY for a Fast-Fix:
    an ordinary Feature with an empty task graph behaves exactly as before."""
    for snap in (_std(feature_status="In Progress"), _rd(feature_status="In Progress")):
        res = di.resolve_next_action(snap)
        assert res["text"] == "Final acceptance review for #305", snap
        assert "Implement" not in res["text"]


# --- the resolver stays PURE over its supplied snapshot --------------------
def test_f501_the_resolver_does_not_mutate_a_fast_fix_snapshot():
    snap = _ff(feature_status="In Progress")
    before = copy.deepcopy(snap)
    di.resolve_next_action(snap)
    assert snap == before
