"""F431-T1 (#432) — the closed `dia-mode` Feature-mode vocabulary, widened from
`{fast-fix}` to `{fast-fix, release-derived}` under inv#74.

Covers matrix rows T1-M1…T1-M7 and acceptance criteria 1–8 of F431-T1.

Everything here is behavioural: markers are built and parsed through the real
`dia_definition` helpers, predicates are called, `validate_workflow.run_checks`
is run against the REAL repository (and proven non-vacuous by monkeypatching the
production helper it exercises), and the standalone traversal is pinned to the
gates it must visit.

The frozen byte-identity and differential-against-the-base assertions this suite
used to carry are removed by Feature #443 (NR-7): they compared the worktree — or
a module loaded out of it — against a blob at a pinned historical revision, so
they expired whenever a later sibling task landed. Every remaining assertion
reads the CURRENT tree or exercises the CURRENT code.
"""

from __future__ import annotations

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

LEAN_SPEC_REL = "Docs/governance/dia-workflow-lean-technical-spec.md"
IMPLEMENT_SKILL_REL = "skills/implement/SKILL.md"

# The two — and only two — values the widened vocabulary admits.
ACCEPTED_MODES = ("fast-fix", "release-derived")
#: #798 (PO item 15): the Fast-Fix lane is retired. `fast-fix` is still READ, so history stays
#: readable, but only `release-derived` is ever WRITTEN.
WRITTEN_MODES = ("release-derived",)

# Values that must stay rejected on BOTH write and read. Includes near-misses
# (case, whitespace, prefixes) and non-string shapes.
REJECTED_STRING_MODES = (
    "slow-fix",
    "standard",
    "high-risk",
    "derived",
    "release",
    "fast",
    "releasederived",
    "release_derived",
    "Release-Derived",
    "FAST-FIX",
    "release-derived ",
    " release-derived",
    "fast-fix ",
    "",
)


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------


def _worktree(rel_path: str) -> str:
    """The file's current working-copy content, normalised to LF."""
    return (ROOT / rel_path).read_bytes().decode("utf-8").replace("\r\n", "\n")


def _mode_body(literal: str) -> str:
    """A Feature issue body carrying exactly one raw `dia-mode` block."""
    return f"Bounded requirements here.\n\n```dia-mode\n{literal}\n```\n"


def _json_literal(value) -> str:
    import json

    return json.dumps(value)


# ---------------------------------------------------------------------------
# T1-M1 — FR-1: the mode enum is widened and the set stays CLOSED (AC1)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("mode", WRITTEN_MODES)
def test_m1_the_written_mode_round_trips(mode):
    body = f"Feature body.\n\n{dd.build_dia_mode_block(mode)}\n"
    assert dd.extract_dia_mode(body) == {"v": 1, "mode": mode}


def test_m1_release_derived_is_the_default_written_mode_and_fast_fix_is_never_written():
    assert dd.extract_dia_mode(dd.build_dia_mode_block()) == {"v": 1, "mode": "release-derived"}
    with pytest.raises(dd.DefinitionError):
        dd.build_dia_mode_block("fast-fix")
    assert dd.extract_dia_mode(_mode_body('{"v":1,"mode":"fast-fix"}')) == {
        "v": 1,
        "mode": "fast-fix",
    }


@pytest.mark.parametrize("mode", REJECTED_STRING_MODES)
def test_m1_unknown_mode_rejected_on_write(mode):
    with pytest.raises(dd.DefinitionError):
        dd.build_dia_mode_block(mode)


@pytest.mark.parametrize("mode", REJECTED_STRING_MODES)
def test_m1_unknown_mode_rejected_on_read(mode):
    body = _mode_body(f'{{"v":1,"mode":{_json_literal(mode)}}}')
    with pytest.raises(dd.DefinitionError):
        dd.extract_dia_mode(body)


@pytest.mark.parametrize("value", [None, 1, True, [], {}, ["release-derived"]])
def test_m1_non_string_mode_rejected_on_write(value):
    with pytest.raises(dd.DefinitionError):
        dd.build_dia_mode_block(value)


@pytest.mark.parametrize("value", [None, 2, [], {}, ["release-derived"]])
def test_m1_non_string_mode_rejected_on_read(value):
    body = _mode_body(f'{{"v":1,"mode":{_json_literal(value)}}}')
    with pytest.raises(dd.DefinitionError):
        dd.extract_dia_mode(body)


def test_m1_accepted_set_is_exactly_two_values():
    """Behavioural closed-set sweep: across the whole candidate corpus, exactly
    `fast-fix` and `release-derived` survive the read guard, and only
    `release-derived` the write guard (#798)."""
    corpus = list(ACCEPTED_MODES) + list(REJECTED_STRING_MODES)
    accepted_on_write = set()
    accepted_on_read = set()
    for mode in corpus:
        try:
            dd.build_dia_mode_block(mode)
            accepted_on_write.add(mode)
        except dd.DefinitionError:
            pass
        try:
            dd.extract_dia_mode(_mode_body(f'{{"v":1,"mode":{_json_literal(mode)}}}'))
            accepted_on_read.add(mode)
        except dd.DefinitionError:
            pass
    assert accepted_on_write == set(WRITTEN_MODES)
    assert accepted_on_read == set(ACCEPTED_MODES)


@pytest.mark.parametrize("mode", WRITTEN_MODES)
def test_m1_marker_shape_is_unchanged(mode):
    """The wire shape stays `{"v":1,"mode":<value>}` — only the value set widened."""
    assert dd.build_dia_mode_block(mode) == f'```dia-mode\n{{"v": 1, "mode": "{mode}"}}\n```'


# ---------------------------------------------------------------------------
# T1-M2 — FR-1: malformed / ambiguous markers still fail closed (AC2)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "literal",
    [
        '{"v":1,"mode":"release-derived","extra":true}',  # wrong key set
        '{"v":2,"mode":"release-derived"}',  # wrong v
        '{"v":1}',  # missing mode
        '{"mode":"release-derived"}',  # missing v
        '{"v":1,"mode":"release-derived","v2":1}',  # extra key
        '["release-derived"]',  # not an object
        "{not json",  # not JSON
    ],
)
def test_m2_malformed_marker_fails_closed(literal):
    with pytest.raises(dd.DefinitionError):
        dd.extract_dia_mode(_mode_body(literal))


@pytest.mark.parametrize(
    "first,second",
    [
        ("release-derived", "release-derived"),
        ("fast-fix", "release-derived"),
        ("release-derived", "fast-fix"),
    ],
)
def test_m2_two_dia_mode_blocks_are_ambiguous(first, second):
    body = (
        f'```dia-mode\n{{"v":1,"mode":"{first}"}}\n```\n\n'
        f'```dia-mode\n{{"v":1,"mode":"{second}"}}\n```'
    )
    with pytest.raises(dd.DefinitionError):
        dd.extract_dia_mode(body)


# ---------------------------------------------------------------------------
# T1-M3 — FR-18: Fast-Fix detection is untouched; the predicate is a SIBLING (AC3)
# ---------------------------------------------------------------------------


def test_m3_sibling_predicate_exists():
    predicate = getattr(di, "is_release_derived_mode", None)
    assert predicate is not None, "dia_implement.is_release_derived_mode is missing"
    assert callable(predicate)


def test_m3_is_release_derived_mode_matches_only_the_exact_shape():
    predicate = getattr(di, "is_release_derived_mode", None)
    assert predicate is not None, "dia_implement.is_release_derived_mode is missing"
    assert predicate({"v": 1, "mode": "release-derived"}) is True
    assert predicate(None) is False
    assert predicate({}) is False
    assert predicate({"v": 1, "mode": "fast-fix"}) is False
    assert predicate({"v": 1, "mode": "something-else"}) is False


def test_m3_the_two_predicates_are_distinct_and_mutually_exclusive():
    predicate = getattr(di, "is_release_derived_mode", None)
    assert predicate is not None, "dia_implement.is_release_derived_mode is missing"
    assert not hasattr(di, "is_fast_fix_mode"), "the Fast-Fix predicate is retired (#798)"
    for mode in ACCEPTED_MODES:
        marker = dd.extract_dia_mode(_mode_body(f'{{"v":1,"mode":"{mode}"}}'))
        assert predicate(marker) is (mode == "release-derived")


# ---------------------------------------------------------------------------
# T1-M4 — FR-2: no heuristic mode selection (AC4)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "body",
    [
        "Standard Feature issue, no marker at all.",
        "This Feature is release-derived in spirit but carries no marker.",
        '```dia-derived\n{"v":1}\n```',  # a DIFFERENT tag is not a mode marker
        "",
    ],
)
def test_m4_absent_marker_is_none_never_inferred(body):
    assert dd.extract_dia_mode(body) is None


def test_m4_absent_marker_is_not_release_derived():
    predicate = getattr(di, "is_release_derived_mode", None)
    assert predicate is not None, "dia_implement.is_release_derived_mode is missing"
    assert predicate(dd.extract_dia_mode("No marker here.")) is False


def test_m4_no_marker_no_prd_resolves_standalone_incomplete():
    action = di.resolve_next_action({"feature": 431, "prd_present": False})
    assert action["kind"] == "claude-command"
    assert action["text"] == "Define feature (no PRD yet for #431)"
    assert "release-derived" not in action["text"]


def test_m4_no_marker_missing_tech_spec_resolves_standalone_incomplete():
    action = di.resolve_next_action(
        {
            "feature": 431,
            "prd_present": True,
            "prd_gate": "accepted",
            "spec_present": False,
        }
    )
    assert action["kind"] == "claude-command"
    assert action["text"] == "Write tech spec for #431"
    assert "release-derived" not in action["text"]


# ---------------------------------------------------------------------------
# T1-M5 — S7: the Fast-Fix conversion guard can never yield release-derived
#             (AC5, AC6)
# ---------------------------------------------------------------------------


def _lean_spec_section_2_8(text: str) -> str:
    start = text.index("### 2.8 Fast-Fix contract (executable)")
    end = text.index("\n---\n", start)
    return text[start:end]


def _conversion_guard_item(section: str) -> str:
    match = re.search(r"^5\. \*\*Conversion guard:.*$", section, re.MULTILINE)
    assert match, "lean spec §2.8 no longer has a numbered `Conversion guard` item"
    return match.group(0)


def test_m5_conversion_guard_names_standard_high_risk_as_the_only_destination():
    guard = _conversion_guard_item(_lean_spec_section_2_8(_worktree(LEAN_SPEC_REL)))
    assert "only" in guard.lower(), guard
    assert "Standard" in guard and "High-Risk" in guard, guard


def test_m5_conversion_guard_forbids_replacing_the_marker_with_release_derived():
    guard = _conversion_guard_item(_lean_spec_section_2_8(_worktree(LEAN_SPEC_REL)))
    assert "release-derived" in guard, (
        "lean spec §2.8's conversion guard must explicitly forbid replacing the "
        "dia-mode marker with `release-derived`; got: " + guard
    )
    assert "never" in guard.lower(), guard


def test_m5_conversion_guard_no_longer_admits_an_unqualified_replace():
    guard = _conversion_guard_item(_lean_spec_section_2_8(_worktree(LEAN_SPEC_REL)))
    assert "remove/replace the `dia-mode` marker" not in guard, (
        "the unqualified `remove/replace` wording still syntactically admits "
        "`release-derived` under the widened enum: " + guard
    )


def _codes(failures: list[str]) -> set[str]:
    return {m.group(0) for f in failures for m in [re.match(r"\[[\w/]+\]", f)] if m}


def test_m6_real_repository_still_passes_validate_workflow():
    assert vw.run_checks() == []


def test_m6_validator_main_returns_zero(capsys):
    assert vw.main() == 0
    assert "PASSED" in capsys.readouterr().out


def test_m6_exactly_seven_installed_skills_each_disable_model_invocation():
    assert len(inst.SKILLS) == 7
    assert inst.SKILLS == vw.SEVEN_LEAN
    for name in inst.SKILLS:
        text = (ROOT / "skills" / name / "SKILL.md").read_text(encoding="utf-8")
        assert "disable-model-invocation: true" in text, name


def test_m6_check_is_behavioural_write_guard(monkeypatch):
    """Non-vacuity: if `build_dia_mode_block` stops rejecting unknown modes, the
    validator must report a [13] failure. A keyword-presence check could not
    detect this, so this proves the guard imports and CALLS the real helper."""
    monkeypatch.setattr(
        dd, "build_dia_mode_block", lambda mode=dd.FAST_FIX_MODE: f"```dia-mode\n{mode}\n```"
    )
    assert "[13]" in _codes(vw.run_checks())


def test_m6_check_is_behavioural_read_guard(monkeypatch):
    """Non-vacuity: an `extract_dia_mode` that accepts an unknown mode must be
    caught by the validator."""
    monkeypatch.setattr(dd, "extract_dia_mode", lambda body: {"v": 1, "mode": "slow-fix"})
    assert "[13]" in _codes(vw.run_checks())


def test_m6_check_catches_a_missing_sibling_predicate(monkeypatch):
    """Non-vacuity: removing the sibling predicate must be a [13] failure."""
    monkeypatch.delattr(di, "is_release_derived_mode", raising=False)
    assert "[13]" in _codes(vw.run_checks())


# ---------------------------------------------------------------------------
# T1-M7 — FR-18: the standalone path is unchanged (AC7)
# ---------------------------------------------------------------------------

# The full standalone traversal: PRD -> spec -> plan -> the ONE planning review
# -> decision -> implement -> verify -> acceptance -> closure. No `dia-mode`
# marker anywhere. #443 (NR-8) collapsed the three planning gates into one,
# resolved once the task plan exists, so the traversal is shorter by two gates
# and every remaining step is unchanged.
STANDALONE_TRAVERSAL = [
    {"feature": 431, "prd_present": False},
    {"feature": 431, "prd_present": True, "spec_present": False},
    {
        "feature": 431,
        "prd_present": True,
        "spec_present": True,
        "arch_approved": True,
        "task_plan_present": False,
    },
    {
        "feature": 431,
        "prd_present": True,
        "spec_present": True,
        "arch_approved": True,
        "task_plan_present": True,
        "package_changed": True,
        "planning_package_id": "pkg1",
    },
    {
        "feature": 431,
        "prd_present": True,
        "spec_present": True,
        "arch_approved": True,
        "task_plan_present": True,
        "planning_gate": "changes-requested",
    },
    {
        "feature": 431,
        "prd_present": True,
        "spec_present": True,
        "arch_approved": True,
        "task_plan_present": True,
        "planning_gate": "accepted-not-applied",
    },
    {
        "feature": 431,
        "prd_present": True,
        "spec_present": True,
        "arch_approved": True,
        "task_plan_present": True,
        "planning_gate": "accepted",
        "tasks": [{"status": "Planning"}],
    },
    {
        "feature": 431,
        "prd_present": True,
        "spec_present": True,
        "arch_approved": True,
        "task_plan_present": True,
        "planning_gate": "accepted",
        "tasks": [{"status": "Review"}],
        "verification_done": False,
    },
    {
        "feature": 431,
        "prd_present": True,
        "spec_present": True,
        "arch_approved": True,
        "task_plan_present": True,
        "planning_gate": "accepted",
        "tasks": [{"status": "Review"}],
        "verification_done": True,
        "head": "abc",
    },
    {
        "feature": 431,
        "prd_present": True,
        "spec_present": True,
        "arch_approved": True,
        "task_plan_present": True,
        "planning_gate": "accepted",
        "tasks": [{"status": "Review"}],
        "verification_done": True,
        "merged": True,
        "closure_complete": True,
    },
]


def test_m7_standalone_traversal_visits_the_expected_gates():
    """Pins the traversal itself, so the differential test above cannot pass
    vacuously on a resolver that answers the same thing everywhere."""
    texts = [di.resolve_next_action(dict(s))["text"] for s in STANDALONE_TRAVERSAL]
    assert texts == [
        "Define feature (no PRD yet for #431)",
        "Write tech spec for #431",
        "Plan tasks for #431",
        "Review planning for #431",
        "Post a dia-decision reply for the Review planning on #431",
        "Apply the accepted Review planning suggestions for #431",
        "Implement Feature #431",
        "Verify Feature #431",
        "Final acceptance review for #431",
        "Feature complete — no workflow action remains.",
    ]


def test_m7_a_body_with_no_marker_never_reads_as_fast_fix():
    """The differential half compared the live extractor against the one loaded
    from the blob at the frozen base; #443/NR-7 removes it. The live claim — a
    body carrying no marker is not Fast-Fix, however much mode vocabulary its
    prose contains — is kept."""
    bodies = [
        "A perfectly ordinary Standard Feature issue.",
        "Mentions fast-fix and release-derived in prose only.",
        "",
        '```dia-task\n{"v":1,"key":"F431-T1"}\n```',
    ]
    for body in bodies:
        assert dd.extract_dia_mode(body) is None
