"""F431-T6 (#437) — mode-aware lifecycle reporting (FR-14). (#798: the High-Risk
architecture-approval gate of FR-19 is retired with the r4 switch; A6 has one planning stop.)

Everything behavioural here runs over the **full `feature-status` assemble →
resolve path**, never `resolve_next_action` in isolation: a fake read-only
`dia_gh`-shaped client feeds the production assembler
`dia_implement.build_status_snapshot`, the Feature mode is resolved through the
**existing** `dia_definition.extract_dia_mode` contract (the one the skill
document names — asserted, not assumed), and the real resolver consumes the
resulting snapshot.

`resolve_next_action` stays a PURE function over that caller-supplied snapshot:
the mode arrives in the snapshot like every other gate field and is never
discovered inside the resolver.

The frozen byte-identity and differential-against-the-base assertions this suite
used to carry are removed by Feature #443 (NR-7): they compared the worktree — or
a resolver loaded out of it — against a blob at a pinned historical revision, so
they expired whenever a later sibling task landed. Every remaining assertion
reads the CURRENT tree or exercises the CURRENT code.
"""

from __future__ import annotations

import ast
import copy
import re
import sys
from pathlib import Path

import pytest

GOV_DIR = Path(__file__).resolve().parents[1]
ROOT = GOV_DIR.parents[1]
sys.path.insert(0, str(GOV_DIR))

import dia_definition as dd  # noqa: E402
import dia_implement as di  # noqa: E402
import install_skills as inst  # noqa: E402
import validate_workflow as vw  # noqa: E402

FEATURE = 431
HEAD_BRANCH = "feature/release-derived-feature-mode"

IMPLEMENT_REL = "scripts/governance/dia_implement.py"
SKILL_REL = "skills/feature-status/SKILL.md"

#: The single mode contract. Named here once so that the harness, the static
#: skill assertions and the anti-second-parser scan all speak about the same
#: helper (FR-2 / critical contract 5).
MODE_CONTRACT = "dia_definition.extract_dia_mode"


STATUSES = [
    "Backlog",
    "Planning",
    "Ready",
    "In Progress",
    "Review",
    "Blocked",
    "Ready to Merge",
    "Done",
]


# ---------------------------------------------------------------------------
# repository helpers
# ---------------------------------------------------------------------------


def _worktree(rel_path: str) -> str:
    path = ROOT / rel_path
    assert path.is_file(), f"missing file: {rel_path}"
    return path.read_bytes().decode("utf-8").replace("\r\n", "\n")


def _skill_text() -> str:
    return _worktree(SKILL_REL)


def _function_source(text: str, name: str) -> str:
    for node in ast.parse(text).body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == name:
            return ast.get_source_segment(text, node)
    raise AssertionError(f"no top-level function {name!r} found")


def _resolver_statements(text: str) -> list:
    """The top-level statement list of `resolve_next_action`, in order."""
    for node in ast.parse(text).body:
        if isinstance(node, ast.FunctionDef) and node.name == "resolve_next_action":
            return list(node.body)
    raise AssertionError("resolve_next_action is missing from dia_implement.py")


def _branch_index(text: str, field: str) -> int:
    """Index of the top-level `if` in `resolve_next_action` whose test reads
    `field` from the snapshot — the gate's POSITION in the precedence order."""
    for index, stmt in enumerate(_resolver_statements(text)):
        if isinstance(stmt, ast.If) and field in (ast.get_source_segment(text, stmt.test) or ""):
            return index
    raise AssertionError(f"no top-level branch on {field!r} in resolve_next_action")


# ---------------------------------------------------------------------------
# the read-only `dia_gh`-shaped client and the documented assembly path
# ---------------------------------------------------------------------------


class MutatingClientError(AssertionError):
    """Raised if the documented assembly path touches a mutating client call."""


class _StatusClient:
    """A read-only stand-in for `dia_gh.DiaGh` exposing exactly the methods the
    `feature-status` skill is allowed to call. Every mutator raises."""

    MUTATORS = (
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
        "assign",
        "write_ref",
    )

    def __init__(self, body: str = "", tasks=None, feature_status="Planning", pr=None):
        self.config = {"statuses": STATUSES}
        self._body = body
        self._tasks = dict(tasks or {})
        self._feature_status = feature_status
        self._pr = pr
        self.calls: list[str] = []

    def __getattr__(self, name):  # only reached for undefined attributes
        if name in _StatusClient.MUTATORS:
            raise MutatingClientError(f"feature-status assembly called mutator {name!r}")
        raise AttributeError(name)

    def read_issue(self, n):
        self.calls.append("read_issue")
        return {"number": n, "body": self._body, "state": "OPEN", "label_names": []}

    def list_sub_issue_states(self, feature):
        self.calls.append("list_sub_issue_states")
        return [{"number": n} for n in self._tasks]

    def read_field_value(self, n, field):
        self.calls.append("read_field_value")
        return self._tasks[n] if n in self._tasks else self._feature_status

    def read_dependency_edges(self, feature):
        self.calls.append("read_dependency_edges")
        return []

    def find_feature_pr(self, head_branch):
        self.calls.append("find_feature_pr")
        return 999 if self._pr else None

    def read_pr(self, number):
        self.calls.append("read_pr")
        return self._pr


def _mode_helper():
    """The mode helper resolved by the NAME the single mode contract gives."""
    module_name, attr = MODE_CONTRACT.split(".")
    assert module_name == "dia_definition"
    fn = getattr(dd, attr, None)
    assert callable(fn), f"{MODE_CONTRACT} is missing"
    return fn


def assemble(client, gates, feature=FEATURE, head_branch=HEAD_BRANCH):
    """The `feature-status` skill's documented **read-only** snapshot assembly,
    executed: the production assembler for the live fields, plus the documented
    overlay — the Feature mode resolved through the single mode contract from
    the issue body, and every planning-gate field the skill lists (the
    architecture-approval state included, never omitted)."""
    dia_mode = _mode_helper()(client.read_issue(feature).get("body") or "")
    overlay = dict(gates)
    overlay["dia_mode"] = dia_mode
    return di.build_status_snapshot(client, feature, head_branch, gates=overlay)


def assemble_and_resolve(client, gates, feature=FEATURE, head_branch=HEAD_BRANCH):
    snapshot = assemble(client, gates, feature=feature, head_branch=head_branch)
    return snapshot, di.resolve_next_action(snapshot)


def _gates(**overrides):
    """The planning-gate overlay `feature-status` supplies. `arch_approved` is
    ALWAYS present: the resolver defaults an omitted value to satisfied, so
    omitting it would silently skip the High-Risk gate (FR-19 / S9)."""
    gates = {
        "corruption": None,
        "scope_blocked": False,
        "prd_present": True,
        "spec_present": True,
        "arch_approved": True,
        "task_plan_present": True,
        "planning_gate": "accepted",
        "package_changed": False,
        "verification_done": True,
        "final_acceptance": None,
        "ci": "green",
    }
    gates.update(overrides)
    return gates


def _derived_gates(**overrides):
    """The overlay `feature-status` assembles for a Release-derived Feature: no
    Feature-local `PRD.md` (FR-5), which is legitimate rather than a gap (NR-9).
    There is still exactly ONE planning gate — the same one every Feature has —
    and the mode difference is carried entirely by the package id's PRD slot,
    which is the literal `"none"`. Everything else, the architecture-approval
    state included, is supplied exactly as for a standalone Feature."""
    return _gates(prd_present=False, **overrides)


def _body(mode: str | None) -> str:
    """A Feature issue body carrying the `dia-mode` marker for `mode`, or none."""
    if mode is None:
        return "An ordinary Standard/High-Risk Feature issue body.\n"
    return f"Feature body.\n\n{dd.build_dia_mode_block(mode)}\n"


def _derived_client(**kw):
    return _StatusClient(body=_body("release-derived"), **kw)


def _standalone_client(**kw):
    return _StatusClient(body=_body(None), **kw)


MISSING_PRD_ACTION = f"Define feature (no PRD yet for #{FEATURE})"
WRITE_TECH_SPEC_ACTION = f"Write tech spec for #{FEATURE}"
PLAN_TASKS_ACTION = f"Plan tasks for #{FEATURE}"


# ===========================================================================
# T6-M1 — FR-14: a Release-derived Feature is never told its PRD is missing
# (AC1, AC4)
# ===========================================================================


def test_m1_release_derived_without_a_feature_local_prd_is_never_told_the_prd_is_missing():
    """The whole point of FR-14: a Release-derived Feature has no Feature-local
    `PRD.md` by design (FR-5), so reporting one missing is a false action."""
    snapshot, action = assemble_and_resolve(_derived_client(), _derived_gates())
    assert action["text"] != MISSING_PRD_ACTION
    assert "no PRD yet" not in action["text"]
    # ... and no retired per-document review command can be reported either:
    # #443 (NR-8) left exactly one planning gate, whose package id carries the
    # literal `"none"` in the PRD slot for this mode (NR-9).
    for retired in ("Review PRD", "Review technical specification", "Review task plan"):
        assert retired not in action["text"], action


def test_m1_release_derived_with_no_prd_reaches_the_next_real_gate():
    """Skipping the PRD branch must land on the NEXT genuine action, not on a
    vacuous 'nothing to do' — here the outstanding task plan. (#798: the separate
    High-Risk architecture stop is retired; A6 has one planning stop.)"""
    _, action = assemble_and_resolve(
        _derived_client(),
        _derived_gates(task_plan_present=False),
    )
    assert action["kind"] == "claude-command"
    assert action["text"] == PLAN_TASKS_ACTION


def test_m1_standalone_without_a_prd_still_reports_the_missing_prd():
    """FR-18 guard: the no-marker path is untouched."""
    _, action = assemble_and_resolve(
        _standalone_client(), _gates(prd_present=False)
    )
    assert action["kind"] == "claude-command"
    assert action["text"] == MISSING_PRD_ACTION


# ===========================================================================
# T6-M2 — FR-14: a missing derived profile is ACTIONABLE, and is never the
# tech-spec command (AC1)
# ===========================================================================


def test_m2_release_derived_missing_profile_is_actionable_and_not_the_tech_spec_command():
    """`tech-spec` refuses a Release-derived subject (FR-5) — the profile is
    written at definition time — so `Write tech spec` would be a dead end."""
    _, action = assemble_and_resolve(
        _derived_client(),
        _derived_gates(spec_present=False, spec_gate="missing"),
    )
    assert action["kind"] == "claude-command"
    assert WRITE_TECH_SPEC_ACTION not in action["text"]
    assert action["text"] != MISSING_PRD_ACTION
    assert "--release-derived" in action["text"], action["text"]
    assert str(FEATURE) in action["text"]


def test_m2_release_derived_missing_profile_names_the_derived_profile():
    _, action = assemble_and_resolve(
        _derived_client(), _derived_gates(spec_present=False, spec_gate="missing")
    )
    assert "profile" in action["text"].lower(), action["text"]


def test_m2_standalone_missing_spec_still_says_write_tech_spec():
    """FR-18 guard."""
    _, action = assemble_and_resolve(
        _standalone_client(), _gates(spec_present=False, spec_gate="missing")
    )
    assert action["kind"] == "claude-command"
    assert action["text"] == WRITE_TECH_SPEC_ACTION


# ===========================================================================
# T6-M3 — S4: the mode reaches the resolver through the assembly path, via the
# single existing contract and no other (AC3, AC4)
# ===========================================================================


def test_m3_the_assembled_snapshot_carries_the_resolved_mode():
    snapshot = assemble(_derived_client(), _derived_gates())
    assert snapshot["dia_mode"] == {"v": 1, "mode": "release-derived"}


def test_m3_the_supplied_mode_changes_what_the_resolver_answers():
    """Non-vacuity for the whole seam: the ONLY difference between these two
    snapshots is the mode the assembler supplied, and it must change the
    answer — otherwise the resolver branch is never reached and FR-14 is not
    delivered."""
    gates = _derived_gates(task_plan_present=False)
    with_mode = assemble(_derived_client(), gates)
    without_mode = {k: v for k, v in with_mode.items() if k != "dia_mode"}
    assert di.resolve_next_action(with_mode) != di.resolve_next_action(without_mode)
    assert di.resolve_next_action(without_mode)["text"] == MISSING_PRD_ACTION
    assert di.resolve_next_action(with_mode)["text"] == PLAN_TASKS_ACTION


def test_m3_the_skill_names_the_single_existing_mode_contract():
    text = _skill_text()
    named = sorted(set(re.findall(r"dia_definition\.([A-Za-z_][A-Za-z0-9_]*)", text)))
    # `compute_planning_package_id` is the one planning gate's bound value
    # (#443, NR-8); the MODE must still come from `extract_dia_mode` alone.
    assert named == ["compute_planning_package_id", "extract_dia_mode"], (
        "feature-status must resolve the Feature mode through the existing "
        f"{MODE_CONTRACT} and no other dia_definition helper beyond the planning "
        f"package id; found {named}"
    )
    assert "dia_gh.read_issue" in text, "the skill must say WHERE the mode is read from"
    assert "dia_mode" in text, "the skill must supply the resolved mode in the snapshot"
    assert "planning_gate" in text, (
        "the skill must name the ONE planning gate field it assembles — an omitted "
        "field silently takes the resolver's default"
    )


def test_m3_the_skill_forbids_a_second_parser_and_a_heuristic():
    text = _skill_text().lower()
    assert "second parser" in text, "the skill must rule out a second mode parser"
    assert "heuristic" in text, "the skill must rule out a heuristic mode"
    assert "raise" in text, "a malformed marker must be documented as raising, not guessed"


def test_m3_the_resolver_contains_no_second_parser():
    """Critical contract 1/5: the resolver is PURE — it consumes the supplied
    mode and never parses a marker, reads a body, or touches transport."""
    source = _function_source(_worktree(IMPLEMENT_REL), "resolve_next_action")
    for forbidden in ("extract_dia_mode", "dia-mode", "```", "json.", "re.search", "client"):
        assert forbidden not in source, f"resolve_next_action must not contain {forbidden!r}"
    assert "is_release_derived_mode" in source, (
        "the resolver must select the mode through the existing predicate, not by "
        "inspecting the marker inline"
    )


def test_m3_the_resolver_does_not_mutate_the_snapshot_it_is_given():
    snapshot = assemble(_derived_client(), _derived_gates(arch_approved=False))
    before = copy.deepcopy(snapshot)
    di.resolve_next_action(snapshot)
    assert snapshot == before, "resolve_next_action must stay pure over its input"


@pytest.mark.parametrize(
    "dia_mode",
    [None, {}],
)
def test_m3_only_the_validated_release_derived_marker_selects_the_derived_path(dia_mode):
    snapshot = assemble(_standalone_client(), _gates(prd_present=False))
    snapshot["dia_mode"] = dia_mode
    assert di.resolve_next_action(snapshot)["text"] == MISSING_PRD_ACTION


def test_m3_a_prose_mention_of_the_mode_is_never_inferred_as_the_mode():
    """FR-2: no heuristic. A body that TALKS about release-derived carries no
    marker and must resolve exactly like any standalone Feature."""
    client = _StatusClient(body="This Feature is release-derived in spirit but has no marker.\n")
    snapshot, action = assemble_and_resolve(client, _gates(prd_present=False))
    assert snapshot["dia_mode"] is None
    assert action["text"] == MISSING_PRD_ACTION


def test_m3_a_malformed_mode_marker_still_fails_closed_over_the_assembly_path():
    client = _StatusClient(body='Feature body.\n\n```dia-mode\n{"v":1,"mode":"release"}\n```\n')
    with pytest.raises(dd.DefinitionError):
        assemble(client, _gates())


# ===========================================================================
# T6-M4 — FR-18: the standalone assemble → resolve path is unchanged (AC5)
# ===========================================================================

#: A full no-marker traversal, expressed as gate overlays.
STANDALONE_TRAVERSAL = [
    _gates(prd_present=False),
    _gates(spec_present=False),
    _gates(task_plan_present=False),
    _gates(package_changed=True),
    _gates(planning_gate="missing"),
    _gates(planning_gate="changes-requested"),
    _gates(planning_gate="accepted-not-applied"),
    _gates(verification_done=False),
]


def test_m4_the_standalone_traversal_visits_the_expected_gates():
    """Pins the traversal so the differential above cannot pass vacuously."""
    texts = [
        di.resolve_next_action(assemble(_standalone_client(), gates))["text"]
        for gates in STANDALONE_TRAVERSAL
    ]
    assert texts == [
        MISSING_PRD_ACTION,
        WRITE_TECH_SPEC_ACTION,
        PLAN_TASKS_ACTION,
        f"Review planning for #{FEATURE}",
        f"Review planning for #{FEATURE}",
        f"Post a dia-decision reply for the Review planning on #{FEATURE}",
        f"Apply the accepted Review planning suggestions for #{FEATURE}",
        f"Verify Feature #{FEATURE}",
    ]


def test_m4_a_no_marker_snapshot_carries_no_mode():
    snapshot = assemble(_standalone_client(), _gates())
    assert snapshot["dia_mode"] is None


# ===========================================================================
# T6-M5 — FR-19 as amended by #798: the separate architecture-approval stop is
# retired (A6 has one planning stop); no architecture review type is invented
# ===========================================================================


def test_m5_release_derived_high_risk_reaches_task_planning_once_approved():
    _, action = assemble_and_resolve(
        _derived_client(),
        _derived_gates(arch_approved=True, task_plan_present=False),
    )
    assert action["kind"] == "claude-command"
    assert action["text"] == PLAN_TASKS_ACTION


def test_m5_no_new_architecture_review_type_or_envelope_was_invented():
    """Critical contract 3: the existing in-session human authorization is
    reused; no new review type, envelope or approval mechanism appears."""
    import dia_envelope as de

    assert "architecture" not in " ".join(de.REVIEW_TYPES).lower()
    assert "architecture" not in " ".join(de.PLANNING_REVIEW_TYPES).lower()
    skill = _skill_text().lower()
    assert "dia-review" not in skill and "architecture-review" not in skill


# ===========================================================================
# T6-M7 — S9: no overclaim of independent hard enforcement (AC7)
# ===========================================================================

#: Claims the code does NOT make. FR-19 is preserved-not-independently-enforced.
OVERCLAIMS = (
    "hard enforcement",
    "hard-enforced",
    "independently enforces",
    "independently enforced architecture",
    "guarantees the architecture",
    "cannot be skipped",
    "enforces the high-risk architecture",
)


@pytest.mark.parametrize("rel", [SKILL_REL, IMPLEMENT_REL])
def test_m7_no_independent_hard_enforcement_is_claimed(rel):
    text = _worktree(rel).lower()
    for claim in OVERCLAIMS:
        assert claim not in text, f"{rel} overclaims FR-19: {claim!r}"


def test_m7_the_skill_records_the_gate_as_preserved_not_independently_enforced():
    lowered = _skill_text().lower()
    assert "preserved" in lowered
    assert "not independently enforced" in lowered, (
        "FR-19's responsibility classification must be recorded honestly "
        "(tech spec S9), not implied to be hard enforcement"
    )


def test_m7_this_suite_claims_only_preservation():
    """The classification is recorded where the evidence is produced, too: this
    suite states the mechanism (a caller-supplied value that DEFAULTS to
    satisfied) and never asserts hard enforcement of it."""
    own = " ".join(Path(__file__).read_text(encoding="utf-8").lower().split())
    assert "preserved, not independently enforced" in own
    assert "not hard enforcement" in own
    assert "defaults to *satisfied*" in own


# ===========================================================================
# T6-M8 — feature-status stays strictly read-only (AC8)
# ===========================================================================


def test_m8_the_documented_assembly_path_calls_only_read_methods():
    client = _derived_client(tasks={501: "Planning"}, pr=None)
    assemble(client, _derived_gates())
    assert set(client.calls) <= {
        "read_issue",
        "list_sub_issue_states",
        "read_field_value",
        "read_dependency_edges",
        "find_feature_pr",
        "read_pr",
    }
    assert "read_issue" in client.calls, "the mode must be read from the Feature issue body"


def test_m8_the_read_only_probe_is_not_vacuous():
    client = _derived_client()
    for mutator in _StatusClient.MUTATORS:
        try:
            getattr(client, mutator)
        except MutatingClientError:
            continue
        raise AssertionError(f"probe failed to guard mutator {mutator!r}")


def test_m8_the_skill_contains_no_mutation_marker():
    text = _skill_text()
    for marker in vw.ANY_MUTATION_MARKERS:
        assert marker not in text, f"feature-status must contain no mutation; found {marker!r}"


def test_m8_validate_workflow_passes_with_no_check_nine_failure():
    failures = vw.run_checks()
    assert [f for f in failures if "[9]" in f] == []
    assert failures == []


def test_m8_the_check_nine_scan_is_not_vacuous(monkeypatch, tmp_path):
    """The check really would trip on a mutation in this skill."""
    skill_dir = tmp_path / "feature-status"
    skill_dir.mkdir()
    (skill_dir / "SKILL.md").write_text(
        _skill_text() + "\n- `dia_gh.comment_on_issue(N, ...)`\n", encoding="utf-8"
    )
    monkeypatch.setattr(vw, "SKILLS_DIR", tmp_path)
    assert any("[9]" in f for f in vw.run_checks())


def test_m8_the_installed_skill_set_is_still_exactly_seven():
    assert len(inst.SKILLS) == 7
    assert set(inst.SKILLS) == set(vw.SEVEN_LEAN)
    for name in inst.SKILLS:
        text = (ROOT / "skills" / name / "SKILL.md").read_text(encoding="utf-8")
        assert "disable-model-invocation: true" in text, name


def test_m8_the_skill_states_its_read_only_contract():
    """The frontmatter-identity half compared the live skill against the blob at
    the frozen base; #443/NR-7 removes it. The read-only contract the skill must
    STATE is a current-content claim and is kept."""
    live = _skill_text()
    assert "This skill performs NO mutation" in live
    assert "**Read-only.**" in live


def test_mark_pr_draft_is_a_listed_mutation_marker():
    """#1187: the review-only surfaces must not call `dia_gh.mark_pr_draft`."""
    assert "dia_gh.mark_pr_draft" in vw.ANY_MUTATION_MARKERS
