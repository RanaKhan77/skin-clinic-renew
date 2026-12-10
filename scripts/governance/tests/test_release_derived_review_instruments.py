"""F431-T9 (#440) — the Release-derived review instruments.

FR-16's authority violations are **semantic**: a profile can cite a real,
resolvable identifier and still locally alter what that identifier authorises.
Deterministic workflow code cannot settle that, and this Feature does not
pretend otherwise — the PRD requires **review-instrument evidence** here, i.e.
static proof that the review playbooks and the derived-profile template carry
the required axes and the escalation section. No machine analysis of meaning,
no LLM judge and no document-dependency engine is introduced by this task, and
these tests must never be read as claiming one exists.

What is nevertheless exercised at runtime, and not merely grepped:

* every playbook example this task touches is driven through the **real**
  `dia_markers` parser and the **real** `dia_envelope` producer/consumer —
  `review-planning.md` still drives a complete planning gate through
  `dia_envelope.consume_planning_decision`;
* the classification and review-type vocabularies asserted here are read off
  the live `dia_envelope` module, never copied into this file;
* `validate_workflow.run_checks()` is executed, so check 9 (playbooks carry no
  mutation operation) is proved by the real checker over the edited files.

The frozen byte-identity and material-scope assertions this suite used to carry
are removed by Feature #443 (NR-7): they compared the worktree against a blob at
a pinned historical revision, so they expired whenever a later sibling task
landed. Every remaining assertion reads the CURRENT tree or exercises the
CURRENT code.

Feature #443 (NR-8) also merged the three planning playbooks into one, so the
FR-10 axes, the FR-16 blocking-authority block and the downstream input
resolution are all asserted against `review-planning.md` now. The axes and the
obligations are unchanged; only the file that carries them moved.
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

import dia_envelope as de  # noqa: E402
import install_skills as inst  # noqa: E402
import validate_workflow as vw  # noqa: E402
from dia_markers import find_fenced_blocks  # noqa: E402

PLAYBOOK_DIR_REL = "Docs/governance/chatgpt-playbooks"
PLANNING_PB = f"{PLAYBOOK_DIR_REL}/review-planning.md"
FINAL_ACCEPTANCE_PB = f"{PLAYBOOK_DIR_REL}/final-acceptance-review.md"
DISCOVERED_BUGS_PB = f"{PLAYBOOK_DIR_REL}/review-discovered-bugs.md"
README_LEAN = f"{PLAYBOOK_DIR_REL}/README-lean.md"
PROFILE_TEMPLATE = "Docs/templates/tech-spec.md"


#: The playbooks whose required inputs were unresolvable for a Release-derived
#: Feature (tech spec, "Downstream review playbooks (FR-10, S5)"). The task-plan
#: playbook merged into `review-planning.md` (#443, NR-8), which carries the same
#: obligation in its own Inputs section.
DOWNSTREAM_PLAYBOOKS = (PLANNING_PB, FINAL_ACCEPTANCE_PB, DISCOVERED_BUGS_PB)


REPO = "example-org/example-repo"
HUMAN = {"example-po"}

# ---------------------------------------------------------------------------
# T9-M1 — the ten FR-10 mode-conditional axes
# ---------------------------------------------------------------------------

#: (axis id, substrings that MUST all appear in that axis's row, FR-10 wording).
#: The wording column is the PRD sentence each row must carry the substance of;
#: it is documentation for a reader of a failure, not itself asserted.
MODE_CONDITIONAL_AXES = (
    ("D1", ("epoch", "authorityepoch"), "correctness of the bound Release authority epoch"),
    ("D2", ("implements", "namespace"), "completeness of ID mappings"),
    ("D3", ("master", "product requirement"), "no local change to master product requirements"),
    ("D4", ("architecture", "ownership"), "no local architecture / responsibility-ownership change"),
    ("D5", ("inv#", "weaken"), "no invariant weakening"),
    ("D6", ("local implementation resolution",), "completeness of local implementation resolution"),
    ("D7", ("must include", "must not change"), "Must Include / Must Not Change"),
    ("D8", ("testing", "rollback"), "testing and rollback"),
    ("D9", ("canonical",), "canonical impact"),
    ("D10", ("upstream escalation",), "whether an upstream escalation is required"),
)

#: Instructions that would ask the derived profile to RESTATE upstream content.
#: Their presence inverts critical contract 5 (the profile is never asked to
#: duplicate master product or architecture content), so the prohibition being
#: present is not enough on its own — the inverse must also be absent.
DUPLICATION_INSTRUCTION_PATTERNS = (
    r"\bthe profile must (?:restate|reproduce|duplicate|copy|quote in full)\b",
    r"\brequire the profile to (?:restate|reproduce|duplicate|copy)\b",
    r"\bprofile\b[^.\n]{0,60}\bmust (?:restate|reproduce|duplicate|copy) (?:the )?(?:master|upstream|architecture)\b",
)

# ---------------------------------------------------------------------------
# T9-M2 — the FR-16 blocking authority axes
# ---------------------------------------------------------------------------

#: (row key, substrings that MUST all appear in that FR-16 axis row).
FR16_BLOCKING_AXES = (
    ("master-prd", ("`prd-h*`", "`prd-u*`")),
    ("acceptance-journey", ("`aj-*`",)),
    ("frozen-tech-spec", ("`ts-*`",)),
    ("responsibility-ownership", ("`r1`", "`r7`", "ownership")),
    ("invariant", ("`inv#", "weaken")),
    ("product-principle", ("`pp-*`",)),
    ("baseline-decision", ("`r-n`", "`q*`")),
    ("register-disposition", ("`rs-*`", "`rm-*`", "non-authorising")),
    ("outside-baseline", ("outside the bound release baseline",)),
)

# ---------------------------------------------------------------------------
# T9-M8 — no false machine-semantic claim
# ---------------------------------------------------------------------------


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


def _normalized(text: str) -> str:
    return " ".join(text.lower().split())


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


def _mode_conditional_section() -> str:
    """The one `##` section of the tech-spec playbook that carries the FR-10
    Release-derived axes."""
    matches = [
        body
        for heading, body in _sections(_worktree(PLANNING_PB))
        if "release-derived" in heading.lower()
    ]
    assert len(matches) == 1, (
        f"{PLANNING_PB} must carry exactly one `##` Release-derived section "
        f"(FR-10 mode-conditional axes); found {len(matches)}"
    )
    return matches[0]


def _table_rows(section: str) -> list[list[str]]:
    """Every markdown table row in ``section`` as its list of trimmed cells."""
    rows = []
    for line in section.splitlines():
        stripped = line.strip()
        if not stripped.startswith("|") or not stripped.endswith("|"):
            continue
        cells = [cell.strip() for cell in stripped.strip("|").split("|")]
        if all(set(cell) <= set("-: ") for cell in cells):
            continue  # separator row
        rows.append(cells)
    return rows


def _axis_row(axis_id: str) -> str:
    """The FR-10 axis row keyed by ``axis_id`` (D1..D10), lower-cased."""
    section = _mode_conditional_section()
    for cells in _table_rows(section):
        if cells and cells[0].strip("* `") == axis_id:
            return _normalized(" ".join(cells))
    raise AssertionError(
        f"{PLANNING_PB} carries no Release-derived axis row {axis_id!r}; "
        f"rows present: {[c[0] for c in _table_rows(section) if c]}"
    )


def _fr16_section() -> str:
    """The FR-16 blocking-axis block inside the Release-derived section."""
    section = _mode_conditional_section()
    marker = None
    for line in section.splitlines():
        if line.startswith("### ") and "fr-16)" in line.lower():
            marker = line
            break
    assert marker is not None, (
        f"{PLANNING_PB}'s Release-derived section must carry a `###` "
        f"blocking-authority-axes heading citing FR-16"
    )
    body = section.split(marker, 1)[1]
    for line in body.splitlines():
        if line.startswith("### "):
            body = body.split(line, 1)[0]
            break
    return body


def _comment(id_, body, author="chatgpt-connector", subject=289, repo=REPO,
             created="2026-07-17T00:00:00Z", updated=None):
    return {
        "id": id_, "body": body, "author_login": author,
        "issue_url": f"https://api.github.com/repos/{repo}/issues/{subject}",
        "created_at": created, "updated_at": updated or created,
    }


def _fenced(tag: str, obj: dict) -> str:
    return f"prose\n\n```{tag}\n{json.dumps(obj)}\n```"


# ===========================================================================
# T9-M1 — FR-10 mode-conditional axes (AC1)
# ===========================================================================


def test_m1_the_tech_spec_playbook_carries_one_release_derived_axis_section():
    section = _mode_conditional_section()
    assert "fr-10" in section.lower(), (
        "the Release-derived section must cite FR-10, the requirement it implements"
    )


@pytest.mark.parametrize("axis_id,needles,wording", MODE_CONDITIONAL_AXES,
                         ids=[axis[0] for axis in MODE_CONDITIONAL_AXES])
def test_m1_each_of_the_ten_mode_conditional_axes_is_present(axis_id, needles, wording):
    row = _axis_row(axis_id)
    for needle in needles:
        assert needle in row, f"axis {axis_id} ({wording}) is missing {needle!r}: {row!r}"


def test_m1_the_axis_set_is_exactly_ten_and_nothing_else():
    ids = [
        cells[0].strip("* `")
        for cells in _table_rows(_mode_conditional_section())
        if cells and re.fullmatch(r"D\d+", cells[0].strip("* `"))
    ]
    assert ids == [axis[0] for axis in MODE_CONDITIONAL_AXES], (
        f"FR-10 names exactly ten axes, in order; found {ids}"
    )


def test_m1_the_axes_apply_only_when_the_feature_is_explicitly_release_derived():
    """FR-2: no heuristic. The axes are conditional on the explicit marker, and
    the playbook must say so — an unconditional section would silently impose
    Release-derived checks on every standalone Feature."""
    normalized = _normalized(_mode_conditional_section())
    assert "`dia-mode`" in normalized or "dia-mode" in normalized, (
        "the section must name the explicit `dia-mode` marker as its condition"
    )
    assert "only" in normalized, "the section must state that the axes apply ONLY in this mode"
    assert "standalone" in normalized or "every other feature" in normalized, (
        "the section must say what happens for a Feature that is not release-derived"
    )


def test_m1_the_profile_is_never_asked_to_duplicate_master_content():
    """Critical contract 5. Asserted in BOTH directions: the prohibition is
    stated, and no instruction requiring duplication appears — a playbook that
    merely dropped the sentence, or that inverted it, fails here."""
    text = _worktree(PLANNING_PB)
    normalized = _normalized(text)
    assert "duplicate" in normalized or "restate" in normalized, (
        "the playbook must state that the profile does not duplicate upstream content"
    )
    assert ("not ask the profile to duplicate" in normalized
            or "do not ask the profile to duplicate" in normalized
            or "never asked to duplicate" in normalized), (
        "FR-10's closing sentence — the profile must not be asked to duplicate master "
        "product or architecture content — is missing"
    )
    for pattern in DUPLICATION_INSTRUCTION_PATTERNS:
        match = re.search(pattern, normalized)
        assert match is None, (
            f"{PLANNING_PB} instructs the profile to duplicate upstream content "
            f"({match.group(0)!r}) — that recreates the second-authority problem "
            f"this mode exists to remove"
        )


def test_m1_the_derived_profile_template_carries_the_escalation_section():
    """The other half of FR-16's review-instrument evidence: the instrument is
    the playbook AND the profile template. The template section landed with
    F431-T4; this task must not regress it."""
    headings = [heading.lower() for heading, _ in _sections(_worktree(PROFILE_TEMPLATE))]
    assert "escalation" in headings, (
        f"{PROFILE_TEMPLATE} must carry the explicit `## Escalation` section (FR-8/FR-16)"
    )


# ===========================================================================
# T9-M2 — the full FR-16 blocking axis set (AC2)
# ===========================================================================


@pytest.mark.parametrize("row_key,needles", FR16_BLOCKING_AXES,
                         ids=[axis[0] for axis in FR16_BLOCKING_AXES])
def test_m2_every_fr16_blocking_axis_is_carried_explicitly(row_key, needles):
    body = _normalized(_fr16_section())
    for needle in needles:
        assert needle in body, (
            f"FR-16 blocking axis {row_key!r} is missing {needle!r} from the playbook's "
            f"blocking-axis block"
        )


def test_m2_the_fr16_block_names_the_four_violation_verbs():
    """FR-16 blocks a local redefinition, weakening, override OR supersession —
    a block that named only some of them would under-specify the axis."""
    body = _normalized(_fr16_section())
    for verb in ("redefin", "weaken", "overrid", "supersed"):
        assert verb in body, f"the FR-16 block must name the {verb!r} violation form"


def test_m2_register_dispositions_carry_authorising_versus_non_authorising_meaning():
    """S4's decisive case: a row the baseline marks NON-AUTHORISING treated as
    though it authorised removal. Naming `RS-*`/`RM-*` without this distinction
    would carry the identifier but not the axis."""
    body = _normalized(_fr16_section())
    assert "authorising" in body and "non-authorising" in body, (
        "the register-disposition axis must carry its authorising-versus-non-authorising meaning"
    )
    assert "removal" in body or "removed" in body, (
        "the axis must give the concrete case: a NON-AUTHORISING row treated as "
        "though it authorised removal"
    )


def test_m2_the_r_hyphen_n_and_rn_namespaces_are_not_conflated():
    """`R-5` is a Release baseline decision; `R5` is a responsibility owner in a
    different document. A reviewer instrument that merged them would mis-scope
    two separate blocking axes."""
    body = _normalized(_fr16_section())
    assert "`r-5`" in body or "`r-n`" in body, "the baseline-decision namespace must be named"
    assert "`r5`" in body or "`r1`" in body, "the responsibility namespace must be named"
    assert "different" in body or "never the same" in body or "not the same" in body, (
        "the playbook must say the two namespaces are distinct"
    )


# ===========================================================================
# T9-M3 — a valid citation is not sufficient (AC3)
# ===========================================================================


def test_m3_the_playbook_states_that_citing_a_valid_identifier_is_not_sufficient():
    normalized = _normalized(_worktree(PLANNING_PB))
    assert "not sufficient" in normalized or "is not enough" in normalized, (
        "FR-16: the playbook must state that referencing a valid identifier is not sufficient"
    )
    assert "authorising meaning" in normalized or "authorising meaning or disposition" in normalized, (
        "the statement must name what can still be altered: the identifier's authorising "
        "meaning or disposition"
    )


def test_m3_the_playbook_separates_machine_existence_from_reviewer_judgement():
    """The honest boundary this Feature exists to state: code checks that an
    identifier HAS a definition at the bound epoch; whether the profile altered
    what it authorises is the reviewer's, and no code claims it."""
    body = _normalized(_fr16_section())
    assert "existence" in body or "has a definition" in body or "is defined" in body, (
        "the block must say what deterministic code actually checks"
    )
    assert "reviewer" in body, "the block must assign the semantic judgement to the reviewer"
    assert "not" in body and ("workflow code" in body or "machine" in body), (
        "the block must state that workflow code does not make this judgement"
    )


# ===========================================================================
# T9-M4 — FR-16a: escalation is finding text, not a classification (AC4)
# ===========================================================================


def test_m4_the_playbook_says_escalation_is_finding_text_not_a_classification():
    normalized = _normalized(_worktree(PLANNING_PB))
    assert "escalation" in normalized, "the playbook must address upstream escalation"
    assert "finding" in normalized, "an upstream escalation is expressed in the finding text"
    for classification in ("blocking", "scope-change"):
        assert classification in normalized, (
            f"the playbook must say `classification` stays {classification!r}"
        )


def test_m4_the_classification_vocabulary_is_the_live_envelope_vocabulary():
    """Read off `dia_envelope`, never copied: if the module's vocabulary ever
    grew an `escalation` value this fails, and so does the playbook wording."""
    assert set(de.CLASSIFICATIONS) == {"blocking", "scope-change", "optional"}, sorted(
        de.CLASSIFICATIONS
    )
    assert "escalation" not in set(de.CLASSIFICATIONS)


@pytest.mark.parametrize("rel", (PLANNING_PB, README_LEAN))
def test_m4_no_escalation_classification_value_appears_in_the_edited_playbooks(rel):
    patterns = (
        re.compile(r'"classification"\s*:\s*"escalation"'),
        re.compile(r"'classification'\s*:\s*'escalation'"),
        re.compile(r"classification\s*=\s*[\"']escalation[\"']"),
    )
    text = _worktree(rel)
    for pattern in patterns:
        assert pattern.search(text) is None, f"{rel} introduces an `escalation` classification"


def test_m4_readme_lean_notes_the_conditional_axes_without_changing_the_contract():
    text = _worktree(README_LEAN)
    normalized = _normalized(text)
    assert "release-derived" in normalized, (
        "README-lean.md must note the Release-derived conditional axes (AC6)"
    )
    assert "review-planning.md" in normalized, (
        "the note must point at the playbook that carries the axes"
    )
    # The review types and the envelope schema are read LIVE off dia_envelope
    # (AC6); #443/NR-8 narrowed the set to four and this assertion follows it
    # rather than restating a frozen list.
    for review_type in sorted(de.REVIEW_TYPES):
        assert f"`{review_type}`" in text, f"README-lean.md dropped reviewType {review_type!r}"
    # The command-table byte-identity row compare against the blob at the frozen
    # base is removed by #443/NR-7; the schema claims below are read live.
    assert '"reviewType": "planning | task | discovered-bugs | final-acceptance"' in text
    assert '"classification": "blocking | scope-change | optional"' in text


# ===========================================================================
# T9-M5 — S5: the three downstream playbooks' inputs resolve (AC5)
# ===========================================================================


@pytest.mark.parametrize("rel", DOWNSTREAM_PLAYBOOKS,
                         ids=[Path(rel).stem for rel in DOWNSTREAM_PLAYBOOKS])
def test_m5_downstream_playbook_resolves_its_input_for_a_release_derived_feature(rel):
    """Each of the three still declared an approved Feature-local PRD as a
    required input; for a Release-derived Feature that file does not exist, so
    the precondition was unresolvable."""
    inputs = [body for heading, body in _sections(_worktree(rel)) if "input" in heading.lower()]
    assert len(inputs) == 1, f"{rel} must carry exactly one Inputs section; found {len(inputs)}"
    normalized = _normalized(inputs[0])
    assert "release-derived" in normalized, (
        f"{rel} does not say what its required input is for a Release-derived Feature"
    )
    assert "no feature-local" in normalized or "does not exist" in normalized, (
        f"{rel} must state that a Release-derived Feature has no Feature-local PRD"
    )


@pytest.mark.parametrize("rel", DOWNSTREAM_PLAYBOOKS,
                         ids=[Path(rel).stem for rel in DOWNSTREAM_PLAYBOOKS])
def test_m5_downstream_playbook_names_the_derived_profile_and_its_bound_authority(rel):
    inputs = [body for heading, body in _sections(_worktree(rel)) if "input" in heading.lower()]
    normalized = _normalized(inputs[0])
    assert "tech-spec.md" in normalized, (
        f"{rel} must name the approved derived `tech-spec.md` profile as the stand-in"
    )
    assert "release authority" in normalized, (
        f"{rel} must name the bound Release authority that stands in with the profile"
    )
    assert "epoch" in normalized, f"{rel} must bind the stand-in authority to its epoch"


# ===========================================================================
# T9-M6 — FR-9: no new review type, no schema change (AC7)
# ===========================================================================


def test_m6_review_types_are_still_exactly_the_closed_set():
    assert set(de.REVIEW_TYPES) == {"planning", "task", "discovered-bugs", "final-acceptance"}
    assert set(de.PLANNING_REVIEW_TYPES) == {"planning"}


def test_m6_the_planning_playbook_still_drives_the_real_planning_gate():
    """The narrowest genuine producer -> consumer runtime call this task has:
    the playbook is the producer of the envelope shape, and the real
    `dia_envelope.consume_planning_decision` is the consumer. If an edit broke
    the shown review/decision pair, the real gate refuses it here."""
    text = _worktree(PLANNING_PB)
    reviews = find_fenced_blocks(text, "dia-review")
    decisions = find_fenced_blocks(text, "dia-decision")
    assert len(reviews) == 1 and len(decisions) == 1, (
        f"the planning playbook must still show exactly one review and one decision; "
        f"found {len(reviews)}/{len(decisions)}"
    )
    review = de.parse_dia_review("```dia-review\n" + reviews[0] + "\n```")
    decision = dict(de.parse_dia_decision("```dia-decision\n" + decisions[0] + "\n```"))
    assert review["reviewType"] == "planning"
    subject = review["subject"]
    review_comment = _comment(500, _fenced("dia-review", review), subject=subject)
    decision["reviewCommentId"] = 500
    decision_comment = _comment(
        501, _fenced("dia-decision", decision), author="example-po", subject=subject
    )
    result = de.consume_planning_decision(
        [review_comment, decision_comment], REPO, subject, "planning",
        review["reviewedRevision"], HUMAN,
    )
    assert result["decision"]["decision"] == "accept"


# ===========================================================================
# T9-M7 — the playbooks stay mutation-free (AC8)
# ===========================================================================


def test_m7_validate_workflow_check9_passes_over_the_edited_playbooks():
    codes = {
        failure.split("]")[0].lstrip("[")
        for failure in vw.run_checks()
        if failure.startswith("[")
    }
    assert "9" not in codes, "check 9 (playbooks carry no mutation operation) must pass"


def test_m7_validate_workflow_reports_no_failures():
    assert vw.run_checks() == []


@pytest.mark.parametrize("rel", DOWNSTREAM_PLAYBOOKS + (README_LEAN,),
                         ids=[Path(r).stem for r in DOWNSTREAM_PLAYBOOKS + (README_LEAN,)])
def test_m7_edited_playbook_carries_no_mutation_marker(rel):
    text = _worktree(rel)
    for marker in vw.ANY_MUTATION_MARKERS:
        assert marker not in text, f"{rel} must instruct no mutating call ({marker!r})"


def test_m7_the_real_checker_still_catches_an_injected_mutation():
    """Proof the check-9 pass above is a real pass, not a vacuous one: inject a
    mutation into the file this task edited most and confirm the live checker
    fails it."""
    path = ROOT / PLANNING_PB
    original = path.read_bytes()
    try:
        path.write_bytes(
            original + b"\n\nChatGPT then runs dia_gh.squash_merge(pr).\n"
        )
        codes = {
            failure.split("]")[0].lstrip("[")
            for failure in vw.run_checks()
            if failure.startswith("[")
        }
        assert "9" in codes, "check 9 did not fire on an injected mutation"
    finally:
        path.write_bytes(original)


# ===========================================================================
# T9-M8 — no claim that deterministic code detects semantic violations (AC9)
# ===========================================================================


def test_m8_the_playbook_states_the_axes_are_reviewer_enforced():
    """The positive half of AC9: not merely the absence of a false claim, but
    the presence of the true one."""
    body = _normalized(_fr16_section())
    assert "reviewer" in body
    assert "judgement" in body or "judgment" in body, (
        "the block must name the semantic axes as a judgement, not a check"
    )


# ===========================================================================
# Boundary regression
# ===========================================================================


def test_boundary_exactly_seven_installed_skills_each_disable_model_invocation():
    """The byte-identity pin on each installed skill compared it against the blob
    at the frozen base; #443/NR-7 removes it. The live contract — exactly seven
    installed skills, each with model invocation disabled — is kept."""
    assert len(inst.SKILLS) == 7
    assert inst.SKILLS == vw.SEVEN_LEAN
    for name in inst.SKILLS:
        rel = f"skills/{name}/SKILL.md"
        assert "disable-model-invocation: true" in _worktree(rel), name
