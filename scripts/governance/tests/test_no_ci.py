"""The explicit no-CI path (`required_ci.no_ci`) and the required-CI config validation.

A project with no required CI never releases silently: `select_ci_verdict` answers
`unconfigured` (never `success`), and release, Verify's ready-CI check and Micro readiness
accept only valid `dia-no-ci` evidence at the exact PR head, authored by a Product Owner
(`human_owner_github_logins`) who attests the verification was independent of the
implementation, and only when the Product Owner enabled the path. Required CI that failed, is pending, skipped,
cancelled or missing is never replaced by that evidence.

The no-CI scenarios run in a subprocess with `DIA_WORKFLOW_CONFIG` pointing at a project
shape without CI (the engine reads `required_ci` at import); the configured-CI scenarios run
in-process against the reference configuration.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

GOV_DIR = Path(__file__).resolve().parents[1]
CONFIG_DIR = Path(__file__).resolve().parent / "fixtures" / "config"
NO_CI_CONFIG = CONFIG_DIR / "no-ci-config.json"
REFERENCE_CONFIG = CONFIG_DIR / "reference-config.json"
TEMPLATE_CONFIG = GOV_DIR / "dia-workflow-config.json"

if str(GOV_DIR) not in sys.path:
    sys.path.insert(0, str(GOV_DIR))

import dia_envelope as de  # noqa: E402
import dia_gh  # noqa: E402
import dia_release  # noqa: E402
from dia_markers import build_marker  # noqa: E402

REPO = "example-org/example-repo"
PR = 42
HEAD = "a" * 40
OTHER = "b" * 40
VERIFIED = "c" * 40
CHECKS = ["lint", "unit tests"]
PO = "example-po"
NO_CI = {"enabled": True, "approved": "https://example.invalid/decision/1", "checks": CHECKS}


def _checks(*results):
    return [
        {"name": n, "command": f"run {n}", "result": r, "detail": ""}
        for n, r in zip(CHECKS, results, strict=False)
    ]


def _evidence(**over):
    doc = {"v": 1, "head": HEAD, "verifier": "fresh-context-verifier",
           "checks": _checks("pass", "pass"), "verdict": "pass",
           "independentOfImplementation": True, "attestedBy": PO}
    doc.update(over)
    return doc


def _old_schema_evidence():
    doc = _evidence()
    del doc["independentOfImplementation"], doc["attestedBy"]
    return doc


def _comment(doc=None, *, cid=1, body=None, updated=None, repo=REPO, pr=PR, author=PO):
    created = "2026-11-01T10:00:00Z"
    return {
        "id": cid,
        "body": body if body is not None else build_marker("dia-no-ci", doc or _evidence()),
        "author_login": author,
        "issue_url": f"https://api.github.com/repos/{repo}/issues/{pr}",
        "created_at": created,
        "updated_at": updated or created,
    }


def _select(comments, head=HEAD, config=None, owners=(PO,)):
    return de.select_no_ci_evidence(
        comments, REPO, PR, head, config or {"no_ci": NO_CI}, human_owner_logins=set(owners)
    )


# --------------------------------------------------------------- the evidence selection


def test_valid_evidence_at_the_exact_head_is_selected():
    evidence, comment = _select([_comment()])
    assert evidence["head"] == HEAD and comment["id"] == 1


@pytest.mark.parametrize(
    "comments, why",
    [
        ([], "missing"),
        ([_comment(_evidence(head=OTHER))], "another head"),
        ([_comment(updated="2026-11-02T10:00:00Z")], "edited"),
        ([_comment(_evidence(verdict="fail"))], "verdict fail"),
        ([_comment(_evidence(checks=_checks("pass", "fail")))], "a failed check"),
        ([_comment(_evidence(checks=_checks("pass")))], "lacking a configured check"),
        ([_comment(_evidence(checks=[]))], "no checks"),
        ([_comment(_evidence(verifier=" "))], "no verifier"),
        ([_comment(_evidence(verifier=""))], "empty verifier"),
        ([_comment(author="not-an-owner")], "author outside human_owner_github_logins"),
        ([_comment(author="not-an-owner", doc=_evidence(attestedBy="not-an-owner"))], "non-owner attests"),
        ([_comment(_evidence(attestedBy="someone-else"))], "attestedBy is not the author"),
        ([_comment(_evidence(attestedBy=""))], "attestedBy empty"),
        ([_comment(_evidence(independentOfImplementation=False))], "attestation false"),
        ([_comment(_evidence(independentOfImplementation="true"))], "attestation not a boolean"),
        ([_comment(_evidence(independentOfImplementation=1))], "attestation is 1, not true"),
        ([_comment(_old_schema_evidence())], "attestation fields missing"),
        ([_comment(_evidence(extra=1))], "extra field"),
        ([_comment(_evidence(head="abc"))], "head is not a 40-hex sha"),
        ([_comment(pr=7)], "another PR"),
        ([_comment(repo="other-org/other-repo")], "another repository"),
        ([_comment(body="```dia-no-ci\n{not json\n```")], "malformed"),
        ([_comment(body=build_marker("dia-no-ci", _evidence()) * 2)], "two blocks"),
        # no fallback: the newest relevant comment decides, an older valid one never rescues it
        ([_comment(cid=1), _comment(_evidence(head=OTHER), cid=2)], "newest is stale"),
        ([_comment(cid=1), _comment(_evidence(verdict="fail"), cid=2)], "newest fails"),
    ],
)
def test_evidence_that_is_not_valid_for_the_head_is_refused(comments, why):
    with pytest.raises((de.EnvelopeError, de.GateError)):
        _select(comments)


def test_the_decision_author_helper_is_the_one_used_for_no_ci_authorship():
    owners = {PO}
    assert de._is_human_owner({"author_login": PO}, owners)
    assert not de._is_human_owner({"author_login": "x"}, owners)
    assert not de._is_human_owner({"author_login": PO}, set())


def test_a_non_owner_author_is_refused_with_an_explicit_reason():
    with pytest.raises(de.EnvelopeError, match="not a configured human owner"):
        _select([_comment(author="not-an-owner", doc=_evidence(attestedBy="not-an-owner"))])


def test_attested_by_must_be_the_comment_author_with_an_explicit_reason():
    with pytest.raises(de.EnvelopeError, match="attestedBy"):
        _select([_comment(_evidence(attestedBy="other-owner"))], owners=(PO, "other-owner"))


def test_a_missing_or_false_attestation_is_refused_with_an_explicit_reason():
    with pytest.raises(de.EnvelopeError, match="independentOfImplementation"):
        _select([_comment(_old_schema_evidence())])
    with pytest.raises(de.EnvelopeError, match="independentOfImplementation"):
        _select([_comment(_evidence(independentOfImplementation=False))])


def test_the_attestation_is_also_required_by_the_evidence_check_itself():
    de.check_no_ci_evidence(_evidence(), HEAD, NO_CI)
    for bad in (_old_schema_evidence(), _evidence(independentOfImplementation=False)):
        with pytest.raises(de.EnvelopeError, match="attestation"):
            de.check_no_ci_evidence(bad, HEAD, NO_CI)


def test_the_label_states_a_po_attested_verification_and_is_not_ci_success():
    label = de.NO_CI_LABEL.lower()
    assert "attestation" in label and "po" in label and "not ci" in label
    assert "success" not in label and "non-author" not in label


def test_a_newer_valid_comment_corrects_an_older_invalid_one():
    older = _comment(_evidence(verdict="fail"), cid=1)
    newer = _comment(cid=2)
    assert _select([older, newer])[1]["id"] == 2


def test_a_moved_head_makes_old_evidence_stale():
    with pytest.raises(de.EnvelopeError, match="not the current PR head"):
        _select([_comment()], head=OTHER)


def test_the_path_must_be_enabled_to_select_anything():
    with pytest.raises(de.EnvelopeError, match="required_ci.no_ci"):
        _select([_comment()], config={"no_ci": {**NO_CI, "enabled": False}})
    with pytest.raises(de.EnvelopeError, match="required_ci.no_ci"):
        _select([_comment()], config={"workflows": []})


def test_no_ci_evidence_is_not_a_dia_review_and_leaves_the_review_selection_alone():
    comments = [_comment()]
    with pytest.raises(de.GateError):
        de.select_authoritative_review(comments, REPO, PR, "final-acceptance")


# ------------------------------------------------- the no-CI project (subprocess, own config)

_PRELUDE = f"""
import json, sys
sys.path.insert(0, {str(GOV_DIR)!r})
import dia_envelope as de, dia_gh, dia_release
from dia_markers import build_marker
REPO, PR, HEAD, OTHER, VERIFIED = {REPO!r}, {PR}, {HEAD!r}, {OTHER!r}, {VERIFIED!r}
CHECKS = {CHECKS!r}

def evidence(head=HEAD, **over):
    doc = {{"v": 1, "head": head, "verifier": "fresh-context-verifier", "verdict": "pass",
           "independentOfImplementation": True, "attestedBy": "example-po",
           "checks": [{{"name": n, "command": "x", "result": "pass", "detail": ""}} for n in CHECKS]}}
    doc.update(over)
    return doc

def comment(doc=None):
    return {{"id": 1, "body": build_marker("dia-no-ci", doc or evidence()),
            "issue_url": "https://api.github.com/repos/" + REPO + "/issues/" + str(PR),
            "created_at": "t", "updated_at": "t", "author_login": "example-po"}}

def selected(comments=None, head=HEAD):
    try:
        return de.select_no_ci_evidence(comments if comments is not None else [comment()],
                                        REPO, PR, head)[0]
    except (de.EnvelopeError, de.GateError):
        return None

PR_DICT = {{"number": PR, "state": "OPEN", "is_draft": True, "merged": False, "head_sha": HEAD,
           "base_ref": "develop", "mergeable": "MERGEABLE"}}
REVIEW = {{"v": 1, "reviewType": "final-acceptance", "subject": 500, "reviewedRevision": HEAD,
          "verdict": "pass", "suggestions": []}}

def preflight(ci, ev, pr=None):
    try:
        dia_release.assert_release_preflight(
            pr or PR_DICT, ci, REVIEW, "Review", main_branch="main", integration_branch="develop",
            feature=500, verified_revision=VERIFIED,
            changed_since_verified=["Docs/features/500/verification.md"], no_ci_evidence=ev)
        return "ok"
    except dia_release.ReleaseError as exc:
        return str(exc)

def out(value):
    print(json.dumps(value))
"""


def _run(body: str, config: Path = NO_CI_CONFIG):
    env = {**os.environ, "DIA_WORKFLOW_CONFIG": str(config)}
    proc = subprocess.run(
        [sys.executable, "-I", "-c", _PRELUDE + textwrap.dedent(body)],
        capture_output=True, text=True, env=env, cwd=str(GOV_DIR), check=False,
    )
    assert proc.returncode == 0, proc.stderr
    return json.loads(proc.stdout.strip().splitlines()[-1])


def _disabled_config(tmp_path: Path) -> Path:
    doc = json.loads(NO_CI_CONFIG.read_text(encoding="utf-8"))
    doc["required_ci"]["no_ci"]["enabled"] = False
    path = tmp_path / "no-ci-disabled.json"
    path.write_text(json.dumps(doc), encoding="utf-8")
    return path


def test_an_empty_required_ci_list_is_unconfigured_never_success():
    got = _run("out(dia_gh.select_ci_verdict(HEAD, [], lambda *a: []))")
    assert got == {"conclusion": "unconfigured", "headSha": "a" * 40, "workflows": {}}


def test_no_ci_verification_with_valid_evidence_passes_release_preflight():
    assert _run("out(preflight('unconfigured', selected()))") == "ok"


def test_the_label_never_says_ci_success():
    got = _run("out([dia_release.ci_basis_label('unconfigured'), dia_release.ci_basis_label('success')])")
    assert got == [
        "no-CI verification (verifier and PO attestation of independent verification at the "
        "exact head); not CI",
        "CI success",
    ]
    assert "success" not in got[0].lower() and "not CI" in got[0]


@pytest.mark.parametrize(
    "ev",
    [
        "None",
        "selected([comment(evidence(verdict='fail'))])",
        "evidence(head=OTHER)",
        "evidence(verdict='fail')",
        "evidence(independentOfImplementation=False)",
        "{k: v for k, v in evidence().items() if k != 'attestedBy'}",
        "selected([{**comment(), 'author_login': 'not-an-owner'}])",
        "evidence(checks=[])",
        "evidence(checks=[c for c in evidence()['checks'] if c['name'] != 'unit tests'])",
        "{**evidence(), 'checks': [{**c, 'result': 'fail'} for c in evidence()['checks']]}",
    ],
)
def test_release_refuses_unconfigured_ci_without_valid_evidence(ev):
    reason = _run(f"out(preflight('unconfigured', {ev}))")
    assert reason != "ok" and "required_ci.no_ci" in reason


def test_release_refuses_when_the_path_is_disabled_even_with_valid_evidence(tmp_path):
    reason = _run("out(preflight('unconfigured', selected()))", _disabled_config(tmp_path))
    assert reason != "ok" and "required_ci.no_ci" in reason and "enable" in reason


def test_evidence_for_an_older_head_is_refused_after_the_head_moves():
    reason = _run(
        "moved = {**PR_DICT, 'head_sha': OTHER}\n"
        "out(preflight('unconfigured', selected(), moved))"
    )
    assert reason != "ok" and "required_ci.no_ci" in reason


@pytest.mark.parametrize("ci", ["failure", "pending", "none"])
def test_failed_pending_or_missing_required_ci_is_never_replaced_by_evidence(ci):
    reason = _run(f"out(preflight({ci!r}, selected()))")
    assert reason != "ok" and "CI" in reason


def test_micro_with_valid_no_ci_evidence_is_ready_and_needs_no_push_run():
    got = _run(
        "check = {'head': HEAD, 'micro': True, 'refused': []}\n"
        "out(dia_gh.micro_merge_ready(HEAD, check, [], lambda *a: [], selected()))"
    )
    assert got == {"ready": True, "reasons": []}


@pytest.mark.parametrize(
    "check, ev",
    [
        ("{'head': HEAD, 'micro': True, 'refused': []}", "None"),
        ("{'head': HEAD, 'micro': True, 'refused': []}", "evidence(head=OTHER)"),
        ("{'head': HEAD, 'micro': True, 'refused': []}", "evidence(verdict='fail')"),
        ("{'head': HEAD, 'micro': True, 'refused': []}", "evidence(independentOfImplementation=False)"),
        ("{'head': HEAD, 'micro': True, 'refused': []}", "selected([{**comment(), 'author_login': 'not-an-owner'}])"),
        ("{'head': OTHER, 'micro': True, 'refused': []}", "selected()"),
        ("{'head': HEAD, 'micro': False, 'refused': ['x']}", "selected()"),
        ("None", "selected()"),
    ],
)
def test_micro_without_both_the_check_and_valid_evidence_is_not_ready(check, ev):
    got = _run(f"out(dia_gh.micro_merge_ready(HEAD, {check}, [], lambda *a: [], {ev}))")
    assert got["ready"] is False and got["reasons"]


def test_micro_is_refused_when_the_path_is_disabled(tmp_path):
    got = _run(
        "check = {'head': HEAD, 'micro': True, 'refused': []}\n"
        "out(dia_gh.micro_merge_ready(HEAD, check, [], lambda *a: [], selected()))",
        _disabled_config(tmp_path),
    )
    assert got["ready"] is False and any("required_ci.no_ci" in r for r in got["reasons"])


# ----------------------------- the configured-CI project: evidence never stands in for CI


def test_with_workflows_configured_the_verdict_is_never_unconfigured():
    got = dia_gh.select_ci_verdict(HEAD, [], lambda *a: [])
    assert got["conclusion"] == "none" and got["workflows"]


@pytest.mark.parametrize("ci", ["failure", "pending", "none", "unconfigured"])
def test_configured_ci_that_is_not_green_is_refused_whatever_evidence_exists(ci):
    review = {"v": 1, "reviewType": "final-acceptance", "subject": 500, "reviewedRevision": HEAD,
              "verdict": "pass", "suggestions": []}
    pr = {"number": PR, "state": "OPEN", "is_draft": True, "merged": False, "head_sha": HEAD,
          "base_ref": "develop", "mergeable": "MERGEABLE"}
    with pytest.raises(dia_release.ReleaseError):
        dia_release.assert_release_preflight(
            pr, ci, review, "Review", main_branch="main", integration_branch="develop",
            feature=500, verified_revision=VERIFIED,
            changed_since_verified=["Docs/features/500/verification.md"],
            no_ci_evidence=_evidence(),
        )


def test_micro_with_failed_required_ci_is_not_rescued_by_no_ci_evidence():
    from test_f798_trigger_policy import HEAD as H, MICRO_CHECK, _a4_push, _event_ctx, _Runs

    runs = _Runs()
    _a4_push(runs)
    runs.event(_event_ctx("pull_request", "opened", draft=True, labels=[]), "heavy")  # skipped jobs
    evidence = {**_evidence(), "head": H}
    got = dia_gh.micro_merge_ready(H, MICRO_CHECK, runs.runs, runs.read_jobs, evidence)
    assert got["ready"] is False


def test_micro_with_real_ci_is_ready_without_any_no_ci_evidence():
    from test_f798_trigger_policy import MICRO_CHECK, _a4_push, _event_ctx, _mode, _Runs
    from test_f798_trigger_policy import HEAD as H

    runs = _Runs()
    _a4_push(runs)
    ctx = _event_ctx("pull_request", "ready_for_review", draft=False, labels=[])
    runs.event(ctx, _mode("pull_request", "ready_for_review", False, [], delta=["Docs/a.md"]))
    assert dia_gh.micro_merge_ready(H, MICRO_CHECK, runs.runs, runs.read_jobs) == {
        "ready": True,
        "reasons": [],
    }


# ------------------------------------------------------------ the required_ci validation


def _cfg(**required_ci):
    base = {"workflows": [], "push_run": None, "no_ci": {"enabled": False, "approved": "", "checks": []}}
    base.update(required_ci)
    return {"required_ci": base}


def _wf(**over):
    wf = {"name": "CI", "path": ".github/workflows/ci.yml", "required_jobs": ["test"], "heavy_jobs": []}
    wf.update(over)
    return wf


def test_the_shipped_template_and_the_reference_and_no_ci_configs_are_valid():
    for path in (TEMPLATE_CONFIG, REFERENCE_CONFIG, NO_CI_CONFIG):
        config = json.loads(path.read_text(encoding="utf-8"))
        assert dia_gh.required_ci_config_problems(config) == [], path.name


def test_a_project_with_ci_and_the_path_disabled_is_valid():
    assert dia_gh.required_ci_config_problems(_cfg(workflows=[_wf()])) == []


def test_no_ci_enabled_with_a_workflow_or_a_push_run_is_a_problem():
    enabled = {"enabled": True, "approved": "https://example.invalid/d", "checks": ["lint"]}
    with_workflow = dia_gh.required_ci_config_problems(_cfg(workflows=[_wf()], no_ci=enabled))
    assert any("never stand in for configured CI" in p for p in with_workflow)
    push = {"name": "Push", "path": ".github/workflows/push.yml", "event": "push"}
    with_push = dia_gh.required_ci_config_problems(_cfg(push_run=push, no_ci=enabled))
    assert any("never stand in for configured CI" in p for p in with_push)
    assert dia_gh.required_ci_config_problems(_cfg(no_ci=enabled)) == []


@pytest.mark.parametrize(
    "no_ci, fragment",
    [
        ({"enabled": True, "approved": "", "checks": ["lint"]}, "approved"),
        ({"enabled": True, "approved": "x", "checks": []}, "named check"),
        ({"enabled": "yes", "approved": "x", "checks": ["a"]}, "no_ci must be"),
        ({"enabled": True, "approved": "x", "checks": "lint"}, "checks a list"),
        ({"enabled": True, "approved": "x", "checks": [""]}, "checks a list"),
    ],
)
def test_a_malformed_or_incomplete_no_ci_block_is_a_problem(no_ci, fragment):
    problems = dia_gh.required_ci_config_problems(_cfg(no_ci=no_ci))
    assert any(fragment in p for p in problems), problems


@pytest.mark.parametrize(
    "required_ci",
    [
        {"workflows": "ci.yml"},
        {"workflows": ["ci"]},
        {"workflows": [_wf(name="")]},
        {"workflows": [_wf(path=3)]},
        {"workflows": [_wf(required_jobs=[])]},
        {"workflows": [_wf(required_jobs="test")]},
        {"workflows": [_wf(heavy_jobs=[1])]},
        {"push_run": {"name": "x"}},
        {"push_run": "push"},
    ],
)
def test_a_malformed_workflows_or_push_run_entry_is_a_problem(required_ci):
    assert dia_gh.required_ci_config_problems(_cfg(**required_ci)), required_ci


def test_a_missing_required_ci_section_is_a_problem():
    assert dia_gh.required_ci_config_problems({}) == ["required_ci must be an object"]


# ------------------------------------------------------------ feature_docs_dir is top-level


def test_the_verification_record_path_follows_a_non_default_feature_docs_dir(tmp_path):
    doc = json.loads(REFERENCE_CONFIG.read_text(encoding="utf-8"))
    doc["feature_docs_dir"] = "records/features/"
    cfg = tmp_path / "records.json"
    cfg.write_text(json.dumps(doc), encoding="utf-8")
    got = _run(
        "import dia_profile\n"
        "out([dia_release.verification_record_path(77), dia_profile._FEATURE_DOCS_DIR])",
        cfg,
    )
    assert got == ["records/features/77/verification.md", "records/features"]
    assert "feature_docs_dir" not in doc["required_ci"]
