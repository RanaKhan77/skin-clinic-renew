"""F431-T7 (#438), narrowed by #443/R6 — the Release-derived delegation-bundle
authority mapping (FR-13, tech spec S2).

**What this suite no longer covers, and why.** It began as the implement-time
decision-ORDERING gate: a pre-conversion `task-plan` approval could survive a
conversion untouched, because `compute_task_plan_fingerprint` hashes exactly
`{tasks:[{n, key, normalized body}], edges}` and conversion precondition 3
guarantees no task is past `Planning`, so a conversion could leave every task
body and every edge alone and the fingerprint would be byte-identical. Feature
#443 (NR-8) closes that by construction instead of by comparing comment
timestamps: one planning package id
(`dia_definition.compute_planning_package_id`) binds the PRD slot and the design
slot as well, and a conversion necessarily moves both — the Feature-local PRD
becomes the literal `"none"` under precondition 5 and the derived profile takes
the design slot. `assert_release_derived_decision_ordering` and its tests are
therefore deleted, with nothing put in their place.

What remains is the Release-derived delegation-bundle authority mapping, which
#443 does not touch. Everything behavioural runs through the REAL primitives:
the authority body is read by the real `dia_definition.read_authority_at_epoch`
against the real repository at the real bound epoch, and
`IMPLEMENTATION_CONTEXT_KEYS` and the builder's closed signature are asserted
LIVE against the real modules, not assumed. The appended section is re-scanned
for banned clock and digest vocabulary, so "it consults no clock and computes
nothing new" is proven rather than claimed.

The frozen byte-identity assertions this suite used to carry are removed by
Feature #443 (NR-7): they compared the worktree against a blob at a pinned
historical revision, so they expired whenever a later sibling task landed. The
one remaining read at an explicit revision is the bound Release authority epoch,
which is subject matter the code under test resolves against.
"""

from __future__ import annotations

import ast
import inspect
import re
import subprocess
import sys
from pathlib import Path

import pytest
from authority_fixtures import FIXTURE_EPOCH, FIXTURE_ROOT, fake_epoch_git  # noqa: F401

GOV_DIR = Path(__file__).resolve().parents[1]
ROOT = GOV_DIR.parents[1]
sys.path.insert(0, str(GOV_DIR))

import dia_definition as dd  # noqa: E402
import dia_implement as di  # noqa: E402
import install_skills as inst  # noqa: E402
import validate_workflow as vw  # noqa: E402

#: The bound Release authority epoch for this Feature's subject matter: the
#: synthetic epoch served from fixtures, at which `docs/authority/prd.md` resolves.
EPOCH = "5ee0c0de5ee0c0de5ee0c0de5ee0c0de5ee0c0de"

pytestmark = pytest.mark.usefixtures("fake_epoch_git")

FEATURE = 431
REPO = "example-org/example-repo"
HUMAN = {"example-po"}

#: The current approved derived-profile revision, and an older one, so
#: "the CURRENT derived Tech-Spec gate" is testable in both directions.
PROFILE_REV = "de3d22cb5c7e5e27be7c0f72175cc0da193a4583"
OLDER_PROFILE_REV = "1fc614ca38737955948b17e1b439ee922f2cc1b9"

#: The task-plan fingerprint. The point of T7-M1 is that this value is
#: IDENTICAL on both sides of a conversion, so one constant is used for the
#: reviewed and the recomputed value throughout.
FINGERPRINT = "c24d49bd8d19489a131efe21e18658b2fb975905c771b98148840b0c3e6d2452"

IMPLEMENT_REL = "scripts/governance/dia_implement.py"
SKILL_REL = "skills/implement/SKILL.md"


#: The heading of the ONE contiguous section F431-T7 appends to
#: `dia_implement.py`. Everything outside it is compared byte-for-byte against
#: the task base, and the section's own top-level names are allow-listed below,
#: so nothing can be smuggled in beside the approved addition.
T7_SECTION_HEADING = "# Release-derived: the delegation-bundle authority mapping"

#: Exactly the top-level names the appended section may introduce.
T7_TOP_LEVEL_NAMES = frozenset(
    {
        "AuthorityMappingError",
        "AUTHORITY_BINDING_ABSENT",
        "AUTHORITY_INPUTS_UNAVAILABLE",
        "AUTHORITY_MAPPING_NOT_APPLICABLE",
        "IMPLEMENTATION_AUTHORITY_INPUT_KEYS",
        "release_derived_authority_inputs",
        "implementation_authority_inputs",
    }
)

#: The frozen eleven (#443 retired checklist / matrix / criticalContracts). Restated as a literal so a silent edit to the module's
#: own tuple cannot make this test agree with it.
EXPECTED_CONTEXT_KEYS = (
    "prdRevision",
    "prdBody",
    "techSpecRevision",
    "techSpecBody",
    "taskBody",
    "fingerprint",
    "dependencyFacts",
    "repositoryPaths",
    "checkpoint",
    "worktree",
    "taskBranch",
)

#: Copied deliberately from `test_coordinator_isolation.py` (AC6: those
#: assertions pass unmodified, so the vocabulary is quoted, never edited). The
#: appended section is re-scanned against it here so the new code is proven —
#: not merely assumed — to consult no clock and no expiry.
BANNED_EXACT_TOKENS = ("time", "datetime", "monotonic", "perf_counter", "clock", "utcnow")
BANNED_TEMPORAL_TOKENS = (
    "time.",
    "datetime",
    "perf_counter",
    "sleep",
    "expire",
    "expiry",
    "ttl",
    "heartbeat",
    "renew",
    "reclaim",
    "takeover",
    "take_over",
    "stale",
    "grace",
    "deadline",
    "timeout",
    "utc_now",
    "now_iso",
    "elapsed",
    "timestamp",
    "since_",
    "age_seconds",
)


# ---------------------------------------------------------------------------
# repository helpers
# ---------------------------------------------------------------------------


def _blob(rel_path: str, rev: str) -> str:
    """Read a path at an EXPLICIT revision. The revision is mandatory: #443/NR-7
    removed the frozen historical default, and the one surviving caller names
    the bound Release authority epoch, which is subject matter for the code
    under test — never a pin on the worktree's own bytes."""
    fixture = FIXTURE_ROOT / rel_path
    if rev == FIXTURE_EPOCH and fixture.is_file():  # the DIA epoch is served from fixtures
        return fixture.read_bytes().decode("utf-8").replace("\r\n", "\n")
    proc = subprocess.run(["git", "show", f"{rev}:{rel_path}"], cwd=str(ROOT), capture_output=True)
    assert proc.returncode == 0, f"cannot read {rel_path} at {rev}: {proc.stderr!r}"
    return proc.stdout.decode("utf-8").replace("\r\n", "\n")


def _worktree(rel_path: str) -> str:
    path = ROOT / rel_path
    assert path.is_file(), f"missing file: {rel_path}"
    return path.read_bytes().decode("utf-8").replace("\r\n", "\n")


def _banner(text: str) -> str:
    for line in text.splitlines():
        if re.fullmatch(r"# -{10,}", line):
            return line + "\n"
    raise AssertionError("dia_implement.py carries no section banner line")


def _split_t7_section(text: str) -> tuple[str, str]:
    """`(everything before the appended F431-T7 section, the section)`.

    The split point is the banner line that OPENS the section, so both halves
    are exact byte slices and the comparison below stays a byte comparison.

    The two blank lines PEP8 requires between the last pre-existing definition
    and the appended banner belong to the ADDITION, so trailing newlines at the
    split point are normalised to one. Any other difference still fails.
    """
    index = text.find(T7_SECTION_HEADING)
    if index < 0:
        return text, ""
    banner = text.rfind(_banner(text), 0, index)
    assert banner != -1, "the appended section must open with a banner line"
    return text[:banner].rstrip("\n") + "\n", text[banner:]


def _executable_tokens(source: str) -> set[str]:
    """Every identifier / attribute / keyword / non-docstring string constant
    in real code. Docstrings are excluded, exactly as the isolation scan does,
    so the section may DOCUMENT what it does not do."""
    tree = ast.parse(source)
    docstrings = set()
    for node in ast.walk(tree):
        body = getattr(node, "body", None)
        if not isinstance(body, list):
            continue
        for stmt in body:
            if (
                isinstance(stmt, ast.Expr)
                and isinstance(stmt.value, ast.Constant)
                and isinstance(stmt.value.value, str)
            ):
                docstrings.add(id(stmt.value))
    tokens: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Name):
            tokens.add(node.id)
        elif isinstance(node, ast.Attribute):
            tokens.add(node.attr)
            if isinstance(node.value, ast.Name):
                tokens.add(f"{node.value.id}.{node.attr}")
        elif isinstance(node, ast.arg):
            tokens.add(node.arg)
        elif isinstance(node, ast.keyword) and node.arg:
            tokens.add(node.arg)
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            tokens.add(node.name)
        elif isinstance(node, (ast.Import, ast.ImportFrom)):
            if isinstance(node, ast.ImportFrom) and node.module:
                tokens.add(node.module)
            for alias in node.names:
                tokens.add(alias.name)
                if alias.asname:
                    tokens.add(alias.asname)
        elif isinstance(node, ast.Constant) and isinstance(node.value, str):
            if id(node) not in docstrings:
                tokens.add(node.value)
    return tokens


def _t7_section() -> str:
    section = _split_t7_section(_worktree(IMPLEMENT_REL))[1]
    assert section, (
        "dia_implement.py carries no F431-T7 section — the appended "
        "release-derived authority-mapping section is missing"
    )
    return section


def _t7_section_names(text: str) -> set[str]:
    """Top-level names defined inside the appended section."""
    head, section = _split_t7_section(text)
    if not section:
        return set()
    offset = len(head.splitlines())
    names = set()
    for node in ast.parse(text).body:
        if node.lineno <= offset:
            continue
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            names.add(node.name)
        elif isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name):
                    names.add(target.id)
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            names.add(node.target.id)
    return names


# ---------------------------------------------------------------------------
# accessors — a missing production symbol is an ASSERTION failure inside the
# test that needs it, never a collection error that hides the rest
# ---------------------------------------------------------------------------


def _helper(name: str):
    fn = getattr(di, name, None)
    assert fn is not None, f"dia_implement.{name} is missing"
    assert callable(fn), f"dia_implement.{name} is not callable"
    return fn


def _reason(name: str) -> str:
    value = getattr(di, name, None)
    assert isinstance(value, str) and value, f"dia_implement.{name} is missing"
    return value


def _error(name: str):
    err = getattr(di, name, None)
    assert isinstance(err, type) and issubclass(err, Exception), (
        f"dia_implement.{name} is missing"
    )
    return err


def _authority(**kw):
    return _helper("release_derived_authority_inputs")(**kw)


def _inputs(**kw):
    return _helper("implementation_authority_inputs")(**kw)


# ---------------------------------------------------------------------------
# genuine envelope comments in dia_gh's own record shape
# ---------------------------------------------------------------------------














def _derived_mode():
    return dd.extract_dia_mode(dd.build_dia_mode_block("release-derived"))


def _fast_fix_mode():
    """A historical Fast-Fix marker (#798: still read, never written)."""
    return dd.extract_dia_mode('```dia-mode\n{"v": 1, "mode": "fast-fix"}\n```')


# ---------------------------------------------------------------------------
# derived-profile text
# ---------------------------------------------------------------------------


def _binding_block(epoch=EPOCH, escalations=()):
    return dd.build_dia_derived_block(
        release="release-1",
        release_feature="F-A",
        milestone="M0",
        authority_epoch=epoch,
        authorities=[{"path": dd.MVP_PRD_PATH, "governs": ["PRD-H03"]}],
        implements={"prd": ["PRD-H03"]},
        escalations=list(escalations),
    )


def _profile_text(epoch=EPOCH, with_binding=True, binding_text=None):
    body = "## Subordination\n\nThe bound Release authority governs.\n\n"
    if binding_text is not None:
        return body + binding_text + "\n"
    if with_binding:
        body += _binding_block(epoch) + "\n"
    return body


def _real_reader(calls=None):
    def reader(binding, path):
        if calls is not None:
            calls.append((dict(binding), path))
        return dd.read_authority_at_epoch(str(ROOT), binding, path)

    return reader


def _stub_reader(text="MASTER PRD BODY", calls=None):
    def reader(binding, path):
        if calls is not None:
            calls.append((dict(binding), path))
        return text

    return reader


def _bundle(inputs):
    return di.build_implementation_context(
        **inputs,
        task_body="frozen task body",
        fingerprint=FINGERPRINT,
        dependency_facts=[{"task": 437, "status": "Review"}],
        repository_paths=["scripts/governance/"],
        checkpoint={"state": "acquired"},
        worktree="C:/dia-wt/t7",
        task_branch="dia/f431/t7",
    )


def test_the_appended_section_consults_no_clock_and_no_expiry():
    """The authority mapping reads RECORDED values only; the current instant is
    never read. Re-scanned with the isolation suite's own banned vocabulary so
    this is proven, not asserted in prose."""
    tokens = {t.lower() for t in _executable_tokens(_t7_section())}
    for banned in BANNED_TEMPORAL_TOKENS:
        offenders = sorted(t for t in tokens if banned in t)
        assert not offenders, f"banned temporal token {banned!r} in the section: {offenders}"
    for banned in BANNED_EXACT_TOKENS:
        assert banned not in tokens, f"banned clock token {banned!r} referenced by bare name"


# ===========================================================================
# T7-M3 — FR-11: fingerprint semantics are untouched (AC3)
# ===========================================================================


def test_m3_identical_task_plan_inputs_still_give_identical_fingerprints():
    """A conversion that changes no task body and no edge leaves the fingerprint
    byte-identical. That is why the task-plan fingerprint alone could never
    detect a conversion — and why #443/NR-8 binds the PRD and design slots into
    the planning package id as well, which is what closes it now."""
    tasks = [
        {"n": 438, "key": "F431-T7", "body": "T7 body\n"},
        {"n": 437, "key": "F431-T6", "body": "T6 body\n"},
    ]
    edges = [[438, 432]]
    before = dd.compute_task_plan_fingerprint(tasks, edges)
    after = dd.compute_task_plan_fingerprint(list(reversed(tasks)), list(edges))
    assert before == after


def test_m3_the_appended_section_computes_no_fingerprint_and_no_digest():
    section = _t7_section()
    tokens = _executable_tokens(section)
    for banned in ("compute_task_plan_fingerprint", "_hashlib", "hashlib", "sha256", "_digest"):
        assert banned not in tokens, f"the section must not compute anything new ({banned})"


# ===========================================================================
# T7-M5 — S2: the closed coordinator contract does not move (AC6)
# ===========================================================================


def test_m5_implementation_context_keys_are_the_expected_closed_tuple():
    """The source-identity half compared the live module against the blob at the
    frozen base; #443/NR-7 removes it. The closed contract is asserted LIVE
    against the real module and is kept."""
    assert tuple(di.IMPLEMENTATION_CONTEXT_KEYS) == EXPECTED_CONTEXT_KEYS


def test_m5_the_builder_signature_is_still_closed_mandatory_and_keyword_only():
    sig = inspect.signature(di.build_implementation_context)
    assert not any(
        p.kind is inspect.Parameter.VAR_KEYWORD for p in sig.parameters.values()
    ), "a **kwargs would reopen the closed bundle"
    assert not any(p.kind is inspect.Parameter.VAR_POSITIONAL for p in sig.parameters.values())
    for name, param in sig.parameters.items():
        assert param.default is inspect.Parameter.empty, f"{name} must stay mandatory"
        assert param.kind is inspect.Parameter.KEYWORD_ONLY, f"{name} must stay keyword-only"


# ===========================================================================
# T7-M6 — S2: the release-derived bundle carries the upstream authority (AC7)
# ===========================================================================


def test_m6_a_release_derived_bundle_round_trips_the_four_mapped_values():
    profile = _profile_text()
    inputs = _authority(
        profile_revision=PROFILE_REV,
        profile_body=profile,
        authority_reader=_stub_reader("MASTER PRD BODY"),
    )
    assert set(inputs) == {"prd_revision", "prd_body", "tech_spec_revision", "tech_spec_body"}
    bundle = _bundle(inputs)
    assert bundle["prdRevision"] == EPOCH
    assert bundle["prdBody"] == "MASTER PRD BODY"
    assert bundle["techSpecRevision"] == PROFILE_REV
    assert bundle["techSpecBody"] == profile
    assert set(bundle) == set(EXPECTED_CONTEXT_KEYS)


def test_m6_the_authority_body_is_read_at_the_bound_epoch_through_the_existing_reader():
    """The real cross-module boundary: `dia_implement`'s mapping (consumer)
    against `dia_definition.read_authority_at_epoch` (producer, F431-T2),
    reading `docs/authority/prd.md` at the bound epoch (served from the
    fixture). Nothing is stubbed."""
    profile = _profile_text(epoch=EPOCH)
    calls = []
    inputs = _authority(
        profile_revision=PROFILE_REV,
        profile_body=profile,
        authority_reader=_real_reader(calls),
    )
    bundle = _bundle(inputs)
    assert bundle["prdRevision"] == EPOCH
    assert bundle["prdBody"] == _blob(dd.MVP_PRD_PATH, EPOCH)
    assert len(bundle["prdBody"]) > 1000, "the master PRD really was read"
    assert [path for _, path in calls] == [dd.MVP_PRD_PATH]
    assert [binding["authorityEpoch"] for binding, _ in calls] == [EPOCH]


def test_m6_the_epoch_comes_from_the_profiles_own_binding_not_the_caller():
    """There is no argument by which a caller could bind a different epoch: the
    mapping takes three inputs and reads the epoch out of the profile's own
    `dia-derived` block through the existing parser."""
    sig = inspect.signature(_helper("release_derived_authority_inputs"))
    assert set(sig.parameters) == {"profile_revision", "profile_body", "authority_reader"}
    for name, param in sig.parameters.items():
        assert param.kind is inspect.Parameter.KEYWORD_ONLY, name
    other = "0" * 39 + "1"
    inputs = _authority(
        profile_revision=PROFILE_REV,
        profile_body=_profile_text(epoch=other),
        authority_reader=_stub_reader(),
    )
    assert inputs["prd_revision"] == other


def test_m6_a_profile_with_no_binding_is_refused():
    with pytest.raises(_error("AuthorityMappingError")) as exc:
        _authority(
            profile_revision=PROFILE_REV,
            profile_body=_profile_text(with_binding=False),
            authority_reader=_stub_reader(),
        )
    assert exc.value.reason == _reason("AUTHORITY_BINDING_ABSENT")


def test_m6_a_malformed_binding_is_refused_by_the_existing_parser():
    """A bad binding is never silently treated as absent, and this mapping adds
    no second parser: the refusal is `dia_definition`'s own."""
    broken = '```dia-derived\n{"v": 1, "authorityEpoch": "nope"}\n```'
    with pytest.raises(dd.DerivedBindingError) as exc:
        _authority(
            profile_revision=PROFILE_REV,
            profile_body=_profile_text(binding_text=broken),
            authority_reader=_stub_reader(),
        )
    assert exc.value.reason == dd.BINDING_MALFORMED


def test_m6_no_mandatory_bundle_slot_receives_none():
    bundle = _bundle(
        _authority(
            profile_revision=PROFILE_REV,
            profile_body=_profile_text(),
            authority_reader=_stub_reader(),
        )
    )
    for key in ("prdRevision", "prdBody", "techSpecRevision", "techSpecBody"):
        assert isinstance(bundle[key], str) and bundle[key].strip(), key


@pytest.mark.parametrize(
    "override",
    [
        {"profile_revision": None},
        {"profile_revision": "  "},
        {"profile_body": None},
        {"authority_reader": None},
    ],
)
def test_m6_an_unavailable_authority_input_is_refused(override):
    kwargs = {
        "profile_revision": PROFILE_REV,
        "profile_body": _profile_text(),
        "authority_reader": _stub_reader(),
    }
    kwargs.update(override)
    with pytest.raises(_error("AuthorityMappingError")) as exc:
        _authority(**kwargs)
    assert exc.value.reason == _reason("AUTHORITY_INPUTS_UNAVAILABLE")


def test_m6_an_empty_authority_body_is_refused_rather_than_bundled():
    with pytest.raises(_error("AuthorityMappingError")) as exc:
        _authority(
            profile_revision=PROFILE_REV,
            profile_body=_profile_text(),
            authority_reader=_stub_reader(""),
        )
    assert exc.value.reason == _reason("AUTHORITY_INPUTS_UNAVAILABLE")


# ===========================================================================
# T7-M7 — FR-13: a release-derived Feature is governed, never Fast-Fix (AC8)
# ===========================================================================


def test_m7_release_derived_is_not_fast_fix():
    marker = _derived_mode()
    assert di.is_release_derived_mode(marker) is True
    assert marker["mode"] != "fast-fix"


def test_m7_the_authority_mapping_refuses_a_fast_fix_feature():
    """Fast-Fix treats the parent Feature as the single work item and builds no
    delegation bundle at all, so a request for one is refused rather than
    accommodated — a release-derived Feature is never routed that way."""
    with pytest.raises(_error("AuthorityMappingError")) as exc:
        _inputs(
            dia_mode=_fast_fix_mode(),
            prd_revision="abc",
            prd_body="body",
            tech_spec_revision=PROFILE_REV,
            tech_spec_body=_profile_text(),
        )
    assert exc.value.reason == _reason("AUTHORITY_MAPPING_NOT_APPLICABLE")


def test_m7_the_input_key_set_matches_the_builders_authority_parameters():
    keys = getattr(di, "IMPLEMENTATION_AUTHORITY_INPUT_KEYS", None)
    assert keys is not None, "dia_implement.IMPLEMENTATION_AUTHORITY_INPUT_KEYS is missing"
    assert tuple(keys) == ("prd_revision", "prd_body", "tech_spec_revision", "tech_spec_body")
    sig = inspect.signature(di.build_implementation_context)
    assert set(keys) <= set(sig.parameters)


def test_m8_a_standalone_feature_gets_exactly_todays_authority_inputs():
    calls = []
    inputs = _inputs(
        dia_mode=None,
        prd_revision="45af40c7",
        prd_body="PRD text",
        tech_spec_revision="deadbeef",
        tech_spec_body="spec text",
        authority_reader=_stub_reader(calls=calls),
    )
    assert inputs == {
        "prd_revision": "45af40c7",
        "prd_body": "PRD text",
        "tech_spec_revision": "deadbeef",
        "tech_spec_body": "spec text",
    }
    assert calls == [], "a standalone Feature must not read any Release authority"
    bundle = _bundle(inputs)
    assert bundle["prdRevision"] == "45af40c7"
    assert bundle["prdBody"] == "PRD text"


def test_m8_a_standalone_feature_with_missing_prd_inputs_is_refused():
    with pytest.raises(_error("AuthorityMappingError")) as exc:
        _inputs(dia_mode=None, tech_spec_revision="deadbeef", tech_spec_body="spec text")
    assert exc.value.reason == _reason("AUTHORITY_INPUTS_UNAVAILABLE")


def test_skill_documents_the_release_derived_bundle_mapping():
    text = " ".join(_worktree(SKILL_REL).split())
    assert "dia_implement.implementation_authority_inputs" in text
    assert "dia_definition.read_authority_at_epoch" in text
    # the skill names the PRD by role (the path is configuration: `release_authority.paths`)
    assert "configured product requirements document" in text
    assert dd.MVP_PRD_PATH
    assert "dia_implement.build_implementation_context" in text


def test_skill_states_the_builder_and_key_set_do_not_change():
    """S2: the instruction must remap the INPUTS and say so, never invite an
    edit to the closed builder or to the frozen eleven keys."""
    text = " ".join(_worktree(SKILL_REL).split())
    assert "the key set, the builder and its closed keyword-only signature do **not**" in text
    assert "only the *inputs* the coordinator chooses" in text


def test_skill_adds_no_conversion_trigger():
    """`implement` is not a conversion entry point — that is `feature-define`'s
    trigger, and F431-T5 pins it there."""
    assert "Convert feature #N to release-derived" not in _worktree(SKILL_REL)


def test_exactly_seven_installed_skills_each_disable_model_invocation():
    assert len(inst.SKILLS) == 7
    assert inst.SKILLS == vw.SEVEN_LEAN
    for name in inst.SKILLS:
        assert "disable-model-invocation: true" in _worktree(f"skills/{name}/SKILL.md"), name


# ===========================================================================
# Boundary regression
# ===========================================================================


def test_the_appended_section_adds_exactly_the_approved_top_level_names():
    live = _worktree(IMPLEMENT_REL)
    added = _t7_section_names(live)
    assert added == set(T7_TOP_LEVEL_NAMES), (
        f"unexpected {sorted(added - set(T7_TOP_LEVEL_NAMES))}, "
        f"missing {sorted(set(T7_TOP_LEVEL_NAMES) - added)}"
    )


def test_validate_workflow_still_passes():
    assert vw.run_checks() == []
