"""Feature #1175 T1: mergeability is read, settled and enforced.

No network: the `gh` transport is stubbed and sleeps are faked.
"""

from __future__ import annotations

import ast
import inspect
from pathlib import Path

import pytest

import dia_release
from dia_gh import DiaGh
from dia_release import (
    ReleaseError,
    assert_pr_mergeable_after_ready,
    assert_release_preflight,
)


def merge_blocker(pr):
    # Resolved at call time so a missing function fails the test, not collection.
    return dia_release.merge_blocker(pr)


MAIN = "main"
INTEGRATION = "develop"
HEAD = "f" * 40
VERIFIED = "a" * 40
CONFIG = {
    "repository": "example-org/example-repo",
    "integration_branch": INTEGRATION,
    "main_branch": MAIN,
    "merge_method": "squash",
    "github_project": {"node_id": "PVT_test"},
    "statuses": ["Backlog", "Planning", "Ready", "In Progress", "Review", "Blocked",
                 "Ready to Merge", "Done"],
}


def _client() -> DiaGh:
    return DiaGh(dict(CONFIG))


def _raw(mergeable="MERGEABLE", state="CLEAN"):
    return {"number": 7, "state": "OPEN", "isDraft": True, "mergedAt": None,
            "headRefOid": HEAD, "baseRefName": INTEGRATION,
            "mergeable": mergeable, "mergeStateStatus": state}


def _pr(mergeable="MERGEABLE", merge_state="CLEAN", is_draft=False, base_ref=INTEGRATION):
    pr = {"number": 7, "state": "OPEN", "is_draft": is_draft, "merged": False,
          "head_sha": HEAD, "base_ref": base_ref}
    if mergeable is not None:
        pr["mergeable"] = mergeable
    if merge_state is not None:
        pr["merge_state"] = merge_state
    return pr


# --- criterion 1: read_pr ------------------------------------------------------

def test_read_pr_returns_mergeable_and_merge_state_and_keeps_other_keys(monkeypatch):
    c = _client()
    seen = {}

    def fake(*args, **kw):
        seen["args"] = args
        return _raw("CONFLICTING", "DIRTY")

    monkeypatch.setattr(c, "gh_json", fake)
    pr = c.read_pr(7)
    assert pr == {"number": 7, "state": "OPEN", "is_draft": True, "merged": False,
                  "head_sha": HEAD, "base_ref": INTEGRATION,
                  "mergeable": "CONFLICTING", "merge_state": "DIRTY"}
    fields = seen["args"][seen["args"].index("--json") + 1]
    assert "mergeable" in fields and "mergeStateStatus" in fields


def test_read_pr_missing_fields_read_as_none(monkeypatch):
    c = _client()
    raw = _raw()
    del raw["mergeable"], raw["mergeStateStatus"]
    monkeypatch.setattr(c, "gh_json", lambda *a, **k: raw)
    pr = c.read_pr(7)
    assert pr["mergeable"] is None and pr["merge_state"] is None


# --- criterion 2: read_pr_settled ----------------------------------------------

def _settle(monkeypatch, sequence, **kw):
    c = _client()
    reads = []
    sleeps = []
    it = iter(sequence)

    def fake_read(n):
        reads.append(n)
        return _pr(next(it))

    monkeypatch.setattr(c, "read_pr", fake_read)
    out = c.read_pr_settled(7, sleep=sleeps.append, **kw)
    return out, reads, sleeps


def test_settled_returns_mergeable_after_three_reads(monkeypatch):
    out, reads, sleeps = _settle(monkeypatch, ["UNKNOWN", "UNKNOWN", "MERGEABLE"])
    assert out["mergeable"] == "MERGEABLE"
    assert len(reads) == 3
    assert sleeps == [3.0, 3.0]


def test_settled_always_unknown_stops_at_attempts(monkeypatch):
    out, reads, sleeps = _settle(monkeypatch, ["UNKNOWN"] * 50)
    assert out["mergeable"] == "UNKNOWN"
    assert len(reads) == 5
    assert len(sleeps) == 4


def test_settled_honours_attempts_and_gap(monkeypatch):
    out, reads, sleeps = _settle(monkeypatch, ["UNKNOWN"] * 50, attempts=2, gap_s=0.5)
    assert len(reads) == 2 and sleeps == [0.5]


def test_settled_conflict_returned_at_once(monkeypatch):
    out, reads, sleeps = _settle(monkeypatch, ["CONFLICTING", "MERGEABLE"])
    assert out["mergeable"] == "CONFLICTING"
    assert len(reads) == 1 and sleeps == []


def test_settled_mergeable_returned_at_once(monkeypatch):
    out, reads, sleeps = _settle(monkeypatch, ["MERGEABLE"])
    assert len(reads) == 1 and sleeps == []


# --- criterion 3: merge_blocker ------------------------------------------------

STATES = ["CLEAN", "UNSTABLE", "BEHIND", "BLOCKED", "HAS_HOOKS", "DIRTY", "DRAFT",
          "UNKNOWN", None]


@pytest.mark.parametrize("state", ["CLEAN", "UNSTABLE", "BEHIND", "BLOCKED", "HAS_HOOKS"])
def test_mergeable_with_non_conflict_states_is_not_refused(state):
    assert merge_blocker(_pr("MERGEABLE", state)) is None


@pytest.mark.parametrize("state", STATES)
def test_conflicting_is_refused_whatever_the_state(state):
    reason = merge_blocker(_pr("CONFLICTING", state))
    assert reason and INTEGRATION in reason
    low = reason.lower()
    assert "merge" in low and "close tests" in low
    assert "verify push" in reason and "re-verify" in low


@pytest.mark.parametrize("mergeable", ["UNKNOWN", None, "", "SOMETHING_NEW"])
@pytest.mark.parametrize("state", STATES)
def test_unknown_absent_or_unrecognised_is_refused(mergeable, state):
    reason = merge_blocker(_pr(mergeable, state))
    assert reason and "not been computed" in reason


def test_merge_blocker_with_no_mergeable_key_at_all():
    pr = _pr(None, None)
    assert "mergeable" not in pr
    assert "not been computed" in merge_blocker(pr)


def test_merge_blocker_is_pure():
    pr = _pr("CONFLICTING", "DIRTY")
    before = dict(pr)
    merge_blocker(pr)
    assert pr == before


def test_dia_release_still_has_no_dia_gh_import():
    tree = ast.parse(Path(inspect.getsourcefile(dia_release)).read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            assert all(a.name != "dia_gh" for a in node.names)
        if isinstance(node, ast.ImportFrom):
            assert node.module != "dia_gh"


# --- criterion 4: the two asserts ----------------------------------------------

def _preflight(pr):
    return assert_release_preflight(
        pr, "success",
        {"reviewType": "final-acceptance", "verdict": "pass", "reviewedRevision": HEAD},
        "Review", main_branch=MAIN, integration_branch=INTEGRATION, feature=1,
        verified_revision=VERIFIED, changed_since_verified=["Docs/features/1/verification.md"],
    )


def test_preflight_passes_for_mergeable():
    assert _preflight(_pr("MERGEABLE", "UNSTABLE", is_draft=True)) is None


def test_preflight_refuses_conflict_with_the_blocker_reason():
    pr = _pr("CONFLICTING", "DIRTY", is_draft=True)
    with pytest.raises(ReleaseError) as exc:
        _preflight(pr)
    assert str(exc.value) == merge_blocker(pr)


@pytest.mark.parametrize("mergeable", ["UNKNOWN", None])
def test_preflight_refuses_not_computed(mergeable):
    with pytest.raises(ReleaseError, match="not been computed"):
        _preflight(_pr(mergeable, None, is_draft=True))


def test_after_ready_passes_for_mergeable():
    assert assert_pr_mergeable_after_ready(
        _pr("MERGEABLE", "CLEAN"), main_branch=MAIN, integration_branch=INTEGRATION) is None


def test_after_ready_refuses_conflict_with_the_blocker_reason():
    pr = _pr("CONFLICTING", "DIRTY")
    with pytest.raises(ReleaseError) as exc:
        assert_pr_mergeable_after_ready(pr, main_branch=MAIN, integration_branch=INTEGRATION)
    assert str(exc.value) == merge_blocker(pr)


@pytest.mark.parametrize("mergeable", ["UNKNOWN", None])
def test_after_ready_refuses_not_computed(mergeable):
    with pytest.raises(ReleaseError, match="not been computed"):
        assert_pr_mergeable_after_ready(
            _pr(mergeable, None), main_branch=MAIN, integration_branch=INTEGRATION)


@pytest.mark.parametrize("state", ["MERGED", "CLOSED"])
def test_a_pr_that_is_not_open_gets_a_clear_reason(state):
    """#1187: GitHub reports mergeable UNKNOWN for a merged PR; the reason must say it is not open."""
    reason = dia_release.merge_blocker({"number": 7, "state": state, "mergeable": "UNKNOWN"})
    assert state in reason and "not open" in reason
    assert "not been computed" not in reason


def test_an_open_pr_is_unchanged_by_the_state_check():
    assert dia_release.merge_blocker({"state": "OPEN", "mergeable": "MERGEABLE"}) is None
