"""Focused W4 tests for dia_release.py (#293): the deterministic release
preflight gate and post-merge closure ordering (spec §2.6, §5-§7, §12;
AC2, AC6, AC11, AC13). No real merge is ever performed — the GitHub
transport boundary is faked, and the release preflight consumes a REAL
final-acceptance review produced by dia_envelope.select_authoritative_review
(not a fabricated intermediate)."""

from __future__ import annotations

import ast
import json
import sys
from pathlib import Path

import dia_definition as dd
import pytest
from dia_envelope import GateError, select_authoritative_review
from dia_release import (
    ReleaseError,
    all_children_closed,
    assemble_closure_snapshot,
    assert_pr_mergeable_after_ready,
    assert_release_preflight,
    merge_already_done,
    plan_child_closures,
    plan_feature_closure,
    pr_needs_ready,
)

REPO = "example-org/example-repo"
INTEGRATION = "develop"
MAIN = "main"
FEATURE = 500
HEAD = "headsha-current"
# The Feature-branch head `verify` recorded (#443, NR-6). A real 40-hex SHA,
# because the preflight refuses anything else.
VERIFIED = "a1b2c3d4" * 5
VERIFICATION_RECORD = f"Docs/features/{FEATURE}/verification.md"


# --- fixtures -----------------------------------------------------------------

def _pr(*, state="OPEN", is_draft=True, merged=False, head_sha=HEAD, base_ref=INTEGRATION, number=296):
    return {"number": number, "state": state, "is_draft": is_draft,
            "merged": merged, "head_sha": head_sha, "base_ref": base_ref,
            "mergeable": "MERGEABLE"}


def _acceptance_review(*, verdict="pass", reviewed_revision=HEAD, subject=FEATURE):
    # A validated dia-review dict of the shape select_authoritative_review returns.
    return {
        "v": 1, "reviewType": "final-acceptance", "subject": subject,
        "reviewedRevision": reviewed_revision, "verdict": verdict, "suggestions": [],
    }


def _preflight(**overrides):
    kwargs = dict(
        pr=_pr(), ci_conclusion="success", acceptance_review=_acceptance_review(),
        feature_status="Review", main_branch=MAIN, integration_branch=INTEGRATION,
        feature=FEATURE, verified_revision=VERIFIED,
        changed_since_verified=[VERIFICATION_RECORD],
    )
    kwargs.update(overrides)
    return assert_release_preflight(**kwargs)


# --- assert_release_preflight: happy path -------------------------------------

def test_preflight_passes_on_open_integration_base_green_ci_pass_acceptance():
    assert _preflight() is None  # no raise


# --- no-main / integration-base protection (AC11) -----------------------------

def test_preflight_refuses_base_main():
    with pytest.raises(ReleaseError, match="main"):
        _preflight(pr=_pr(base_ref=MAIN))


def test_preflight_allows_main_when_it_is_the_integration_branch():
    single = dict(main_branch=MAIN, integration_branch=MAIN)
    assert _preflight(pr=_pr(base_ref=MAIN), **single) is None
    with pytest.raises(ReleaseError, match="integration"):
        _preflight(pr=_pr(base_ref="some-other-branch"), **single)


def test_mergeable_after_ready_allows_main_only_when_it_is_the_integration_branch():
    ready = _pr(is_draft=False, base_ref=MAIN)
    assert_pr_mergeable_after_ready(ready, main_branch=MAIN, integration_branch=MAIN)
    with pytest.raises(ReleaseError, match="main"):
        assert_pr_mergeable_after_ready(ready, main_branch=MAIN, integration_branch=INTEGRATION)


def test_preflight_refuses_non_integration_base():
    with pytest.raises(ReleaseError, match="integration"):
        _preflight(pr=_pr(base_ref="some-other-branch"))


# --- CI gate ------------------------------------------------------------------

@pytest.mark.parametrize("ci", ["failure", "pending", "none"])
def test_preflight_refuses_non_green_ci(ci):
    with pytest.raises(ReleaseError, match="CI"):
        _preflight(ci_conclusion=ci)


# --- final-acceptance binding (AC6) -------------------------------------------

def test_preflight_refuses_absent_acceptance():
    with pytest.raises(ReleaseError, match="acceptance"):
        _preflight(acceptance_review=None)


def test_preflight_refuses_non_pass_verdict():
    with pytest.raises(ReleaseError, match="verdict|pass"):
        _preflight(acceptance_review=_acceptance_review(verdict="changes-requested"))


def test_preflight_refuses_blocked_verdict():
    with pytest.raises(ReleaseError, match="verdict|pass"):
        _preflight(acceptance_review=_acceptance_review(verdict="blocked"))


def test_preflight_refuses_stale_acceptance_head_moved():
    # Acceptance was bound to an OLDER head; the PR head has since moved.
    with pytest.raises(ReleaseError, match="head|stale|revision"):
        _preflight(acceptance_review=_acceptance_review(reviewed_revision="headsha-OLD"))


def test_preflight_refuses_wrong_review_type():
    review = _acceptance_review()
    review["reviewType"] = "prd"
    with pytest.raises(ReleaseError, match="final-acceptance|type"):
        _preflight(acceptance_review=review)


# --- feature-state gate (no unapproved scope change) --------------------------

def test_preflight_refuses_feature_blocked():
    # A pending scope-change sets the Feature Blocked -> not releasable.
    with pytest.raises(ReleaseError, match="Review|Blocked|status"):
        _preflight(feature_status="Blocked")


@pytest.mark.parametrize("bad", ["In Progress", "Planning", "Ready", "Backlog", "Done"])
def test_preflight_refuses_other_non_releasable_feature_states(bad):
    with pytest.raises(ReleaseError):
        _preflight(feature_status=bad)


def test_preflight_accepts_ready_to_merge_on_resume():
    # Resume after the Review->Ready to Merge write but before the merge
    # landed: the gate must re-validate and proceed, not fail on release's
    # own prior write. (Ready to Merge is only ever set by release itself
    # after this gate passed once, so this does not weaken the scope-change
    # check.)
    assert _preflight(feature_status="Ready to Merge") is None


# --- PR must be open, unmerged ------------------------------------------------

def test_preflight_refuses_already_merged_pr():
    with pytest.raises(ReleaseError, match="merged"):
        _preflight(pr=_pr(state="MERGED", merged=True))


def test_preflight_refuses_closed_pr():
    with pytest.raises(ReleaseError, match="OPEN|open|closed"):
        _preflight(pr=_pr(state="CLOSED"))


def test_merge_already_done_reflects_pr_merged_flag():
    assert merge_already_done(_pr(merged=True, state="MERGED")) is True
    assert merge_already_done(_pr(merged=False)) is False


# --- mark-ready before merge (correction 1) ----------------------------------

def test_pr_needs_ready_true_for_draft_false_for_ready():
    assert pr_needs_ready(_pr(is_draft=True)) is True
    assert pr_needs_ready(_pr(is_draft=False)) is False


def test_after_ready_accepts_open_nondraft_integration_unmerged():
    assert_pr_mergeable_after_ready(
        _pr(is_draft=False), main_branch=MAIN, integration_branch=INTEGRATION,
    )  # no raise


def test_after_ready_rejects_still_draft():
    with pytest.raises(ReleaseError, match="Draft|draft"):
        assert_pr_mergeable_after_ready(_pr(is_draft=True), main_branch=MAIN, integration_branch=INTEGRATION)


def test_after_ready_rejects_wrong_base():
    with pytest.raises(ReleaseError, match="main|integration"):
        assert_pr_mergeable_after_ready(_pr(is_draft=False, base_ref=MAIN), main_branch=MAIN, integration_branch=INTEGRATION)
    with pytest.raises(ReleaseError, match="integration"):
        assert_pr_mergeable_after_ready(_pr(is_draft=False, base_ref="x"), main_branch=MAIN, integration_branch=INTEGRATION)


def test_after_ready_rejects_closed():
    with pytest.raises(ReleaseError, match="OPEN"):
        assert_pr_mergeable_after_ready(_pr(is_draft=False, state="CLOSED"), main_branch=MAIN, integration_branch=INTEGRATION)


def test_after_ready_rejects_merged():
    with pytest.raises(ReleaseError, match="merged"):
        assert_pr_mergeable_after_ready(_pr(is_draft=False, merged=True, state="MERGED"), main_branch=MAIN, integration_branch=INTEGRATION)


# --- plan_child_closures (real (Status, issue_state) pairs) -------------------

def _child(number, status, issue_state):
    return {"number": number, "status": status, "issue_state": issue_state}


def test_child_review_open_requires_set_done_then_close():
    assert plan_child_closures([_child(5, "Review", "OPEN")]) == [
        {"number": 5, "set_done": True, "close": True}
    ]


def test_child_done_open_requires_close_only():
    # Resume after the Status write but before the close landed.
    assert plan_child_closures([_child(5, "Done", "OPEN")]) == [
        {"number": 5, "set_done": False, "close": True}
    ]


def test_child_done_closed_is_skipped():
    assert plan_child_closures([_child(5, "Done", "CLOSED")]) == []


def test_child_review_closed_fails_closed():
    with pytest.raises(ReleaseError, match="inconsistent"):
        plan_child_closures([_child(5, "Review", "CLOSED")])


@pytest.mark.parametrize("status,state", [
    ("In Progress", "OPEN"), ("Planning", "OPEN"), ("Ready", "OPEN"),
    ("Backlog", "OPEN"), ("Review", "MERGED"),
])
def test_child_unexpected_combinations_fail_closed(status, state):
    with pytest.raises(ReleaseError):
        plan_child_closures([_child(5, status, state)])


def test_child_closures_ordered_ascending_and_mixed():
    children = [_child(9, "Done", "CLOSED"), _child(2, "Review", "OPEN"), _child(5, "Done", "OPEN")]
    assert plan_child_closures(children) == [
        {"number": 2, "set_done": True, "close": True},
        {"number": 5, "set_done": False, "close": True},
    ]


# --- all_children_closed (Feature-last gate) ---------------------------------

def test_all_children_closed_true_only_when_every_child_done_and_closed():
    assert all_children_closed([_child(2, "Done", "CLOSED"), _child(5, "Done", "CLOSED")]) is True


def test_all_children_closed_false_if_any_open():
    assert all_children_closed([_child(2, "Done", "CLOSED"), _child(5, "Done", "OPEN")]) is False


def test_all_children_closed_false_if_any_not_done_status():
    assert all_children_closed([_child(2, "Review", "OPEN")]) is False


# --- plan_feature_closure -----------------------------------------------------

def test_feature_ready_to_merge_open_requires_set_done_then_close():
    assert plan_feature_closure("Ready to Merge", "OPEN") == {"set_done": True, "close": True}


def test_feature_done_open_requires_close_only():
    assert plan_feature_closure("Done", "OPEN") == {"set_done": False, "close": True}


def test_feature_done_closed_is_no_action():
    assert plan_feature_closure("Done", "CLOSED") is None


@pytest.mark.parametrize("status,state", [
    ("Review", "OPEN"), ("Ready to Merge", "CLOSED"), ("In Progress", "OPEN"),
])
def test_feature_inconsistent_combinations_fail_closed(status, state):
    with pytest.raises(ReleaseError):
        plan_feature_closure(status, state)


# --- REAL producer -> consumer integration ------------------------------------
# Build a genuine final-acceptance dia-review comment, run it through the real
# dia_envelope selector (producer), and feed the validated review to the real
# release preflight (consumer). Only the GitHub transport RESULTS are faked.

def _review_comment(id_, head_sha, verdict="pass", subject=FEATURE, repo=REPO,
                    created="2026-07-17T00:00:00Z", updated=None):
    payload = {
        "v": 1, "reviewType": "final-acceptance", "subject": subject,
        "reviewedRevision": head_sha, "verdict": verdict, "suggestions": [],
    }
    return {
        "id": id_, "body": f"## acceptance\n\n```dia-review\n{json.dumps(payload)}\n```",
        "author_login": "chatgpt-connector",
        "issue_url": f"https://api.github.com/repos/{repo}/issues/{subject}",
        "created_at": created, "updated_at": updated or created,
    }


class FakeDiaGh:
    """Fakes only the transport results release consumes. Project Status
    (`read_field_value`) and issue OPEN/CLOSED state (`list_sub_issue_states`
    / `read_issue`) are kept as SEPARATE facts, so a test can prove a
    Status-`Done`-but-still-OPEN item is treated as needing a close."""

    def __init__(self, *, comments=None, pr=None, ci="success",
                 subs=None, status_values=None, feature_issue_state=None, feature_status=None):
        self.integration_branch = INTEGRATION
        self.main_branch = MAIN
        self._comments = comments or []
        self._pr = pr
        self._ci = ci
        self._subs = subs or []                       # [{number, state}] (issue OPEN/CLOSED)
        self._status_values = status_values or {}     # {number: Project Status}
        self._feature_issue_state = feature_issue_state
        self._feature_status = feature_status

    def list_issue_comments(self, n):
        return [dict(c) for c in self._comments]

    def read_pr(self, pr_number):
        return dict(self._pr)

    def ci_conclusion(self, pr_number):
        return self._ci

    def list_sub_issue_states(self, feature_number):
        return [dict(s) for s in self._subs]

    def read_field_value(self, number, field_name):
        assert field_name == "Status"
        if number == FEATURE:
            return self._feature_status
        return self._status_values.get(number)

    def read_issue(self, number):
        return {"number": number, "state": self._feature_issue_state}


def test_integration_real_acceptance_review_drives_release_preflight():
    client = FakeDiaGh(comments=[_review_comment(700, HEAD)], pr=_pr(), ci="success")
    # producer: the real envelope selector validates & returns the review
    comments = client.list_issue_comments(FEATURE)
    review, comment = select_authoritative_review(comments, REPO, FEATURE, "final-acceptance")
    assert comment["id"] == 700
    # consumer: the real release preflight accepts it
    assert assert_release_preflight(
        pr=client.read_pr(296), ci_conclusion=client.ci_conclusion(296),
        acceptance_review=review, feature_status="Review",
        main_branch=client.main_branch, integration_branch=client.integration_branch,
        feature=FEATURE, verified_revision=VERIFIED,
        changed_since_verified=[VERIFICATION_RECORD],
    ) is None


def test_integration_stale_acceptance_review_rejected_end_to_end():
    # The only final-acceptance review is bound to an old head; the PR head
    # has moved. The real producer returns it; the real consumer rejects it
    # as stale -- no fabricated "fresh" record is invented.
    client = FakeDiaGh(comments=[_review_comment(700, "headsha-OLD")],
                       pr=_pr(head_sha=HEAD), ci="success")
    comments = client.list_issue_comments(FEATURE)
    review, _ = select_authoritative_review(comments, REPO, FEATURE, "final-acceptance")
    with pytest.raises(ReleaseError, match="head|stale|revision"):
        assert_release_preflight(
            pr=client.read_pr(296), ci_conclusion=client.ci_conclusion(296),
            acceptance_review=review, feature_status="Review",
            main_branch=client.main_branch, integration_branch=client.integration_branch,
            feature=FEATURE, verified_revision=VERIFIED,
            changed_since_verified=[VERIFICATION_RECORD],
        )


def test_integration_absent_acceptance_review_is_missing_gate_error():
    # No final-acceptance review at all -> the real producer raises
    # GateError('missing'); the skill treats that as "acceptance absent".
    client = FakeDiaGh(comments=[], pr=_pr(), ci="success")
    comments = client.list_issue_comments(FEATURE)
    with pytest.raises(GateError) as exc:
        select_authoritative_review(comments, REPO, FEATURE, "final-acceptance")
    assert exc.value.reason == "missing"


# --- assemble_closure_snapshot: real boundary (Status + issue state) ---------

def _sub(number, issue_state):
    return {"number": number, "title": f"t{number}", "state": issue_state, "parent_number": FEATURE}


def test_assemble_closure_snapshot_keeps_status_and_issue_state_separate():
    # A child whose Project Status is Done but whose ISSUE is still OPEN must
    # be reported with both facts — never collapsing "Status Done" into
    # "closed".
    client = FakeDiaGh(
        subs=[_sub(291, "OPEN"), _sub(292, "CLOSED")],
        status_values={291: "Done", 292: "Done"},
        feature_issue_state="OPEN", feature_status="Ready to Merge",
    )
    snap = assemble_closure_snapshot(client, FEATURE)
    by = {c["number"]: c for c in snap["children"]}
    assert by[291] == {"number": 291, "status": "Done", "issue_state": "OPEN"}
    assert by[292] == {"number": 292, "status": "Done", "issue_state": "CLOSED"}
    assert snap["feature"] == {"status": "Ready to Merge", "issue_state": "OPEN"}


def test_end_to_end_closure_plan_child_done_open_closes_only():
    # Full boundary path: a child with Status Done but issue OPEN (interrupted
    # after the Status write) is planned as close-only, recovering the
    # interruption — NOT skipped as "already done".
    client = FakeDiaGh(
        subs=[_sub(291, "OPEN")], status_values={291: "Done"},
        feature_issue_state="OPEN", feature_status="Ready to Merge",
    )
    snap = assemble_closure_snapshot(client, FEATURE)
    assert plan_child_closures(snap["children"]) == [{"number": 291, "set_done": False, "close": True}]
    # feature not closable yet: its child is not Done+CLOSED
    assert all_children_closed(snap["children"]) is False


def test_end_to_end_feature_closes_only_after_all_children_done_and_closed():
    client = FakeDiaGh(
        subs=[_sub(291, "CLOSED"), _sub(292, "CLOSED")],
        status_values={291: "Done", 292: "Done"},
        feature_issue_state="OPEN", feature_status="Ready to Merge",
    )
    snap = assemble_closure_snapshot(client, FEATURE)
    assert plan_child_closures(snap["children"]) == []          # children all done
    assert all_children_closed(snap["children"]) is True         # gate open
    assert plan_feature_closure(snap["feature"]["status"], snap["feature"]["issue_state"]) == {
        "set_done": True, "close": True,
    }


def test_end_to_end_already_merged_resume_reads_feature_state_fresh():
    # Correction 3: on an already-merged resume the closure decision reads the
    # live Feature Status + issue state from the boundary (not a pre-merge
    # variable). Here the Feature Status is already Done but the issue is still
    # OPEN -> the plan is close-only.
    client = FakeDiaGh(
        pr=_pr(merged=True, state="MERGED", is_draft=False),
        subs=[_sub(291, "CLOSED")], status_values={291: "Done"},
        feature_issue_state="OPEN", feature_status="Done",
    )
    assert merge_already_done(client.read_pr(296)) is True
    snap = assemble_closure_snapshot(client, FEATURE)
    assert all_children_closed(snap["children"]) is True
    assert plan_feature_closure(snap["feature"]["status"], snap["feature"]["issue_state"]) == {
        "set_done": False, "close": True,
    }


def test_end_to_end_fully_closed_feature_is_no_action_on_resume():
    client = FakeDiaGh(
        pr=_pr(merged=True, state="MERGED", is_draft=False),
        subs=[_sub(291, "CLOSED")], status_values={291: "Done"},
        feature_issue_state="CLOSED", feature_status="Done",
    )
    snap = assemble_closure_snapshot(client, FEATURE)
    assert plan_child_closures(snap["children"]) == []
    assert plan_feature_closure(snap["feature"]["status"], snap["feature"]["issue_state"]) is None


def test_children_complete_before_any_feature_closure():
    # If a child is not yet Done+CLOSED, the all_children_closed gate is False,
    # so the Feature closure step is never reached — children complete first.
    client = FakeDiaGh(
        subs=[_sub(291, "OPEN")], status_values={291: "Review"},
        feature_issue_state="OPEN", feature_status="Ready to Merge",
    )
    snap = assemble_closure_snapshot(client, FEATURE)
    assert plan_child_closures(snap["children"]) == [{"number": 291, "set_done": True, "close": True}]
    assert all_children_closed(snap["children"]) is False  # Feature closure gated off


# --- the Verify binding (#443, NR-6) ------------------------------------------


def test_preflight_passes_when_nothing_changed_since_verify():
    assert _preflight(changed_since_verified=[]) is None


def test_preflight_refuses_a_substantive_change_after_verify():
    with pytest.raises(ReleaseError, match="verified revision"):
        _preflight(changed_since_verified=[VERIFICATION_RECORD,
                                           "scripts/governance/dia_release.py"])


def test_preflight_refuses_an_absent_or_malformed_verified_revision():
    for bad in (None, "", "not-a-sha", "a" * 39):
        with pytest.raises(ReleaseError, match="verified revision"):
            _preflight(verified_revision=bad)


def test_preflight_refuses_an_unobserved_change_set():
    """An unobserved change set is never treated as empty."""
    with pytest.raises(ReleaseError, match="changed-path set"):
        _preflight(changed_since_verified=None)


def test_the_verification_record_round_trips_the_revision():
    import dia_release as drel

    doc = "# Verification\n\nbody\n"
    once = drel.apply_verified_revision(doc, VERIFIED)
    assert drel.extract_verified_revision(once) == VERIFIED
    later = "0f1e2d3c" * 5
    twice = drel.apply_verified_revision(once, later)
    assert twice.count("verifiedRevision:") == 1
    assert drel.extract_verified_revision(twice) == later
    assert drel.verification_record_path(FEATURE) == VERIFICATION_RECORD


# ===========================================================================
# F501-T1 (#502) — what survives the Fast-Fix lane's retirement (#798): the NR-6
# binding is mandatory for every Feature, the `dia-mode` reader still refuses
# near-misses, and this module holds no mode predicate.
# ===========================================================================

GOV_DIR = Path(__file__).resolve().parents[1]
ROOT = GOV_DIR.parents[1]


def test_f501_the_nr6_binding_is_mandatory_for_every_feature():
    """No Fast-Fix exemption remains (#798): the NR-6 binding is mandatory."""
    assert _preflight() is None
    for bad in (None, "", "not-a-sha", "a" * 39):
        with pytest.raises(ReleaseError, match="verified revision"):
            _preflight(verified_revision=bad)
    with pytest.raises(ReleaseError, match="changed-path set"):
        _preflight(changed_since_verified=None)
    with pytest.raises(ReleaseError, match="verified revision"):
        _preflight(changed_since_verified=[VERIFICATION_RECORD, "shared/llm/orchestrator.py"])


# --- req. 1/2: mode is read, never inferred; near-misses fail closed ---------

def _mode_body(literal: str) -> str:
    """A Feature issue body carrying exactly one raw `dia-mode` block."""
    return "Bounded requirements here.\n\n```dia-mode\n" + literal + "\n```\n"


@pytest.mark.parametrize("near_miss", ["Fast-Fix", "fast_fix", "fast-fix ", " fast-fix",
                                       "FAST-FIX", "fastfix", "fast"])
def test_f501_a_near_miss_mode_value_raises_before_any_predicate_sees_it(near_miss):
    with pytest.raises(dd.DefinitionError):
        dd.extract_dia_mode(_mode_body(json.dumps({"v": 1, "mode": near_miss})))


@pytest.mark.parametrize("literal", ['{"v": 1}', '{"mode": "fast-fix"}',
                                     '{"v": 2, "mode": "fast-fix"}',
                                     '{"v": 1, "mode": "fast-fix", "x": 1}',
                                     'not json at all'])
def test_f501_a_malformed_marker_raises_in_the_parser(literal):
    with pytest.raises(dd.DefinitionError):
        dd.extract_dia_mode(_mode_body(literal))


def test_f501_dia_release_holds_no_second_fast_fix_predicate_and_no_mode_parser():
    """The mode is resolved once by the skill and supplied. `dia_release`
    imports only the standard library, and a second predicate for one
    closed-vocabulary value is exactly what inv#74 guards against."""
    src = (GOV_DIR / "dia_release.py").read_text(encoding="utf-8")
    imported = set()
    for node in ast.walk(ast.parse(src)):
        if isinstance(node, ast.Import):
            imported.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported.add(node.module.split(".")[0])
    # #710 AR13 adds the stdlib `hashlib`, `ast` and `sys` for the qualification
    # digest and closure; the protected property is "standard library only".
    assert imported <= set(sys.stdlib_module_names) | {"__future__", "dia_config", "dia_envelope"}, (
        f"dia_release.py must import only the standard library, got {sorted(imported)}"
    )
    for banned in ("extract_dia_mode(", "is_fast_fix_mode(", '"fast-fix"', "'fast-fix'"):
        assert banned not in src, "dia_release.py must not contain " + repr(banned)


# --- req. 5 / criterion 7: no new escape --------------------------------------


def test_f501_the_release_skill_keeps_the_no_override_no_substitute_rule():
    text = (ROOT / "skills/release/SKILL.md").read_text(encoding="utf-8")
    assert "no override and no bypass label" in text
    assert "not to supply a substitute" in text
