"""F431-T4 (#435) — `Define feature --release-derived`: the definition-time,
review-ready Release-derived implementation profile.

Covers matrix rows T4-M1…T4-M7 and acceptance criteria 1–9 of F431-T4.

A newly-created Release-derived Feature never later runs
`Write tech spec for #N`, so the single definition-time write must leave a
profile at the same standard the standalone `tech-spec` command must meet.
Everything below is therefore driven through the real emitter and the real
pre-handoff gate, against the REAL repository:

* identifiers are resolved against the real authority documents at the real
  bound epoch `5ee0c0de…` through F431-T3's `validate_identifier_existence`;
* the mode/binding agreement goes through F431-T2's `validate_derived_binding`.

The T4-M5 rows that exercised the Canonical Document Impact Audit are removed
with nothing in their place: the audit is retired and `dia_canon_audit.py` is
deleted (#443, NR-10/AC4), and with it the profile's
`Canonical Document Impact Plan` section. Every assertion about how the emitter
and the pre-handoff gate behave NOW is kept.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import pytest
from authority_fixtures import fake_epoch_git  # noqa: F401  (serves the synthetic epoch from fixtures)

GOV_DIR = Path(__file__).resolve().parents[1]
ROOT = GOV_DIR.parents[1]
sys.path.insert(0, str(GOV_DIR))

import dia_definition as dd  # noqa: E402
import dia_implement as di  # noqa: E402
import dia_markers as dm  # noqa: E402
import validate_workflow as vw  # noqa: E402

#: The synthetic Release authority epoch, served from fixtures.
EPOCH = "5ee0c0de5ee0c0de5ee0c0de5ee0c0de5ee0c0de"

pytestmark = pytest.mark.usefixtures("fake_epoch_git")

#: A well-formed 40-hex SHA that is not a commit in this repository.
ABSENT_SHA = "0" * 40

#: A Feature id with no `Docs/features/<id>/` directory in this repository —
#: used wherever the gate must be exercised against the REAL repo root.
CLEAN_FEATURE = "999"

#: Feature #431 itself: it has a real, committed `Docs/features/431/PRD.md`,
#: which is exactly the condition FR-5 forbids for a release-derived Feature.
PRD_BEARING_FEATURE = "431"

#: A file that exists at HEAD of this repository but not at the authority epoch.
LOCAL_ONLY_PATH = "scripts/governance/dia_definition.py"

SKILLS_DIR = ROOT / "skills"
TEMPLATES_DIR = ROOT / "Docs" / "templates"
FEATURE_DEFINE = SKILLS_DIR / "feature-define" / "SKILL.md"
TECH_SPEC_TEMPLATE = TEMPLATES_DIR / "tech-spec.md"

#: Identifiers verified to have real definitions at the bound epoch, one per
#: `implements` key the profile uses.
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
    {"path": "docs/authority/prd.md", "governs": ["PRD-H03", "PRD-U05"]},
    {"path": "docs/authority/acceptance-journeys.md", "governs": ["AJ-20"]},
]

#: The nine free-prose sections a derived profile must carry a body for, on
#: top of the subordination statement, the two marker sections.
PROSE_BODIES = {
    "Must include": "Every FR-8 element, mapped to the bound authority.",
    "Must not change": "R1-R7 ownership; the bound epoch's meaning.",
    "Current runtime and code paths": "scripts/governance/dia_definition.py:326-540.",
    "Local implementation resolutions": "The emitter lives in the declaration module.",
    "Known runtime drift": "None observed against the bound epoch.",
    "Approved bounded Product-Owner clarifications": "None beyond the frozen PRD decisions.",
    "Testing and evidence": "Behavioural coverage per matrix row T4-M1..T4-M7.",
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


# ---------------------------------------------------------------------------
# helpers — resolved lazily so a missing helper fails as a behavioural
# assertion inside a test, never as a collection-time import error
# ---------------------------------------------------------------------------


def _helper(name):
    fn = getattr(dd, name, None)
    assert fn is not None, f"dia_definition.{name} is missing"
    assert callable(fn), f"dia_definition.{name} is not callable"
    return fn


def _const(name):
    value = getattr(dd, name, None)
    assert value is not None, f"dia_definition.{name} is missing"
    return value


def _reason(name: str) -> str:
    value = getattr(dd, name, None)
    assert isinstance(value, str) and value, f"dia_definition.{name} is missing"
    return value


def _required_sections():
    sections = _const("DERIVED_PROFILE_SECTIONS")
    assert isinstance(sections, tuple), "DERIVED_PROFILE_SECTIONS must be an ordered tuple"
    return sections


def _mode_body(mode: str = "release-derived") -> str:
    # #798: a historical `fast-fix` marker is still read but never written.
    return "# Feature\n\n" + '```dia-mode\n{"v": 1, "mode": "' + mode + '"}\n```' + "\n"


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
    return _helper("build_derived_profile")(**kwargs)


def _validate(profile_text, *, feature=CLEAN_FEATURE, issue_body=None, repo_root=ROOT):
    return _helper("validate_derived_profile")(
        repo_root,
        feature,
        _mode_body() if issue_body is None else issue_body,
        profile_text,
    )


def _headings(text: str) -> list:
    """Every `##` heading in `text`, in order, ignoring fenced code blocks."""
    out, fenced = [], False
    for line in text.splitlines():
        if line.lstrip().startswith("```"):
            fenced = not fenced
            continue
        if not fenced and line.startswith("## "):
            out.append(line[3:].strip())
    return out


def _drop_section(text: str, name: str) -> str:
    """Remove one whole `##` section (its heading and body) from a profile."""
    lines, out, dropping, fenced = text.splitlines(True), [], False, False
    for line in lines:
        if line.lstrip().startswith("```"):
            fenced = not fenced
        elif not fenced and line.startswith("## "):
            dropping = line[3:].strip().lower().startswith(name.lower())
        if not dropping:
            out.append(line)
    result = "".join(out)
    assert result != text, f"section {name!r} was not found to drop"
    return result


def _blank_section(text: str, name: str) -> str:
    """Keep a `##` section's heading but empty its body."""
    lines, out, blanking, fenced = text.splitlines(True), [], False, False
    for line in lines:
        if line.lstrip().startswith("```"):
            fenced = not fenced
        elif not fenced and line.startswith("## "):
            blanking = line[3:].strip().lower().startswith(name.lower())
            out.append(line)
            continue
        if not blanking or not line.strip():
            out.append(line)
    result = "".join(out)
    assert result != text, f"section {name!r} was not found to blank"
    return result


def _read(path: Path) -> str:
    assert path.is_file(), f"missing file: {path}"
    return path.read_text(encoding="utf-8")


# ===========================================================================
# T4-M1 — FR-5: no Feature-local PRD, ever (AC1)
# ===========================================================================


def test_m1_definition_writes_exactly_one_artifact_and_it_is_the_tech_spec():
    artifacts = _helper("derived_definition_artifacts")(CLEAN_FEATURE)
    assert tuple(artifacts) == (f"Docs/features/{CLEAN_FEATURE}/tech-spec.md",), (
        "the release-derived definition artifact set is closed at the profile: "
        "no PRD.md is created for a release-derived Feature, ever"
    )


def test_m1_no_prd_path_is_ever_in_the_definition_artifact_set():
    for feature in ("1", "431", "9999"):
        artifacts = _helper("derived_definition_artifacts")(feature)
        assert not any(a.endswith("PRD.md") for a in artifacts)


def test_m1_the_profile_path_is_the_feature_tech_spec_path():
    assert (
        _helper("derived_profile_path")(CLEAN_FEATURE)
        == f"Docs/features/{CLEAN_FEATURE}/tech-spec.md"
    )


def test_m1_an_existing_feature_local_prd_refuses_before_handoff(tmp_path):
    """A Feature that carries a committed `Docs/features/<id>/PRD.md` (a
    stand-in repository root holds one). A release-derived profile for it must be refused: the
    profile would be a second authority standing beside a Feature-local PRD."""
    feature_dir = tmp_path / "Docs" / "features" / PRD_BEARING_FEATURE
    feature_dir.mkdir(parents=True)
    (feature_dir / "PRD.md").write_text("# PRD\n", encoding="utf-8", newline="\n")
    with pytest.raises(dd.DefinitionError) as exc:
        _validate(
            _profile(feature=PRD_BEARING_FEATURE),
            feature=PRD_BEARING_FEATURE,
            repo_root=tmp_path,
        )
    assert exc.value.reason == _reason("PROFILE_PRD_PRESENT")


def test_m1_a_prd_created_after_the_profile_still_refuses(tmp_path):
    """Absence is checked at handoff, not remembered from build time."""
    feature_dir = tmp_path / "Docs" / "features" / CLEAN_FEATURE
    feature_dir.mkdir(parents=True)
    profile = _profile()
    (feature_dir / "PRD.md").write_text("# PRD\n", encoding="utf-8", newline="\n")
    with pytest.raises(dd.DefinitionError) as exc:
        _validate(profile, repo_root=tmp_path)
    assert exc.value.reason == _reason("PROFILE_PRD_PRESENT")


def test_m1_the_standalone_branch_still_writes_a_prd():
    """FR-18: the Standard/High-Risk branch is untouched — `feature-define`
    still writes `Docs/features/<id>/PRD.md` from the PRD template."""
    text = _read(FEATURE_DEFINE)
    assert "<feature_docs_dir>/<id>/PRD.md" in text
    assert "Docs/templates/PRD.md" in text
    assert (TEMPLATES_DIR / "PRD.md").is_file()


def test_m1_the_skill_states_the_release_derived_branch_creates_no_prd():
    text = _read(FEATURE_DEFINE)
    assert "--release-derived" in text
    lowered = text.lower()
    assert "no `<feature_docs_dir>/<id>/prd.md`" in lowered or "creates no prd" in lowered, (
        "feature-define must state in words that --release-derived creates no Feature-local PRD"
    )
    assert "dia_definition.build_derived_profile" in text


def test_m1_the_skill_routes_the_profile_to_the_one_planning_gate():
    """#443 (NR-8) retired the separate PRD / Tech-Spec / task-plan review
    gates: requirements, design and task plan are ONE package, reviewed once
    and decided once. `feature-define` must therefore hand a derived profile on
    to `Plan tasks for #N` -> one `Review planning for #N` -> one human
    `dia-decision`, and must never route it to a Tech-Spec review gate."""
    normalized = " ".join(_read(FEATURE_DEFINE).split())

    for step in ("Plan tasks for #N", "Review planning for #N", "dia-decision"):
        assert step in normalized, f"feature-define no longer names {step!r}"

    for stale in (
        "ordinary Tech-Spec review",
        "ordinary `tech-spec` review",
        "Review tech spec for",
        "Review technical specification",
    ):
        assert stale.lower() not in normalized.lower(), (
            f"feature-define routes the derived profile to a retired gate: {stale!r}"
        )

    # Any surviving mention of a Tech-Spec review gate must be a DENIAL of one.
    denials = ("no separate", "never", "do not route", "none of the three")
    for match in re.finditer(r"[Tt]ech-[Ss]pec review", normalized):
        window = normalized[max(0, match.start() - 130) : match.end() + 130].lower()
        assert any(denial in window for denial in denials), (
            "feature-define asserts a Tech-Spec review gate without denying it: "
            f"...{window}..."
        )


def test_m1_a_release_derived_feature_never_traverses_a_tech_spec_gate():
    """The resolver side of the same routing. Once the definition-time profile
    exists there is no spec-drafting and no spec-review step left: task
    planning, then the ONE planning review and its one human decision. (#798:
    the separate High-Risk architecture stop is retired.)"""
    base = {
        "feature": 431,
        "dia_mode": {"v": 1, "mode": "release-derived"},
        "prd_present": False,  # FR-5: this mode has no Feature-local PRD, ever
        "spec_present": True,  # the definition-time derived profile
    }
    traversal = [
        dict(base, arch_approved=True, task_plan_present=False),
        dict(base, arch_approved=True, task_plan_present=True, planning_gate="missing"),
        dict(base, arch_approved=True, task_plan_present=True, planning_gate="changes-requested"),
    ]
    texts = [di.resolve_next_action(dict(s))["text"] for s in traversal]
    assert texts == [
        "Plan tasks for #431",
        "Review planning for #431",
        "Post a dia-decision reply for the Review planning on #431",
    ]
    assert not any("tech spec" in text.lower() for text in texts)


# ===========================================================================
# T4-M2 — FR-6: the subordination statement is the FIRST section (AC2)
# ===========================================================================


def test_m2_the_first_section_of_a_built_profile_is_the_subordination_statement():
    headings = _headings(_profile())
    assert headings, "the built profile carries no `##` sections at all"
    assert headings[0].lower().startswith(_const("SUBORDINATION_SECTION").lower())


def test_m2_the_subordination_statement_governs_all_four_subjects():
    body = _profile().lower()
    for subject in ("product requirements", "acceptance journeys",
                    "responsibility ownership", "implementation architecture"):
        assert subject in body, f"the subordination statement omits {subject!r}"


def test_m2_the_subordination_statement_states_both_halves_of_the_boundary():
    body = _profile().lower()
    assert "narrow scope" in body
    assert "resolve local implementation mechanics" in body
    assert "may not restate, weaken, override or supersede" in body


def test_m2_a_profile_whose_subordination_is_not_first_is_refused():
    profile = _profile()
    headings = _headings(profile)
    moved = profile.replace(f"## {headings[0]}", "## Must include", 1)
    moved = moved.replace("## Must include\n\nEvery FR-8", f"## {headings[0]}\n\nEvery FR-8", 1)
    with pytest.raises(dd.DefinitionError) as exc:
        _validate(moved)
    assert exc.value.reason in (
        _reason("PROFILE_SUBORDINATION_NOT_FIRST"),
        _reason("PROFILE_SUBORDINATION_INCOMPLETE"),
    )


@pytest.mark.parametrize(
    "phrase",
    ["product requirements", "Acceptance Journeys", "responsibility ownership",
     "implementation architecture", "may not restate, weaken, override or supersede"],
)
def test_m2_a_subordination_statement_missing_any_required_element_is_refused(phrase):
    profile = _profile().replace(phrase, "REDACTED", 1)
    with pytest.raises(dd.DefinitionError) as exc:
        _validate(profile)
    assert exc.value.reason == _reason("PROFILE_SUBORDINATION_INCOMPLETE")


def test_m2_the_template_carries_the_subordination_section_first():
    text = _read(TECH_SPEC_TEMPLATE)
    subordination = f"## {_const('SUBORDINATION_SECTION')}"
    assert subordination in text
    # Scoped to the derived half of the template: the standalone half legitimately
    # carries its own `## Rollback`, which is also a derived required section.
    marker = "# Release-derived implementation profile"
    assert marker in text, "the tech-spec template has no derived-profile part"
    derived_headings = [h for h in _headings(text[text.index(marker):])
                        if h in _required_sections()]
    assert derived_headings, "the tech-spec template carries no derived-profile sections"
    assert derived_headings == list(_required_sections()), (
        "the template must carry the derived section set complete and in contract order"
    )


# ===========================================================================
# T4-M3 — FR-7/FR-8: the `dia-derived` binding block (AC3)
# ===========================================================================


def test_m3_the_built_profile_carries_a_parseable_binding():
    binding = dd.extract_dia_derived(_profile())
    assert binding is not None
    assert set(binding) == set(dd.DERIVED_FIELDS)
    assert binding["authorityEpoch"] == EPOCH
    assert binding["implements"] == IMPLEMENTS
    assert binding["escalations"] == []


def test_m3_a_profile_with_no_binding_block_is_refused():
    profile = _profile()
    start = profile.index("```dia-derived")
    end = profile.index("```", profile.index("\n", start)) + 3
    stripped = profile[:start] + profile[end:]
    assert dd.extract_dia_derived(stripped) is None
    with pytest.raises(dd.DefinitionError) as exc:
        _validate(stripped)
    assert exc.value.reason in (
        _reason("BINDING_MODE_DISAGREEMENT"),
        _reason("PROFILE_BINDING_MISSING"),
    )


@pytest.mark.parametrize("field", ["release", "releaseFeature", "milestone", "authorityEpoch",
                                   "authorities", "implements", "escalations"])
def test_m3_a_binding_missing_any_required_field_is_refused(field):
    with pytest.raises(dd.DefinitionError) as exc:
        _profile(**{_BUILDER_KW[field]: None} if field in _BUILDER_KW else {})
    assert exc.value.reason == _reason("BINDING_MALFORMED")


def test_m3_a_non_epoch_authority_reference_is_refused_at_build():
    for bad in ("HEAD", "main", EPOCH[:8], EPOCH.upper()):
        with pytest.raises(dd.DefinitionError) as exc:
            _profile(authority_epoch=bad)
        assert exc.value.reason == _reason("BINDING_MALFORMED")


def test_m3_escalations_are_recordable_but_refuse_before_handoff():
    profile = _profile(escalations=["MASTER PRD CHANGE REQUIRED — PRD-H03 narrowing"])
    assert dd.extract_dia_derived(profile)["escalations"]
    with pytest.raises(dd.DefinitionError) as exc:
        _validate(profile)
    assert exc.value.reason == _reason("BINDING_OPEN_ESCALATIONS")


def test_m3_the_binding_block_goes_through_the_unmodified_marker_transport():
    profile = _profile()
    assert dm.try_extract_marker(profile, dd.DIA_DERIVED_TAG) == dd.extract_dia_derived(profile)


#: builder keyword for each binding field, for the missing-field parametrisation.
_BUILDER_KW = {
    "release": "release",
    "releaseFeature": "release_feature",
    "milestone": "milestone",
    "authorityEpoch": "authority_epoch",
    "authorities": "authorities",
    "implements": "implements",
    "escalations": "escalations",
}


# ===========================================================================
# T4-M4 — FR-8: the required section set, including escalation (AC4, AC7)
# ===========================================================================


def test_m4_the_required_section_set_is_the_documented_one():
    sections = _required_sections()
    for required in ("Subordination", "Authority binding", "Must include", "Must not change",
                     "Current runtime and code paths", "Local implementation resolutions",
                     "Known runtime drift", "Approved bounded Product-Owner clarifications",
                     "Testing and evidence", "Rollback", "Estimate", "Escalation"):
        assert required in sections, f"the derived profile omits the required section {required!r}"


def test_m4_a_built_profile_carries_every_required_section():
    headings = _headings(_profile())
    for required in _required_sections():
        assert any(h.lower().startswith(required.lower()) for h in headings), (
            f"the built profile omits {required!r}"
        )


@pytest.mark.parametrize("section", ["Must include", "Must not change",
                                     "Current runtime and code paths",
                                     "Local implementation resolutions", "Known runtime drift",
                                     "Approved bounded Product-Owner clarifications",
                                     "Testing and evidence", "Rollback", "Estimate",
                                     "Escalation"])
def test_m4_a_profile_missing_any_required_section_is_refused(section):
    with pytest.raises(dd.DefinitionError) as exc:
        _validate(_drop_section(_profile(), section))
    assert exc.value.reason == _reason("PROFILE_SECTION_MISSING")
    assert section.lower() in str(exc.value).lower()


def test_m4_a_present_but_empty_escalation_section_is_refused():
    with pytest.raises(dd.DefinitionError) as exc:
        _validate(_blank_section(_profile(), "Escalation"))
    assert exc.value.reason == _reason("PROFILE_SECTION_EMPTY")
    assert "escalation" in str(exc.value).lower()


@pytest.mark.parametrize("section", ["Must include", "Known runtime drift", "Rollback"])
def test_m4_an_empty_body_in_any_prose_section_is_refused(section):
    with pytest.raises(dd.DefinitionError) as exc:
        _validate(_blank_section(_profile(), section))
    assert exc.value.reason == _reason("PROFILE_SECTION_EMPTY")


@pytest.mark.parametrize("section", ["Must include", "Escalation", "Rollback"])
def test_m4_the_builder_refuses_an_empty_prose_section_too(section):
    bodies = dict(PROSE_BODIES)
    bodies[section] = "   "
    with pytest.raises(dd.DefinitionError) as exc:
        _profile(sections=bodies)
    assert exc.value.reason == _reason("PROFILE_SECTION_EMPTY")


def test_m4_the_builder_refuses_a_missing_prose_section():
    bodies = dict(PROSE_BODIES)
    bodies.pop("Known runtime drift")
    with pytest.raises(dd.DefinitionError) as exc:
        _profile(sections=bodies)
    assert exc.value.reason == _reason("PROFILE_SECTION_MISSING")


def test_m4_the_template_carries_every_required_derived_section():
    text = _read(TECH_SPEC_TEMPLATE)
    headings = _headings(text)
    for required in _required_sections():
        assert any(h.lower().startswith(required.lower()) for h in headings), (
            f"Docs/templates/tech-spec.md omits the derived-profile section {required!r}"
        )


def test_m4_the_template_still_carries_the_standalone_tech_spec_sections():
    """The template gains sections only — the standalone set is untouched."""
    text = _read(TECH_SPEC_TEMPLATE)
    for heading in ["# Technical Specification", "## Architecture", "## Reuse",
                    "## Contracts / schema / data changes", "## Security implications",
                    "## Rollback", "## Testing", "## Material scope",
                    "## Design preflight"]:
        assert heading in text


def test_m4_the_lean_template_set_is_unchanged_in_membership():
    """Critical contract: the template gains sections only; `validate_workflow`
    check 10's artifact/template set membership does not move."""
    assert vw.LEAN_TEMPLATES == {"PRD.md", "tech-spec.md", "verification.md"}
    assert not [f for f in vw.run_checks() if f.startswith("[10]")]


# ===========================================================================
# T4-M5 — the canonical audit is RETIRED (#443, NR-10/AC4)
#
# The rows that built, embedded and validated a Canonical Document Impact Plan
# are deleted with nothing in their place. What replaces them is the inverse
# assertion: the machinery is gone and the profile no longer carries it.
# ===========================================================================


def test_m5_the_profile_carries_no_canonical_audit_section_or_marker():
    profile = _profile()
    assert "Canonical Document Impact Plan" not in profile
    assert "dia-canon-audit" not in profile
    assert "Canonical Document Impact Plan" not in _required_sections()


def test_m5_the_audit_module_is_deleted_and_nothing_replaced_it():
    import importlib.util

    assert not (GOV_DIR / "dia_canon_audit.py").exists()
    assert importlib.util.find_spec("dia_canon_audit") is None
    for module in sorted(GOV_DIR.glob("dia_*.py")):
        text = module.read_text(encoding="utf-8")
        assert '"dia-canon-audit"' not in text, module.name
        for owned in ("def build_audit_skeleton", "def merge_candidate_impacts",
                      "def unconsolidated_candidates", "def parse_candidate_markers"):
            assert owned not in text, f"{module.name}: {owned}"


def test_m5_the_gate_no_longer_reports_an_audit_or_an_audit_refusal():
    assert "audit" not in _validate(_profile())
    for retired in ("PROFILE_AUDIT_INVALID", "PROFILE_AUDIT_UNRESOLVED",
                    "DERIVED_PROFILE_AUDIT_PHASE", "CANONICAL_PLAN_SECTION"):
        assert not hasattr(dd, retired), retired


def test_m5_no_second_canonical_audit_validator_was_written():
    src = (GOV_DIR / "dia_definition.py").read_text(encoding="utf-8")
    for banned in ("def validate_canon", "def build_audit_skeleton", "CANON_DOCS = ",
                   "AUDIT_GLOBS = ", "VALID_DECISIONS = "):
        assert banned not in src, f"dia_definition.py restates canonical-audit machinery: {banned!r}"


# ===========================================================================
# T4-M6 — FR-15: identifiers validated at the bound epoch (AC8)
# ===========================================================================


def test_m6_a_real_profile_resolves_every_identifier_at_the_epoch():
    resolved = _validate(_profile())["identifiers"]
    assert resolved["PRD-H"] == ["PRD-H03"]
    assert resolved["AJ"] == ["AJ-20"]
    assert resolved["PP"] == ["PP-02"]
    assert resolved["R1-R7"] == ["R5"]


def test_m6_an_unresolvable_identifier_refuses_at_definition_time():
    implements = dict(IMPLEMENTS)
    implements["ts"] = ["TS-09"]  # documented unused at the epoch — a mention, not a definition
    with pytest.raises(dd.DefinitionError) as exc:
        _validate(_profile(implements=implements))
    assert exc.value.reason == _reason("IDENTIFIER_UNDEFINED")


def test_m6_a_prose_mention_never_satisfies_a_reference():
    implements = dict(IMPLEMENTS)
    implements["baselineDecisions"] = ["R-10"]  # "no R-10 exists" is a mention
    with pytest.raises(dd.DefinitionError) as exc:
        _validate(_profile(implements=implements))
    assert exc.value.reason == _reason("IDENTIFIER_UNDEFINED")


def test_m6_r_hyphen_n_and_rn_are_not_conflated_at_definition_time():
    implements = dict(IMPLEMENTS)
    implements["responsibilities"] = ["R-5"]
    with pytest.raises(dd.DefinitionError) as exc:
        _validate(_profile(implements=implements))
    assert exc.value.reason == _reason("IDENTIFIER_OUTSIDE_NAMESPACE")


def test_m6_an_unknown_namespace_key_refuses():
    implements = dict(IMPLEMENTS)
    implements["inventedNamespace"] = ["X-01"]
    with pytest.raises(dd.DefinitionError) as exc:
        _validate(_profile(implements=implements))
    assert exc.value.reason == _reason("NAMESPACE_UNKNOWN")


def test_m6_an_unresolvable_epoch_refuses_before_handoff():
    with pytest.raises(dd.DefinitionError) as exc:
        _validate(_profile(authority_epoch=ABSENT_SHA))
    assert exc.value.reason == _reason("EPOCH_UNRESOLVABLE")


def test_m6_identifiers_are_resolved_at_the_bound_epoch_not_at_head():
    """The gate must go through F431-T3's epoch-bound reader, so a path that
    does not exist at the epoch fails closed even though it exists at HEAD."""
    authorities = AUTHORITIES + [{"path": LOCAL_ONLY_PATH, "governs": ["local"]}]
    binding = dd.extract_dia_derived(_profile(authorities=authorities))
    assert (ROOT / LOCAL_ONLY_PATH).is_file()
    with pytest.raises(dd.DefinitionError) as exc:
        dd.read_authority_at_epoch(ROOT, binding, LOCAL_ONLY_PATH)
    assert exc.value.reason == _reason("EPOCH_PATH_ABSENT")


# ===========================================================================
# T4-M7 — FR-3: the flag is the ONLY creation-time entry path
# ===========================================================================


def test_m7_artifact_presence_never_confers_the_mode():
    """A complete profile beside an issue body with no `dia-mode` marker is a
    disagreement, not a conversion."""
    with pytest.raises(dd.DefinitionError) as exc:
        _validate(_profile(), issue_body="# Feature\n\nNo mode marker here.\n")
    assert exc.value.reason == _reason("BINDING_MODE_DISAGREEMENT")


def test_m7_a_fast_fix_marker_never_selects_the_release_derived_path():
    with pytest.raises(dd.DefinitionError) as exc:
        _validate(_profile(), issue_body=_mode_body("fast-fix"))
    assert exc.value.reason == _reason("BINDING_MODE_DISAGREEMENT")
    assert di.is_release_derived_mode(dd.extract_dia_mode(_mode_body("fast-fix"))) is False


def test_m7_artifact_absence_never_implies_release_derived():
    body = "# Feature\n\nAn ordinary Standard-lane Feature, no PRD written yet.\n"
    assert dd.extract_dia_mode(body) is None
    assert di.is_release_derived_mode(dd.extract_dia_mode(body)) is False
    assert dd.validate_derived_binding(body, "# no profile yet\n") is None


def test_m7_the_release_derived_marker_is_what_selects_the_path():
    assert di.is_release_derived_mode(dd.extract_dia_mode(_mode_body())) is True
    assert _validate(_profile())["binding"]["authorityEpoch"] == EPOCH


def test_m7_the_skill_states_the_flag_is_the_only_creation_time_entry():
    text = _read(FEATURE_DEFINE).lower()
    assert "only creation-time entry" in text
    assert "never" in text and "absence" in text, (
        "feature-define must state that artifact absence never implies release-derived"
    )


# ===========================================================================
# Boundary and hard-boundary regression (AC9)
# ===========================================================================


def test_boundary_the_profile_emitter_no_longer_calls_an_audit_validator(monkeypatch):
    """The producer -> consumer edge this test used to observe --
    `validate_derived_profile` -> `dia_canon_audit.validate` at `phase="spec"`
    -- is retired with the audit (#443, NR-10/AC4). The inverse is asserted:
    the gate reaches no audit module at all, and the narrowest genuine edge it
    still creates (`validate_derived_binding` at the bound epoch) still runs.
    """
    assert getattr(dd, "dia_canon_audit", None) is None
    result = _validate(_profile())
    assert set(result) == {"binding", "identifiers", "sections", "profile_path"}
    assert result["binding"]["authorityEpoch"] == EPOCH


def test_boundary_validate_workflow_still_passes_on_the_real_repository():
    assert vw.run_checks() == []


def test_boundary_exactly_seven_installed_skills_with_model_invocation_disabled():
    import install_skills as inst

    assert len(inst.SKILLS) == 7
    for name in inst.SKILLS:
        assert "disable-model-invocation: true" in _read(SKILLS_DIR / name / "SKILL.md")


def test_boundary_the_derived_profile_json_is_canonical_and_stable():
    """Two builds of the same inputs are byte-identical — the profile is a
    deterministic artifact, so a re-run of definition does not churn the file."""
    assert _profile() == _profile()
    payload = json.loads(
        _profile().split("```dia-derived\n", 1)[1].split("\n```", 1)[0]
    )
    assert payload["authorityEpoch"] == EPOCH
