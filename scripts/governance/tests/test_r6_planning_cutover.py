"""F443-R6 (#460) — NR-8 / NR-9: one planning review, one final approval.

The planning surface had three review types, three human approvals, and a
freshness/lineage subsystem (`resolve_planning_freshness`,
`gather_freshness_range`, the `DIA-Review-Lineage` commit trailer and its
formatter/parser) whose job was to decide whether a document delta was still
covered by a standing review. That subsystem is a *proxy*: it never diffs the
change against the suggestions, and it cannot see task bodies at all, because
task bodies are GitHub issues rather than commits.

This suite is the behavioural contract for the replacement. One planning
package — requirements + design + task plan — has ONE identity
(`dia_definition.compute_planning_package_id`), ONE independent review bound to
that identity, and ONE human approval bound to that review's immutable comment
id. Freshness is plain equality between the reviewed package id and the package
id computed now; a package no review covered can never be approved, and no new
envelope field carries any of it.

Every assertion reads the real modules and the real repository files. Nothing
about the workflow's own history is proven here, because nothing needs to be.
"""

from __future__ import annotations

import hashlib
import inspect
import json
import re
import sys
from pathlib import Path

import pytest

GOV_DIR = Path(__file__).resolve().parents[1]
ROOT = GOV_DIR.parents[1]
PLAYBOOK_DIR = ROOT / "Docs" / "governance" / "chatgpt-playbooks"
SKILLS_DIR = ROOT / "skills"

if str(GOV_DIR) not in sys.path:
    sys.path.insert(0, str(GOV_DIR))

import dia_definition  # noqa: E402
import dia_envelope  # noqa: E402

REPO = "example-org/example-repo"
HUMAN = {"example-po"}
SUBJECT = 443

#: This suite quotes the trailer token it forbids, so it is the one file the
#: absence scan skips. Named literally — never a wildcard.
SELF = Path(__file__).name

RETIRED_REVIEW_TYPES = ("prd", "tech-spec", "task-plan")
RETIRED_PLAYBOOKS = (
    "review-prd.md",
    "review-technical-specification.md",
    "review-task-plan.md",
)


# ---------------------------------------------------------------------------
# helpers — real envelopes through the real parser/selector
# ---------------------------------------------------------------------------


def _comment(id_, body, author="chatgpt-connector", subject=SUBJECT, repo=REPO,
             created="2026-09-13T00:00:00Z", updated=None):
    return {
        "id": id_,
        "body": body,
        "author_login": author,
        "issue_url": f"https://api.github.com/repos/{repo}/issues/{subject}",
        "created_at": created,
        "updated_at": updated or created,
    }


def _fenced(tag: str, obj: dict) -> str:
    return f"prose\n\n```{tag}\n{json.dumps(obj)}\n```"


def _planning_stream(package_id: str, *, decision="accept", suggestions=None,
                     review_id=500, decision_ref=None, verdict="pass"):
    """A real (review, decision) comment pair for the single planning gate."""
    suggestions = suggestions or []
    review = {
        "v": 1,
        "reviewType": "planning",
        "subject": SUBJECT,
        "reviewedRevision": package_id,
        "verdict": verdict,
        "suggestions": suggestions,
    }
    dec = {
        "v": 1,
        "reviewCommentId": review_id if decision_ref is None else decision_ref,
        "decision": decision,
        "approvedSuggestionIds": [s["id"] for s in suggestions],
        "rejectedSuggestionIds": [],
    }
    return [
        _comment(review_id, _fenced("dia-review", review)),
        _comment(review_id + 1, _fenced("dia-decision", dec), author="example-po"),
    ]


def _read(path: Path) -> str:
    assert path.is_file(), f"missing file: {path}"
    return path.read_text(encoding="utf-8")


def _norm(text: str) -> str:
    """Lowercase, decoration-free, whitespace-collapsed comparison text, so a
    playbook may emphasise a phrase without defeating the assertion."""
    for src, dst in (("’", "'"), ("‘", "'"), ("“", '"'),
                     ("”", '"'), ("—", "-"), ("–", "-")):
        text = text.replace(src, dst)
    text = re.sub(r"[*`_]", "", text)
    return " ".join(text.lower().split())


# ---------------------------------------------------------------------------
# AC1 — the planning package id
# ---------------------------------------------------------------------------


def _package_id(*args):
    fn = getattr(dia_definition, "compute_planning_package_id", None)
    assert fn is not None, (
        "dia_definition.compute_planning_package_id must exist — it is the one "
        "identity a planning package is reviewed and approved against (AC1)"
    )
    return fn(*args)


def test_ac1_package_id_is_the_sha256_of_the_three_components_newline_joined():
    prd, spec, fingerprint = "a" * 40, "b" * 40, "c" * 64
    expected = hashlib.sha256("\n".join([prd, spec, fingerprint]).encode("utf-8")).hexdigest()
    assert _package_id(prd, spec, fingerprint) == expected


def test_ac1_package_id_is_64_hex():
    value = _package_id("a" * 40, "b" * 40, "c" * 64)
    assert re.fullmatch(r"[0-9a-f]{64}", value), value


def test_ac1_package_id_is_stable_across_calls():
    assert _package_id("a" * 40, "b" * 40, "c" * 64) == _package_id("a" * 40, "b" * 40, "c" * 64)


def test_ac1_package_id_component_order_is_fixed():
    """Swapping two components must change the identity — otherwise a spec
    approved as a PRD would carry the same id."""
    assert _package_id("x" * 40, "y" * 40, "z" * 64) != _package_id("y" * 40, "x" * 40, "z" * 64)


@pytest.mark.parametrize("absent_slot", [0, 1, 2])
def test_ac1_absent_component_is_the_literal_none(absent_slot):
    components = ["a" * 40, "b" * 40, "c" * 64]
    supplied = list(components)
    supplied[absent_slot] = None
    literal = list(components)
    literal[absent_slot] = "none"
    assert _package_id(*supplied) == _package_id(*literal)
    expected = hashlib.sha256("\n".join(literal).encode("utf-8")).hexdigest()
    assert _package_id(*supplied) == expected


def test_ac1_task_plan_component_is_the_existing_fingerprint():
    """The task-plan slot is the EXISTING `compute_task_plan_fingerprint`
    value — the package id binds task bodies precisely because no git revision
    can see them."""
    tasks = [{"n": 461, "key": "R6", "body": "acceptance criteria"}]
    edges = [[461, 460]]
    fingerprint = dia_definition.compute_task_plan_fingerprint(tasks, edges)
    assert _package_id("a" * 40, "b" * 40, fingerprint) == hashlib.sha256(
        "\n".join(["a" * 40, "b" * 40, fingerprint]).encode("utf-8")
    ).hexdigest()


def test_ac1_a_changed_task_body_changes_the_package_id():
    edges: list[list[int]] = []
    before = dia_definition.compute_task_plan_fingerprint(
        [{"n": 461, "key": "R6", "body": "original"}], edges
    )
    after = dia_definition.compute_task_plan_fingerprint(
        [{"n": 461, "key": "R6", "body": "materially changed"}], edges
    )
    assert _package_id("a" * 40, "b" * 40, before) != _package_id("a" * 40, "b" * 40, after)


# ---------------------------------------------------------------------------
# AC2 — one planning review type
# ---------------------------------------------------------------------------


def test_ac2_review_types_is_the_closed_four_element_set():
    assert dia_envelope.REVIEW_TYPES == {"planning", "task", "discovered-bugs", "final-acceptance"}


def test_ac2_planning_review_types_is_exactly_planning():
    assert dia_envelope.PLANNING_REVIEW_TYPES == {"planning"}


@pytest.mark.parametrize("retired", RETIRED_REVIEW_TYPES)
def test_ac2_a_retired_review_type_is_rejected_by_the_real_parser(retired):
    body = _fenced("dia-review", {
        "v": 1, "reviewType": retired, "subject": SUBJECT,
        "reviewedRevision": "d" * 64, "verdict": "pass", "suggestions": [],
    })
    with pytest.raises(dia_envelope.EnvelopeError, match="reviewType"):
        dia_envelope.parse_dia_review(body)


@pytest.mark.parametrize("retired", RETIRED_REVIEW_TYPES)
def test_ac2_a_retired_review_type_is_refused_by_the_gate(retired):
    with pytest.raises(ValueError):
        dia_envelope.consume_planning_decision(
            [], REPO, SUBJECT, retired, "d" * 64, HUMAN
        )


def test_ac2_a_planning_review_is_accepted_by_the_real_parser():
    review = dia_envelope.parse_dia_review(_fenced("dia-review", {
        "v": 1, "reviewType": "planning", "subject": SUBJECT,
        "reviewedRevision": "d" * 64, "verdict": "pass", "suggestions": [],
    }))
    assert review["reviewType"] == "planning"


# ---------------------------------------------------------------------------
# AC3 / R6-CC1 / R6-CC2 — the gate establishes exactly two facts
# ---------------------------------------------------------------------------


def test_ac3_gate_passes_when_the_review_covers_the_current_package():
    package_id = _package_id("a" * 40, "b" * 40, "c" * 64)
    result = dia_envelope.consume_planning_decision(
        _planning_stream(package_id), REPO, SUBJECT, "planning", package_id, HUMAN
    )
    assert result["decision"]["decision"] == "accept"
    assert result["review"]["reviewedRevision"] == package_id


def test_cc1_a_superseded_package_fails_despite_an_accepting_decision():
    """R6-CC1 — a planning package that no independent review covered can never
    be approved. The human's acceptance stands; it simply does not reach the
    package computed now."""
    reviewed = _package_id("a" * 40, "b" * 40, "c" * 64)
    current = _package_id("a" * 40, "b" * 40, "d" * 64)
    with pytest.raises(dia_envelope.GateError) as exc:
        dia_envelope.consume_planning_decision(
            _planning_stream(reviewed), REPO, SUBJECT, "planning", current, HUMAN
        )
    assert exc.value.reason == "stale"


def test_ac3_decision_must_bind_the_reviewed_comment_id():
    package_id = _package_id("a" * 40, "b" * 40, "c" * 64)
    comments = _planning_stream(package_id, decision_ref=999999)
    with pytest.raises(dia_envelope.GateError) as exc:
        dia_envelope.consume_planning_decision(
            comments, REPO, SUBJECT, "planning", package_id, HUMAN
        )
    assert exc.value.reason == "missing"


def test_ac3_a_rejecting_decision_stops_the_gate():
    package_id = _package_id("a" * 40, "b" * 40, "c" * 64)
    with pytest.raises(dia_envelope.GateError) as exc:
        dia_envelope.consume_planning_decision(
            _planning_stream(package_id, decision="reject"),
            REPO, SUBJECT, "planning", package_id, HUMAN,
        )
    assert exc.value.reason == "rejected"


def test_ac3_a_non_owner_decision_is_refused():
    package_id = _package_id("a" * 40, "b" * 40, "c" * 64)
    comments = _planning_stream(package_id)
    comments[1]["author_login"] = "someone-else"
    with pytest.raises(dia_envelope.GateError) as exc:
        dia_envelope.consume_planning_decision(
            comments, REPO, SUBJECT, "planning", package_id, HUMAN
        )
    assert exc.value.reason == "malformed"


def test_cc2_the_same_package_is_never_approved_twice():
    """R6-CC2 — the gate consumes an id, not an event count: an unchanged
    package keeps passing on the one approval it already has, and no second
    human decision is ever demanded for it."""
    package_id = _package_id("a" * 40, "b" * 40, "c" * 64)
    comments = _planning_stream(package_id)
    first = dia_envelope.consume_planning_decision(
        comments, REPO, SUBJECT, "planning", package_id, HUMAN
    )
    second = dia_envelope.consume_planning_decision(
        comments, REPO, SUBJECT, "planning", package_id, HUMAN
    )
    assert first["review_comment_id"] == second["review_comment_id"]
    assert first["decision_comment_id"] == second["decision_comment_id"]


def test_ac3_no_new_field_is_added_to_either_envelope():
    assert dia_envelope.REQUIRED_REVIEW_FIELDS == {
        "v", "reviewType", "subject", "reviewedRevision", "verdict", "suggestions",
    }
    assert dia_envelope.REQUIRED_DECISION_FIELDS == {
        "v", "reviewCommentId", "decision", "approvedSuggestionIds", "rejectedSuggestionIds",
    }


def test_ac3_the_gate_carries_no_freshness_parameters():
    """Plain equality is the whole model: no doc path, no commit range and no
    ancestry flag survives on the gate's signature."""
    params = set(inspect.signature(dia_envelope.consume_planning_decision).parameters)
    assert params == {
        "comments", "repository", "subject", "review_type",
        "current_package_id", "human_owner_logins",
    }, sorted(params)


# ---------------------------------------------------------------------------
# AC4 — the freshness / lineage surface is gone, with nothing in its place
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("symbol", [
    "resolve_planning_freshness",
    "gather_freshness_range",
    "format_lineage_trailer",
    "parse_lineage_trailer",
    "_LINEAGE_RE",
])
def test_ac4_freshness_and_lineage_symbols_are_absent(symbol):
    assert not hasattr(dia_envelope, symbol), (
        f"dia_envelope.{symbol} must be deleted, not deprecated (AC4)"
    )


def _scanned_files():
    for path in sorted((GOV_DIR).glob("*.py")):
        yield path
    for path in sorted((GOV_DIR / "tests").glob("*.py")):
        if path.name != SELF:
            yield path
    for path in sorted(SKILLS_DIR.rglob("*.md")):
        yield path
    for path in sorted(PLAYBOOK_DIR.glob("*.md")):
        yield path
    yield ROOT / "Docs" / "codebase-state.md"


def test_ac4_no_lineage_trailer_remains_on_the_live_surface():
    trailer = "DIA-Review-" + "Lineage"
    offenders = [
        str(p.relative_to(ROOT)) for p in _scanned_files()
        if p.is_file() and trailer in p.read_text(encoding="utf-8")
    ]
    assert offenders == [], (
        f"the {trailer} commit trailer is deleted with nothing in its place; "
        f"still referenced by: {offenders}"
    )


def test_ac4_apply_review_has_no_lineage_procedure():
    text = _norm(_read(SKILLS_DIR / "_shared" / "apply-review.md"))
    for token in ("lineage", "format_lineage_trailer", "resolve_planning_freshness"):
        assert token not in text, f"apply-review.md still carries {token!r} (AC4)"


def test_ac4_nothing_replaced_freshness_with_another_subsystem():
    """No authorized-delta, ancestry or freshness mechanism took its place."""
    source = (GOV_DIR / "dia_envelope.py").read_text(encoding="utf-8")
    for token in ("authorized-delta", "authorized_delta", "is_descendant", "range_commits"):
        assert token not in source, f"dia_envelope.py still carries {token!r} (AC4)"


# ---------------------------------------------------------------------------
# AC5 / NR-12 — one planning playbook, split blocking scope inline
# ---------------------------------------------------------------------------


def test_ac5_the_single_planning_playbook_exists():
    assert (PLAYBOOK_DIR / "review-planning.md").is_file()


@pytest.mark.parametrize("name", RETIRED_PLAYBOOKS)
def test_ac5_the_three_planning_playbooks_are_deleted(name):
    assert not (PLAYBOOK_DIR / name).exists(), f"{name} is replaced by review-planning.md (AC5)"


REQUIREMENTS_BLOCKING_SCOPE = (
    "a requirements finding may block only on contradictory Product requirements, "
    "a missing material Product decision, a missing meaningful engineering safety "
    "property, or an inherently impossible outcome"
)

REQUIREMENTS_NON_BLOCKER = (
    "a missing implementation or design decision the design can resolve is not a blocker"
)

DESIGN_BLOCKING_SCOPE = (
    "the design and task-plan axes own implementation correctness and proportionality, "
    "prefer the simplest mechanism that satisfies the approved requirements, and treat "
    "existing machinery as not a compatibility obligation unless the requirements demand it"
)

PRD_AXIS_OPERATIVE_SENTENCE = (
    "Blocking scope limited to the four Product defects; design questions belong to the "
    "design axis; no default optional suggestions."
)

SPEC_AXIS_OPERATIVE_SENTENCE = (
    "Review correctness and proportionality; require simplification where a materially "
    "simpler design satisfies the same requirements and safety properties; do not reward "
    "formal completeness; existing machinery is not automatically a compatibility "
    "requirement."
)


@pytest.mark.parametrize("sentence", [
    REQUIREMENTS_BLOCKING_SCOPE,
    REQUIREMENTS_NON_BLOCKER,
    DESIGN_BLOCKING_SCOPE,
])
def test_ac5_planning_playbook_states_the_per_artifact_blocking_scope(sentence):
    assert _norm(sentence) in _norm(_read(PLAYBOOK_DIR / "review-planning.md")), sentence


@pytest.mark.parametrize("sentence", [
    PRD_AXIS_OPERATIVE_SENTENCE,
    SPEC_AXIS_OPERATIVE_SENTENCE,
])
def test_ac5_planning_playbook_carries_both_axis_operative_sentences(sentence):
    assert _norm(sentence) in _norm(_read(PLAYBOOK_DIR / "review-planning.md")), sentence


def test_ac5_planning_playbook_links_the_shared_proportionality_page():
    assert "skills/_shared/proportionality.md" in _read(PLAYBOOK_DIR / "review-planning.md")


def test_ac5_planning_playbook_envelope_is_accepted_by_the_real_parser():
    from dia_markers import find_fenced_blocks

    text = _read(PLAYBOOK_DIR / "review-planning.md")
    blocks = find_fenced_blocks(text, "dia-review")
    assert len(blocks) == 1, f"expected exactly one dia-review example, found {len(blocks)}"
    review = dia_envelope.parse_dia_review("```dia-review\n" + blocks[0] + "\n```")
    assert review["reviewType"] == "planning"
    decisions = find_fenced_blocks(text, "dia-decision")
    assert len(decisions) == 1, "the one planning gate shows exactly one human decision reply"
    decision = dia_envelope.parse_dia_decision("```dia-decision\n" + decisions[0] + "\n```")
    dia_envelope.validate_decision_against_review(decision, review)


@pytest.mark.parametrize("command", [
    "Review PRD for",
    "Review technical specification for",
    "Review task plan for",
])
def test_ac5_no_live_instruction_still_names_a_retired_review_command(command):
    offenders = [
        str(p.relative_to(ROOT)) for p in _scanned_files()
        if p.is_file() and command in p.read_text(encoding="utf-8")
    ]
    assert offenders == [], (
        f"{command!r} is retired by the single planning review; still named by: {offenders}"
    )


# ---------------------------------------------------------------------------
# AC6 / NR-9 — Release-derived, through the same call, with no branch
# ---------------------------------------------------------------------------


def test_ac6_release_derived_package_id_uses_the_none_prd_slot():
    profile_sha = "e" * 40
    fingerprint = "f" * 64
    expected = hashlib.sha256(
        "\n".join(["none", profile_sha, fingerprint]).encode("utf-8")
    ).hexdigest()
    assert _package_id(None, profile_sha, fingerprint) == expected
    assert _package_id("none", profile_sha, fingerprint) == expected


def test_ac6_derived_gate_consumes_the_same_planning_review():
    """The derived Tech-Spec condition is the SAME planning gate: the derived
    profile occupies the spec slot, the absent Feature-local PRD is the literal
    `none`, and there is no derived-only review type, gate or package
    function."""
    profile_sha = "e" * 40
    package_id = _package_id(None, profile_sha, None)
    result = dia_definition.assert_derived_tech_spec_decision(
        comments=_planning_stream(package_id),
        repository=REPO,
        feature=SUBJECT,
        profile_revision=profile_sha,
        human_owner_logins=HUMAN,
    )
    assert result["review"]["reviewType"] == "planning"
    assert result["review"]["reviewedRevision"] == package_id


def test_ac6_derived_gate_refuses_a_review_of_a_different_profile():
    package_id = _package_id(None, "e" * 40, None)
    with pytest.raises(dia_envelope.GateError) as exc:
        dia_definition.assert_derived_tech_spec_decision(
            comments=_planning_stream(package_id),
            repository=REPO,
            feature=SUBJECT,
            profile_revision="9" * 40,
            human_owner_logins=HUMAN,
        )
    assert exc.value.reason == "stale"


def test_ac6_there_is_no_second_package_identity_function():
    names = [
        n for n in dir(dia_definition)
        if "package_id" in n and n != "compute_planning_package_id"
    ]
    assert names == [], f"Release-derived gets no branch of its own: {names}"


# ---------------------------------------------------------------------------
# R6-CC3 — the cutover itself
# ---------------------------------------------------------------------------


_GATE_CALL = re.compile(r"consume_planning_decision\s*\(([^)]*)\)", re.S)


def test_cc3_no_skill_still_consumes_a_retired_planning_gate():
    offenders = []
    for path in sorted(SKILLS_DIR.rglob("*.md")):
        for call in _GATE_CALL.findall(path.read_text(encoding="utf-8")):
            for retired in RETIRED_REVIEW_TYPES:
                if f'"{retired}"' in call:
                    offenders.append(f"{path.relative_to(ROOT)}: {retired}")
    assert offenders == [], offenders


def test_cc3_implement_consumes_the_one_planning_gate_at_the_package_id():
    text = _read(SKILLS_DIR / "implement" / "SKILL.md")
    assert "compute_planning_package_id" in text, (
        "implement's preflight binds the planning decision to the package id (R6-CC3)"
    )
    calls = _GATE_CALL.findall(text)
    assert calls, "implement must still consume a planning decision"
    assert all('"planning"' in c for c in calls), calls


@pytest.mark.parametrize("skill", ["tech-spec", "task-plan"])
def test_cc3_no_intermediate_planning_approval_remains(skill):
    """One approval per package: neither `tech-spec` nor `task-plan` may gate
    itself on a separate earlier planning decision."""
    text = _read(SKILLS_DIR / skill / "SKILL.md")
    assert _GATE_CALL.findall(text) == [], (
        f"{skill} must not consume a planning decision of its own — the package "
        f"is reviewed once, after the task plan exists (NR-8)"
    )
