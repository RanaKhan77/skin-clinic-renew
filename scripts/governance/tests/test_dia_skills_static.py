"""Static, source-inspection tests for the three W2 skills, the two shared
procedures, and the two Feature-artifact templates (#291, spec §2, §3, §6-plan).

No GitHub calls; no execution of the skills themselves (they are natural-
language instructions for a live Claude session) — these tests verify the
STRUCTURAL contracts: frontmatter, required sections, cross-references, and
that the shared procedures are deliberately NOT installed skills.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

GOV_DIR = Path(__file__).resolve().parents[1]
ROOT = GOV_DIR.parents[1]
SKILLS_DIR = ROOT / "skills"
TEMPLATES_DIR = ROOT / "Docs" / "templates"

sys.path.insert(0, str(GOV_DIR))
import install_skills as inst  # noqa: E402

THE_THREE_SKILLS = ["feature-define", "tech-spec", "task-plan"]
W3_SKILL = "implement"
W4_SKILLS = ["verify", "release", "feature-status"]
LEAN_SKILLS_SO_FAR = THE_THREE_SKILLS + [W3_SKILL] + W4_SKILLS
REQUIRED_SECTIONS = ["## Trigger", "## Inputs", "## Preconditions", "## Operations",
                     "## Outputs", "## Stop conditions", "## Resumability", "## Status effects"]

# Any of these substrings in a skill body indicates a mutating GitHub call.
_MUTATION_MARKERS = [
    "dia_gh.set_status", "dia_gh.create_issue", "dia_gh.comment_on_issue",
    "dia_gh.close_issue", "dia_gh.create_draft_pr", "dia_gh.squash_merge",
    "dia_gh.set_field_by_name", "dia_gh.mark_pr_ready", "dia_gh.link_sub_issues",
    "dia_gh.link_blocked_by", "dia_gh.assign", "dia_gh.replace_status_options",
    "dia_gh.set_item_status",
]


def _read(path: Path) -> str:
    assert path.is_file(), f"missing file: {path}"
    return path.read_text(encoding="utf-8")


@pytest.mark.parametrize("name", LEAN_SKILLS_SO_FAR)
def test_skill_file_exists_with_frontmatter_and_disable_model_invocation(name):
    text = _read(SKILLS_DIR / name / "SKILL.md")
    assert text.startswith("---\n")
    frontmatter, _, body = text[4:].partition("\n---\n")
    assert f"name: {name}" in frontmatter
    assert "description:" in frontmatter
    assert "disable-model-invocation: true" in frontmatter


@pytest.mark.parametrize("name", LEAN_SKILLS_SO_FAR)
def test_skill_states_every_required_section(name):
    text = _read(SKILLS_DIR / name / "SKILL.md")
    for section in REQUIRED_SECTIONS:
        assert section in text, f"{name}/SKILL.md missing required section {section!r}"


def test_feature_define_references_prd_template():
    text = _read(SKILLS_DIR / "feature-define" / "SKILL.md")
    assert "Docs/templates/PRD.md" in text


def test_tech_spec_references_template_and_has_no_gate_of_its_own():
    """#443 (NR-8): the requirements, the design and the task plan are ONE
    package reviewed once, so `tech-spec` consumes no planning decision — it
    reads the drafted PRD and writes the design."""
    text = _read(SKILLS_DIR / "tech-spec" / "SKILL.md")
    assert "Docs/templates/tech-spec.md" in text
    assert "consume_planning_decision" not in text
    assert "<feature_docs_dir>/<id>/PRD.md" in text


def test_task_plan_references_package_id_fingerprint_and_reconciliation():
    """`task-plan` completes the planning package rather than gating on an
    earlier approval: it computes the fingerprint AND the package id the one
    planning review binds to (#443, NR-8)."""
    text = _read(SKILLS_DIR / "task-plan" / "SKILL.md")
    assert "consume_planning_decision" not in text
    assert "dia_definition.compute_task_plan_fingerprint" in text
    assert "dia_definition.compute_planning_package_id" in text
    assert "dia_definition.reconcile_tasks_by_key" in text
    assert "dia_definition.build_dia_task_block" in text


def test_task_plan_never_sets_ready():
    # Tightened per adversarial self-review: an independent-word check
    # ("never" ... "ready" anywhere in the doc) would still pass even if this
    # specific guarantee were deleted, because "never" also appears in the
    # unrelated "never match by title" sentence. Require the exact guarantee,
    # normalizing whitespace/newlines so line-wrapping can't break the match.
    normalized = " ".join(_read(SKILLS_DIR / "task-plan" / "SKILL.md").lower().split())
    assert (
        "never sets a task to ready" in normalized
        or "never releases a task to ready" in normalized
    )


def test_task_plan_uses_native_sub_issue_and_blocked_by_links():
    text = _read(SKILLS_DIR / "task-plan" / "SKILL.md")
    assert "dia_gh.link_sub_issues" in text
    assert "dia_gh.link_blocked_by" in text


# --- shared procedures are NOT installed skills -------------------------------

SHARED_PROCEDURES = ["apply-review", "scope-change", "implementation-repair"]


@pytest.mark.parametrize("name", SHARED_PROCEDURES)
def test_shared_procedure_exists_and_is_not_a_skill(name):
    text = _read(SKILLS_DIR / "_shared" / f"{name}.md")
    assert not text.startswith("---\n"), f"{name}.md must not carry skill frontmatter"
    assert "disable-model-invocation: true" not in text  # no skill-frontmatter field, prose mention is fine
    assert "not an installed skill" in text.lower()


@pytest.mark.parametrize("name", SHARED_PROCEDURES)
def test_shared_procedure_not_registered_in_installer(name):
    assert name not in inst.SKILLS


def test_installed_catalogue_is_exactly_the_seven_lean_skills():
    # W6 atomic cutover: the installed catalogue is now EXACTLY the seven lean
    # skills (the old 21 adapters have been pruned from consumption; their
    # canonical source is retained until the post-merge pilot).
    for name in LEAN_SKILLS_SO_FAR:
        assert name in inst.SKILLS
        assert name in inst.LEAN_SKILLS
    assert inst.SKILLS == inst.LEAN_SKILLS
    assert len(inst.SKILLS) == 7


@pytest.mark.parametrize("name", LEAN_SKILLS_SO_FAR)
def test_new_skill_has_generated_claude_and_cursor_adapters(name):
    # Proves each lean skill is genuinely DISCOVERABLE, not merely listed:
    # the installer must have produced a real adapter file in both trees,
    # each pointing at the canonical skills/{name}/SKILL.md.
    claude_adapter = ROOT / ".claude" / "skills" / name / "SKILL.md"
    cursor_adapter = ROOT / ".cursor" / "skills" / name / "SKILL.md"
    assert claude_adapter.is_file(), f"missing generated Claude adapter for {name}"
    assert cursor_adapter.is_file(), f"missing generated Cursor adapter for {name}"
    assert f"skills/{name}/SKILL.md" in claude_adapter.read_text(encoding="utf-8")
    assert f"skills/{name}/SKILL.md" in cursor_adapter.read_text(encoding="utf-8")


def test_skills_reference_shared_procedures_by_path():
    tech_spec_text = _read(SKILLS_DIR / "tech-spec" / "SKILL.md")
    task_plan_text = _read(SKILLS_DIR / "task-plan" / "SKILL.md")
    implement_text = _read(SKILLS_DIR / "implement" / "SKILL.md")
    # `apply-review` moved to the one consumer of the one planning decision
    # (#443, NR-8); `scope-change` is unchanged for all three.
    assert "skills/_shared/apply-review.md" in implement_text
    assert "skills/_shared/scope-change.md" in tech_spec_text
    assert "skills/_shared/scope-change.md" in task_plan_text


def test_feature_define_references_scope_change():
    # Correction 5: feature-define must explicitly reference and follow the
    # existing scope-change procedure (no new procedure/architecture added).
    text = _read(SKILLS_DIR / "feature-define" / "SKILL.md")
    assert "skills/_shared/scope-change.md" in text


# --- templates ----------------------------------------------------------------

def test_prd_and_tech_spec_templates_exist():
    assert (TEMPLATES_DIR / "PRD.md").is_file()
    assert (TEMPLATES_DIR / "tech-spec.md").is_file()


def test_lean_workflow_templates_are_exactly_three():
    # The lean workflow owns exactly three templates: PRD.md + tech-spec.md
    # (W2) and verification.md (W4). (Docs/templates/ also still contains
    # OLD-framework leftovers like feature-plan*.md, which W6 archives — they
    # are not part of the lean set and no lean skill references them.)
    for name in ("PRD.md", "tech-spec.md", "verification.md"):
        assert (TEMPLATES_DIR / name).is_file()
    # No lean skill references any template other than these three.
    referenced = set()
    import re as _re
    for skill in ("feature-define", "tech-spec", "task-plan", "implement",
                  "verify", "release", "feature-status"):
        body = _read(SKILLS_DIR / skill / "SKILL.md")
        referenced.update(_re.findall(r"Docs/templates/([\w.-]+\.md)", body))
    assert referenced == {"PRD.md", "tech-spec.md", "verification.md"}


def test_templates_are_referenced_by_their_owning_skill():
    feature_define = _read(SKILLS_DIR / "feature-define" / "SKILL.md")
    tech_spec_skill = _read(SKILLS_DIR / "tech-spec" / "SKILL.md")
    assert "Docs/templates/PRD.md" in feature_define
    assert "Docs/templates/tech-spec.md" in tech_spec_skill


def test_prd_template_has_required_sections():
    text = _read(TEMPLATES_DIR / "PRD.md")
    for heading in ["# PRD", "## Problem", "## Product requirements", "## Must include", "## Must not change"]:
        assert heading in text


def test_tech_spec_template_has_required_sections():
    text = _read(TEMPLATES_DIR / "tech-spec.md")
    for heading in ["# Technical Specification", "## Architecture", "## Reuse",
                    "## Contracts / schema / data changes", "## Security implications",
                    "## Rollback", "## Testing"]:
        assert heading in text


# --- W3: implement skill (#292) -----------------------------------------------

def test_implement_references_mode_detection():
    text = _read(SKILLS_DIR / "implement" / "SKILL.md")
    assert "dia_definition.extract_dia_mode" in text
    # #798: the Fast-Fix lane is retired; the one mode branch left is Release-derived.
    assert "dia_implement.is_release_derived_mode" in text


def test_implement_references_the_one_planning_gate():
    text = _read(SKILLS_DIR / "implement" / "SKILL.md")
    assert "dia_envelope.consume_planning_decision" in text
    assert '"planning"' in text
    assert "dia_definition.compute_planning_package_id" in text
    for retired in ('"prd"', '"tech-spec"', '"task-plan"'):
        assert retired not in text, retired


def test_implement_references_frontier_and_resume_functions():
    text = _read(SKILLS_DIR / "implement" / "SKILL.md")
    assert "dia_implement.compute_newly_unblocked" in text
    assert "dia_implement.select_next_tasks" in text
    assert "dia_implement.resolve_draft_pr_action" in text


def test_implement_uses_real_task_graph_assembly():
    # Correction 1: the skill must assemble the snapshot via the real
    # production function, reading Status from read_field_value — and must
    # NOT claim list_sub_issue_states returns the Project Status.
    text = _read(SKILLS_DIR / "implement" / "SKILL.md")
    assert "dia_implement.assemble_task_graph" in text
    assert 'dia_gh.read_field_value(task, "Status")' in text
    normalized = " ".join(text.lower().split())
    # explicitly disclaims using the issue OPEN/CLOSED state as Status
    assert "not** the open/closed issue `state`" in normalized or "not the open/closed issue" in normalized


def test_implement_checks_pre_merge_lifecycle_and_completion_gate():
    # Correction 2: pre-merge lifecycle check + all-Review completion gate.
    text = _read(SKILLS_DIR / "implement" / "SKILL.md")
    assert "dia_implement.check_pre_merge_lifecycle" in text
    assert "dia_implement.feature_is_complete" in text
    normalized = " ".join(text.lower().split())
    assert "every child task is **exactly** `review`" in normalized or "exactly** `review`" in normalized


def test_implement_validates_reusable_draft_pr():
    # Correction 3: safe draft-PR reuse.
    text = _read(SKILLS_DIR / "implement" / "SKILL.md")
    assert "dia_implement.validate_reusable_draft_pr" in text


def test_implement_references_the_durable_correction_budget_and_repair_procedure():
    """The `implement` correction budget is the reservation's own DURABLE pair
    (#443, NR-5): `correctionProblemId` + `correctionAttempts`, reserved by the
    `correcting` transition. `CorrectionBudget` is deliberately NOT named here
    any more - an in-memory tally a resumed coordinator does not have would be
    a second source of truth for the same fact."""
    text = _read(SKILLS_DIR / "implement" / "SKILL.md")
    assert "skills/_shared/implementation-repair.md" in text
    assert "dia_implement.assert_correction_permitted" in text
    assert "correctionProblemId" in text
    assert "correctionAttempts" in text
    assert 'problem_id=' in text
    assert "dia_implement.CorrectionBudget" not in text


def test_implement_references_scope_change():
    text = _read(SKILLS_DIR / "implement" / "SKILL.md")
    assert "skills/_shared/scope-change.md" in text


def test_implement_never_closes_or_dones_a_task():
    normalized = " ".join(_read(SKILLS_DIR / "implement" / "SKILL.md").lower().split())
    assert "never closed and never set to done here" in normalized


def test_implement_uses_no_main_guarded_pr_creation():
    text = _read(SKILLS_DIR / "implement" / "SKILL.md")
    assert "dia_gh.create_draft_pr" in text
    assert "never from or targeting" in text.lower() or "refuses" in text.lower()


def test_implementation_repair_references_the_durable_correction_budget():
    text = _read(SKILLS_DIR / "_shared" / "implementation-repair.md")
    assert "dia_implement.assert_correction_permitted" in text
    assert "correctionProblemId" in text
    assert "correctionAttempts" in text
    # #798: the bound is K3 per problem (`dia_r4.k3_gate`), not a two-attempt budget.
    assert "dia_r4.k3_gate" in text
    assert "dia_implement.CorrectionBudget" not in text


def test_verify_keeps_its_own_in_memory_verification_repair_budget():
    """`verify` runs against a finished Feature and holds NO reservation, so it
    has no durable record to carry a budget in. `CorrectionBudget` survives for
    exactly that one caller, and its scope is stated where it is used."""
    text = _read(SKILLS_DIR / "verify" / "SKILL.md")
    assert "dia_implement.CorrectionBudget" in text
    assert "verification" in text.lower()
    assert "no reservation" in text.lower()


def test_implementation_repair_followed_by_implement_and_future_verify():
    text = _read(SKILLS_DIR / "_shared" / "implementation-repair.md")
    assert "`implement`" in text
    assert "`verify`" in text


# --- W4: verify / release / feature-status (#293) ----------------------------

def test_verify_references_repair_procedure_and_budget():
    text = _read(SKILLS_DIR / "verify" / "SKILL.md")
    assert "skills/_shared/implementation-repair.md" in text
    assert "dia_implement.CorrectionBudget" in text
    # verify must NOT model-invoke the disabled implement skill
    normalized = " ".join(text.lower().split())
    assert "does **not** model-invoke the disabled\n     `implement`" in text or "does not model-invoke the disabled" in normalized


def test_verify_references_verification_template():
    text = _read(SKILLS_DIR / "verify" / "SKILL.md")
    assert "Docs/templates/verification.md" in text


def test_verify_is_status_free():
    # verify writes no Status of its own (repairs run through the shared
    # procedure's calling context).
    text = _read(SKILLS_DIR / "verify" / "SKILL.md")
    normalized = " ".join(text.lower().split())
    assert "writes no status" in normalized


def test_release_references_preflight_and_closure_contracts():
    text = _read(SKILLS_DIR / "release" / "SKILL.md")
    assert "dia_release.assert_release_preflight" in text
    assert "dia_release.merge_already_done" in text
    assert "dia_envelope.select_authoritative_review" in text
    assert '"final-acceptance"' in text
    # real-boundary closure + mark-ready contracts (W4 correction)
    assert "dia_release.assemble_closure_snapshot" in text
    assert "dia_release.plan_child_closures" in text
    assert "dia_release.all_children_closed" in text
    assert "dia_release.plan_feature_closure" in text
    assert "dia_release.pr_needs_ready" in text
    assert "dia_gh.mark_pr_ready" in text
    assert "dia_release.assert_pr_mergeable_after_ready" in text


def test_release_marks_ready_only_after_gate_and_rereads():
    text = _read(SKILLS_DIR / "release" / "SKILL.md")
    normalized = " ".join(text.lower().split())
    # #798 (PRD C6): a still-draft PR is marked ready only after the Verify binding is
    # read, and the release then stops as pending; the merge re-reads the PR.
    assert text.index("extract_verified_revision") < text.index("dia_gh.mark_pr_ready")
    assert "assert_pr_mergeable_after_ready" in text
    # closure never before the PR is confirmed merged
    assert "no closure action is ever produced before the pr is confirmed merged" in normalized


def test_release_uses_no_main_guarded_squash_merge():
    text = _read(SKILLS_DIR / "release" / "SKILL.md")
    assert "dia_gh.squash_merge" in text
    normalized = " ".join(text.lower().split())
    assert "squash-merge" in normalized
    assert "never merge to `main`" in normalized or "refuses any base" in normalized


def test_release_closes_only_post_merge():
    normalized = " ".join(_read(SKILLS_DIR / "release" / "SKILL.md").lower().split())
    assert "no task or the\n  feature is ever set done or closed before" in normalized \
        or "ever set done or closed before the squash-merge" in normalized


def test_feature_status_template_exists_and_is_referenced():
    # W4 owns exactly ONE new template (verification.md); it must exist and
    # be referenced by verify.
    assert (TEMPLATES_DIR / "verification.md").is_file()
    assert "Docs/templates/verification.md" in _read(SKILLS_DIR / "verify" / "SKILL.md")


def test_feature_status_skill_contains_no_mutation_operation():
    # AC17 / spec §2.7: feature-status is read-only — its body must contain
    # NO mutating dia_gh call. This is the static guarantee behind the
    # "no generic set-status / read-only" contract.
    text = _read(SKILLS_DIR / "feature-status" / "SKILL.md")
    for marker in _MUTATION_MARKERS:
        assert marker not in text, f"feature-status must not contain mutating call {marker!r}"


def test_feature_status_uses_only_read_only_helpers():
    text = _read(SKILLS_DIR / "feature-status" / "SKILL.md")
    assert "dia_gh.read_field_value" in text
    assert "dia_implement.assemble_task_graph" in text
    assert "dia_implement.compute_newly_unblocked" in text
    # Feature #305 / T7 (req 15-16): feature-status is expanded into a
    # lifecycle next-action reporter driven by the read-only resolver — the
    # skill now names resolve_next_action as its recommended-next-action source.
    assert "dia_implement.resolve_next_action" in text


# --- #443 / R2: integration keeps exactly the two approved conditions ---------
#
# (#798: the B1 validate-before-review and B2 protected-state bracket ordering
# pins are retired with the validation pass and the bracket.)

import dia_implement as _di2  # noqa: E402


def _implement_text() -> str:
    return _read(SKILLS_DIR / "implement" / "SKILL.md")


def test_b1_integration_keeps_exactly_the_two_approved_conditions():
    normalized = " ".join(_implement_text().lower().split())
    assert "exactly **two** conditions" in normalized
    assert "not three" in normalized


# #443 / R2, correction 1: the coordinator instruction must not name a
# reservation state the code refuses. Three occurrences of `correction-requested`
# had to be retired and one survived the sweep; the ordering assertions above
# check where things happen, not what they are called, so nothing caught it.
RETIRED_RESERVATION_STATES = (
    "context-built",
    "red-checkpointed",
    "impl-checkpointed",
    "under-review",
    "review-passed",
    "coordinator-validated",
    "correction-requested",
)


def test_no_live_instruction_names_a_retired_reservation_state():
    live = sorted(SKILLS_DIR.rglob("*.md"))
    assert live, "no skill instruction files found to scan"
    offenders = [
        (path.relative_to(ROOT).as_posix(), state)
        for path in live
        for state in RETIRED_RESERVATION_STATES
        if state in path.read_text(encoding="utf-8")
    ]
    assert offenders == [], (
        f"{offenders} name a reservation state #443/NR-5 retired; the lifecycle is "
        f"{list(_di2.RESERVATION_STATES)} and `_legal_next_states` refuses everything else"
    )


# --- #443 / R5: whole-lifecycle proportionality (NR-12 / NR-13) ---------------
#
# NR-13 is carried by the EXISTING instructions: one shared page, and one link
# plus one operative sentence in each lifecycle phase file. The enforcement
# mechanism is this static string assertion and nothing else - any runtime
# layer could only check artifacts ABOUT the decision, which is the
# proof-about-proof NR-12/NR-13 forbid.

PROPORTIONALITY_REL = "skills/_shared/proportionality.md"
PROPORTIONALITY_PAGE = SKILLS_DIR / "_shared" / "proportionality.md"


def _norm(text: str) -> str:
    """Lower-case, whitespace-collapsed, typography-insensitive comparison
    text, so line wrapping and em/curly-quote style cannot break an assertion
    about a sentence's presence."""
    for src, dst in (("\u2019", "'"), ("\u2018", "'"), ("\u201c", '"'),
                     ("\u201d", '"'), ("\u2014", "-"), ("\u2013", "-")):
        text = text.replace(src, dst)
    return " ".join(text.lower().split())


# AC1 - every rule the one shared page must state.
PROPORTIONALITY_RULES = {
    "governing design rule": (
        "it must materially reduce recurring development effort, or prevent a "
        "meaningful engineering risk at proportionate cost"
    ),
    "minimum sufficient standard": "the minimum sufficient solution",
    "evolvable architecture": "evolvable architecture without speculative implementation",
    "model-drift clause": (
        "formal completeness and speculative future usefulness are insufficient"
    ),
    "ordered optimisation targets": (
        "(1) the correct committed Product outcome, (2) excellent user experience, "
        "(3) speed to user value, (4) evolvable architecture, and (5) proportionate safety"
    ),
    "design broadly, implement narrowly": "design broadly, implement narrowly",
    "scope authority": (
        "scope expands only through explicit Product Owner scope-change authority"
    ),
    # The Product Owner's execution-audit clarification: a delegation brief
    # transmits approved authority, it does not create obligations of its own.
    "delegation is not a second authority": (
        "a delegation brief must not add testing, assurance, proof, review, "
        "rediscovery or scope obligations that the approved risk-proportionate "
        "workflow does not require"
    ),
    "deterministic facts are supplied": (
        "deterministic facts already established by the coordinator are supplied, "
        "not routinely re-derived"
    ),
    "repo-wide suite is a Feature boundary": (
        "the repo-wide suite is the Feature-boundary/CI assurance, not a per-task obligation"
    ),
    # Verify (#443) found the three clauses above stated as non-obligations
    # rather than prohibitions, and an agent told a broad check is "not
    # required" still ran it. Each is now stated as a prohibition, and asserted
    # as one.
    "repo-wide suite is not run at task level": (
        "the repo-wide suite is not run during task implementation or task review"
    ),
    "behavioural RED is read, not re-executed": (
        "behavioural RED is read, not re-executed, by default"
    ),
    "reviewer input excludes implementer reasoning": (
        "a reviewer is not given the implementer's reasoning"
    ),
}

_IMPLEMENTATION_SENTENCE = (
    "Implement the selected design and the task's stated requirements; no "
    '"while we\'re here" sophistication, no speculative abstraction.'
)
_SCOPE_SENTENCE = (
    "Scope expansion requires explicit Product Owner authority; a model's judgement "
    "that extra work is useful is not scope authority."
)

# AC2 - the existing phase files, and the single operative sentence each carries.
PROPORTIONALITY_PHASE_FILES = {
    "skills/feature-define/SKILL.md": (
        "Requirements state committed Product outcomes; do not invent speculative "
        "Product scope or technical completeness."
    ),
    "skills/tech-spec/SKILL.md": (
        "Choose the simplest evolvable design that satisfies the approved requirements; "
        "surface material alternatives, commit to one, and only the selected design "
        "becomes scope; reject speculative implementation."
    ),
    "skills/task-plan/SKILL.md": (
        "Every task traces to an approved requirement or a necessary meaningful "
        "safety/correctness property; no speculative governance, future-scale or "
        "cleanup task."
    ),
    "skills/implement/SKILL.md": _IMPLEMENTATION_SENTENCE,
    "skills/verify/SKILL.md": (
        "Test the approved Feature and its meaningful safety properties; run broad "
        "checks once at the boundary; Verify creates no new Product scope or maturity "
        "requirement."
    ),
    "skills/release/SKILL.md": (
        "Assess the committed outcome, UX and required safety/correctness; do not "
        "demand unapproved governance, maturity, edge-case or scaling work."
    ),
    "skills/_shared/scope-change.md": _SCOPE_SENTENCE,
    "skills/_shared/implementation-repair.md": _SCOPE_SENTENCE,
}


def test_r5_ac1_the_one_shared_proportionality_page_exists():
    assert PROPORTIONALITY_PAGE.is_file(), f"missing {PROPORTIONALITY_REL}"


@pytest.mark.parametrize("rule", sorted(PROPORTIONALITY_RULES))
def test_r5_ac1_the_shared_page_states_each_rule(rule):
    body = _norm(_read(PROPORTIONALITY_PAGE))
    assert _norm(PROPORTIONALITY_RULES[rule]) in body, (
        f"{PROPORTIONALITY_REL} must state the {rule!r} rule"
    )


@pytest.mark.parametrize("rel", sorted(PROPORTIONALITY_PHASE_FILES))
def test_r5_ac2_each_phase_file_links_the_shared_page(rel):
    assert PROPORTIONALITY_REL in _read(ROOT / rel), (
        f"{rel} must link {PROPORTIONALITY_REL} in one line"
    )


@pytest.mark.parametrize("rel", sorted(PROPORTIONALITY_PHASE_FILES))
def test_r5_ac2_each_phase_file_carries_its_operative_sentence(rel):
    assert _norm(PROPORTIONALITY_PHASE_FILES[rel]) in _norm(_read(ROOT / rel)), (
        f"{rel} must carry its single operative proportionality sentence"
    )


def test_r5_ac5_shared_dir_holds_only_the_known_procedure_pages():
    """No register, checklist artifact, scorecard or evidence page is added
    beside the shared procedures - the whole change is instruction text."""
    names = sorted(p.name for p in (SKILLS_DIR / "_shared").glob("*.md"))
    # #710 A4 adds the canonical reviewer delegation brief, and #710 A10 the
    # canonical implementation delegation brief: procedure pages (instruction
    # text), not a register, checklist artifact or evidence page.
    assert names == [
        "apply-review.md",
        "implementation-repair.md",
        "proportionality.md",
        "r4-operating-mode.md",  # #777 T4b: the one r4 operating procedure (instruction text)
        "scope-change.md",
        "task-implementation-brief.md",
        "task-review-brief.md",
    ]


def test_r5_ac5_the_shared_page_introduces_no_schema_marker_or_artifact():
    # A fenced block in this page could only be a marker, schema, template or
    # score - i.e. exactly the machinery NR-13 enumerates as not added.
    assert "```" not in _read(PROPORTIONALITY_PAGE)


def test_r5_ac5_the_shared_page_declares_the_machinery_it_does_not_add():
    body = _norm(_read(PROPORTIONALITY_PAGE))
    assert "this page adds none of" in body
    for phrase in ["mvp score", "complexity metric", "architecture scorecard",
                   "maturity model", "edge-case register", "deferral register",
                   "reviewer checklist artifact", "justification document",
                   "further reviewer", "further approval", "state machine",
                   "registry", "attestation", "evidence record", "proof mechanism"]:
        assert phrase in body, f"{PROPORTIONALITY_REL} must name {phrase!r} as not added"


def test_r5_ac5_the_shared_page_is_not_an_installed_skill():
    text = _read(PROPORTIONALITY_PAGE)
    assert not text.startswith("---\n"), "proportionality.md must not carry skill frontmatter"
    assert "not an installed skill" in text.lower()
    assert "proportionality" not in inst.SKILLS
    assert not (ROOT / ".claude" / "skills" / "proportionality").exists()
    assert not (ROOT / ".cursor" / "skills" / "proportionality").exists()


# --- #710 T6: parallel lanes (Package B) --------------------------------------


def test_lean_spec_supersession_notes_point_at_the_implement_skill():
    """#716 (C9): the lean spec's §2.4 and §13.1 are edited in place with a supersession
    note; the executable contract stays in one place (the implement skill)."""
    text = _read(ROOT / "Docs" / "governance" / "dia-workflow-lean-technical-spec.md")
    assert text.count("Supersession note (Feature #710") == 2
    assert '`skills/implement/SKILL.md` ("Parallel lanes")' in text
