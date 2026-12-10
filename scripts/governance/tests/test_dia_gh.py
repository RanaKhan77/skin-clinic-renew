"""Focused W1 tests for dia_gh.py (#290). No network: gh transport is stubbed.

Covers only the W1 contract surface: UTF-8 transport, GraphQL scalar guard,
repository/Project scoping, dependency create/read, comment provenance, PR
find/resume metadata, no-main guards, and set_status failure modes.
"""

from __future__ import annotations

import ast
import hashlib
import json
import os
import subprocess
import types
import uuid
from pathlib import Path

import pytest

import dia_gh
from dia_gh import DiaGh, DiaGhError

CONFIG = {
    "repository": "example-org/example-repo",
    "integration_branch": "develop",
    "main_branch": "main",
    "merge_method": "squash",
    "github_project": {"node_id": "PVT_test"},
    "statuses": [
        "Backlog",
        "Planning",
        "Ready",
        "In Progress",
        "Review",
        "Blocked",
        "Ready to Merge",
        "Done",
    ],
}


def client() -> DiaGh:
    return DiaGh(dict(CONFIG))


def _fake_completed(stdout: str, returncode: int = 0, stderr: str = ""):
    return types.SimpleNamespace(stdout=stdout, stderr=stderr, returncode=returncode)


# --- UTF-8 transport + fail-closed -------------------------------------------


def test_gh_json_utf8_and_strict(monkeypatch):
    monkeypatch.setattr(
        dia_gh.subprocess, "run", lambda *a, **k: _fake_completed('{"msg":"em—dash “quote”"}')
    )
    assert client().gh_json("api", "x")["msg"] == "em—dash “quote”"


def test_gh_json_nonzero_fails_closed(monkeypatch):
    monkeypatch.setattr(
        dia_gh.subprocess, "run", lambda *a, **k: _fake_completed("", returncode=1, stderr="boom")
    )
    with pytest.raises(DiaGhError):
        client().gh_json("api", "x")


def test_gh_json_empty_fails_closed(monkeypatch):
    # Empty/whitespace-only stdout must never be read as a valid empty result
    # ("no dependencies", "no PR", etc.) — it fails closed.
    monkeypatch.setattr(dia_gh.subprocess, "run", lambda *a, **k: _fake_completed("   "))
    with pytest.raises(DiaGhError):
        client().gh_json("api", "x")


def test_gh_json_malformed_fails_closed(monkeypatch):
    monkeypatch.setattr(dia_gh.subprocess, "run", lambda *a, **k: _fake_completed("{not json"))
    with pytest.raises(DiaGhError):
        client().gh_json("api", "x")


# --- GraphQL scalar-only guard (never reaches the network) -------------------


def test_graphql_rejects_dict_variable():
    with pytest.raises(DiaGhError) as exc:
        client().gh_graphql("query{x}", {"bad": {"a": 1}})
    assert "dict/list" in str(exc.value)


def test_graphql_rejects_list_variable():
    with pytest.raises(DiaGhError):
        client().gh_graphql("query{x}", {"bad": [1, 2]})


def test_graphql_sends_int_variables_via_capital_f(monkeypatch):
    # Discovered-bug regression (W2/#291): an Int!-typed GraphQL variable
    # sent via `-f` transports as a plain JSON string, which the server
    # rejects ("Could not coerce value ... to Int") — there is no
    # server-side string->Int coercion. `-F` lets `gh` type-convert a bare
    # number correctly. Confirmed empirically against the live API before
    # this fix; this test locks the correct CLI argument shape in place.
    captured = {}

    def fake_run(cmd, **kwargs):
        captured["cmd"] = cmd
        return _fake_completed('{"data":{}}')

    monkeypatch.setattr(dia_gh.subprocess, "run", fake_run)
    client().gh_graphql("query($n:Int!){x(n:$n)}", {"n": 291})
    assert "-F" in captured["cmd"]
    idx = captured["cmd"].index("-F")
    # the query itself is also sent via -F (as "query=@<tmpfile>"); the int
    # variable must appear as its own "-F n=291" pair, not via "-f".
    assert "n=291" in captured["cmd"]
    assert "-f" not in captured["cmd"] or "n=291" not in [
        captured["cmd"][i + 1] for i, a in enumerate(captured["cmd"]) if a == "-f"
    ]


# --- Repository / configured-Project scoping ---------------------------------


def test_read_field_value_rejects_foreign_project(monkeypatch):
    c = client()
    monkeypatch.setattr(
        c,
        "gh_graphql",
        lambda *a, **k: {
            "data": {
                "repository": {
                    "issue": {
                        "projectItems": {
                            "nodes": [{"project": {"id": "OTHER"}, "fieldValues": {"nodes": []}}]
                        }
                    }
                }
            }
        },
    )
    with pytest.raises(DiaGhError) as exc:
        c.read_field_value(289, "Status")
    assert "configured Project" in str(exc.value)


def test_read_field_value_unset_returns_none(monkeypatch):
    c = client()
    monkeypatch.setattr(
        c,
        "gh_graphql",
        lambda *a, **k: {
            "data": {
                "repository": {
                    "issue": {
                        "projectItems": {
                            "nodes": [{"project": {"id": "PVT_test"}, "fieldValues": {"nodes": []}}]
                        }
                    }
                }
            }
        },
    )
    assert c.read_field_value(289, "Status") is None


# --- Dependency create / read ------------------------------------------------


def test_link_blocked_by_uses_addblockedby(monkeypatch):
    c = client()
    seen = {}
    monkeypatch.setattr(c, "issue_id", lambda n: f"ID{n}")

    def fake_graphql(query, variables=None, headers=None):
        seen["query"] = query
        seen["vars"] = variables
        return {"data": {"addBlockedBy": {"issue": {"number": 292}}}}

    monkeypatch.setattr(c, "gh_graphql", fake_graphql)
    c.link_blocked_by(292, 291)
    assert "addBlockedBy" in seen["query"]
    assert seen["vars"] == {"i": "ID292", "b": "ID291"}


def test_read_dependency_edges_normalized(monkeypatch):
    c = client()
    monkeypatch.setattr(
        c, "list_sub_issue_states", lambda p: [{"number": 293}, {"number": 292}, {"number": 290}]
    )
    monkeypatch.setattr(
        c, "read_blocked_by", lambda n: {293: [290, 292], 292: [290, 291], 290: []}[n]
    )
    assert c.read_dependency_edges(289) == [[292, 290], [292, 291], [293, 290], [293, 292]]


# --- list_issue_comments pagination deduplication (correction 3) ------------


def _raw_comment(cid, body="x", login="example-po", updated=None, created="2026-07-17T00:00:00Z"):
    return {
        "id": cid,
        "body": body,
        "user": {"login": login},
        "issue_url": "https://api.github.com/repos/o/r/issues/291",
        "created_at": created,
        "updated_at": updated or created,
    }


def test_list_issue_comments_missing_id_fails_closed(monkeypatch):
    c = client()
    page_without_id = [{"body": "no id here", "user": {"login": "x"}}]
    monkeypatch.setattr(c, "gh_json", lambda *a, **k: [page_without_id])
    with pytest.raises(DiaGhError, match="no id"):
        c.list_issue_comments(291)


def test_list_issue_comments_dedupes_identical_repeat_across_pages(monkeypatch):
    c = client()
    # comment 100 appears identically on both "pages" (pagination-boundary overlap)
    page1 = [_raw_comment(100), _raw_comment(101)]
    page2 = [_raw_comment(100), _raw_comment(102)]  # 100 repeated, identical content
    monkeypatch.setattr(c, "gh_json", lambda *a, **k: [page1, page2])
    result = c.list_issue_comments(291)
    ids = [r["id"] for r in result]
    assert ids == [100, 101, 102]  # emitted once, oldest-first order preserved
    assert len(result) == 3


def test_list_issue_comments_conflicting_duplicate_fails_closed(monkeypatch):
    c = client()
    page1 = [_raw_comment(100, body="original body")]
    page2 = [_raw_comment(100, body="DIFFERENT body — conflicting")]
    monkeypatch.setattr(c, "gh_json", lambda *a, **k: [page1, page2])
    with pytest.raises(DiaGhError, match="CONFLICTING"):
        c.list_issue_comments(291)


# --- Comment provenance ------------------------------------------------------


def test_read_comment_provenance_fields(monkeypatch):
    c = client()
    monkeypatch.setattr(
        c,
        "gh_json",
        lambda *a, **k: {
            "id": 4567,
            "body": "```dia-decision\n{}\n```",
            "user": {"login": "example-po"},
            "issue_url": "https://api.github.com/repos/example-org/example-repo/issues/289",
            "created_at": "2026-07-17T00:00:00Z",
            "updated_at": "2026-07-17T00:00:00Z",
        },
    )
    got = c.read_comment(4567)
    assert got["id"] == 4567
    assert got["author_login"] == "example-po"
    assert got["issue_url"].endswith("/issues/289")
    assert got["created_at"] == got["updated_at"]


def test_read_comment_missing_fails_closed(monkeypatch):
    c = client()
    monkeypatch.setattr(c, "gh_json", lambda *a, **k: {})
    with pytest.raises(DiaGhError):
        c.read_comment(9999)


# --- PR find / resume metadata ----------------------------------------------


def test_find_feature_pr(monkeypatch):
    c = client()
    monkeypatch.setattr(c, "gh_json", lambda *a, **k: [{"number": 296}])
    assert c.find_feature_pr("feature/x") == 296


def test_read_pr_metadata(monkeypatch):
    c = client()
    monkeypatch.setattr(
        c,
        "gh_json",
        lambda *a, **k: {
            "number": 296,
            "state": "OPEN",
            "isDraft": True,
            "mergedAt": None,
            "headRefOid": "abc123",
            "baseRefName": "develop",
            "mergeable": "MERGEABLE",
            "mergeStateStatus": "CLEAN",
        },
    )
    pr = c.read_pr(296)
    assert pr == {
        "number": 296,
        "state": "OPEN",
        "is_draft": True,
        "merged": False,
        "head_sha": "abc123",
        "base_ref": "develop",
        "mergeable": "MERGEABLE",
        "merge_state": "CLEAN",
    }


# --- No-main guards ----------------------------------------------------------


def test_create_draft_pr_refuses_main():
    with pytest.raises(DiaGhError):
        client().create_draft_pr("feature/x", "main", "t", "body.md")


def test_create_draft_pr_refuses_other_branch():
    with pytest.raises(DiaGhError):
        client().create_draft_pr("feature/x", "some-other-branch", "t", "body.md")


def test_create_draft_pr_refuses_empty_base():
    with pytest.raises(DiaGhError):
        client().create_draft_pr("feature/x", "", "t", "body.md")


def test_squash_merge_refuses_main(monkeypatch):
    c = client()
    monkeypatch.setattr(c, "read_pr", lambda n: {"base_ref": "main"})
    with pytest.raises(DiaGhError):
        c.squash_merge(296)


def _single_branch_client() -> DiaGh:
    return DiaGh(dict(CONFIG, integration_branch=CONFIG["main_branch"]))


def test_single_branch_project_may_target_main(monkeypatch):
    c = _single_branch_client()
    main = CONFIG["main_branch"]
    monkeypatch.setattr(
        dia_gh.subprocess, "run", lambda *a, **k: _fake_completed("https://github.com/o/r/pull/7")
    )
    assert c.create_draft_pr("feature/x", main, "t", "body.md") == 7
    monkeypatch.setattr(c, "read_pr", lambda n: {"base_ref": main})
    c.squash_merge(296)  # no refusal: main is the integration branch
    # the integration-base requirement still holds for any other base
    with pytest.raises(DiaGhError):
        c.create_draft_pr("feature/x", "some-other-branch", "t", "body.md")
    monkeypatch.setattr(c, "read_pr", lambda n: {"base_ref": "some-other-branch"})
    with pytest.raises(DiaGhError):
        c.squash_merge(296)


def test_squash_merge_refuses_non_integration_base(monkeypatch):
    c = client()
    monkeypatch.setattr(c, "read_pr", lambda n: {"base_ref": "some-other-branch"})
    with pytest.raises(DiaGhError):
        c.squash_merge(296)


# --- set_status failure modes ------------------------------------------------


def test_set_status_expected_current_mismatch(monkeypatch):
    c = client()
    monkeypatch.setattr(c, "read_field_value", lambda n, f: "Backlog")
    with pytest.raises(DiaGhError) as exc:
        c.set_status(289, "Planning", "Ready")
    assert "optimistic-concurrency" in str(exc.value)


def test_set_status_unknown_option(monkeypatch):
    c = client()
    monkeypatch.setattr(c, "read_field_value", lambda n, f: "Backlog")
    monkeypatch.setattr(
        c,
        "field_registry",
        lambda force_refresh=False: {"Status": {"id": "F", "options": {"Backlog": "o1"}}},
    )  # no "Planning"
    with pytest.raises(DiaGhError) as exc:
        c.set_status(289, "Backlog", "Planning")
    assert "not a valid option" in str(exc.value)


# ---------------------------------------------------------------------------
# T3 / D8 — the reservation-ref transport, at the real subprocess seam. (#798: the
# PR-surface readers of the retired protected-state bracket are deleted with it.)
# ---------------------------------------------------------------------------


def _json_fields(args) -> set:
    if "--json" not in args:
        return set()
    return set(args[args.index("--json") + 1].split(","))


def test_d8_matching_refs_normalizes_ref_and_oid(monkeypatch):
    rows = [
        {"ref": "refs/dia/reservation/318", "object": {"sha": "oid-1", "type": "blob"}},
        {"ref": "refs/dia/reservation/319", "object": {"sha": "oid-2"}},
    ]
    monkeypatch.setattr(dia_gh.subprocess, "run", lambda *a, **k: _fake_completed(json.dumps(rows)))
    assert client().matching_refs("refs/dia/reservation/") == [
        {"ref": "refs/dia/reservation/318", "oid": "oid-1"},
        {"ref": "refs/dia/reservation/319", "oid": "oid-2"},
    ]


def test_d8_matching_refs_strips_the_leading_refs_segment(monkeypatch):
    seen = {}

    def fake_run(args, **kwargs):
        seen["args"] = list(args)
        return _fake_completed("[]")

    monkeypatch.setattr(dia_gh.subprocess, "run", fake_run)
    client().matching_refs("refs/dia/reservation/")
    joined = " ".join(seen["args"])
    assert "git/matching-refs/dia/reservation/" in joined
    assert "matching-refs/refs/" not in joined


def test_d8_matching_refs_returns_empty_when_the_namespace_is_absent(monkeypatch):
    monkeypatch.setattr(
        dia_gh.subprocess, "run", lambda *a, **k: _fake_completed("", returncode=1, stderr="404")
    )
    assert client().matching_refs("refs/dia/reservation/") == []


def test_d8_read_branch_oid_reads_the_heads_namespace(monkeypatch):
    seen = {}

    def fake_run(args, **kwargs):
        seen["args"] = list(args)
        return _fake_completed("branch-oid\n")

    monkeypatch.setattr(dia_gh.subprocess, "run", fake_run)
    assert client().read_branch_oid("feature/x") == "branch-oid"
    assert "git/ref/heads/feature/x" in " ".join(seen["args"])


def test_d8_read_branch_oid_returns_none_for_an_absent_branch(monkeypatch):
    monkeypatch.setattr(
        dia_gh.subprocess,
        "run",
        lambda *a, **k: _fake_completed("", returncode=1, stderr="HTTP 404: Not Found"),
    )
    assert client().read_branch_oid("feature/absent") is None


def test_d8_read_branch_oid_fails_closed_on_a_transport_error(monkeypatch):
    monkeypatch.setattr(
        dia_gh.subprocess,
        "run",
        lambda *a, **k: _fake_completed("", returncode=1, stderr="HTTP 500: server error"),
    )
    with pytest.raises(DiaGhError):
        client().read_branch_oid("feature/x")


# ---------------------------------------------------------------------------
# T3 — the compare-and-swap ref updater (the tech spec's proven primitive).
# ---------------------------------------------------------------------------


def test_cas_update_ref_pushes_with_force_with_lease(monkeypatch):
    seen = {}

    def fake_run(args, **kwargs):
        seen["args"] = list(args)
        return _fake_completed("", returncode=0)

    monkeypatch.setattr(dia_gh.subprocess, "run", fake_run)
    client().cas_update_ref("refs/dia/reservation/318", "new-oid", "old-oid")
    args = seen["args"]
    assert args[0] == "git"
    assert "push" in args
    assert "new-oid:refs/dia/reservation/318" in args
    assert "--force-with-lease=refs/dia/reservation/318:old-oid" in args


def test_cas_update_ref_raises_ref_cas_error_on_the_rejection_stderr(monkeypatch):
    monkeypatch.setattr(
        dia_gh.subprocess,
        "run",
        lambda *a, **k: _fake_completed(
            "", returncode=1, stderr="! [rejected] new -> refs/dia/reservation/318 (stale info)"
        ),
    )
    with pytest.raises(dia_gh.RefCasError):
        client().cas_update_ref("refs/dia/reservation/318", "new", "old")


def test_cas_update_ref_other_failures_are_plain_transport_errors(monkeypatch):
    monkeypatch.setattr(
        dia_gh.subprocess,
        "run",
        lambda *a, **k: _fake_completed(
            "", returncode=1, stderr="fatal: could not read from remote"
        ),
    )
    with pytest.raises(DiaGhError) as exc:
        client().cas_update_ref("refs/dia/reservation/318", "new", "old")
    assert not isinstance(exc.value, dia_gh.RefCasError)


def test_cas_error_is_distinct_from_the_create_if_absent_error():
    assert issubclass(dia_gh.RefCasError, DiaGhError)
    assert not issubclass(dia_gh.RefCasError, dia_gh.RefExistsError)
    assert not issubclass(dia_gh.RefExistsError, dia_gh.RefCasError)


# ---------------------------------------------------------------------------
# T3 correction round 4 — the durable blob must exist where the pusher looks.
#
# `create_blob` created the blob SERVER-SIDE via the REST API; `cas_update_ref`
# then ran `git push origin <sha>:<ref>` from the LOCAL repository, which had
# never heard of that object. Against the real service every `transition` and
# `apply_guarded_write` died with `fatal: bad object <sha>` — the whole durable
# write path was unusable, while `acquire`/`release`/`clear` were fine because
# they use REST `create_ref`/`delete_ref`, where a server-side blob is right.
#
# No existing test could see it: every stub gives `create_blob` and
# `cas_update_ref` ONE in-process dict, so producer and consumer agree about
# where objects live by construction. That is defect class D8 — correct by
# inspection, unproven by execution.
#
# The fake below is the honest one: it models the local object store and the
# server as SEPARATE stores, hashes content exactly as git does, and makes
# `git push` fail with `fatal: bad object` when asked to push a sha the LOCAL
# store has never seen. It reproduces the live failure with no network.
# ---------------------------------------------------------------------------


def _git_blob_sha(data: bytes) -> str:
    """The real git blob object id: sha1 over ``blob <len>\\0<bytes>``."""
    return hashlib.sha1(b"blob %d\x00" % len(data) + data).hexdigest()


class TwoStoreGit:
    """A subprocess fake with a LOCAL object store and a SERVER object store
    that are genuinely distinct — the property every previous stub erased."""

    def __init__(self):
        self.local: dict[str, bytes] = {}
        self.server: dict[str, bytes] = {}
        self.pushed: list[tuple[str, str]] = []
        self.calls: list[list[str]] = []

    def run(self, args, **kwargs):
        args = list(args)
        self.calls.append(args)
        text = bool(kwargs.get("text")) or bool(kwargs.get("encoding"))

        def done(stdout="", returncode=0, stderr=""):
            if text:
                return types.SimpleNamespace(stdout=stdout, stderr=stderr, returncode=returncode)
            return types.SimpleNamespace(
                stdout=stdout.encode("utf-8"),
                stderr=stderr.encode("utf-8"),
                returncode=returncode,
            )

        if args[:2] == ["git", "hash-object"]:
            data = kwargs.get("input")
            assert isinstance(data, bytes), (
                "hash-object must be fed BYTES; text mode would translate newlines on Windows "
                "and the two SHAs would silently diverge"
            )
            sha = _git_blob_sha(data)
            self.local[sha] = data
            return done(sha + "\n")

        if args[0] == "gh" and any("git/blobs" in a for a in args):
            content = next(a.split("=", 1)[1] for a in args if a.startswith("content="))
            sha = _git_blob_sha(content.encode("utf-8"))
            self.server[sha] = content.encode("utf-8")
            return done(sha + "\n")

        if args[:2] == ["git", "push"]:
            spec = next(a for a in args if ":" in a and not a.startswith("--"))
            sha, ref = spec.split(":", 1)
            if sha not in self.local:
                # EXACTLY what the live service produced.
                return done(
                    returncode=128,
                    stderr=(
                        f"fatal: bad object {sha}\n"
                        "fatal: the remote end hung up unexpectedly\n"
                        "error: failed to push some refs\n"
                    ),
                )
            lease = next((a for a in args if a.startswith("--force-with-lease=")), "")
            if lease.endswith(":wrong-old"):
                return done(returncode=1, stderr=f"! [rejected] {sha} -> {ref} (stale info)\n")
            self.pushed.append((sha, ref))
            return done()

        return done()


def test_c4_a_blob_created_for_a_cas_push_is_resolvable_in_the_local_object_store():
    """The always-on regression guard. It needs no network, and it would have
    caught the live failure: the sha handed to `cas_update_ref` must be one the
    LOCAL object store can resolve, not merely one the server knows about."""
    git = TwoStoreGit()
    c = client()
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(dia_gh.subprocess, "run", git.run)
        sha = c.create_blob('{"v": 1, "state": "acquired"}')
        c.cas_update_ref("refs/dia/reservation/318", sha, "old-oid")
    assert sha in git.local, (
        "the blob was never written to the local object store, so `git push` cannot resolve "
        "it — this is the live `fatal: bad object` failure"
    )
    assert sha in git.server, "the blob must also exist server-side for the REST create_ref path"
    assert git.pushed == [(sha, "refs/dia/reservation/318")]


@pytest.mark.parametrize(
    "content",
    (
        '{"v": 1}',
        '{"owner": "example-po", "note": "em—dash \\u201cquote\\u201d"}',
        '{"multi": "a\nb\nc"}',
        "{}",
    ),
)
def test_c4_local_and_remote_blob_shas_are_proven_equal_not_assumed(content):
    """Git objects are content-addressed, so the two routes must agree — but
    that is a claim about ENCODING, and it is proven here rather than trusted.
    A newline translation or a non-UTF-8 encode would diverge the SHAs."""
    git = TwoStoreGit()
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(dia_gh.subprocess, "run", git.run)
        sha = client().create_blob(content)
    assert sha in git.local and sha in git.server
    assert git.local[sha] == git.server[sha] == content.encode("utf-8")
    assert sha == _git_blob_sha(content.encode("utf-8"))


def test_c4_create_blob_writes_the_object_locally():
    git = TwoStoreGit()
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(dia_gh.subprocess, "run", git.run)
        client().create_blob('{"v": 1}')
    written = [a for a in git.calls if a[:2] == ["git", "hash-object"]]
    assert written, "create_blob must write the object into the local store"
    assert "-w" in written[0] and "--stdin" in written[0]


def test_c4_diverging_local_and_remote_shas_fail_closed_loudly():
    """If the two routes ever disagree the cause is an encoding difference, and
    that must be loud — a silently divergent pair would push one object while
    recording the other."""
    git = TwoStoreGit()

    def skewed(args, **kwargs):
        result = git.run(args, **kwargs)
        if list(args)[0] == "gh" and any("git/blobs" in a for a in args):
            return types.SimpleNamespace(stdout="f" * 40 + "\n", stderr="", returncode=0)
        return result

    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(dia_gh.subprocess, "run", skewed)
        with pytest.raises(DiaGhError) as exc:
            client().create_blob('{"v": 1}')
    assert "sha" in str(exc.value).lower()


def test_c4_a_locally_absent_object_is_a_transport_error_not_a_lost_cas():
    """`fatal: bad object` must never be mistaken for `(stale info)`: one is a
    broken write path, the other is a legitimately lost race, and conflating
    them would have made this defect look like ordinary contention."""
    git = TwoStoreGit()
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(dia_gh.subprocess, "run", git.run)
        with pytest.raises(DiaGhError) as exc:
            client().cas_update_ref("refs/dia/reservation/318", "e" * 40, "old-oid")
    assert not isinstance(exc.value, dia_gh.RefCasError)
    assert "bad object" in str(exc.value)


def test_c4_a_stale_lease_is_still_a_lost_cas_through_the_same_path():
    git = TwoStoreGit()
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(dia_gh.subprocess, "run", git.run)
        sha = client().create_blob('{"v": 1}')
        with pytest.raises(dia_gh.RefCasError):
            client().cas_update_ref("refs/dia/reservation/318", sha, "wrong-old")
    assert git.pushed == []


# --- REAL boundary (opt-in; the coordinator runs it) -------------------------


def _real_boundary_gh_available() -> bool:
    try:
        return (
            subprocess.run(
                ["gh", "auth", "status"], capture_output=True, text=True, timeout=30
            ).returncode
            == 0
        )
    except (OSError, subprocess.SubprocessError):
        return False


@pytest.mark.integration  # live GitHub transport — excluded from the offline suite
def test_c4_real_boundary_create_blob_then_cas_update_ref():
    """The proof a stub cannot give, and the reason this defect survived four
    reviews: `create_blob` and `cas_update_ref` must agree about where the
    object lives, against the REAL service.

    Opt-in and self-cleaning, following the D12 safety rule: it operates only on
    a scratch ref under `refs/dia/scratch/`, never a Feature reservation ref, so
    a failure can never leave a stray `refs/dia/reservation/<feature>` behind —
    that ref is non-expiring with no takeover path and would deadlock the
    Feature. Every ref it creates is removed in `finally`.

    Covers: a successful CAS; a losing CAS against a wrong expected-old
    (`stale info` -> `RefCasError`); and cleanup.
    """
    if os.environ.get("DIA_LOCK_REAL_BOUNDARY") != "1":
        pytest.skip(
            "C4 real-boundary CAS test not run: it writes scratch refs to the real "
            "repository. Set DIA_LOCK_REAL_BOUNDARY=1 to opt in."
        )
    if not _real_boundary_gh_available():
        pytest.skip("C4 real-boundary CAS test not run: `gh` is not authenticated.")
    c = DiaGh.from_config()
    scratch = f"refs/dia/scratch/c4-{uuid.uuid4().hex}"
    try:
        first = c.create_blob('{"scratch": true, "n": 1}')
        # The blob must be resolvable LOCALLY, which is the whole defect.
        resolved = subprocess.run(
            ["git", "cat-file", "-t", first],
            cwd=dia_gh.ROOT,
            capture_output=True,
            text=True,
        )
        assert resolved.returncode == 0 and resolved.stdout.strip() == "blob", (
            f"create_blob returned {first} but the local object store cannot resolve it: "
            f"{resolved.stderr.strip()}"
        )
        c.create_ref(scratch, first)
        assert c.read_ref(scratch) == first

        second = c.create_blob('{"scratch": true, "n": 2}')
        # 1. A losing CAS against a wrong expected-old.
        with pytest.raises(dia_gh.RefCasError):
            c.cas_update_ref(scratch, second, "0" * 40)
        assert c.read_ref(scratch) == first, "a lost CAS must not move the ref"
        # 2. The successful CAS.
        c.cas_update_ref(scratch, second, first)
        assert c.read_ref(scratch) == second
    finally:
        try:
            c.delete_ref(scratch)
        except DiaGhError:
            pass


def test_c4_the_real_boundary_test_never_touches_a_reservation_ref():
    """A static guard on the opt-in guard, mirroring the D12 rule: the test is
    normally unrun, so a regression in it would be invisible until the day
    someone opts in and poisons the repository."""
    src = Path(__file__).read_text(encoding="utf-8")
    fn = next(
        node
        for node in ast.parse(src).body
        if isinstance(node, ast.FunctionDef)
        and node.name == "test_c4_real_boundary_create_blob_then_cas_update_ref"
    )
    # EXECUTABLE string constants only — the docstring is free to explain which
    # ref namespace must never be touched without the guard tripping over its
    # own subject matter (the D9 lesson, applied here).
    docstrings = {
        id(node.body[0].value)
        for node in ast.walk(fn)
        if getattr(node, "body", None)
        and isinstance(node.body[0], ast.Expr)
        and isinstance(node.body[0].value, ast.Constant)
        and isinstance(node.body[0].value.value, str)
    }
    literals = [
        node.value
        for node in ast.walk(fn)
        if isinstance(node, ast.Constant)
        and isinstance(node.value, str)
        and id(node) not in docstrings
    ]
    offenders = [text for text in literals if "refs/dia/reservation" in text]
    assert not offenders, (
        f"the real-boundary test names a Feature reservation ref in executable code "
        f"({offenders}) — a stray one is non-expiring with no takeover path and would "
        "deadlock the Feature"
    )
    assert any("refs/dia/scratch/" in text for text in literals)
    assert any("DIA_LOCK_REAL_BOUNDARY" in text for text in literals)
    body = src[
        src.index("def test_c4_real_boundary_create_blob_then_cas_update_ref") : src.index(
            "def test_c4_the_real_boundary_test_never_touches_a_reservation_ref"
        )
    ]
    assert "c.delete_ref(scratch)" in body
