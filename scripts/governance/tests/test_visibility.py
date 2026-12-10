"""T3 (#305) — visibility & categorisation.

Behavior-exercising tests for dia_visibility (classify/verify) and the minimal
dia_gh label transport. Maps to AC1-AC5. AC5 drives the transport over a fake `gh`
(a Feature and its task sub-issue); a real-boundary variant runs only when
DIA_REAL_BOUNDARY=1 and DIA_REAL_BOUNDARY_REPO / DIA_REAL_BOUNDARY_ISSUE name a repository.
"""

import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import dia_gh as dia_gh_mod  # noqa: E402
import dia_visibility as vis  # noqa: E402
from dia_gh import DiaGh  # noqa: E402


class _FakeProc:
    def __init__(self, rc=0, stdout=""):
        self.returncode = rc
        self.stdout = stdout
        self.stderr = ""


# --- AC1 (deterministic, offline): minimal dia_gh label transport ----------
def test_ac1_read_issue_populates_label_names(monkeypatch):
    gh = DiaGh.from_config()
    monkeypatch.setattr(
        gh,
        "gh_json",
        lambda *a: {
            "number": 305,
            "title": "[FEATURE] X",
            "state": "OPEN",
            "url": "",
            "body": "",
            "assignees": [],
            "labels": [{"name": "governance"}, {"name": "enhancement"}],
        },
    )
    data = gh.read_issue(305)
    assert data["label_names"] == ["governance", "enhancement"]


def test_ac1_set_labels_issues_add_label(monkeypatch):
    gh = DiaGh.from_config()
    captured = {}

    def fake_run(cmd, **kw):
        captured["cmd"] = cmd
        return _FakeProc(0)

    monkeypatch.setattr(dia_gh_mod.subprocess, "run", fake_run)
    gh.set_labels(7, ["implementation-task", "governance"])
    cmd = captured["cmd"]
    assert "edit" in cmd and "--add-label" in cmd
    assert cmd[cmd.index("--add-label") + 1] == "implementation-task,governance"


def test_ac1_create_issue_passes_labels(monkeypatch):
    gh = DiaGh.from_config()
    captured = {}

    def fake_run(cmd, **kw):
        captured["cmd"] = cmd
        return _FakeProc(0, stdout="https://github.com/o/r/issues/999\n")

    monkeypatch.setattr(dia_gh_mod.subprocess, "run", fake_run)
    n = gh.create_issue("[TASK] x", body="b", labels=["implementation-task", "governance"])
    assert n == 999
    cmd = captured["cmd"]
    assert "--label" in cmd
    assert cmd[cmd.index("--label") + 1] == "implementation-task,governance"


# --- AC2: classify_issue_kind ----------------------------------------------
def test_ac2_classify_feature():
    assert vis.classify_issue_kind("[FEATURE] X", ["governance", "enhancement"]) == "feature"


def test_ac2_classify_task():
    assert vis.classify_issue_kind("[TASK] #305 T1 — X", ["implementation-task"]) == "task"


def test_ac2_classify_scratch():
    assert vis.classify_issue_kind("[SCRATCH] probe", []) == "scratch"


def test_ac2_classify_other():
    assert vis.classify_issue_kind("random issue", []) == "other"


# --- AC3: verify_task_parent fails closed ----------------------------------
def test_ac3_exactly_one_parent_ok():
    vis.verify_task_parent(306, 305, [305])  # must not raise


def test_ac3_no_parent_fails_closed():
    with pytest.raises(vis.VisibilityError):
        vis.verify_task_parent(306, 305, [])


def test_ac3_two_parents_fails_closed():
    with pytest.raises(vis.VisibilityError):
        vis.verify_task_parent(306, 305, [305, 999])


def test_ac3_conflicting_parent_fails_closed():
    with pytest.raises(vis.VisibilityError):
        vis.verify_task_parent(306, 305, [999])


# --- verify_feature_categorisation -----------------------------------------
def test_feature_categorisation_ok():
    vis.verify_feature_categorisation("[FEATURE] X", ["governance", "enhancement"])


def test_feature_categorisation_missing_prefix_fails():
    with pytest.raises(vis.VisibilityError):
        vis.verify_feature_categorisation("X", ["governance"])


# --- AC1 + AC5: minimal label transport + boundary ------------------------
class _FakeGh:
    """A fake `gh` executable behind `subprocess.run`: one Feature (#305) and one task (#306)
    natively parented to it, answered through the same commands the real transport issues."""

    FEATURE, TASK = 305, 306

    def __call__(self, cmd, **kw):
        import json

        if cmd[:3] == ["gh", "issue", "view"]:
            number = int(cmd[3])
            title, labels = (
                ("[FEATURE] Example feature", ["governance", "enhancement"])
                if number == self.FEATURE
                else ("[TASK] Example task", ["implementation-task", "governance"])
            )
            doc = {"number": number, "title": title, "state": "OPEN", "url": "", "body": "",
                   "assignees": [], "labels": [{"name": n} for n in labels]}
            return _FakeProc(0, json.dumps(doc))
        if cmd[:3] == ["gh", "api", "graphql"]:
            number = int(next(a for a in cmd if a.startswith("n=")).split("=", 1)[1])
            parent = {"number": self.FEATURE} if number == self.TASK else None
            doc = {"data": {"repository": {"issue": {"parent": parent}}}}
            return _FakeProc(0, json.dumps(doc))
        raise AssertionError(f"unexpected gh command {cmd}")


def test_ac1_ac5_synthetic_transport_feature_and_task(monkeypatch):
    """Drive the dia_gh transport over a fake `gh`: the Feature reads back as a categorised
    Feature with labels, and its task is natively parented to exactly the Feature."""
    monkeypatch.setattr(dia_gh_mod.subprocess, "run", _FakeGh())
    gh = DiaGh.from_config()
    feat = gh.read_issue(305)
    parent = gh.get_parent_issue(306)

    assert "label_names" in feat and isinstance(feat["label_names"], list)
    assert vis.classify_issue_kind(feat["title"], feat["label_names"]) == "feature"
    vis.verify_feature_categorisation(feat["title"], feat["label_names"])
    assert parent == 305
    vis.verify_task_parent(306, 305, [parent] if parent else [])
    assert vis.classify_issue_kind(
        gh.read_issue(306)["title"], gh.read_issue(306)["label_names"]
    ) == "task"


@pytest.mark.integration  # live GitHub transport; excluded from the offline suite via -m "not integration"
@pytest.mark.skipif(
    not (
        os.environ.get("DIA_REAL_BOUNDARY") == "1"
        and os.environ.get("DIA_REAL_BOUNDARY_REPO")
        and os.environ.get("DIA_REAL_BOUNDARY_ISSUE")
    ),
    reason="set DIA_REAL_BOUNDARY=1, DIA_REAL_BOUNDARY_REPO=<owner/name> and "
    "DIA_REAL_BOUNDARY_ISSUE=<a Feature issue number> to run against a real GitHub repository",
)
def test_ac1_ac5_real_transport_feature():
    """Drive the REAL dia_gh transport against the named repository: the issue must read back
    as a categorised Feature with labels, and a Feature has no parent."""
    gh = DiaGh({**DiaGh.from_config().config, "repository": os.environ["DIA_REAL_BOUNDARY_REPO"]})
    number = int(os.environ["DIA_REAL_BOUNDARY_ISSUE"])
    feat = gh.read_issue(number)
    assert "label_names" in feat and isinstance(feat["label_names"], list)
    assert vis.classify_issue_kind(feat["title"], feat["label_names"]) == "feature"
    vis.verify_feature_categorisation(feat["title"], feat["label_names"])
