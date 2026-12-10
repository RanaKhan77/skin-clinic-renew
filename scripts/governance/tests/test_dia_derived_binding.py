"""F431-T2 (#433) — the `dia-derived` binding block and the fail-closed
Release-authority-epoch reader, hosted in `dia_definition.py`.

Covers matrix rows T2-M1…T2-M8 and acceptance criteria 1–8 of F431-T2.

Everything here is behavioural. Markers are built and parsed through the real
`dia_definition` helpers (which in turn go through the real, unmodified
`dia_markers` transport); epoch resolution is driven against REAL git
repositories — this worktree at the real Release authority epoch
`5ee0c0de…`, and throwaway repositories built in `tmp_path` whose tip is
advanced after an epoch is bound.

The four fail-closed reasons are each driven by a real condition rather than
by stubbing the module's own logic:

* `unresolvable-epoch` — a well-formed SHA that is not a commit in the repo
  (`git rev-parse --verify --quiet` exits 1);
* `git-error`          — a repository root that is not a git repository
  (git exits 128);
* `path-absent-at-epoch` — a path that genuinely does not exist at the bound
  commit;
* `git-unavailable`    — the git executable cannot be spawned (the module's
  `GIT_EXECUTABLE` is pointed at a binary that does not exist, and separately
  `subprocess.run` itself raises `FileNotFoundError`).

The last of these is the S8 anti-precedent case:
`dia_canon_audit.commit_exists` (`:276-287`) returns ``None`` under exactly
that condition so its caller SKIPS the check.
``test_m3_differential_against_the_commit_exists_precedent`` puts both
functions under the identical condition and asserts they behave differently —
the precedent still skips (it is hard boundary and untouched), while this
task's reader refuses.

The frozen byte-identity assertions this suite used to carry are removed by
Feature #443 (NR-7): they compared the worktree against a blob at a pinned
historical revision, so they expired whenever a later sibling task landed. Every
remaining assertion reads the CURRENT tree or exercises the CURRENT code.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

import pytest
from authority_fixtures import fake_epoch_git  # noqa: F401  (serves the DIA epoch from fixtures)

GOV_DIR = Path(__file__).resolve().parents[1]
ROOT = GOV_DIR.parents[1]
sys.path.insert(0, str(GOV_DIR))

import dia_definition as dd  # noqa: E402
import dia_markers as dm  # noqa: E402

#: The synthetic Release authority epoch (served from fixtures by `fake_epoch_git`).
EPOCH = "5ee0c0de5ee0c0de5ee0c0de5ee0c0de5ee0c0de"

pytestmark = pytest.mark.usefixtures("fake_epoch_git")

#: A path that exists at EPOCH, and one that does not.
PATH_AT_EPOCH = "docs/authority/prd.md"
PATH_NOT_AT_EPOCH = "docs/authority/absent.md"

#: A well-formed 40-hex SHA that is not a commit in any repository here.
ABSENT_SHA = "0" * 40

VALID_PAYLOAD = {
    "v": 1,
    "release": "release-1",
    "releaseFeature": "F-A",
    "milestone": "M0",
    "authorityEpoch": EPOCH,
    "authorities": [{"path": PATH_AT_EPOCH, "governs": ["PRD-H03"]}],
    "implements": {"prd": ["PRD-H03"], "aj": ["AJ-20"]},
    "escalations": [],
}

BUILDER_KWARGS = {
    "release": "release-1",
    "release_feature": "F-A",
    "milestone": "M0",
    "authority_epoch": EPOCH,
    "authorities": [{"path": PATH_AT_EPOCH, "governs": ["PRD-H03"]}],
    "implements": {"prd": ["PRD-H03"], "aj": ["AJ-20"]},
    "escalations": [],
}

#: Every value that must be refused as an `authorityEpoch`. `HEAD`, a branch
#: name and a ref expression are in here deliberately: accepting any of them
#: would be repository-tip tracking, which the binding forbids by construction.
REJECTED_EPOCHS = [
    "HEAD",
    "main",
    "refs/heads/main",
    "HEAD~1",
    EPOCH[:8],
    EPOCH[:39],
    EPOCH + "a",
    EPOCH.upper(),
    "g" * 40,
    "",
    "  " + EPOCH,
    EPOCH + " ",
]


# ---------------------------------------------------------------------------
# helpers — resolved lazily so a missing helper fails as a behavioural
# assertion inside a test, not as a collection-time import error
# ---------------------------------------------------------------------------


def _helper(name):
    fn = getattr(dd, name, None)
    assert fn is not None, f"dia_definition.{name} is missing"
    assert callable(fn), f"dia_definition.{name} is not callable"
    return fn


def _reason(name: str) -> str:
    value = getattr(dd, name, None)
    assert isinstance(value, str) and value, f"dia_definition.{name} is missing"
    return value


def _build(**overrides):
    kwargs = dict(BUILDER_KWARGS)
    kwargs.update(overrides)
    return _helper("build_dia_derived_block")(**kwargs)


def _extract(text):
    return _helper("extract_dia_derived")(text)


def _validate_binding(issue_body, profile_text):
    return _helper("validate_derived_binding")(issue_body, profile_text)


def _read_at_epoch(repo_root, epoch, path):
    return _helper("read_path_at_epoch")(repo_root, epoch, path)


def _read_authority(repo_root, binding, path):
    return _helper("read_authority_at_epoch")(repo_root, binding, path)


def _derived_body(literal: str) -> str:
    """A derived profile carrying exactly one raw `dia-derived` block."""
    return f"# Derived profile\n\nSubordination statement.\n\n```dia-derived\n{literal}\n```\n"


def _payload_body(**overrides) -> str:
    payload = dict(VALID_PAYLOAD)
    payload.update(overrides)
    return _derived_body(json.dumps(payload))


def _worktree(rel_path: str) -> str:
    return (ROOT / rel_path).read_bytes().decode("utf-8").replace("\r\n", "\n")


def _git(repo: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["git", "-C", str(repo), *args],
        capture_output=True,
        text=True,
        check=True,
    )


@pytest.fixture
def bound_repo(tmp_path):
    """A real repository whose tip has moved AFTER an epoch was bound.

    Returns ``(repo_path, epoch_sha, tip_sha, rel_path)`` where ``rel_path``
    holds ``"V1"`` at ``epoch_sha`` and ``"V2"`` at ``tip_sha``.
    """
    repo = tmp_path / "bound_repo"
    (repo / "Docs").mkdir(parents=True)
    _git(repo.parent, "init", "-q", str(repo))
    _git(repo, "config", "user.email", "f431@example.invalid")
    _git(repo, "config", "user.name", "F431 T2")
    rel = "Docs/authority.md"
    (repo / rel).write_text("V1\n", encoding="utf-8", newline="\n")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "authority v1")
    epoch = _git(repo, "rev-parse", "HEAD").stdout.strip()
    (repo / rel).write_text("V2\n", encoding="utf-8", newline="\n")
    (repo / "Docs" / "later.md").write_text(
        "added after the epoch\n", encoding="utf-8", newline="\n"
    )
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "authority v2 — integration tip moves on")
    tip = _git(repo, "rev-parse", "HEAD").stdout.strip()
    assert epoch != tip
    return repo, epoch, tip, rel


# ===========================================================================
# T2-M1 — FR-7: exactly ONE immutable authority epoch (AC1, AC2)
# ===========================================================================


def test_m1_binding_round_trips_through_the_documented_shape():
    body = f"# Derived profile\n\n{_build()}\n"
    assert _extract(body) == VALID_PAYLOAD


def test_m1_built_block_carries_exactly_the_documented_field_set():
    obj = _extract(f"{_build()}\n")
    assert set(obj) == {
        "v",
        "release",
        "releaseFeature",
        "milestone",
        "authorityEpoch",
        "authorities",
        "implements",
        "escalations",
    }
    assert obj["v"] == 1
    assert obj["authorityEpoch"] == EPOCH


def test_m1_absent_block_is_none_never_inferred():
    assert _extract("A profile with no binding block at all.") is None
    assert _extract("") is None


@pytest.mark.parametrize("epoch", REJECTED_EPOCHS)
def test_m1_non_sha_epoch_rejected_on_write(epoch):
    with pytest.raises(dd.DefinitionError):
        _build(authority_epoch=epoch)


@pytest.mark.parametrize("epoch", REJECTED_EPOCHS)
def test_m1_non_sha_epoch_rejected_on_read(epoch):
    with pytest.raises(dd.DefinitionError):
        _extract(_payload_body(authorityEpoch=epoch))


@pytest.mark.parametrize("epoch", [None, 1, True, [EPOCH], {"sha": EPOCH}])
def test_m1_non_string_epoch_rejected(epoch):
    with pytest.raises(dd.DefinitionError):
        _build(authority_epoch=epoch)
    with pytest.raises(dd.DefinitionError):
        _extract(_payload_body(authorityEpoch=epoch))


@pytest.mark.parametrize("extra_key", ["revision", "rev", "sha", "epoch", "authorityEpoch", "pin"])
def test_m1_per_document_revision_is_rejected_by_construction(extra_key):
    """AC2: an authority entry may carry a path and what it governs — never its
    own pinned revision. One epoch binds every authority."""
    entry = {"path": PATH_AT_EPOCH, "governs": ["PRD-H03"], extra_key: EPOCH}
    with pytest.raises(dd.DefinitionError):
        _build(authorities=[entry])
    with pytest.raises(dd.DefinitionError):
        _extract(_payload_body(authorities=[entry]))


@pytest.mark.parametrize(
    "extra_key", ["prdRevision", "techSpecRevision", "authorityEpochs", "revisions"]
)
def test_m1_top_level_revision_fields_are_rejected(extra_key):
    payload = dict(VALID_PAYLOAD)
    payload[extra_key] = EPOCH
    with pytest.raises(dd.DefinitionError):
        _extract(_derived_body(json.dumps(payload)))


def test_m1_a_second_epoch_cannot_be_smuggled_in_as_a_list():
    with pytest.raises(dd.DefinitionError):
        _extract(_payload_body(authorityEpoch=[EPOCH, ABSENT_SHA]))


# ===========================================================================
# T2-M2 — FR-15: an unresolvable epoch fails closed (AC3)
# ===========================================================================


def test_m2_unresolvable_epoch_refuses_with_its_own_reason(bound_repo):
    repo, _epoch, _tip, rel = bound_repo
    with pytest.raises(dd.DefinitionError) as exc:
        _read_at_epoch(repo, ABSENT_SHA, rel)
    assert getattr(exc.value, "reason", None) == _reason("EPOCH_UNRESOLVABLE")


def test_m2_unresolvable_epoch_refuses_in_this_repository_too():
    with pytest.raises(dd.DefinitionError) as exc:
        _read_at_epoch(ROOT, ABSENT_SHA, PATH_AT_EPOCH)
    assert getattr(exc.value, "reason", None) == _reason("EPOCH_UNRESOLVABLE")


@pytest.mark.parametrize("epoch", ["HEAD", "main", "refs/heads/main", "HEAD~1", EPOCH[:8]])
def test_m2_a_ref_expression_is_never_resolved(epoch, bound_repo):
    """Critical contract 4: no repository-tip tracking. A ref that git WOULD
    resolve must still be refused — only an immutable 40-hex epoch is read."""
    repo, _e, _t, rel = bound_repo
    with pytest.raises(dd.DefinitionError) as exc:
        _read_at_epoch(repo, epoch, rel)
    assert getattr(exc.value, "reason", None) == _reason("EPOCH_UNRESOLVABLE")


def test_m2_path_absent_at_the_epoch_refuses_with_its_own_reason():
    with pytest.raises(dd.DefinitionError) as exc:
        _read_at_epoch(ROOT, EPOCH, PATH_NOT_AT_EPOCH)
    assert getattr(exc.value, "reason", None) == _reason("EPOCH_PATH_ABSENT")


def test_m2_path_added_after_the_epoch_is_absent_at_the_epoch(bound_repo):
    repo, epoch, tip, _rel = bound_repo
    assert _read_at_epoch(repo, tip, "Docs/later.md") == "added after the epoch\n"
    with pytest.raises(dd.DefinitionError) as exc:
        _read_at_epoch(repo, epoch, "Docs/later.md")
    assert getattr(exc.value, "reason", None) == _reason("EPOCH_PATH_ABSENT")


def test_m2_a_real_read_at_the_real_epoch_succeeds():
    """Non-vacuity for every refusal above: the happy path really does read."""
    text = _read_at_epoch(ROOT, EPOCH, PATH_AT_EPOCH)
    assert isinstance(text, str)
    assert "PRD-H03" in text


# ===========================================================================
# T2-M3 — S8: git unavailable / git error each fail CLOSED (AC3, AC4)
# ===========================================================================


def test_m3_git_unavailable_refuses(monkeypatch, bound_repo):
    """The git executable cannot be spawned at all. The reader must refuse —
    never return, never treat the check as skippable."""
    repo, epoch, _tip, rel = bound_repo
    assert hasattr(dd, "GIT_EXECUTABLE"), "dia_definition.GIT_EXECUTABLE is missing"
    monkeypatch.setattr(dd, "GIT_EXECUTABLE", "git-does-not-exist-f431-t2")
    with pytest.raises(dd.DefinitionError) as exc:
        _read_at_epoch(repo, epoch, rel)
    assert getattr(exc.value, "reason", None) == _reason("EPOCH_GIT_UNAVAILABLE")


def test_m3_git_unavailable_at_the_syscall_refuses(monkeypatch, bound_repo):
    """Same refusal when `subprocess.run` itself cannot find git."""
    repo, epoch, _tip, rel = bound_repo

    def _no_git(*args, **kwargs):
        raise FileNotFoundError(2, "The system cannot find the file specified")

    monkeypatch.setattr(subprocess, "run", _no_git)
    with pytest.raises(dd.DefinitionError) as exc:
        _read_at_epoch(repo, epoch, rel)
    assert getattr(exc.value, "reason", None) == _reason("EPOCH_GIT_UNAVAILABLE")


def test_m3_git_error_refuses_with_its_own_reason(tmp_path):
    """A repository root that is not a git repository: git exits 128. That is a
    git ERROR, distinct from an epoch that merely does not resolve."""
    not_a_repo = tmp_path / "not_a_repo"
    not_a_repo.mkdir()
    with pytest.raises(dd.DefinitionError) as exc:
        _read_at_epoch(not_a_repo, EPOCH, PATH_AT_EPOCH)
    assert getattr(exc.value, "reason", None) == _reason("EPOCH_GIT_ERROR")


def test_m3_the_four_failure_reasons_are_all_distinct():
    reasons = {
        _reason("EPOCH_GIT_UNAVAILABLE"),
        _reason("EPOCH_GIT_ERROR"),
        _reason("EPOCH_UNRESOLVABLE"),
        _reason("EPOCH_PATH_ABSENT"),
    }
    assert len(reasons) == 4


def test_m3_no_failure_mode_ever_returns(monkeypatch, tmp_path, bound_repo):
    """The sweep the S8 anti-precedent needs: across ALL four failure modes the
    reader raises. Not one of them returns a value a caller could mistake for
    'checked and fine', and not one of them returns None."""
    repo, epoch, _tip, rel = bound_repo
    not_a_repo = tmp_path / "sweep_not_a_repo"
    not_a_repo.mkdir()

    cases = []

    def _run(label, fn):
        try:
            result = fn()
        except dd.DefinitionError as exc:
            cases.append((label, "refused", getattr(exc, "reason", None)))
        else:
            cases.append((label, "RETURNED", result))

    _run("unresolvable", lambda: _read_at_epoch(repo, ABSENT_SHA, rel))
    _run("path-absent", lambda: _read_at_epoch(repo, epoch, "Docs/never-existed.md"))
    _run("git-error", lambda: _read_at_epoch(not_a_repo, EPOCH, PATH_AT_EPOCH))
    with monkeypatch.context() as patched:
        patched.setattr(dd, "GIT_EXECUTABLE", "git-does-not-exist-f431-t2")
        _run("git-unavailable", lambda: _read_at_epoch(repo, epoch, rel))

    assert [outcome for _label, outcome, _detail in cases] == ["refused"] * 4, cases
    assert len({detail for _label, _outcome, detail in cases}) == 4, cases


def test_m3_git_unavailable_refuses_rather_than_skipping(monkeypatch, bound_repo):
    """AC4 / S8, stated as the property rather than as a comparison.

    The then-nearest in-repo precedent, the retired
    `dia_canon_audit.commit_exists`, returned None when git could not be
    spawned, and its caller SKIPPED the check. A skipped check would silently
    satisfy FR-15's first machine-enforced condition, so this reader REFUSES
    instead. The precedent is gone (#443, NR-10); the property it motivated is
    asserted directly, which is what mattered.
    """
    repo, epoch, _tip, rel = bound_repo

    def _no_git(*args, **kwargs):
        raise FileNotFoundError(2, "The system cannot find the file specified")

    monkeypatch.setattr(subprocess, "run", _no_git)
    with pytest.raises(dd.DefinitionError):
        _read_at_epoch(repo, epoch, rel)


# ===========================================================================
# T2-M4 — FR-15: a malformed authority binding fails closed (AC1)
# ===========================================================================


@pytest.mark.parametrize(
    "literal",
    [
        '{"v":2,"release":"release-1","releaseFeature":"F-A","milestone":"M0",'
        '"authorityEpoch":"' + EPOCH + '","authorities":[],"implements":{},"escalations":[]}',
        '{"v":1,"release":"release-1","releaseFeature":"F-A","milestone":"M0",'
        '"authorities":[],"implements":{},"escalations":[]}',
        '{"v":1,"releaseFeature":"F-A","milestone":"M0","authorityEpoch":"'
        + EPOCH
        + '","authorities":[],"implements":{},"escalations":[]}',
        '{"v":1,"release":"release-1","releaseFeature":"F-A","milestone":"M0",'
        '"authorityEpoch":"' + EPOCH + '","authorities":[],"implements":{}}',
        '{"v":1,"release":"release-1","releaseFeature":"F-A","milestone":"M0",'
        '"authorityEpoch":"'
        + EPOCH
        + '","authorities":[],"implements":{},"escalations":[],"extra":true}',
        '["release-derived"]',
        "{not json",
        "{}",
        '{"v":1,"release":"release-1","release":"release-2","releaseFeature":"F-A",'
        '"milestone":"M0","authorityEpoch":"'
        + EPOCH
        + '","authorities":[],"implements":{},"escalations":[]}',
    ],
    ids=[
        "wrong-v",
        "missing-epoch",
        "missing-release",
        "missing-escalations",
        "extra-field",
        "not-an-object",
        "not-json",
        "empty-object",
        "duplicate-json-key",
    ],
)
def test_m4_malformed_binding_fails_closed(literal):
    with pytest.raises(dd.DefinitionError):
        _extract(_derived_body(literal))


def test_m4_two_binding_blocks_are_ambiguous():
    body = f"# Derived profile\n\n{_build()}\n\nSome prose.\n\n{_build()}\n"
    with pytest.raises(dd.DefinitionError):
        _extract(body)


def test_m4_duplicate_block_is_ambiguous_even_when_the_two_differ():
    other = _build(milestone="M1")
    body = f"{_build()}\n\n{other}\n"
    with pytest.raises(dd.DefinitionError):
        _extract(body)


@pytest.mark.parametrize(
    "field,value",
    [
        ("release", ""),
        ("release", 1),
        ("release", None),
        ("releaseFeature", ""),
        ("releaseFeature", []),
        ("milestone", ""),
        ("milestone", {}),
        ("authorities", {}),
        ("authorities", "Docs/x.md"),
        ("authorities", [{"path": "", "governs": []}]),
        ("authorities", [{"path": "Docs/x.md"}]),
        ("authorities", [{"governs": ["§1"]}]),
        ("authorities", ["Docs/x.md"]),
        ("authorities", [{"path": "Docs/x.md", "governs": "§1"}]),
        ("authorities", [{"path": "Docs/x.md", "governs": [1]}]),
        ("implements", []),
        ("implements", {"prd": "PRD-H03"}),
        ("implements", {"prd": [1]}),
        ("implements", {"prd": [""]}),
        ("implements", {"": ["PRD-H03"]}),
        ("escalations", "none"),
        ("escalations", {}),
        ("escalations", [1]),
        ("escalations", [""]),
    ],
)
def test_m4_field_shapes_are_enforced(field, value):
    with pytest.raises(dd.DefinitionError):
        _extract(_payload_body(**{field: value}))


def test_m4_the_builder_refuses_the_same_malformed_shapes():
    with pytest.raises(dd.DefinitionError):
        _build(release="")
    with pytest.raises(dd.DefinitionError):
        _build(authorities=[{"path": "Docs/x.md"}])
    with pytest.raises(dd.DefinitionError):
        _build(implements={"prd": "PRD-H03"})


# ===========================================================================
# T2-M5 — FR-15: dia-mode and the committed dia-derived block must agree (AC5)
# ===========================================================================


def _mode_body(mode: str | None) -> str:
    if mode is None:
        return "An ordinary Feature issue body with no mode marker."
    # #798: a historical `fast-fix` marker is still read but never written.
    return "Feature body.\n\n" + '```dia-mode\n{"v": 1, "mode": "' + mode + '"}\n```' + "\n"


def test_m5_agreement_returns_the_binding():
    binding = _validate_binding(_mode_body("release-derived"), f"{_build()}\n")
    assert binding == VALID_PAYLOAD


def test_m5_release_derived_marker_without_a_binding_block_refuses():
    with pytest.raises(dd.DefinitionError) as exc:
        _validate_binding(_mode_body("release-derived"), "# Profile with no binding block\n")
    assert getattr(exc.value, "reason", None) == _reason("BINDING_MODE_DISAGREEMENT")


@pytest.mark.parametrize("mode", [None, "fast-fix"])
def test_m5_binding_block_without_a_release_derived_marker_refuses(mode):
    with pytest.raises(dd.DefinitionError) as exc:
        _validate_binding(_mode_body(mode), f"{_build()}\n")
    assert getattr(exc.value, "reason", None) == _reason("BINDING_MODE_DISAGREEMENT")


def test_m5_neither_present_is_a_standalone_feature_not_a_refusal():
    assert _validate_binding(_mode_body(None), "# An ordinary tech spec\n") is None


def test_m5_a_malformed_mode_marker_still_fails_closed():
    body = 'Feature body.\n\n```dia-mode\n{"v":1,"mode":"slow-fix"}\n```\n'
    with pytest.raises(dd.DefinitionError):
        _validate_binding(body, f"{_build()}\n")


def test_m5_a_malformed_binding_block_fails_closed_through_the_gate():
    with pytest.raises(dd.DefinitionError):
        _validate_binding(_mode_body("release-derived"), _derived_body('{"v":1}'))


# ===========================================================================
# T2-M6 — FR-15: a non-empty `escalations` list fails closed (AC6)
# ===========================================================================


def test_m6_an_open_escalation_refuses():
    profile = f"{_build(escalations=['E1: authority conflict, unresolved'])}\n"
    with pytest.raises(dd.DefinitionError) as exc:
        _validate_binding(_mode_body("release-derived"), profile)
    assert getattr(exc.value, "reason", None) == _reason("BINDING_OPEN_ESCALATIONS")


def test_m6_an_open_escalation_is_still_parseable_before_it_is_refused():
    """Recording an escalation is legitimate; PROCEEDING with one open is not.
    The block therefore parses, and the gate is what refuses."""
    profile = f"{_build(escalations=['E1'])}\n"
    assert _extract(profile)["escalations"] == ["E1"]


def test_m6_an_empty_escalations_list_is_accepted():
    assert _validate_binding(_mode_body("release-derived"), f"{_build()}\n")["escalations"] == []


# ===========================================================================
# T2-M7 — FR-7: the binding is stable against integration-tip movement (AC7)
# ===========================================================================


def test_m7_resolution_is_unaffected_by_a_later_tip(bound_repo):
    repo, epoch, tip, rel = bound_repo
    assert _read_at_epoch(repo, epoch, rel) == "V1\n"
    assert _read_at_epoch(repo, tip, rel) == "V2\n"
    # advance the tip again — the bound Feature is not invalidated
    (repo / rel).write_text("V3\n", encoding="utf-8", newline="\n")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "authority v3")
    assert _read_at_epoch(repo, epoch, rel) == "V1\n"


def test_m7_a_dirty_worktree_does_not_change_resolution(bound_repo):
    repo, epoch, _tip, rel = bound_repo
    (repo / rel).write_text("UNCOMMITTED\n", encoding="utf-8", newline="\n")
    assert _read_at_epoch(repo, epoch, rel) == "V1\n"


def test_m7_authority_reads_go_through_the_bound_epoch(bound_repo):
    """`read_authority_at_epoch` takes the binding, so there is no argument by
    which a caller could ask for HEAD."""
    repo, epoch, tip, rel = bound_repo
    binding = _extract(
        f"{_build(authority_epoch=epoch, authorities=[{'path': rel, 'governs': ['x']}])}\n"
    )
    assert _read_authority(repo, binding, rel) == "V1\n"
    assert _read_at_epoch(repo, tip, rel) == "V2\n"


def test_m7_authority_reader_refuses_a_binding_whose_epoch_is_gone(bound_repo):
    repo, _epoch, _tip, rel = bound_repo
    binding = dict(VALID_PAYLOAD, authorityEpoch=ABSENT_SHA)
    with pytest.raises(dd.DefinitionError) as exc:
        _read_authority(repo, binding, rel)
    assert getattr(exc.value, "reason", None) == _reason("EPOCH_UNRESOLVABLE")


def test_m7_authority_reader_revalidates_the_binding(bound_repo):
    repo, _epoch, _tip, rel = bound_repo
    with pytest.raises(dd.DefinitionError):
        _read_authority(repo, {"v": 1}, rel)


# ===========================================================================
# Boundary — the narrowest genuine cross-module producer -> consumer call
# ===========================================================================


def test_boundary_derived_block_round_trips_through_dia_markers():
    """Producer `dia_definition.build_dia_derived_block` -> consumer
    `dia_markers.try_extract_marker`, called DIRECTLY here (not through the
    dia_definition wrapper), proving the block really is transported by the
    existing marker primitive and that no second parser was introduced."""
    profile = f"# Derived profile\n\n{_build()}\n"
    parsed_by_transport = dm.try_extract_marker(profile, "dia-derived")
    assert parsed_by_transport == VALID_PAYLOAD
    assert _extract(profile) == parsed_by_transport


def test_boundary_transport_rejects_a_duplicate_block_before_we_see_it():
    """The strictness is the transport's, not a reimplementation: two blocks
    raise `MarkerError` in `dia_markers`, which surfaces as `DefinitionError`."""
    body = f"{_build()}\n\n{_build()}\n"
    with pytest.raises(dm.MarkerError):
        dm.try_extract_marker(body, "dia-derived")
    with pytest.raises(dd.DefinitionError):
        _extract(body)


# ===========================================================================
# T2-M8 — hard boundary: the canonical-audit module is untouched (AC8)
# ===========================================================================


def test_m8_no_invariant_reference_validator_lives_in_the_definition_module():
    """`validate_invariant_refs` is reused as a design PATTERN only — it is not
    copied, wrapped or relocated into the definition module.

    The retired canonical-audit module used to be its home; #443/NR-10 moved it
    verbatim into `validate_workflow.py` and deleted the rest. The property this
    test protects is unchanged and is now simply stated: no second
    implementation of the invariant-reference check, and no audit data model or
    lifecycle, lives in `dia_definition.py`."""
    import ast

    source = _worktree("scripts/governance/dia_definition.py")
    # AST, not a text scan: NAMING the pattern in prose is allowed (the first
    # correction to this test exists to allow exactly that); DEFINING or CALLING
    # it here is not.
    tree = ast.parse(source)
    defined = {n.name for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))}
    assert "validate_invariant_refs" not in defined
    assert "commit_exists" not in defined
    referenced = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)} | {
        n.attr for n in ast.walk(tree) if isinstance(n, ast.Attribute)
    }
    assert "validate_invariant_refs" not in referenced
    assert "import dia_canon_audit" not in source
    for restated in ("CANON_DOCS", "AUDIT_GLOBS", "VALID_DECISIONS", "AUDIT_VERSION",
                     "VALID_DISPOSITIONS", "TRACKED_PREFIXES", "_UNRESOLVED_OK_PHASES"):
        assert not re.search(rf"^\s*{restated}\s*=", source, re.MULTILINE), restated
    for owned in ("def build_audit_skeleton", "def extract_audit", "def ci_gate",
                  "def audit_required", "def merge_candidate_impacts"):
        assert owned not in source, owned
    assert '"dia-canon-audit"' not in source
