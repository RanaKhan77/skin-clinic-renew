"""F431-T5 (#436) — the governed conversion entry path and its ten
fail-closed preflight conditions (FR-4, FR-2, FR-15, FR-19, S6).

Covers matrix rows T5-M1…T5-M10 and acceptance criteria 1–10 of F431-T5.

Conversion is the ONLY non-creation entry into `release-derived`, and it is
entered ONLY by an explicit human invocation typed as
`Convert feature #N to release-derived`. It is a third invocation on the
EXISTING `feature-define` skill: the installed catalogue stays at exactly
seven, which `validate_workflow` check 1 asserts by equality.

Everything below is behavioural against the real primitives:

* the "no task past `Planning`" signal runs through the REAL
  `dia_implement.assemble_task_graph` against a client stub that answers the
  same three `DiaGh` calls production uses;
* the reservation signal reads the REAL `dia_lock.reservation_ref(N)` ref name
  through the client's `read_ref`;
* the implementation-commit predicate (S6) runs `git` against REAL temporary
  repositories with REAL commits — merge-base, per-commit path sets, rename
  detection — never a string fixture standing in for git;
* the derived Tech-Spec gate is the EXISTING, unmodified
  `dia_envelope.consume_planning_decision`, so all four of its refusal reasons
  (`missing`, `rejected`, `malformed`, `stale`) are the real ones;
* the mode/binding agreement is F431-T2's `validate_derived_binding`.

Two deliberate NON-goals, asserted rather than assumed:

* the decision-ordering half of conditions 9-10 is F431-T7's, so a passing
  conversion preflight NEVER authorizes implementation, and this task
  introduces no ordering gate of its own;
* nothing here touched `Docs/features/425/**` or issues #425-#430. That was
  once asserted as a live absence of the directory; the assertion is retired,
  because #425 has since performed the migration #431 explicitly deferred to it
  and a permanent-absence claim cannot survive its own Feature's plan. What
  #431 actually rules — that release-derived mode is never inferred from a
  missing artifact — is asserted by
  `test_m1_artifact_absence_never_implies_conversion` below, and by
  `test_m7_artifact_absence_never_implies_release_derived` in
  `test_derived_profile_definition.py`.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

GOV_DIR = Path(__file__).resolve().parents[1]
ROOT = GOV_DIR.parents[1]
sys.path.insert(0, str(GOV_DIR))

import dia_definition as dd  # noqa: E402
import dia_envelope as de  # noqa: E402
import dia_implement as di  # noqa: E402
import dia_lock as dl  # noqa: E402
import install_skills as inst  # noqa: E402
import validate_workflow as vw  # noqa: E402

REPO = "example-org/example-repo"
INTEGRATION = "develop"
HUMAN = {"example-po"}

FEATURE = 431
FEATURE_BRANCH = "feature/release-derived-feature-mode"
PROFILE_REV = "de3d22cb5c7e5e27be7c0f72175cc0da193a4583"
EPOCH = "5ee0c0de5ee0c0de5ee0c0de5ee0c0de5ee0c0de"

SKILLS_DIR = ROOT / "skills"
FEATURE_DEFINE = SKILLS_DIR / "feature-define" / "SKILL.md"

SEVEN_LEAN = [
    "feature-define",
    "tech-spec",
    "task-plan",
    "implement",
    "verify",
    "release",
    "feature-status",
]


# ---------------------------------------------------------------------------
# lazy resolution — a missing helper fails as a behavioural assertion inside a
# test, never as a collection-time ImportError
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


def _error_type():
    exc = getattr(dd, "ConversionError", None)
    assert exc is not None, "dia_definition.ConversionError is missing"
    assert issubclass(exc, dd.DefinitionError), "ConversionError must be a DefinitionError"
    return exc


# ---------------------------------------------------------------------------
# real git repositories — no fixture stands in for git
# ---------------------------------------------------------------------------


def _git(repo: Path, *args: str, check: bool = True) -> str:
    proc = subprocess.run(
        ["git", "-C", str(repo), *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    if check:
        assert proc.returncode == 0, f"git {args} failed: {proc.stderr}{proc.stdout}"
    return (proc.stdout or "").strip()


def _write(repo: Path, rel: str, text: str) -> None:
    target = repo / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8", newline="\n")


def _commit(repo: Path, message: str, *paths: str) -> str:
    _git(repo, "add", "-A", *(paths or ()))
    _git(repo, "commit", "-q", "-m", message)
    return _git(repo, "rev-parse", "HEAD")


@pytest.fixture
def repo(tmp_path):
    """A real repository with an integration branch and one seed commit."""
    r = tmp_path / "repo"
    r.mkdir()
    _git(r, "init", "-q", "-b", INTEGRATION)
    _git(r, "config", "user.email", "f431-t5@example.invalid")
    _git(r, "config", "user.name", "F431 T5")
    _git(r, "config", "commit.gpgsign", "false")
    _write(r, "README.md", "seed\n")
    _commit(r, "seed")
    return r


def _feature_branch(repo: Path, name: str = FEATURE_BRANCH) -> None:
    _git(repo, "checkout", "-q", "-b", name)


def _planning_history(repo: Path, feature: int = FEATURE) -> None:
    """Ordinary planning-document commits — every path inside the Feature's own
    `Docs/features/<id>/` prefix."""
    _write(repo, f"Docs/features/{feature}/PRD.md", "# PRD\n\nproblem\n")
    _commit(repo, "docs: PRD")
    _write(repo, f"Docs/features/{feature}/tech-spec.md", "# Tech spec\n\ndesign\n")
    _commit(repo, "docs: tech spec")
    _write(repo, f"Docs/features/{feature}/evidence/F-T1.md", "evidence\n")
    _commit(repo, "docs: evidence")


def _converted_history(repo: Path, feature: int = FEATURE) -> None:
    """A planning-only history whose PRD has been `git mv`-ed into the derived
    profile: the one shape a satisfied conversion leaves behind."""
    _write(repo, f"Docs/features/{feature}/PRD.md", "# PRD\n\nproblem\n")
    _commit(repo, "docs: PRD")
    _write(repo, f"Docs/features/{feature}/evidence/F-T1.md", "evidence\n")
    _commit(repo, "docs: evidence")
    _git(repo, "mv", f"Docs/features/{feature}/PRD.md", f"Docs/features/{feature}/tech-spec.md")
    _commit(repo, "docs: move the PRD into the derived profile")


# ---------------------------------------------------------------------------
# a client stub answering exactly the DiaGh calls production uses
# ---------------------------------------------------------------------------


class FakeGh:
    """Answers the five real `DiaGh` reads the conversion preflight makes.

    Nothing is decided here: `assemble_task_graph` is the REAL one, and the
    reservation ref name is the REAL `dia_lock.reservation_ref`."""

    def __init__(
        self,
        *,
        issues=None,
        subs=(),
        statuses=None,
        edges=(),
        refs=None,
        ref_error=None,
        issue_error=None,
    ):
        self.config = {"statuses": list(vw.APPROVED_EIGHT_STATUSES)}
        self.repository = REPO
        self.integration_branch = INTEGRATION
        self._issues = issues if issues is not None else {FEATURE: _feature_issue()}
        self._subs = list(subs)
        self._statuses = dict(statuses or {})
        self._edges = [list(e) for e in edges]
        self._refs = dict(refs or {})
        self._ref_error = ref_error
        self._issue_error = issue_error
        self.refs_read = []
        self.issues_read = []

    def read_issue(self, n):
        self.issues_read.append(n)
        if self._issue_error is not None:
            raise self._issue_error
        if n not in self._issues:
            raise RuntimeError(f"gh: issue #{n} not found (HTTP 404)")
        return dict(self._issues[n])

    def list_sub_issue_states(self, feature_number):
        return [dict(s) for s in self._subs]

    def read_field_value(self, number, field_name):
        return self._statuses.get(number)

    def read_dependency_edges(self, feature_number):
        return [list(e) for e in self._edges]

    def read_ref(self, ref):
        self.refs_read.append(ref)
        if self._ref_error is not None:
            raise self._ref_error
        return self._refs.get(ref)


def _feature_issue(number: int = FEATURE, body: str | None = None) -> dict:
    return {
        "number": number,
        "title": "[FEATURE] Release-derived Feature mode",
        "state": "OPEN",
        "body": body if body is not None else "# Feature\n\nstandalone, no mode marker yet\n",
        "labels": [{"name": "governance"}, {"name": "enhancement"}],
        "label_names": ["governance", "enhancement"],
    }


def _subs(*numbers):
    return [
        {"number": n, "title": f"task {n}", "state": "OPEN", "parent_number": FEATURE}
        for n in numbers
    ]


# ---------------------------------------------------------------------------
# profile / issue-body text
# ---------------------------------------------------------------------------


def _binding_block(escalations=()) -> str:
    return dd.build_dia_derived_block(
        release="release-1",
        release_feature="F-A",
        milestone="M0",
        authority_epoch=EPOCH,
        authorities=[{"path": "docs/authority/prd.md", "governs": ["PRD-H03"]}],
        implements={"prd": ["PRD-H03"]},
        escalations=list(escalations),
    )


def _profile_text(escalations=(), with_binding=True) -> str:
    body = "## Subordination\n\nThe bound authority governs.\n\n"
    if with_binding:
        body += _binding_block(escalations) + "\n"
    return body


def _issue_body(mode: str | None = "release-derived") -> str:
    if mode is None:
        return "# Feature\n\nno mode marker\n"
    # #798: a historical `fast-fix` marker is still read but never written, so the
    # marker is spelled literally rather than built.
    return f'# Feature\n\n```dia-mode\n{{"v": 1, "mode": "{mode}"}}\n```\n'


# ---------------------------------------------------------------------------
# real dia-review / dia-decision comments for the Tech-Spec gate
# ---------------------------------------------------------------------------


def _comment(id_, body, *, author="chatgpt-connector", created="2026-09-10T00:00:00Z"):
    return {
        "id": id_,
        "body": body,
        "author_login": author,
        "issue_url": f"https://api.github.com/repos/{REPO}/issues/{FEATURE}",
        "created_at": created,
        "updated_at": created,
    }


def _review_comment(id_=9001, revision=None, review_type="planning", verdict="pass"):
    revision = _package(PROFILE_REV) if revision is None else revision
    payload = {
        "v": 1,
        "reviewType": review_type,
        "subject": FEATURE,
        "reviewedRevision": revision,
        "verdict": verdict,
        "suggestions": [],
    }
    return _comment(id_, f"```dia-review\n{json.dumps(payload)}\n```")


def _decision_comment(review_id=9001, id_=9002, decision="accept"):
    payload = {
        "v": 1,
        "reviewCommentId": review_id,
        "decision": decision,
        "approvedSuggestionIds": [],
        "rejectedSuggestionIds": [],
    }
    return _comment(
        id_,
        f"```dia-decision\n{json.dumps(payload)}\n```",
        author=sorted(HUMAN)[0],
        created="2026-09-10T01:00:00Z",
    )


def _package(profile_revision=PROFILE_REV) -> str:
    """The planning package id a derived profile forms at conversion time
    (#443, NR-8/NR-9): the absent Feature-local PRD is the literal `"none"`,
    the profile occupies the design slot, and no task plan has been re-planned
    yet."""
    return dd.compute_planning_package_id(None, profile_revision, None)


def _accepted_gate_comments(revision=None):
    revision = _package() if revision is None else revision
    return [_review_comment(revision=revision), _decision_comment()]


# ---------------------------------------------------------------------------
# a fully-satisfied conversion, so every refusal test changes exactly one thing
# ---------------------------------------------------------------------------


def _identity(feature=FEATURE, branch=FEATURE_BRANCH, tasks=(432, 433)):
    return {"feature": feature, "branch": branch, "tasks": list(tasks)}


def _preflight_kwargs(repo_path, **overrides):
    kwargs = {
        "invocation": f"Convert feature #{FEATURE} to release-derived",
        "repo_root": repo_path,
        "integration_branch": INTEGRATION,
        "repository": REPO,
        "issue_body": _issue_body(),
        "profile_text": _profile_text(),
        "profile_revision": PROFILE_REV,
        "comments": _accepted_gate_comments(),
        "human_owner_logins": HUMAN,
        "identity_before": _identity(),
        "identity_after": _identity(),
        "base_revision": None,
        "head_revision": None,
        "risk": "standard",
        "architecture_approved": False,
    }
    kwargs.update(overrides)
    return kwargs


def _clean_repo_and_client(repo_path):
    """A repository whose Feature branch carries planning documents only, plus
    a client with no tasks past Planning and no reservation ref."""
    _feature_branch(repo_path)
    _converted_history(repo_path)
    head = _git(repo_path, "rev-parse", "HEAD")
    base = _git(repo_path, "merge-base", INTEGRATION, FEATURE_BRANCH)
    client = FakeGh(
        subs=_subs(432, 433),
        statuses={432: "Planning", 433: "Planning"},
    )
    return client, base, head


def _preflight(repo_path, client=None, **overrides):
    fn = _helper("conversion_preflight")
    if client is None:
        client, base, head = _clean_repo_and_client(repo_path)
        overrides.setdefault("base_revision", base)
        overrides.setdefault("head_revision", head)
    return fn(client, **_preflight_kwargs(repo_path, **overrides))


def _read(path: Path) -> str:
    assert path.is_file(), f"missing file: {path}"
    return path.read_text(encoding="utf-8")


# ===========================================================================
# T5-M1 — FR-4/FR-2: explicit governed entry only; the catalogue stays at seven
# (AC1, AC3)
# ===========================================================================


def test_m1_the_exact_invocation_is_the_conversion_entry():
    parse = _helper("parse_conversion_invocation")
    assert parse(f"Convert feature #{FEATURE} to release-derived") == FEATURE
    assert parse(f"  Convert feature #{FEATURE} to release-derived  ") == FEATURE
    assert parse("convert feature #7 to release-derived") == 7


@pytest.mark.parametrize(
    "text",
    [
        None,
        "",
        "   ",
        "Define feature --release-derived",
        "Define feature --release-derived #431",
        "Define feature",
        "Define feature --fast",
        "Convert feature 431 to release-derived",  # no '#'
        "Convert feature #431 to release derived",  # no hyphen
        "Convert feature #431 to fast-fix",
        "Convert #431 to release-derived",
        "Convert feature #431",
        "Convert feature #431 to release-derived please",
        "Please Convert feature #431 to release-derived",
        "The PRD is missing, so convert feature to release-derived",
        "Convert feature #abc to release-derived",
        "Implement Feature #431",
        "Write tech spec for #431",
        431,
        {"mode": "release-derived"},
    ],
)
def test_m1_nothing_but_the_exact_invocation_enters_conversion(text):
    assert _helper("parse_conversion_invocation")(text) is None


def test_m1_the_creation_time_flag_is_not_a_conversion_invocation():
    """`Define feature --release-derived` creates; it never converts. The two
    have different preconditions and different failure modes, which is why the
    verb is distinct."""
    parse = _helper("parse_conversion_invocation")
    for text in (
        "Define feature --release-derived",
        f"Define feature --release-derived #{FEATURE}",
    ):
        assert parse(text) is None


def test_m1_absent_invocation_refuses_and_never_converts():
    require = _helper("require_conversion_invocation")
    with pytest.raises(_error_type()) as exc:
        require(None)
    assert exc.value.reason == _reason("CONVERT_NO_EXPLICIT_INVOCATION")


def test_m1_artifact_absence_never_implies_conversion(repo):
    """FR-2: a Feature with no PRD, no tech spec and no mode marker is an
    incomplete STANDALONE Feature. Absence is not an invocation, so the entry
    guard refuses before anything else is even looked at."""
    _feature_branch(repo)
    _write(repo, "Docs/features/999/.keep", "")
    _commit(repo, "empty feature dir")
    assert not (repo / f"Docs/features/{FEATURE}/PRD.md").exists()
    assert not (repo / f"Docs/features/{FEATURE}/tech-spec.md").exists()
    client = FakeGh(issues={FEATURE: _feature_issue(body=_issue_body(None))})
    with pytest.raises(_error_type()) as exc:
        _preflight(repo, client=client, invocation=None, issue_body=_issue_body(None))
    assert exc.value.reason == _reason("CONVERT_NO_EXPLICIT_INVOCATION")


def test_m1_the_entry_guard_is_outermost_even_when_the_feature_is_absent():
    """With BOTH no invocation and no such Feature, the refusal is the entry
    guard: conversion is never reached, so nothing downstream is consulted."""
    client = FakeGh(issues={})
    with pytest.raises(_error_type()) as exc:
        _helper("conversion_preflight")(client, **_preflight_kwargs(ROOT, invocation=None))
    assert exc.value.reason == _reason("CONVERT_NO_EXPLICIT_INVOCATION")
    assert client.issues_read == [], "the Feature was read despite no invocation"


def test_m1_installed_catalogue_is_still_exactly_seven():
    assert inst.SKILLS == SEVEN_LEAN
    assert len(inst.SKILLS) == 7
    assert vw.SEVEN_LEAN == SEVEN_LEAN


def test_m1_validate_workflow_check_one_passes():
    failures = [f for f in vw.run_checks() if f.startswith("[1]")]
    assert failures == [], failures


def test_m1_validate_workflow_reports_no_failure_at_all():
    assert vw.run_checks() == []


def test_m1_no_conversion_skill_directory_exists():
    names = {p.name for p in SKILLS_DIR.iterdir() if p.is_dir()}
    for forbidden in ("feature-convert", "convert", "feature-conversion", "release-derived"):
        assert forbidden not in names, f"a new skill {forbidden!r} was added"
    for tree in (".claude/skills", ".cursor/skills"):
        adapters = {p.name for p in (ROOT / tree).iterdir() if p.is_dir()}
        assert adapters == set(SEVEN_LEAN), f"{tree} is no longer exactly the seven"


def test_m1_the_trigger_is_declared_on_feature_define():
    text = _read(FEATURE_DEFINE)
    assert "Convert feature #N to release-derived" in text
    trigger = text.split("## Trigger", 1)[1].split("\n## ", 1)[0]
    assert "Convert feature #N to release-derived" in trigger, (
        "the conversion invocation must be declared in feature-define's Trigger section"
    )


def test_m1_no_other_installed_skill_claims_the_conversion_trigger():
    owners = [
        name
        for name in SEVEN_LEAN
        if "Convert feature #N to release-derived" in _read(SKILLS_DIR / name / "SKILL.md")
    ]
    assert owners == ["feature-define"], owners


def test_m1_the_trigger_constant_matches_the_documented_invocation():
    assert _const("CONVERSION_TRIGGER") == "Convert feature #N to release-derived"
    assert _const("CONVERSION_TRIGGER") in _read(FEATURE_DEFINE)


def test_m1_feature_define_frontmatter_advertises_the_conversion_invocation():
    text = _read(FEATURE_DEFINE)
    frontmatter = text.split("---\n", 2)[1]
    assert "disable-model-invocation: true" in frontmatter
    assert "Convert feature" in frontmatter, (
        "the skill description must advertise the third invocation, or the trigger "
        "is undiscoverable"
    )


def test_m1_generated_adapters_match_the_canonical_frontmatter():
    """The adapters carry the canonical frontmatter verbatim; a skill edit that
    is not reinstalled leaves the installed surface stale."""
    canonical = _read(FEATURE_DEFINE).split("---\n", 2)[1].strip()
    for tree in (".claude/skills", ".cursor/skills"):
        adapter = _read(ROOT / tree / "feature-define" / "SKILL.md").split("---\n", 2)[1].strip()
        assert adapter == canonical, f"{tree}/feature-define/SKILL.md frontmatter is stale"


def test_m1_the_skill_states_conversion_is_never_inferred():
    lowered = _read(FEATURE_DEFINE).lower()
    assert "artifact absence" in lowered
    assert "never" in lowered
    assert "explicit" in lowered


def test_m1_all_ten_preconditions_are_declared_in_order():
    preconditions = _const("CONVERSION_PRECONDITIONS")
    assert len(preconditions) == 10, f"expected ten preconditions, got {len(preconditions)}"
    assert [p.number for p in preconditions] == list(range(1, 11))
    assert len({p.name for p in preconditions}) == 10


# ===========================================================================
# T5-M2 — FR-4 condition 3a: no task past `Planning` (AC4)
# ===========================================================================


@pytest.mark.parametrize(
    "status", ["Ready", "In Progress", "Review", "Blocked", "Ready to Merge", "Done"]
)
def test_m2_any_task_past_planning_refuses(repo, status):
    _feature_branch(repo)
    _planning_history(repo)
    client = FakeGh(subs=_subs(432, 433), statuses={432: "Planning", 433: status})
    with pytest.raises(_error_type()) as exc:
        _helper("assert_implementation_not_started")(
            client,
            feature=FEATURE,
            repo_root=repo,
            feature_branch=FEATURE_BRANCH,
            integration_branch=INTEGRATION,
        )
    assert exc.value.reason == _reason("CONVERT_TASK_PAST_PLANNING")
    assert "433" in str(exc.value)


@pytest.mark.parametrize("status", ["Backlog", "Planning"])
def test_m2_a_task_at_or_before_planning_does_not_trip_the_signal(repo, status):
    _feature_branch(repo)
    _planning_history(repo)
    client = FakeGh(subs=_subs(432), statuses={432: status})
    signals = _helper("conversion_implementation_signals")(
        client,
        feature=FEATURE,
        repo_root=repo,
        feature_branch=FEATURE_BRANCH,
        integration_branch=INTEGRATION,
    )
    assert signals == []


def test_m2_a_feature_with_no_tasks_does_not_trip_the_signal(repo):
    _feature_branch(repo)
    _planning_history(repo)
    client = FakeGh(subs=(), statuses={})
    assert (
        _helper("conversion_implementation_signals")(
            client,
            feature=FEATURE,
            repo_root=repo,
            feature_branch=FEATURE_BRANCH,
            integration_branch=INTEGRATION,
        )
        == []
    )


def test_m2_the_status_comes_from_the_real_task_graph_not_the_issue_state(repo):
    """`assemble_task_graph` fails closed on an unset Status; the conversion
    signal must inherit that rather than reading the OPEN/CLOSED issue state."""
    _feature_branch(repo)
    _planning_history(repo)
    client = FakeGh(subs=_subs(432), statuses={})  # read_field_value -> None
    with pytest.raises((di.ImplementError, _error_type())):
        _helper("conversion_implementation_signals")(
            client,
            feature=FEATURE,
            repo_root=repo,
            feature_branch=FEATURE_BRANCH,
            integration_branch=INTEGRATION,
        )


def test_m2_the_pre_implementation_status_set_is_exactly_backlog_and_planning():
    assert tuple(_const("CONVERSION_PRE_IMPLEMENTATION_STATUSES")) == ("Backlog", "Planning")


# ===========================================================================
# T5-M3 — FR-4 condition 3b: no reservation ref (AC4)
# ===========================================================================


def test_m3_a_present_reservation_ref_refuses(repo):
    _feature_branch(repo)
    _planning_history(repo)
    client = FakeGh(
        subs=_subs(432),
        statuses={432: "Planning"},
        refs={dl.reservation_ref(FEATURE): "a" * 40},
    )
    with pytest.raises(_error_type()) as exc:
        _helper("assert_implementation_not_started")(
            client,
            feature=FEATURE,
            repo_root=repo,
            feature_branch=FEATURE_BRANCH,
            integration_branch=INTEGRATION,
        )
    assert exc.value.reason == _reason("CONVERT_RESERVATION_PRESENT")


def test_m3_the_ref_queried_is_the_real_reservation_ref(repo):
    _feature_branch(repo)
    _planning_history(repo)
    client = FakeGh(subs=_subs(432), statuses={432: "Planning"})
    _helper("conversion_implementation_signals")(
        client,
        feature=FEATURE,
        repo_root=repo,
        feature_branch=FEATURE_BRANCH,
        integration_branch=INTEGRATION,
    )
    assert client.refs_read == [dl.reservation_ref(FEATURE)]
    assert client.refs_read == [f"refs/dia/reservation/{FEATURE}"]


def test_m3_an_unreadable_reservation_ref_fails_closed(repo):
    """A signal that cannot be read is never assumed clean."""
    _feature_branch(repo)
    _planning_history(repo)
    client = FakeGh(
        subs=_subs(432),
        statuses={432: "Planning"},
        ref_error=RuntimeError("gh: transient API failure"),
    )
    with pytest.raises(_error_type()) as exc:
        _helper("conversion_implementation_signals")(
            client,
            feature=FEATURE,
            repo_root=repo,
            feature_branch=FEATURE_BRANCH,
            integration_branch=INTEGRATION,
        )
    assert exc.value.reason == _reason("CONVERT_SIGNAL_UNREADABLE")


def test_m3_each_signal_refuses_independently(repo):
    """Every one of the three S6 signals is sufficient on its own."""
    _feature_branch(repo)
    _planning_history(repo)
    _write(repo, "scripts/governance/new_helper.py", "x = 1\n")
    _commit(repo, "feat: code")
    client = FakeGh(
        subs=_subs(432),
        statuses={432: "Review"},
        refs={dl.reservation_ref(FEATURE): "b" * 40},
    )
    signals = _helper("conversion_implementation_signals")(
        client,
        feature=FEATURE,
        repo_root=repo,
        feature_branch=FEATURE_BRANCH,
        integration_branch=INTEGRATION,
        collect_all=True,
    )
    assert set(signals) == set(_const("CONVERSION_IMPLEMENTATION_SIGNALS"))


def test_m3_the_three_signals_are_the_documented_set():
    assert tuple(_const("CONVERSION_IMPLEMENTATION_SIGNALS")) == (
        _reason("CONVERT_TASK_PAST_PLANNING"),
        _reason("CONVERT_RESERVATION_PRESENT"),
        _reason("CONVERT_IMPLEMENTATION_COMMIT"),
    )


# ===========================================================================
# T5-M4 — S6 condition 3c: the objective implementation-commit predicate (AC4)
# ===========================================================================


def _outside(repo_path, feature=FEATURE, branch=FEATURE_BRANCH):
    return _helper("implementation_commits_outside_profile")(
        repo_path, feature=feature, feature_branch=branch, integration_branch=INTEGRATION
    )


def test_m4_a_planning_document_only_history_does_not_trip_the_signal(repo):
    _feature_branch(repo)
    _planning_history(repo)
    assert _outside(repo) == []


def test_m4_a_feature_branch_with_no_commits_does_not_trip_the_signal(repo):
    _feature_branch(repo)
    assert _outside(repo) == []


@pytest.mark.parametrize(
    "path",
    [
        "scripts/governance/dia_definition.py",
        "skills/feature-define/SKILL.md",
        "scripts/governance/tests/test_x.py",
        "Docs/governance/dia-workflow-lean-technical-spec.md",
        "services/orders-service/main.py",
        "README.md",
    ],
)
def test_m4_any_commit_touching_a_path_outside_the_prefix_refuses(repo, path):
    _feature_branch(repo)
    _planning_history(repo)
    _write(repo, path, "changed\n")
    sha = _commit(repo, "work outside the Feature's document prefix")
    found = _outside(repo)
    assert [c["sha"] for c in found] == [sha]
    assert path in found[0]["paths"]


def test_m4_another_features_documents_are_outside_this_features_prefix(repo):
    _feature_branch(repo)
    _planning_history(repo)
    _write(repo, "Docs/features/425/PRD.md", "not ours\n")
    sha = _commit(repo, "touch another Feature")
    assert [c["sha"] for c in _outside(repo)] == [sha]


def test_m4_a_sibling_directory_sharing_the_id_prefix_is_outside(repo):
    """`Docs/features/431-extra/` is NOT inside `Docs/features/431/` — a bare
    string-prefix test would wrongly treat it as a planning document."""
    _feature_branch(repo)
    _planning_history(repo)
    _write(repo, f"Docs/features/{FEATURE}-extra/notes.md", "sibling\n")
    sha = _commit(repo, "sibling directory")
    assert [c["sha"] for c in _outside(repo)] == [sha]


def test_m4_nested_paths_inside_the_prefix_stay_inside(repo):
    _feature_branch(repo)
    _write(repo, f"Docs/features/{FEATURE}/evidence/deep/nested/F-T1.evidence.json", "{}\n")
    _commit(repo, "deep evidence")
    assert _outside(repo) == []


def test_m4_commits_before_the_merge_base_never_count(repo):
    """History that is already on the integration branch is not this Feature's
    implementation."""
    _write(repo, "services/orders-service/main.py", "pre-existing\n")
    _commit(repo, "integration work")
    _feature_branch(repo)
    _planning_history(repo)
    assert _outside(repo) == []


def test_m4_an_added_then_reverted_outside_path_still_counts(repo):
    """The predicate is per-COMMIT, not the aggregate range diff: work that was
    done and then undone still proves implementation started."""
    _feature_branch(repo)
    _planning_history(repo)
    _write(repo, "scripts/governance/scratch.py", "x = 1\n")
    added = _commit(repo, "feat: scratch")
    (repo / "scripts/governance/scratch.py").unlink()
    removed = _commit(repo, "revert: scratch")
    assert sorted(c["sha"] for c in _outside(repo)) == sorted([added, removed])


def test_m4_the_merge_base_is_computed_against_the_integration_branch(repo):
    """The range is merge-base(integration, branch)..branch, so integration
    advancing after the branch point does not import its commits."""
    _feature_branch(repo)
    _planning_history(repo)
    _git(repo, "checkout", "-q", INTEGRATION)
    _write(repo, "services/orders-service/later.py", "later\n")
    _commit(repo, "integration advances")
    _git(repo, "checkout", "-q", FEATURE_BRANCH)
    assert _outside(repo) == []


def test_m4_an_unresolvable_branch_fails_closed(repo):
    _feature_branch(repo)
    _planning_history(repo)
    with pytest.raises((_error_type(), dd.DerivedBindingError)) as exc:
        _outside(repo, branch="feature/does-not-exist")
    assert getattr(exc.value, "reason", None) in (
        _reason("CONVERT_SIGNAL_UNREADABLE"),
        dd.EPOCH_GIT_ERROR,
    )


def test_m4_the_signal_reports_the_commit_and_the_offending_paths(repo):
    _feature_branch(repo)
    _planning_history(repo)
    _write(repo, "scripts/governance/a.py", "a\n")
    _write(repo, f"Docs/features/{FEATURE}/PRD.md", "# PRD\n\nedited\n")
    sha = _commit(repo, "mixed commit")
    found = _outside(repo)
    assert len(found) == 1
    assert found[0]["sha"] == sha
    assert found[0]["paths"] == ["scripts/governance/a.py"], (
        "only the paths OUTSIDE the Feature's own document prefix are reported"
    )


def test_m4_the_commit_signal_reaches_the_composed_gate(repo):
    _feature_branch(repo)
    _planning_history(repo)
    _write(repo, "scripts/governance/impl.py", "started\n")
    _commit(repo, "feat: implementation begins")
    client = FakeGh(subs=_subs(432), statuses={432: "Planning"})
    with pytest.raises(_error_type()) as exc:
        _helper("assert_implementation_not_started")(
            client,
            feature=FEATURE,
            repo_root=repo,
            feature_branch=FEATURE_BRANCH,
            integration_branch=INTEGRATION,
        )
    assert exc.value.reason == _reason("CONVERT_IMPLEMENTATION_COMMIT")


# ===========================================================================
# T5-M5 — FR-4 condition 4: identity and Git history preserved (AC5)
# ===========================================================================


def test_m5_an_unchanged_identity_passes():
    result = _helper("assert_identity_preserved")(_identity(), _identity())
    assert result["feature"] == FEATURE
    assert result["branch"] == FEATURE_BRANCH
    assert result["tasks"] == [432, 433]


@pytest.mark.parametrize(
    "after,detail",
    [
        (_identity(feature=999), "feature"),
        (_identity(branch="feature/converted-copy"), "branch"),
        (_identity(tasks=(432, 433, 434)), "tasks"),  # a NEW task was created
        (_identity(tasks=(432,)), "tasks"),  # a task was orphaned
        (_identity(tasks=()), "tasks"),
        (_identity(tasks=(432, 999)), "tasks"),  # renumbered
    ],
)
def test_m5_any_identity_change_refuses(after, detail):
    with pytest.raises(_error_type()) as exc:
        _helper("assert_identity_preserved")(_identity(), after)
    assert exc.value.reason == _reason("CONVERT_IDENTITY_NOT_PRESERVED")
    assert detail in str(exc.value)


def test_m5_task_order_is_not_an_identity_change():
    result = _helper("assert_identity_preserved")(_identity(), _identity(tasks=(433, 432)))
    assert result["tasks"] == [432, 433]


def test_m5_an_incomplete_identity_record_fails_closed():
    for broken in ({"feature": FEATURE}, {"branch": FEATURE_BRANCH}, {}, None):
        with pytest.raises(_error_type()) as exc:
            _helper("assert_identity_preserved")(_identity(), broken)
        assert exc.value.reason == _reason("CONVERT_IDENTITY_NOT_PRESERVED")


def test_m5_a_git_mv_preserves_the_prd_history(repo):
    """`git mv` records a rename, so `git log --follow` still reaches the PRD's
    original commits through the profile path."""
    _feature_branch(repo)
    _write(repo, f"Docs/features/{FEATURE}/PRD.md", "# PRD\n\nrequirements\n")
    original = _commit(repo, "docs: PRD")
    _git(repo, "mv", f"Docs/features/{FEATURE}/PRD.md", f"Docs/features/{FEATURE}/tech-spec.md")
    head = _commit(repo, "docs: move the PRD into the derived profile")
    base = _git(repo, "merge-base", INTEGRATION, FEATURE_BRANCH)
    disposition = _helper("classify_prd_disposition")(
        repo, feature=FEATURE, base=base, head=head
    )
    assert disposition == _const("PRD_MOVED")
    followed = _git(
        repo,
        "log",
        "--follow",
        "--format=%H",
        "--",
        f"Docs/features/{FEATURE}/tech-spec.md",
    ).split()
    assert original in followed, "the PRD's history did not survive the move"


def test_m5_the_conversion_creates_no_new_feature_and_no_new_tasks(repo):
    """The composed preflight reads the existing Feature and never asks the
    client to create anything."""
    client, base, head = _clean_repo_and_client(repo)
    assert not hasattr(client, "created")
    result = _preflight(repo, client=client, base_revision=base, head_revision=head)
    assert result["feature"] == FEATURE
    assert result["identity"]["tasks"] == [432, 433]
    assert client.issues_read == [FEATURE], client.issues_read


def test_m5_the_skill_instructs_git_mv_rather_than_a_rewrite():
    text = _read(FEATURE_DEFINE)
    assert "git mv" in text
    lowered = text.lower()
    assert "history" in lowered


# ===========================================================================
# T5-M6 — FR-4 condition 5: PRD moved, never deleted, never a second authority
# (AC6)
# ===========================================================================


def test_m6_a_deleted_prd_refuses(repo):
    _feature_branch(repo)
    _write(repo, f"Docs/features/{FEATURE}/PRD.md", "# PRD\n\nrequirements\n")
    _commit(repo, "docs: PRD")
    (repo / f"Docs/features/{FEATURE}/PRD.md").unlink()
    _write(repo, f"Docs/features/{FEATURE}/tech-spec.md", "# profile\n\nwritten fresh\n")
    head = _commit(repo, "docs: drop the PRD and write a profile")
    base = _git(repo, "merge-base", INTEGRATION, FEATURE_BRANCH)
    with pytest.raises(_error_type()) as exc:
        _helper("assert_prd_authority_singular")(repo, feature=FEATURE, base=base, head=head)
    assert exc.value.reason == _reason("CONVERT_PRD_DELETED")


def test_m6_retaining_both_documents_refuses(repo):
    _feature_branch(repo)
    _write(repo, f"Docs/features/{FEATURE}/PRD.md", "# PRD\n\nrequirements\n")
    _commit(repo, "docs: PRD")
    _write(repo, f"Docs/features/{FEATURE}/tech-spec.md", "# profile\n")
    head = _commit(repo, "docs: add a profile beside the PRD")
    base = _git(repo, "merge-base", INTEGRATION, FEATURE_BRANCH)
    with pytest.raises(_error_type()) as exc:
        _helper("assert_prd_authority_singular")(repo, feature=FEATURE, base=base, head=head)
    assert exc.value.reason == _reason("CONVERT_PRD_SECOND_AUTHORITY")
    assert _helper("classify_prd_disposition")(
        repo, feature=FEATURE, base=base, head=head
    ) == _const("PRD_RETAINED")


def test_m6_a_prd_created_during_the_conversion_refuses(repo):
    _feature_branch(repo)
    _write(repo, f"Docs/features/{FEATURE}/tech-spec.md", "# profile\n")
    _commit(repo, "docs: profile")
    base = _git(repo, "merge-base", INTEGRATION, FEATURE_BRANCH)
    _write(repo, f"Docs/features/{FEATURE}/PRD.md", "# PRD\n\nsneaked back in\n")
    head = _commit(repo, "docs: reintroduce a PRD")
    with pytest.raises(_error_type()) as exc:
        _helper("assert_prd_authority_singular")(repo, feature=FEATURE, base=base, head=head)
    assert exc.value.reason == _reason("CONVERT_PRD_SECOND_AUTHORITY")


def test_m6_a_move_into_the_profile_is_accepted(repo):
    _feature_branch(repo)
    _write(repo, f"Docs/features/{FEATURE}/PRD.md", "# PRD\n\nrequirements\n")
    _commit(repo, "docs: PRD")
    _git(repo, "mv", f"Docs/features/{FEATURE}/PRD.md", f"Docs/features/{FEATURE}/tech-spec.md")
    head = _commit(repo, "docs: git mv the PRD into the profile")
    base = _git(repo, "merge-base", INTEGRATION, FEATURE_BRANCH)
    assert _helper("assert_prd_authority_singular")(
        repo, feature=FEATURE, base=base, head=head
    ) == _const("PRD_MOVED")


def test_m6_a_move_to_anywhere_but_the_profile_refuses(repo):
    """Relocated is not resolved: a PRD parked elsewhere is still a second
    requirements authority free to drift."""
    _feature_branch(repo)
    _write(repo, f"Docs/features/{FEATURE}/PRD.md", "# PRD\n\nrequirements\n")
    _commit(repo, "docs: PRD")
    _git(repo, "mv", f"Docs/features/{FEATURE}/PRD.md", f"Docs/features/{FEATURE}/PRD-old.md")
    head = _commit(repo, "docs: park the PRD beside the profile")
    base = _git(repo, "merge-base", INTEGRATION, FEATURE_BRANCH)
    with pytest.raises(_error_type()) as exc:
        _helper("assert_prd_authority_singular")(repo, feature=FEATURE, base=base, head=head)
    assert exc.value.reason == _reason("CONVERT_PRD_SECOND_AUTHORITY")


def test_m6_a_feature_that_never_had_a_prd_is_absent_not_deleted(repo):
    _feature_branch(repo)
    _write(repo, f"Docs/features/{FEATURE}/tech-spec.md", "# profile\n")
    head = _commit(repo, "docs: profile")
    base = _git(repo, "merge-base", INTEGRATION, FEATURE_BRANCH)
    assert _helper("assert_prd_authority_singular")(
        repo, feature=FEATURE, base=base, head=head
    ) == _const("PRD_ABSENT")


def test_m6_the_four_dispositions_are_distinct():
    values = {
        _const("PRD_MOVED"),
        _const("PRD_DELETED"),
        _const("PRD_RETAINED"),
        _const("PRD_ABSENT"),
    }
    assert len(values) == 4


# ===========================================================================
# T5-M7 — FR-15 condition 6: `dia-mode` and `dia-derived` must agree (AC7)
# ===========================================================================


def test_m7_agreement_returns_the_binding():
    binding = _helper("assert_mode_and_binding_agree")(_issue_body(), _profile_text())
    assert binding["authorityEpoch"] == EPOCH
    assert binding["release"] == "release-1"


def test_m7_a_marker_without_a_binding_fails_closed():
    with pytest.raises(dd.DerivedBindingError) as exc:
        _helper("assert_mode_and_binding_agree")(_issue_body(), "## Subordination\n\ntext\n")
    assert exc.value.reason == dd.BINDING_MODE_DISAGREEMENT


def test_m7_a_binding_without_the_marker_fails_closed():
    with pytest.raises(dd.DerivedBindingError) as exc:
        _helper("assert_mode_and_binding_agree")(_issue_body(None), _profile_text())
    assert exc.value.reason == dd.BINDING_MODE_DISAGREEMENT


def test_m7_a_fast_fix_marker_beside_a_derived_binding_fails_closed():
    with pytest.raises(dd.DerivedBindingError) as exc:
        _helper("assert_mode_and_binding_agree")(_issue_body("fast-fix"), _profile_text())
    assert exc.value.reason == dd.BINDING_MODE_DISAGREEMENT


def test_m7_a_conversion_that_establishes_neither_refuses():
    """Conversion must END in `release-derived`. A Feature that carries neither
    declaration has simply not been converted."""
    with pytest.raises(_error_type()) as exc:
        _helper("assert_mode_and_binding_agree")(_issue_body(None), "## Subordination\n\nx\n")
    assert exc.value.reason == _reason("CONVERT_MODE_NOT_ESTABLISHED")


def test_m7_an_open_escalation_blocks_the_conversion():
    with pytest.raises(dd.DerivedBindingError) as exc:
        _helper("assert_mode_and_binding_agree")(
            _issue_body(), _profile_text(escalations=["upstream conflict"])
        )
    assert exc.value.reason == dd.BINDING_OPEN_ESCALATIONS


def test_m7_the_disagreement_reaches_the_composed_gate(repo):
    client, base, head = _clean_repo_and_client(repo)
    with pytest.raises(dd.DerivedBindingError) as exc:
        _preflight(
            repo,
            client=client,
            base_revision=base,
            head_revision=head,
            issue_body=_issue_body("fast-fix"),
        )
    assert exc.value.reason == dd.BINDING_MODE_DISAGREEMENT


# ===========================================================================
# T5-M8 — FR-4 condition 7: the derived Tech-Spec gate is mandatory (AC8)
# ===========================================================================


def _gate(**overrides):
    kwargs = {
        "comments": _accepted_gate_comments(),
        "repository": REPO,
        "feature": FEATURE,
        "profile_revision": PROFILE_REV,
        "human_owner_logins": HUMAN,
    }
    kwargs.update(overrides)
    return _helper("assert_derived_tech_spec_decision")(**kwargs)


def test_m8_an_accepted_decision_at_the_profile_revision_passes():
    result = _gate()
    assert result["decision"]["decision"] == "accept"
    assert result["review"]["reviewType"] == "planning"
    assert result["review"]["reviewedRevision"] == _package(PROFILE_REV)


def test_m8_an_absent_decision_raises_gate_error_missing():
    with pytest.raises(de.GateError) as exc:
        _gate(comments=[])
    assert exc.value.reason == "missing"


def test_m8_a_review_without_a_human_decision_raises_gate_error_missing():
    with pytest.raises(de.GateError) as exc:
        _gate(comments=[_review_comment()])
    assert exc.value.reason == "missing"


def test_m8_a_rejected_decision_raises_gate_error_rejected():
    with pytest.raises(de.GateError) as exc:
        _gate(comments=[_review_comment(), _decision_comment(decision="reject")])
    assert exc.value.reason == "rejected"


def test_m8_a_malformed_review_raises_gate_error_malformed():
    broken = _comment(9001, '```dia-review\n{"v":1,"reviewType":"planning"}\n```')
    with pytest.raises(de.GateError) as exc:
        _gate(comments=[broken, _decision_comment()])
    assert exc.value.reason == "malformed"


def test_m8_a_stale_review_raises_gate_error_stale():
    """The review is bound to the PRE-conversion package; the profile has
    moved on, so the package id it reviewed is not the one computed now."""
    with pytest.raises(de.GateError) as exc:
        _gate(comments=_accepted_gate_comments(revision=_package("0" * 40)))
    assert exc.value.reason == "stale"


def test_m8_a_review_of_the_raw_profile_revision_never_satisfies_the_gate():
    """The gate binds the planning PACKAGE id, not the bare profile SHA: the
    PRD slot is the literal `"none"` and the task-plan slot is absent (#443,
    NR-8/NR-9). A review bound to the raw revision is stale, not accepted."""
    with pytest.raises(de.GateError) as exc:
        _gate(comments=_accepted_gate_comments(revision=PROFILE_REV))
    assert exc.value.reason == "stale"


def test_m8_a_non_planning_review_never_satisfies_the_gate():
    comments = [_review_comment(review_type="task"), _decision_comment()]
    with pytest.raises(de.GateError) as exc:
        _gate(comments=comments)
    assert exc.value.reason == "missing"


def test_m8_a_decision_from_a_non_owner_fails_closed():
    """The EXISTING gate refuses a decision posted by anyone but a configured
    human owner. It reports `malformed` rather than `missing`, because such a
    comment is relevant to this review and is deliberately NOT ignored — the
    reason is recorded here exactly as the unmodified gate produces it."""
    impostor = dict(_decision_comment())
    impostor["author_login"] = "not-the-owner"
    with pytest.raises(de.GateError) as exc:
        _gate(comments=[_review_comment(), impostor])
    assert exc.value.reason == "malformed"
    assert "not-the-owner" in str(exc.value)


def test_m8_the_gate_stops_the_conversion(repo):
    client, base, head = _clean_repo_and_client(repo)
    with pytest.raises(de.GateError) as exc:
        _preflight(repo, client=client, base_revision=base, head_revision=head, comments=[])
    assert exc.value.reason == "missing"


def test_m8_the_gate_is_the_existing_planning_gate_not_a_new_review_type():
    assert de.REVIEW_TYPES == {
        "planning",
        "task",
        "discovered-bugs",
        "final-acceptance",
    }
    assert de.PLANNING_REVIEW_TYPES == {"planning"}


def test_m8_the_derived_package_id_comes_from_the_one_shared_function():
    """NR-9: Release-derived follows NR-8 through the SAME call — `"none"` in
    the PRD slot, the derived profile in the design slot, no branch of its
    own."""
    assert _package(PROFILE_REV) == dd.compute_planning_package_id(
        "none", PROFILE_REV, "none"
    )


# ===========================================================================
# T5-M9 — FR-19 condition 8: High-Risk architecture approval, unmoved (AC9)
# ===========================================================================


def test_m9_a_high_risk_conversion_without_approval_refuses():
    with pytest.raises(_error_type()) as exc:
        _helper("assert_architecture_approval")(risk="high-risk", approved=False)
    assert exc.value.reason == _reason("CONVERT_ARCHITECTURE_APPROVAL_MISSING")


def test_m9_a_high_risk_conversion_with_approval_passes():
    assert _helper("assert_architecture_approval")(risk="high-risk", approved=True) is None


def test_m9_a_standard_conversion_does_not_require_it():
    assert _helper("assert_architecture_approval")(risk="standard", approved=False) is None


def test_m9_an_unknown_risk_fails_closed():
    with pytest.raises(_error_type()) as exc:
        _helper("assert_architecture_approval")(risk="low", approved=True)
    assert exc.value.reason == _reason("CONVERT_ARCHITECTURE_APPROVAL_MISSING")


def test_m9_approval_is_required_after_the_tech_spec_decision(repo):
    """Both conditions 7 and 8 unsatisfied: the Tech-Spec gate is reported,
    because condition 8 sits AFTER it."""
    client, base, head = _clean_repo_and_client(repo)
    with pytest.raises(de.GateError) as exc:
        _preflight(
            repo,
            client=client,
            base_revision=base,
            head_revision=head,
            comments=[],
            risk="high-risk",
            architecture_approved=False,
        )
    assert exc.value.reason == "missing"


def test_m9_a_high_risk_conversion_still_refuses_after_an_accepted_tech_spec(repo):
    client, base, head = _clean_repo_and_client(repo)
    with pytest.raises(_error_type()) as exc:
        _preflight(
            repo,
            client=client,
            base_revision=base,
            head_revision=head,
            risk="high-risk",
            architecture_approved=False,
        )
    assert exc.value.reason == _reason("CONVERT_ARCHITECTURE_APPROVAL_MISSING")


def test_m9_the_skill_records_the_architecture_gate_position():
    text = _read(FEATURE_DEFINE).lower()
    assert "architecture" in text
    assert "high-risk" in text


# ===========================================================================
# Conditions 9-10 — declared here, ENFORCED by F431-T7
# ===========================================================================


def test_conditions_nine_and_ten_are_declared_and_delegated():
    preconditions = _const("CONVERSION_PRECONDITIONS")
    deferred = [p for p in preconditions if p.enforced_by != _const("CONVERSION_PREFLIGHT_OWNER")]
    assert [p.number for p in deferred] == [9, 10]
    # #443 deleted the implement-time ordering enforcer that used to own both.
    # Condition 9 is structural (the package id itself); condition 10 is a
    # `task-plan` instruction obligation. Each must name its real owner.
    owners = {p.number: p.enforced_by for p in deferred}
    assert owners[9] == _const("CONVERSION_STRUCTURAL_OWNER")
    assert owners[10] == _const("CONVERSION_TASK_PLAN_OWNER")


def test_a_passing_conversion_preflight_never_authorizes_implementation(repo):
    client, base, head = _clean_repo_and_client(repo)
    result = _preflight(repo, client=client, base_revision=base, head_revision=head)
    assert result["authorizes_implementation"] is False
    assert _helper("conversion_authorizes_implementation")(result) is False
    outstanding = {p.number for p in result["deferred"]}
    assert outstanding == {9, 10}


def test_this_task_adds_no_implement_time_ordering_gate():
    """F431-T7 owns the decision-ordering half. Nothing here may pre-empt it."""
    implement_skill = _read(SKILLS_DIR / "implement" / "SKILL.md")
    assert "Convert feature #N to release-derived" not in implement_skill
    src = _read(GOV_DIR / "dia_definition.py")
    assert "created_at" not in src, (
        "comment-timestamp ordering is F431-T7's mechanism, not this task's"
    )


# ===========================================================================
# T5-M10 — scope boundary: #425 and the Must-Not-Change surface (AC10)
# ===========================================================================


def test_m10_the_fingerprint_and_context_contracts_are_present():
    """The byte-identity half compared the live module against the blob at the
    frozen base; #443/NR-7 removes it. The live half — the fingerprint primitive
    is still defined, and the context keys are still a closed tuple — is kept."""
    assert di.IMPLEMENTATION_CONTEXT_KEYS == tuple(di.IMPLEMENTATION_CONTEXT_KEYS)
    src = _read(GOV_DIR / "dia_definition.py")
    marker = "def compute_task_plan_fingerprint"
    assert marker in src


def test_m10_no_scope_manifest_or_new_derived_module_was_added():
    assert not (GOV_DIR / "dia_derived.py").exists()
    assert not (ROOT / "Docs" / "features" / str(FEATURE) / "scope-manifest.md").exists()


def test_m10_the_conversion_surface_lives_in_the_declaration_module():
    for name in (
        "CONVERSION_TRIGGER",
        "CONVERSION_PRECONDITIONS",
        "parse_conversion_invocation",
        "conversion_preflight",
    ):
        assert hasattr(dd, name), f"dia_definition.{name} is missing"
        assert not hasattr(di, name), f"{name} must not be added to dia_implement"


# ===========================================================================
# The composed happy path
# ===========================================================================


def test_a_fully_satisfied_conversion_reports_every_condition(repo):
    client, base, head = _clean_repo_and_client(repo)
    result = _preflight(repo, client=client, base_revision=base, head_revision=head)
    assert result["feature"] == FEATURE
    assert result["signals"] == []
    assert result["prd"] == _const("PRD_MOVED")
    assert result["binding"]["authorityEpoch"] == EPOCH
    assert result["gate"]["decision"]["decision"] == "accept"
    assert result["authorizes_implementation"] is False
    satisfied = set(result["conditions_satisfied"])
    assert satisfied == {1, 2, 3, 4, 5, 6, 7, 8}


def test_the_feature_must_already_exist(repo):
    _feature_branch(repo)
    _planning_history(repo)
    client = FakeGh(issues={})
    with pytest.raises(_error_type()) as exc:
        _preflight(repo, client=client)
    assert exc.value.reason == _reason("CONVERT_NOT_AN_EXISTING_FEATURE")
    assert "Define feature --release-derived" in str(exc.value), (
        "a non-existent Feature must be directed to the CREATION path"
    )


def test_a_task_issue_is_not_a_convertible_feature(repo):
    _feature_branch(repo)
    _planning_history(repo)
    task_issue = _feature_issue()
    task_issue["body"] = f"# task\n\n{dd.build_dia_task_block('F431-T5')}\n"
    client = FakeGh(issues={FEATURE: task_issue})
    with pytest.raises(_error_type()) as exc:
        _preflight(repo, client=client)
    assert exc.value.reason == _reason("CONVERT_NOT_AN_EXISTING_FEATURE")


def test_an_unreadable_feature_fails_closed(repo):
    _feature_branch(repo)
    _planning_history(repo)
    client = FakeGh(issue_error=RuntimeError("gh: 500 upstream error"))
    with pytest.raises(_error_type()) as exc:
        _preflight(repo, client=client)
    assert exc.value.reason == _reason("CONVERT_NOT_AN_EXISTING_FEATURE")


def test_every_precondition_maps_to_at_least_one_refusal_reason():
    for precondition in _const("CONVERSION_PRECONDITIONS"):
        assert precondition.reasons, f"condition {precondition.number} declares no refusal reason"
        for reason in precondition.reasons:
            assert isinstance(reason, str) and reason


def test_the_ten_conditions_cover_the_documented_refusal_vocabulary():
    declared = {r for p in _const("CONVERSION_PRECONDITIONS") for r in p.reasons}
    for name in (
        "CONVERT_NOT_AN_EXISTING_FEATURE",
        "CONVERT_NO_EXPLICIT_INVOCATION",
        "CONVERT_TASK_PAST_PLANNING",
        "CONVERT_RESERVATION_PRESENT",
        "CONVERT_IMPLEMENTATION_COMMIT",
        "CONVERT_IDENTITY_NOT_PRESERVED",
        "CONVERT_PRD_DELETED",
        "CONVERT_PRD_SECOND_AUTHORITY",
        "CONVERT_ARCHITECTURE_APPROVAL_MISSING",
    ):
        assert _reason(name) in declared, f"{name} is not attached to any precondition"
