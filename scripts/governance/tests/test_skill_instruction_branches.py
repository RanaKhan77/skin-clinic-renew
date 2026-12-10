"""F431-T8 (#439) — the remaining Release-derived skill-instruction branches.

Four branches, all additive and all mode-guarded, and **no Python change at
all**:

* **FR-5** — `Write tech spec for #N` REFUSES a release-derived subject. The
  profile is written once, at definition time, by
  `Define feature --release-derived`; `tech-spec` must never become a second
  producer of it. There is no ownership gap: `skills/task-plan/SKILL.md`
  precondition step 4 already owns applying approved tech-spec-review
  suggestions through `skills/_shared/apply-review.md`.
* **FR-14** — `verify` sources its traceability rows from the profile for a
  Release-derived Feature, and from `PRD.md` for a standalone one. Fast-Fix
  still skips `Verify` entirely.
* **FR-4** — the conversion re-plan sequencing (re-plan → reconcile-by-key →
  re-fingerprint → re-review → re-decide) is recorded in `task-plan` as
  INSTRUCTIONS. `task-plan` needs no code change (FR-11): it already consumes
  `("tech-spec", current_tech_spec_revision)` and the derived profile IS
  `tech-spec.md`.
* **FR-16a** — `skills/_shared/scope-change.md` routes an upstream escalation
  token through the EXISTING `blocking`/`scope-change` classifications. No
  `escalation` classification is introduced and `dia_envelope.py` is untouched.

**How an instruction surface is tested behaviourally here.** The instruction
files are the deliverable, so the tests do not merely grep them: they read the
symbols each new branch NAMES, resolve those symbols on the real modules, and
RUN them — over a real derived profile built by the real
`dia_definition.build_derived_profile`, over real `dia-review`/`dia-decision`
comments consumed by the real `dia_envelope.consume_planning_decision`, and
over the real repository at the real bound epoch. An instruction that names a
primitive which does not exist, or whose named primitive does not actually
produce the rows / refuse the subject the instruction claims, fails here.

The frozen byte-identity and material-scope assertions this suite used to carry
are removed by Feature #443 (NR-7): they compared the worktree against a blob at
a pinned historical revision, so they expired whenever a later sibling task
landed. Every remaining assertion reads the CURRENT tree or exercises the
CURRENT code.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import pytest

GOV_DIR = Path(__file__).resolve().parents[1]
ROOT = GOV_DIR.parents[1]
sys.path.insert(0, str(GOV_DIR))

import dia_definition as dd  # noqa: E402
import dia_envelope as de  # noqa: E402
import dia_implement as di  # noqa: E402
import install_skills as inst  # noqa: E402
import validate_workflow as vw  # noqa: E402

#: The real Release authority epoch bound by Feature #431's subject matter.
EPOCH = "c6d2711d1b5872d542f947cdd2d81df6e8d7c8d0"

#: The approved derived-profile revision used as a gate subject below.
PROFILE_REV = "de3d22cb5c7e5e27be7c0f72175cc0da193a4583"


def _epoch_commit_available() -> bool:
    """True only in a checkout whose git history holds the DIA authority epoch commit."""
    import subprocess

    probe = subprocess.run(
        ["git", "cat-file", "-e", EPOCH + "^{commit}"], cwd=ROOT, capture_output=True
    )
    return probe.returncode == 0


needs_epoch_history = pytest.mark.skipif(
    not _epoch_commit_available(),
    reason="reads the DIA authority epoch commit from git history, which this checkout lacks",
)

FEATURE = 431
REPO = "example-org/example-repo"
HUMAN = {"example-po"}

#: A Feature id with no `Docs/features/<id>/` directory in this repository.
CLEAN_FEATURE = "999"

TECH_SPEC_REL = "skills/tech-spec/SKILL.md"
VERIFY_REL = "skills/verify/SKILL.md"
TASK_PLAN_REL = "skills/task-plan/SKILL.md"
SCOPE_CHANGE_REL = "skills/_shared/scope-change.md"


#: Identifiers verified to have real definitions at the bound epoch.
IMPLEMENTS = {
    "prd": ["PRD-H03", "PRD-U05"],
    "aj": ["AJ-20"],
    "ts": ["TS-31a"],
    "register": ["RS-26"],
    "baselineDecisions": ["R-9"],
    "responsibilities": ["R5"],
    "principles": ["PP-02"],
}

AUTHORITIES = [
    {"path": "Docs/product/prd.md", "governs": ["PRD-H03", "PRD-U05"]},
    {"path": "Docs/product/acceptance-journeys.md", "governs": ["AJ-20"]},
]

PROSE_BODIES = {
    "Must include": "- The bounded slice of PRD-H03 named by the binding.\n- AJ-20 end to end.",
    "Must not change": "- R1-R7 ownership.\n- The bound epoch's meaning.",
    "Current runtime and code paths": "scripts/governance/dia_definition.py:326-540.",
    "Local implementation resolutions": "The emitter lives in the declaration module.",
    "Known runtime drift": "None observed against the bound epoch.",
    "Approved bounded Product-Owner clarifications": "None beyond the frozen PRD decisions.",
    "Testing and evidence": "Behavioural coverage per matrix row T8-M1..T8-M7.",
    "Rollback": "Revert the profile commit; no migration and no runtime change.",
    # #710 T8 (A1, AC24): the closed section set gains "Estimate", with the M6 structure.
    "Estimate": (
        "### Effort\n\n| | P50 | P90 |\n|---|---|---|\n| Critical path | 2 h | 5 h |\n\n"
        "### Proof and validation cardinality\n\nOne configuration; largest node 30 s.\n\n"
        "### Confidence and unknowns\n\nMEDIUM.\n\n"
        "### Cheaper safe alternative\n\nNone cheaper that is safe.\n\n"
        "### Actuals and forecast\n\nNot started.\n\n"
        "### External obligations\n\n"
        "| Id | Obligation | Owner | Evidence / status | Blocks |\n|---|---|---|---|---|"
    ),
    "Escalation": "No upstream escalation is required by this profile.",
}

#: The two upstream escalation tokens FR-16a names, verbatim.
ESCALATION_TOKENS = ("MASTER PRD CHANGE REQUIRED", "ARCHITECTURE ESCALATION REQUIRED")

#: The five conversion re-plan steps, in the ONLY order FR-4 permits.
#: #443 (NR-8) merged "re-review" and "re-decide" into the one planning gate
#: and replaced "re-fingerprint" with recomputing the whole package id.
REPLAN_SEQUENCE = ("re-plan", "reconcile by key", "recompute the package id", "re-review")


# ---------------------------------------------------------------------------
# repository helpers
# ---------------------------------------------------------------------------


def _worktree(rel_path: str) -> str:
    path = ROOT / rel_path
    assert path.is_file(), f"missing file: {rel_path}"
    return path.read_bytes().decode("utf-8").replace("\r\n", "\n")


# ---------------------------------------------------------------------------
# markdown helpers
# ---------------------------------------------------------------------------


def _sections(text: str) -> list[tuple[str, str]]:
    """``[(heading, body), ...]`` for every `##` section, fenced blocks skipped."""
    out: list[list] = []
    current = None
    fenced = False
    for line in text.splitlines():
        if line.lstrip().startswith("```"):
            fenced = not fenced
        elif not fenced and line.startswith("## "):
            current = [line[3:].strip(), []]
            out.append(current)
            continue
        if current is not None:
            current[1].append(line)
    return [(heading, "\n".join(body)) for heading, body in out]


def _section(text: str, prefix: str, *, where: str) -> str:
    """The body of the one `##` section whose heading starts with `prefix`."""
    matches = [
        (heading, body)
        for heading, body in _sections(text)
        if heading.lower().startswith(prefix.lower())
    ]
    assert matches, f"{where} carries no `## {prefix}...` section"
    assert len(matches) == 1, f"{where} carries {len(matches)} `## {prefix}...` sections"
    return matches[0][1]


def _heading_index(text: str, prefix: str) -> int:
    for index, (heading, _) in enumerate(_sections(text)):
        if heading.lower().startswith(prefix.lower()):
            return index
    return -1


def _cited(text: str, module: str) -> set[str]:
    """Every `<module>.<symbol>` the instruction text names."""
    return set(re.findall(rf"\b{re.escape(module)}\.([A-Za-z_][A-Za-z0-9_]*)", text))


def _attr(module, name: str):
    value = getattr(module, name, None)
    assert value is not None, f"{module.__name__}.{name} is missing"
    return value


def _normalized(text: str) -> str:
    return " ".join(text.lower().split())


# ---------------------------------------------------------------------------
# The approved F431-T8 additions, each `(first bytes of the addition, first
# bytes of the text that FOLLOWS it)`. Removing the half-open slice between
# the two must rejoin the surrounding bytes EXACTLY as the base has them, so
# the comparison stays a byte comparison over the whole remainder — every
# section the additions do not touch included. Copied in shape from F431-T7's
# `T7_SKILL_ADDITIONS` / `_without_t7_skill_additions`.
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# real artifacts — a real profile, real envelope comments
# ---------------------------------------------------------------------------


def _mode_body(mode: str = "release-derived") -> str:
    # #798: a historical `fast-fix` marker is still read but never written.
    return '# Feature\n\n```dia-mode\n{"v": 1, "mode": "' + mode + '"}\n```\n'


def _profile(**overrides) -> str:
    kwargs = {
        "feature": CLEAN_FEATURE,
        "title": "Bounded Release-1 slice",
        "release": "release-1",
        "release_feature": "F-A",
        "milestone": "M0",
        "authority_epoch": EPOCH,
        "authorities": AUTHORITIES,
        "implements": IMPLEMENTS,
        "escalations": [],
        "sections": dict(PROSE_BODIES),
    }
    kwargs.update(overrides)
    return dd.build_derived_profile(**kwargs)


def _comment(id_, body, *, author="chatgpt-connector", created="2026-09-09T00:00:00Z"):
    return {
        "id": id_,
        "body": body,
        "author_login": author,
        "issue_url": f"https://api.github.com/repos/{REPO}/issues/{FEATURE}",
        "created_at": created,
        "updated_at": created,
    }


def _review_comment(*, id_, review_type, revision, verdict="pass", suggestions=(), created=None):
    payload = {
        "v": 1,
        "reviewType": review_type,
        "subject": FEATURE,
        "reviewedRevision": revision,
        "verdict": verdict,
        "suggestions": list(suggestions),
    }
    kwargs = {"created": created} if created else {}
    return _comment(id_, f"```dia-review\n{json.dumps(payload)}\n```", **kwargs)


def _decision_comment(*, id_, review_id, approved=(), rejected=(), decision="accept", created=None):
    payload = {
        "v": 1,
        "reviewCommentId": review_id,
        "decision": decision,
        "approvedSuggestionIds": list(approved),
        "rejectedSuggestionIds": list(rejected),
    }
    kwargs = {"created": created} if created else {}
    return _comment(
        id_,
        f"```dia-decision\n{json.dumps(payload)}\n```",
        author=sorted(HUMAN)[0],
        **kwargs,
    )


# ===========================================================================
# T8-M1 — `tech-spec` refuses a release-derived subject (FR-5)
# ===========================================================================


def _tech_spec_mode_gate() -> str:
    return _section(_worktree(TECH_SPEC_REL), "Mode gate", where=TECH_SPEC_REL)


def test_m1_the_tech_spec_mode_gate_precedes_the_preconditions_and_every_operation():
    """The refusal is worthless if it runs after the command has already read
    the PRD or written the profile."""
    text = _worktree(TECH_SPEC_REL)
    gate = _heading_index(text, "Mode gate")
    preconditions = _heading_index(text, "Preconditions")
    operations = _heading_index(text, "Operations")
    assert gate >= 0, f"{TECH_SPEC_REL} carries no `## Mode gate ...` section (FR-5)"
    assert preconditions >= 0 and operations >= 0
    assert gate < preconditions < operations, (
        "the Release-derived mode gate must come BEFORE the preconditions and "
        f"the Operations, got mode-gate={gate}, preconditions={preconditions}, "
        f"operations={operations}"
    )


def test_m1_the_mode_gate_keys_on_the_existing_mode_primitives_and_they_really_refuse():
    """Run the two-module chain the gate NAMES over real issue bodies: it must
    select the refusal for release-derived and for nothing else."""
    gate = _tech_spec_mode_gate()
    assert "extract_dia_mode" in _cited(gate, "dia_definition"), (
        "the mode gate must resolve the mode through the existing "
        "dia_definition.extract_dia_mode parser — no second parser, no heuristic"
    )
    assert "is_release_derived_mode" in _cited(gate, "dia_implement"), (
        "the mode gate must select the refusal through the existing "
        "dia_implement.is_release_derived_mode predicate"
    )
    extract = _attr(dd, "extract_dia_mode")
    is_release_derived = _attr(di, "is_release_derived_mode")
    assert is_release_derived(extract(_mode_body("release-derived"))) is True
    assert is_release_derived(extract("# Feature\n\nno marker at all\n")) is False
    assert is_release_derived(extract(_mode_body("fast-fix"))) is False


def test_m1_the_gate_refuses_with_a_reason_and_never_writes_the_profile():
    gate = _normalized(_tech_spec_mode_gate())
    assert "refuse" in gate, "the mode gate must REFUSE, not warn"
    assert "stop" in gate, "the mode gate must stop the command"
    assert "never overwrite" in gate or "never overwrites" in gate, (
        "the mode gate must state that the existing profile is never overwritten"
    )
    assert "<feature_docs_dir>/<id>/tech-spec.md" in gate, (
        "the refusal must name the profile path it declines to write"
    )
    assert "definition time" in gate or "definition-time" in gate, (
        "the refusal must say the profile was already produced at definition time"
    )


def test_m1_the_gate_names_the_single_owner_and_the_profile_path_it_declines_to_write():
    """One owner, asserted against the real path builder — not a prose path
    that could drift away from the one `feature-define` actually writes."""
    gate = _tech_spec_mode_gate()
    normalized = _normalized(gate)
    assert "define feature --release-derived" in normalized, (
        "the refusal must name the ONE owner that produces the profile"
    )
    path_builder = _attr(dd, "derived_profile_path")
    assert path_builder(CLEAN_FEATURE) == f"Docs/features/{CLEAN_FEATURE}/tech-spec.md"
    assert "tech-spec.md" in gate


@needs_epoch_history
def test_m1_the_definition_time_profile_is_already_review_ready_so_a_second_writer_overwrites_it():
    """The one-owner contract, proven rather than asserted: the definition-time
    write already passes the pre-handoff review-ready gate, so a `tech-spec`
    run over the same path could only destroy an approved artifact."""
    profile = _profile()
    result = dd.validate_derived_profile(ROOT, CLEAN_FEATURE, _mode_body(), profile)
    assert result["profile_path"] == dd.derived_profile_path(CLEAN_FEATURE)
    assert result["binding"]["authorityEpoch"] == EPOCH
    for name in dd.DERIVED_PROFILE_SECTIONS:
        assert any(
            heading.lower().startswith(name.lower()) for heading, _ in _sections(profile)
        ), f"the definition-time profile is missing the required section {name!r}"


# ===========================================================================
# T8-M2 — no ownership gap for approved suggestions (FR-5)
# ===========================================================================


def test_m2_the_existing_planning_gate_binds_to_a_derived_profile_package_unchanged():
    """A `changes-requested` review on the derived profile plus a human accept
    is consumed by the REAL, unmodified planning gate — this is why no new
    review type and no new owner is needed. #443 (NR-8/NR-9) moved the bound
    value from the bare profile revision to the planning package id, with
    `"none"` in the PRD slot; the gate itself is untouched."""
    package_id = dd.compute_planning_package_id(None, PROFILE_REV, None)
    comments = [
        _review_comment(
            id_=8001,
            review_type="planning",
            revision=package_id,
            verdict="changes-requested",
            suggestions=[{"id": "S1", "classification": "blocking"}],
        ),
        _decision_comment(id_=8002, review_id=8001, approved=["S1"]),
    ]
    gate = de.consume_planning_decision(comments, REPO, FEATURE, "planning", package_id, HUMAN)
    assert gate["approved_suggestion_ids"] == ["S1"]
    assert gate["review"]["reviewedRevision"] == package_id
    assert de.PLANNING_REVIEW_TYPES == {"planning"}


def test_m2_the_refusal_routes_approved_suggestions_to_the_existing_apply_path():
    gate = _tech_spec_mode_gate()
    normalized = _normalized(gate)
    assert "skills/_shared/apply-review.md" in gate, (
        "the refusal must name where approved derived-profile suggestions ARE applied, "
        "through the existing apply-review procedure — otherwise it leaves the human "
        "with no next action (the ownership gap)"
    )
    assert "changes-requested" in normalized


def test_m2_apply_review_still_owns_applying_approved_suggestions():
    """The consuming half of the routing: the path the refusal points at must
    exist, and it must consume the ONE planning decision."""
    live = _worktree("skills/_shared/apply-review.md")
    assert "consume_planning_decision" in live
    assert '"planning"' in live
    assert "Apply only the approved IDs" in live


# ===========================================================================
# T8-M3 — `verify` sources traceability rows from the profile (FR-14)
# ===========================================================================


def _verify_release_derived_branch() -> str:
    text = _worktree(VERIFY_REL)
    marker = "**Release-derived Features (FR-14)"
    start = text.find(marker)
    assert start >= 0, (
        f"{VERIFY_REL} carries no Release-derived traceability row source — a "
        "Release-derived Feature has no Docs/features/<id>/PRD.md to build rows from (FR-14)"
    )
    end = text.find("4. **Gaps.**", start)
    assert end > start
    return text[start:end]


def test_m3_verify_resolves_the_feature_mode_before_choosing_the_row_source():
    preconditions = _section(_worktree(VERIFY_REL), "Preconditions", where=VERIFY_REL)
    assert "extract_dia_mode" in _cited(preconditions, "dia_definition"), (
        "verify must resolve the Feature mode through the existing parser before "
        "choosing a traceability row source"
    )
    assert "is_release_derived_mode" in _cited(preconditions, "dia_implement")
    extract = _attr(dd, "extract_dia_mode")
    is_release_derived = _attr(di, "is_release_derived_mode")
    assert is_release_derived(extract(_mode_body("release-derived"))) is True
    assert is_release_derived(extract("# Feature\n\nno marker at all\n")) is False


def test_m3_the_release_derived_row_source_is_the_profile_and_really_produces_rows():
    """Run the primitives the branch NAMES over a real profile: every consumed
    identifier and every Must-include item must become a row."""
    branch = _verify_release_derived_branch()
    named = _cited(branch, "dia_definition")
    assert "extract_dia_derived" in named, (
        "the profile's consumed identifiers must be read through the existing "
        "dia_definition.extract_dia_derived binding parser"
    )
    assert "split_profile_sections" in named, (
        "the profile's Must include / Must not change rows must be read through the "
        "existing dia_definition.split_profile_sections parser"
    )
    assert "tech-spec.md" in branch, "the branch must name the profile path"

    profile = _profile()
    binding = _attr(dd, "extract_dia_derived")(profile)
    identifier_rows = [
        (key, identifier)
        for key, identifiers in binding["implements"].items()
        for identifier in identifiers
    ]
    assert identifier_rows, "the profile-sourced identifier rows must not be empty"
    assert {key for key, _ in identifier_rows} == set(IMPLEMENTS)
    assert ("prd", "PRD-H03") in identifier_rows

    sections = dict(_attr(dd, "split_profile_sections")(profile))
    must_include = next(body for heading, body in sections.items() if heading == "Must include")
    assert must_include.strip(), "the Must include section must supply rows"
    assert any(heading == "Must not change" for heading in sections)


@needs_epoch_history
def test_m3_the_release_derived_branch_reads_authority_only_at_the_bound_epoch():
    branch = _verify_release_derived_branch()
    assert "read_authority_at_epoch" in _cited(branch, "dia_definition"), (
        "upstream authority must be read at the BOUND EPOCH, never at the repository tip (FR-17)"
    )
    reader = _attr(dd, "read_authority_at_epoch")
    binding = _attr(dd, "extract_dia_derived")(_profile())
    body = reader(ROOT, binding, "Docs/product/prd.md")
    assert "PRD-H03" in body, "the authority read at the bound epoch must be the real document"


def test_m3_the_standalone_row_source_is_still_prd_md_and_step_one_is_unchanged():
    """The PRD-sourced row source the standalone path depends on stays; the
    Release-derived branch is beside it, never in place of it. (#798 r5: Verify's
    rows are the A9.2 per-AC checklist.)"""
    live = _worktree(VERIFY_REL)
    sentence = (
        "one row per approved acceptance criterion of `<feature_docs_dir>/<id>/PRD.md` at the "
        "scope SHA"
    )
    assert sentence in " ".join(live.split()), (
        "the standalone PRD row source must still be present (FR-18)"
    )
    assert "<feature_docs_dir>/<id>/PRD.md" in live
    assert "no `dia-mode` marker" in _verify_release_derived_branch(), (
        "the branch must state that a Feature with no marker keeps the PRD row source"
    )


def test_m3_an_open_escalation_in_the_profile_is_an_out_of_scope_gap():
    """`verify` may never resolve an upstream escalation locally; and the
    binding validator really does fail closed on one."""
    branch_and_stops = _verify_release_derived_branch() + _section(
        _worktree(VERIFY_REL), "Stop conditions", where=VERIFY_REL
    )
    normalized = _normalized(branch_and_stops)
    assert "escalation" in normalized
    assert "skills/_shared/scope-change.md" in branch_and_stops, (
        "an upstream escalation is a scope-change stop, never a local repair"
    )
    with pytest.raises(dd.DerivedBindingError) as excinfo:
        dd.validate_derived_binding(_mode_body(), _profile(escalations=["MASTER PRD CHANGE"]))
    assert excinfo.value.reason == dd.BINDING_OPEN_ESCALATIONS


# ===========================================================================
# T8-M4 — the conversion re-plan sequencing is recorded (FR-4)
# ===========================================================================


def _replan_section() -> str:
    return _section(_worktree(TASK_PLAN_REL), "Release-derived conversion", where=TASK_PLAN_REL)


def test_m4_task_plan_records_the_conversion_steps_in_the_required_order():
    section = _normalized(_replan_section())
    positions = []
    for step in REPLAN_SEQUENCE:
        index = section.find(step)
        assert index >= 0, (
            f"the conversion re-plan sequence step {step!r} is missing from {TASK_PLAN_REL} "
            f"(FR-4 condition 10)"
        )
        positions.append(index)
    assert positions == sorted(positions), (
        "the steps must appear in the order re-plan -> reconcile by key -> "
        f"recompute the package id -> re-review; got positions {positions}"
    )


def test_m4_every_primitive_the_sequence_names_exists_and_is_the_existing_one():
    section = _replan_section()
    named = _cited(section, "dia_definition")
    assert "reconcile_tasks_by_key" in named
    assert "compute_task_plan_fingerprint" in named
    reconcile = _attr(dd, "reconcile_tasks_by_key")
    fingerprint = _attr(dd, "compute_task_plan_fingerprint")
    existing = [(501, dd.build_dia_task_block("T1")), (502, dd.build_dia_task_block("T2"))]
    assert reconcile(existing, ["T1", "T2", "T3"]) == {"T1": 501, "T2": 502, "T3": None}
    assert len(fingerprint([{"n": 501, "key": "T1", "body": "b"}], [])) == 64


def test_m4_a_conversion_that_touches_no_task_leaves_the_fingerprint_byte_identical():
    """Why the sequence has to be an INSTRUCTION rather than an inference: a
    matching fingerprint is not evidence that any of it happened."""
    tasks = [{"n": 501, "key": "T1", "body": "unchanged body"}]
    edges: list[list[int]] = []
    before = dd.compute_task_plan_fingerprint(tasks, edges)
    after = dd.compute_task_plan_fingerprint(tasks, edges)
    assert before == after
    assert "byte-identical" in _normalized(_replan_section()), (
        "the section must warn that an unchanged fingerprint proves nothing"
    )


def test_m4_the_sequence_is_bound_to_the_release_derived_mode_only():
    section = _replan_section()
    assert "is_release_derived_mode" in _cited(section, "dia_implement"), (
        "the sequencing must be mode-guarded — a standalone task-plan run never enters it"
    )
    assert "extract_dia_mode" in _cited(section, "dia_definition")
    normalized = _normalized(section)
    assert "CONVERSION_TRIGGER" in _cited(section, "dia_definition"), (
        "the section must name the conversion entry point it follows — through the ONE "
        "constant that declares it, because `feature-define` is the only installed skill "
        "permitted to carry the trigger literal (F431-T5, "
        "test_m1_no_other_installed_skill_claims_the_conversion_trigger)"
    )
    assert dd.CONVERSION_TRIGGER == "Convert feature #N to release-derived"
    assert "no code change" in normalized, (
        "the section must state that task-plan needs no code change (FR-11)"
    )


def test_m4_the_unobservable_reconcile_by_key_step_is_owned_here():
    """FR-4 conditions 9-10 are declared by `dia_definition` and decided
    elsewhere; the deferral must land somewhere — here.

    #443 (NR-8) deleted the implement-time ordering gate: condition 9 is now
    structural, because a conversion moves the package id's PRD and design
    slots, so a pre-conversion approval can never cover the post-conversion
    package. Condition 10 is still unobservable and still owned by this
    instruction."""
    assert not hasattr(di, "assert_release_derived_decision_ordering"), (
        "the implement-time ordering gate is deleted (#443, NR-8)"
    )
    deferred = {p.number for p in dd.CONVERSION_DEFERRED_CONDITIONS}
    assert deferred == {9, 10}
    section = _replan_section()
    assert "CONVERT_REPLAN_SEQUENCE_INCOMPLETE" in section or (
        dd.CONVERT_REPLAN_SEQUENCE_INCOMPLETE in section
    ), "the section must name condition 10's refusal reason"
    assert "compute_planning_package_id" in _cited(section, "dia_definition") or (
        "compute_planning_package_id" in section
    ), "the section must name the identity that makes condition 9 structural"
    normalized = _normalized(section)
    assert "machine-observable" in normalized or "observable" in normalized, (
        "the section must state which half of the sequence the machine can see, so "
        "reconcile-by-key is not silently assumed to be enforced"
    )


# ===========================================================================
# T8-M5 — `task-plan` requires no code change (FR-11)
# ===========================================================================


# ===========================================================================
# T8-M6 — escalation-token routing, no `escalation` classification (FR-16a)
# ===========================================================================


def test_m6_the_classification_vocabulary_is_exactly_the_existing_three():
    """The whole-module byte-identity half compared `dia_envelope.py` against the
    blob at the frozen base; #443/NR-7 removes it. The vocabulary claim is read
    LIVE off the real module and is kept."""
    assert de.CLASSIFICATIONS == {"blocking", "scope-change", "optional"}


def test_m6_the_real_envelope_parser_refuses_an_escalation_classification():
    body = json.dumps(
        {
            "v": 1,
            "reviewType": "planning",
            "subject": FEATURE,
            "reviewedRevision": PROFILE_REV,
            "verdict": "changes-requested",
            "suggestions": [{"id": "S1", "classification": "escalation"}],
        }
    )
    with pytest.raises(de.EnvelopeError) as excinfo:
        de.parse_dia_review(f"```dia-review\n{body}\n```")
    assert "invalid classification" in str(excinfo.value)


def test_m6_an_escalation_token_rides_on_an_existing_classification_and_parses():
    """The token is explanatory finding text; the machine classification stays
    `blocking`. The real parser accepts exactly that."""
    comment = _review_comment(
        id_=8101,
        review_type="planning",
        revision=PROFILE_REV,
        verdict="changes-requested",
        suggestions=[{"id": "S1", "classification": "blocking"}],
    )
    comment["body"] = (
        f"S1 — {ESCALATION_TOKENS[0]}: the slice cannot be delivered without changing "
        f"PRD-H03 upstream.\n\n{comment['body']}"
    )
    review = de.parse_dia_review(comment["body"])
    assert review["suggestions"] == [{"id": "S1", "classification": "blocking"}]
    assert ESCALATION_TOKENS[0] in comment["body"]


def test_m6_scope_change_routes_both_escalation_tokens_through_the_existing_vocabulary():
    section = _section(_worktree(SCOPE_CHANGE_REL), "Upstream escalation tokens", where=SCOPE_CHANGE_REL)
    for token in ESCALATION_TOKENS:
        assert token in section, f"the routing must name the escalation token {token!r}"
    for classification in sorted(de.CLASSIFICATIONS):
        assert classification in section, (
            f"the routing must say what happens for classification {classification!r}"
        )
    normalized = _normalized(section)
    assert "no `escalation` classification" in normalized or (
        "no escalation classification" in normalized
    ), "the routing must state that no escalation classification exists"
    assert "dia_envelope" in section, "the routing must cite the unchanged envelope vocabulary"
    assert "escalation section" in normalized, (
        "the routing must tie the token to the profile's explicit escalation section"
    )


def test_m6_no_escalation_classification_appears_anywhere_in_the_governance_surface():
    """A value-shaped `escalation` classification anywhere — a skill, a
    playbook, a governance module — would be a second vocabulary."""
    patterns = (
        re.compile(r'"classification"\s*:\s*"escalation"'),
        re.compile(r"'classification'\s*:\s*'escalation'"),
        re.compile(r"classification\s*=\s*[\"']escalation[\"']"),
        re.compile(r"`escalation`\s*classification\s*(?:value|is\s*added|exists\b(?!\.))"),
    )
    surface = sorted(
        list((ROOT / "scripts" / "governance").glob("*.py"))
        + list((ROOT / "skills").rglob("*.md"))
        + list((ROOT / "Docs" / "governance" / "chatgpt-playbooks").glob("*.md"))
    )
    offenders = []
    for path in surface:
        text = path.read_text(encoding="utf-8", errors="replace")
        for pattern in patterns:
            if pattern.search(text):
                offenders.append(f"{path.relative_to(ROOT)}: {pattern.pattern}")
    assert offenders == [], f"an `escalation` classification appeared: {offenders}"


# ===========================================================================
# T8-M7 — exactly seven installed skills, workflow invariants hold
# ===========================================================================


def test_m7_exactly_seven_installed_skills_each_disable_model_invocation():
    assert len(inst.SKILLS) == 7
    assert inst.SKILLS == vw.SEVEN_LEAN
    for name in inst.SKILLS:
        assert "disable-model-invocation: true" in _worktree(f"skills/{name}/SKILL.md"), name


def test_m7_validate_workflow_reports_no_failures():
    failures = vw.run_checks()
    assert failures == [], "validate_workflow.py must pass: " + "; ".join(failures)


# ===========================================================================
# Boundary regression
# ===========================================================================


def test_boundary_extract_dia_mode_feeds_is_release_derived_mode_across_both_modules():
    """The narrowest genuine cross-module producer -> consumer call in this
    task: `dia_definition.extract_dia_mode` (producer) hands its validated
    marker dict to `dia_implement.is_release_derived_mode` (consumer). Both new
    mode guards — `tech-spec`'s refusal and `verify`'s row-source choice — are
    exactly this call, so it is asserted end to end over real issue bodies
    rather than assumed."""
    produced = dd.extract_dia_mode(_mode_body("release-derived"))
    assert produced == {"v": 1, "mode": dd.RELEASE_DERIVED_MODE}
    assert di.is_release_derived_mode(produced) is True

    fast_fix = dd.extract_dia_mode(_mode_body("fast-fix"))
    assert di.is_release_derived_mode(fast_fix) is False

    standalone = dd.extract_dia_mode("# Feature\n\nno marker at all\n")
    assert standalone is None
    assert di.is_release_derived_mode(standalone) is False

    with pytest.raises(dd.DefinitionError):
        dd.extract_dia_mode("# Feature\n\n```dia-mode\n{\"v\": 1, \"mode\": \"slow-fix\"}\n```\n")
