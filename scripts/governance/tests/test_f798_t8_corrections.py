"""#798 T8 (#824) — the post-V1 corrections (tech spec §10a; PRD V4).

* **R5-D3 (AC1).** `dia_lock.integrate` reads ``refs/heads/<taskBranch>`` in `repo_root`
  itself and refuses before any write unless that tip equals the lane's
  ``reviewedTaskRevision``; the coordinator no longer supplies the task revision. The
  regression runs in a REAL temporary Git repository (``git init``, commits, branches, a
  ``git worktree`` lane and a bare ``origin`` standing in for GitHub's Feature branch). It
  does not use the shared lane fixture: the reservation, issues and Status are a small
  in-memory client written here, and every git operation is real.
* **R5-D1 / R5-D2 (AC2).** In the corrected lane-start order the lane is built with its
  planned ``reviewerAgentId`` and the task worktree exists before
  `dia_implement.assert_lane_preflight`, so the preflight and
  `dia_implement.validate_agent_roles` pass; step 3 confirms or replaces the reviewer.
* **R5-F4..F8, R5-F10 (AC3).** Skill and template text pins.

No network, no real ``refs/dia/*``, nothing outside ``tmp_path``.
"""

from __future__ import annotations

import inspect
import re
import subprocess
import sys
from pathlib import Path

import pytest

GOV_DIR = Path(__file__).resolve().parents[1]
ROOT = GOV_DIR.parents[1]
sys.path.insert(0, str(GOV_DIR))

import dia_gh  # noqa: E402
import dia_implement as di  # noqa: E402
import dia_lock as dl  # noqa: E402
from dia_markers import build_marker  # noqa: E402

FEATURE = 798
TASK = 824
KEY = "T8"
FEATURE_BRANCH = "feature/f798-t8-fixture"
TASK_BRANCH = "task/f798-t8-fixture"
SESSION = "22222222-2222-4222-8222-222222222222"
COORDINATOR = "dia-f798-coord-fixture"
IMPLEMENTER = "dia-f798-t8-impl"
PLANNED_REVIEWER = "dia-f798-t8-rev"


# --------------------------------------------------------------------------- #
# Real git
# --------------------------------------------------------------------------- #


def git(root, *args, check=True):
    done = subprocess.run(
        ["git", "-C", str(root), *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    if check and done.returncode != 0:
        raise AssertionError(f"git {' '.join(args)} failed: {done.stderr.strip()}")
    return done.stdout.strip() if check else done


def _identity(root):
    git(root, "config", "user.email", "t8@example.invalid")
    git(root, "config", "user.name", "t8")
    git(root, "config", "core.autocrlf", "false")


def commit(root, rel, text, message):
    path = Path(root) / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")
    git(root, "add", rel)
    git(root, "commit", "-q", "-m", message)
    return git(root, "rev-parse", "HEAD")


class Client:
    """The reservation ref, issues and Status in memory; the Feature branch is a real push
    into the bare ``origin``. Every write is logged in `writes`."""

    def __init__(self, origin: Path, coord: Path):
        self.origin, self.coord = origin, coord
        self.refs: dict = {}
        self.blobs: dict = {}
        self.status: dict = {TASK: "In Progress"}
        self.writes: list = []
        self._n = 0
        self._comment = 7000

    def create_blob(self, content):
        self._n += 1
        sha = f"{self._n:040x}"
        self.blobs[sha] = content
        return sha

    def create_ref(self, ref, sha):
        if ref in self.refs:
            raise dia_gh.RefExistsError(ref)
        self.writes.append(("create_ref", ref))
        self.refs[ref] = sha

    def read_ref(self, ref):
        return self.refs.get(ref)

    def read_blob(self, sha):
        return self.blobs[sha]

    def delete_ref(self, ref):
        self.writes.append(("delete_ref", ref))
        self.refs.pop(ref, None)

    def matching_refs(self, prefix):
        return [{"ref": ref} for ref in self.refs if ref.startswith(prefix)]

    def cas_update_ref(self, ref, sha, expected):
        self.writes.append(("cas_update_ref", ref))
        if ref.startswith("refs/heads/"):
            done = git(
                self.coord,
                "push",
                "-q",
                "origin",
                f"{sha}:{ref}",
                f"--force-with-lease={ref}:{expected}",
                check=False,
            )
            if done.returncode != 0:
                raise dia_gh.RefCasError(done.stderr.strip())
            return
        if self.refs.get(ref) != expected:
            raise dia_gh.RefCasError(ref)
        self.refs[ref] = sha

    def read_branch_oid(self, branch):
        done = git(self.origin, "rev-parse", "--verify", f"refs/heads/{branch}", check=False)
        return done.stdout.strip() if done.returncode == 0 else None

    def set_status(self, n, expected_current, new_status):
        if self.status.get(n) != expected_current:
            raise dia_gh.DiaGhError(f"#{n} is {self.status.get(n)!r}")
        self.writes.append(("set_status", n, new_status))
        self.status[n] = new_status

    def comment_on_issue(self, n, body):
        self._comment += 1
        self.writes.append(("comment", n))
        return self._comment


class World:
    """``origin`` (bare), ``coord`` (the coordinator's Feature worktree) and one lane."""

    def __init__(self, tmp: Path):
        self.tmp = tmp
        self.origin = tmp / "origin.git"
        self.coord = tmp / "coord"
        self.lane_dir = tmp / "lanes" / "t8"
        git(tmp, "init", "-q", "--bare", "-b", FEATURE_BRANCH, str(self.origin))
        self.coord.mkdir()
        git(self.coord, "init", "-q", "-b", FEATURE_BRANCH)
        _identity(self.coord)
        self.base = commit(self.coord, "pkg/core.py", "X = 1\n", "base")
        git(self.coord, "remote", "add", "origin", str(self.origin))
        git(self.coord, "push", "-q", "origin", f"{FEATURE_BRANCH}:{FEATURE_BRANCH}")
        self.client = Client(self.origin, self.coord)

    def lane(self, reviewer=PLANNED_REVIEWER):
        return dl.build_lane(
            task=TASK,
            task_key=KEY,
            implementation_agent_id=IMPLEMENTER,
            worktree=str(self.lane_dir),
            task_branch=TASK_BRANCH,
            base_revision=self.base,
            reviewer_agent_id=reviewer,
        )

    def acquire(self, reviewer=PLANNED_REVIEWER):
        out = dl.acquire(
            self.client,
            feature=FEATURE,
            record=dl.build_reservation_record(
                feature=FEATURE,
                coordinator_id=COORDINATOR,
                session_id=SESSION,
                owner="example-po",
                acquired_at="audit-only",
                authorized_max_parallel_tasks=1,
                lane=self.lane(reviewer),
            ),
        )
        return out["record"], out["oid"]

    def create_worktree(self):
        git(self.coord, "worktree", "add", "-q", "-b", TASK_BRANCH, str(self.lane_dir), self.base)
        _identity(self.lane_dir)

    def capabilities(self):
        """What the coordinator observes at step 1 (nothing is assumed)."""
        return {
            "subagent_capability": True,
            "worktree_created": (self.lane_dir / ".git").exists(),
            "agent_identities_recorded": True,
            "active_reservation_count": dl.active_reservation_count(self.client, FEATURE),
            "roles_distinct": True,
            "fresh_reviewer_available": True,
            "evidence_reconstructed": True,
        }

    def feature_head(self):
        return self.client.read_branch_oid(FEATURE_BRANCH)

    def coord_state(self):
        """Everything a merge, even one undone afterwards, would change locally."""
        return (
            git(self.coord, "rev-parse", "HEAD"),
            git(self.coord, "reflog", "--format=%H %gs"),
            git(self.coord, "status", "--porcelain"),
            (self.coord / ".git" / "MERGE_HEAD").exists(),
        )


def _review_body(revision, reviewer):
    payload = {
        "v": 1,
        "feature": FEATURE,
        "task": TASK,
        "taskKey": KEY,
        "reviewedRevision": revision,
        "scope": "full",
        "basis": {"priorReviewComment": None, "deltaFrom": None},
        "verdict": "PASS",
        "findings": [],
        "reexecuted": [],
        "reviewerAgentId": reviewer,
    }
    return "Review.\n\n" + build_marker("dia-task-review", payload)


def _pass_review_and_enqueue(world, record, oid):
    """Steps 3-4 at the lane's current head: confirm the planned reviewer, post and record
    a PASS, enqueue it. Returns ``(record, oid, reviewed)``."""
    reviewed = git(world.lane_dir, "rev-parse", "HEAD")
    di.assign_reviewer(dl.lane_view(record, TASK), PLANNED_REVIEWER)
    record, oid = dl.transition(
        world.client,
        feature=FEATURE,
        record=record,
        expected_oid=oid,
        task=TASK,
        to_state="active",
        updates={"reviewerAgentId": PLANNED_REVIEWER},
    )
    body = _review_body(reviewed, PLANNED_REVIEWER)
    comment_id = world.client.comment_on_issue(TASK, body)
    outcome = di.classify_task_review(body, lane=dl.lane_view(record, TASK))
    record, oid = dl.record_review(
        world.client,
        feature=FEATURE,
        record=record,
        expected_oid=oid,
        task=TASK,
        outcome=outcome,
        comment_id=comment_id,
        contract={"feature": FEATURE, "taskKey": KEY},
    )
    record, oid = dl.enqueue(
        world.client, feature=FEATURE, record=record, expected_oid=oid, task=TASK
    )
    return record, oid, reviewed


def _integrate_as_step_6_instructs(world, record, oid):
    """Integrate as the implement skill's step 6 instructs. Before #824 the skill had the
    coordinator pass the reviewed head as `current_task_revision`, which made the gate's
    second condition compare the review with itself (R5-D3); when `integrate` still takes
    that argument, it is given exactly that."""
    kwargs = {
        "feature": FEATURE,
        "record": record,
        "expected_oid": oid,
        "task": TASK,
        "repo_root": world.coord,
        "feature_branch": FEATURE_BRANCH,
        "worker_liveness": "inactive",
    }
    if "current_task_revision" in inspect.signature(dl.integrate).parameters:
        kwargs["current_task_revision"] = dl.lane_view(record, TASK)["reviewedTaskRevision"]
    return dl.integrate(world.client, **kwargs)


@pytest.fixture
def world(tmp_path):
    return World(tmp_path)


@pytest.fixture
def reviewed_lane(world):
    """A lane started in the corrected order, one implementation commit, a recorded PASS
    review of that commit, enqueued."""
    record, oid = world.acquire()
    world.create_worktree()
    commit(world.lane_dir, "pkg/core.py", "X = 2\n", "feat: T8")
    return _pass_review_and_enqueue(world, record, oid)


# --------------------------------------------------------------------------- #
# R5-D3 — AC1: the independent real-Git regression
# --------------------------------------------------------------------------- #


def test_d3_a_commit_after_the_pass_review_makes_integrate_refuse_with_nothing_written(
    world, reviewed_lane
):
    record, oid, reviewed = reviewed_lane
    late = commit(world.lane_dir, "pkg/core.py", "X = 3\n", "a commit after the review")
    assert git(world.coord, "rev-parse", f"refs/heads/{TASK_BRANCH}") == late != reviewed

    head_before = world.feature_head()
    local_before = world.coord_state()
    writes_before = list(world.client.writes)
    reservation_before = dl.read_reservation(world.client, feature=FEATURE)

    with pytest.raises(di.IsolationError) as refused:
        _integrate_as_step_6_instructs(world, record, oid)
    assert refused.value.reason == "review-not-usable"
    assert late in str(refused.value) and reviewed in str(refused.value)

    assert world.feature_head() == head_before == world.base, "no push"
    assert world.coord_state() == local_before, "no merge, not even one undone afterwards"
    assert world.client.writes == writes_before, "no Status, reservation or other write"
    assert world.client.status[TASK] == "In Progress"
    assert dl.read_reservation(world.client, feature=FEATURE) == reservation_before
    assert git(world.coord, "rev-parse", f"refs/heads/{TASK_BRANCH}") == late, "branch kept"


def test_d3_a_tip_equal_to_the_reviewed_revision_integrates(world, reviewed_lane):
    record, oid, reviewed = reviewed_lane
    out = _integrate_as_step_6_instructs(world, record, oid)
    new = world.feature_head()
    assert out["featureHead"] == new != world.base
    assert git(world.coord, "rev-list", "--parents", "-n", "1", new).split()[1:] == [
        world.base,
        reviewed,
    ]
    assert git(world.coord, "rev-parse", f"{new}^{{tree}}") == git(
        world.coord, "rev-parse", f"{reviewed}^{{tree}}"
    )
    assert world.client.status[TASK] == "Review"
    assert out["record"] is None and dl.read_reservation(world.client, feature=FEATURE) == (
        None,
        None,
    )


def test_d3_a_missing_task_branch_is_refused_before_any_write(world, reviewed_lane):
    record, oid, _reviewed = reviewed_lane
    git(world.coord, "worktree", "remove", "--force", str(world.lane_dir))
    git(world.coord, "branch", "-q", "-D", TASK_BRANCH)
    writes_before, local_before = list(world.client.writes), world.coord_state()
    with pytest.raises(di.IsolationError) as refused:
        _integrate_as_step_6_instructs(world, record, oid)
    assert refused.value.reason == "review-not-usable"
    assert world.client.writes == writes_before and world.coord_state() == local_before
    assert world.feature_head() == world.base


def test_d3_integrate_takes_no_caller_supplied_task_revision():
    params = inspect.signature(dl.integrate).parameters
    assert "current_task_revision" not in params, (
        "integrate must observe the task branch itself; a caller-supplied revision lets the "
        "coordinator compare the review with itself (R5-D3)"
    )


# --------------------------------------------------------------------------- #
# R5-D1 / R5-D2 — AC2: the corrected lane-start order passes both gates
# --------------------------------------------------------------------------- #


def test_d1_d2_the_corrected_lane_start_order_passes_preflight_and_roles(world):
    record, _oid = world.acquire(reviewer=PLANNED_REVIEWER)
    world.create_worktree()
    assert git(world.lane_dir, "rev-parse", "HEAD") == dl.lane_view(record, TASK)["baseRevision"]
    di.assert_lane_preflight(world.capabilities(), record=record, task=TASK)
    roles = di.validate_agent_roles(dl.lane_view(record, TASK))
    assert roles == {
        "coordinatorId": COORDINATOR,
        "implementationAgentId": IMPLEMENTER,
        "reviewerAgentId": PLANNED_REVIEWER,
    }


def test_d1_the_old_order_fails_preflight_before_the_worktree_exists(world):
    record, _oid = world.acquire()
    with pytest.raises(di.IsolationError) as refused:
        di.assert_lane_preflight(world.capabilities(), record=record, task=TASK)
    assert refused.value.reason == "worktree-unavailable"


def test_d2_a_lane_born_without_a_reviewer_fails_validate_agent_roles(world):
    record, _oid = world.acquire(reviewer=None)
    with pytest.raises(di.IsolationError) as refused:
        di.validate_agent_roles(dl.lane_view(record, TASK))
    assert refused.value.reason == "agent-identity-unrecordable"


def test_d2_step_3_confirms_or_replaces_the_planned_reviewer(world):
    record, oid = world.acquire()
    world.create_worktree()
    confirmed = di.assign_reviewer(dl.lane_view(record, TASK), PLANNED_REVIEWER)
    assert confirmed["reviewerAgentId"] == PLANNED_REVIEWER
    record, oid = dl.transition(
        world.client,
        feature=FEATURE,
        record=record,
        expected_oid=oid,
        task=TASK,
        to_state="active",
        updates={"reviewerAgentId": "dia-f798-t8-rev-2"},
    )
    assert dl.lane_view(record, TASK)["reviewerAgentId"] == "dia-f798-t8-rev-2"
    di.validate_agent_roles(dl.lane_view(record, TASK))
    with pytest.raises(di.IsolationError):
        di.assign_reviewer(dl.lane_view(record, TASK), IMPLEMENTER)


# --------------------------------------------------------------------------- #
# Skill pins: D1, D2, D3 (implement)
# --------------------------------------------------------------------------- #


def _read(rel: str) -> str:
    return (ROOT / rel).read_text(encoding="utf-8")


def _flat(text: str) -> str:
    return " ".join(text.split())


IMPLEMENT = "skills/implement/SKILL.md"


def _loop_step(n: int) -> str:
    text = _read(IMPLEMENT)
    loop = text[text.index("### Per-task loop") : text.index("### Scheduling")]
    start = loop.index(f"\n{n}. **")
    end = loop.find(f"\n{n + 1}. **", start + 1)
    return _flat(loop[start : end if end != -1 else len(loop)])


def test_d1_skill_creates_the_worktree_before_the_lane_preflight():
    step = _loop_step(1)
    assert "git worktree add" in step and "dia_implement.assert_lane_preflight(" in step
    assert step.index("git worktree add") < step.index("dia_implement.assert_lane_preflight(")
    assert step.index("git worktree add") < step.index("dia_implement.validate_agent_roles(")


def test_d2_skill_builds_the_lane_with_its_planned_reviewer():
    text = _read(IMPLEMENT)
    lanes = _flat(text[text.index("### The reservation and lanes") : text.index("### Admission")])
    assert "reviewer_agent_id=<planned reviewer id>" in lanes
    step3 = _loop_step(3)
    assert "planned reviewer" in step3
    assert "confirm" in step3 and "replace" in step3


def test_d3_skill_step_6_no_longer_passes_the_reviewed_head():
    step6 = _loop_step(6)
    assert "current_task_revision" not in step6
    assert "reviewed head" not in step6
    assert "refs/heads/<taskBranch>" in step6 and "reviewedTaskRevision" in step6


def test_d3_integrate_docstring_states_it_reads_the_task_branch():
    doc = _flat(dl.integrate.__doc__ or "")
    assert "refs/heads/<taskBranch>" in doc


# --------------------------------------------------------------------------- #
# Text pins: F4, F5, F6, F7, F8, F10
# --------------------------------------------------------------------------- #

OPERATING_PAGE = "skills/_shared/r4-operating-mode.md"


def test_f4_the_forecast_stop_decision_protocol_is_defined():
    page = _flat(_read(OPERATING_PAGE))
    m = re.search(r"\*\*Forecast-stop decision\.\*\*(.*?)(?=\*\*|$)", page)
    assert m, "the operating page has no forecast-stop decision protocol"
    protocol = m.group(1)
    for token in (
        "Feature issue",  # the form: where the stop is reported and decided
        "human owner",
        "ledger",  # the durable record
        "forecast decision",
        "resumed",  # how a resumed Implement treats later integrations
        "later integration",
        "accepted forecast",
        "scope-change.md",
    ):
        assert token in protocol, token
    assert "no new" in protocol and "gate" in protocol
    # Review F1 (#824 comment 6108907363): an accepted forecast below P90 never switches off
    # the P4 / kernel stop on reaching the approved P90, and compute and elapsed are accepted
    # (and checked) separately.
    assert "first reaches the approved P90" in protocol
    assert "only when the forecast exceeds the accepted forecast" not in protocol
    assert "accepted forecast for agent compute and for elapsed time" in protocol
    assert "both accepted forecasts" in protocol
    step7 = _loop_step(7)
    assert "Forecast-stop decision" in step7 and "forecast decision" in step7


def test_f5_the_tech_spec_template_names_no_retired_gate():
    text = _read("Docs/templates/tech-spec.md")
    assert "PRD-review" not in text
    assert not re.search(r"`tech-spec`\s+`dia-decision`", text)
    assert "Based on the approved PRD" not in text and "frozen PRD revision" not in text
    assert "planning `dia-decision`" in _flat(text)


def test_f6_feature_define_step_8_has_no_stale_w1_note():
    text = _read("skills/feature-define/SKILL.md")
    assert "W1" not in text
    assert "does not exist" not in _flat(text[text.index("\n8. ") : text.index("\n9. ")])


def test_f7_windows_uses_py_3():
    for rel in (OPERATING_PAGE, "CLAUDE.md"):
        if not (ROOT / rel).is_file():  # an adopting project may carry no CLAUDE.md
            continue
        flat = _flat(_read(rel))
        assert "py -3" in flat and "Windows" in flat, rel


@pytest.mark.parametrize("skill", ["feature-define", "tech-spec", "task-plan"])
def test_f8_planning_skills_tell_subagents_to_use_absolute_paths(skill):
    flat = _flat(_read(f"skills/{skill}/SKILL.md"))
    assert "subagent" in flat and "absolute paths" in flat, skill


def test_f10_verify_step_2_states_the_actual_activation_rule():
    text = _read("skills/verify/SKILL.md")
    start = text.index("\n2. **Feature-close integration")
    step2 = _flat(text[start : text.index("\n3. **", start)])
    assert "dia_r4.close_required(" in step2
    for token in ("High-Risk", "parallel", "integration.pattern", "journeys", "heavy"):
        assert token in step2, token
    assert "always for High-Risk and whenever a task ran in parallel" not in step2
