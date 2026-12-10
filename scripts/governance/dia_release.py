"""dia_release.py — deterministic decision core for the `release` skill
(W4 / #293, spec §2.6, §5-§7, §12).

Like `dia_implement`, the `release` skill performs the real, un-mechanizable
work (the actual squash-merge, the closures, posting the summary) through
`dia_gh`. This module holds the SMALL, PURE, high-correctness-risk decisions
release depends on: the pre-merge readiness gate (no-`main`/integration-base
protection, CI, and the final-acceptance PASS bound to the *current* PR head)
and the post-merge closure ordering. None of these functions perform any I/O
or any merge.
"""

from __future__ import annotations

import re
import time

import dia_config
import dia_envelope


class ReleaseError(RuntimeError):
    """A release preflight or closure-ordering invariant failed closed. The
    `release` skill stops and reports; it never merges or closes on a caught
    ReleaseError."""


# ---------------------------------------------------------------------------
# The Feature-boundary binding (#443, NR-6).
#
# `verify` records the Feature-branch head it actually verified as ONE front
# matter line in the verification report, and `assert_release_preflight` refuses
# to release if anything substantive changed since. Both ends of that contract
# live here so there is one definition of the record's shape, not two.
#
# The condition compares CONTENT - the changed-path set - and never SHA
# equality. `verify` commits `verification.md` itself, so the recorded revision
# is by construction the head's parent and never the head: SHA equality would be
# self-invalidating, unsatisfiable in the normal case, and would say nothing
# about whether the work changed.
# ---------------------------------------------------------------------------

VERIFIED_REVISION_KEY = "verifiedRevision"

_SHA40_RE = re.compile(r"^[0-9a-f]{40}$")
_VERIFIED_LINE_RE = re.compile(rf"^{VERIFIED_REVISION_KEY}:\s*(.*)$", re.MULTILINE)


def verification_record_path(feature) -> str:
    """The one path `verify` writes and Release is allowed to see move."""
    return f"{dia_config.feature_docs_dir()}/{feature}/verification.md"


def _split_front_matter(text: str) -> tuple[str, str]:
    """``(front_matter_body, rest)`` for a `---`-delimited block, or
    ``("", text)`` when there is none."""
    if not text.startswith("---\n"):
        return ("", text)
    body, sep, rest = text[4:].partition("\n---\n")
    if not sep:
        return ("", text)
    return (body, rest)


def apply_verified_revision(text: str, revision: str) -> str:
    """Return `text` with exactly one `verifiedRevision:` front-matter line set
    to `revision` — inserted if absent, REPLACED if present.

    Replacing rather than appending is what makes `verify` idempotent: a second
    run over its own output must not accumulate a second record, because then
    "the revision Verify checked" would stop being a single fact.
    """
    if not _SHA40_RE.match(str(revision or "")):
        raise ReleaseError(
            f"the verified revision must be a 40-hex commit SHA, got {revision!r}"
        )
    line = f"{VERIFIED_REVISION_KEY}: {revision}"
    front, rest = _split_front_matter(text)
    if front:
        if _VERIFIED_LINE_RE.search(front):
            front = _VERIFIED_LINE_RE.sub(line, front, count=1)
        else:
            front = f"{front.rstrip()}\n{line}"
        return f"---\n{front.strip()}\n---\n{rest}"
    return f"---\n{line}\n---\n{text}"


def extract_verified_revision(text: str) -> str | None:
    """The recorded 40-hex revision, or None when the record is absent or
    malformed. Absent and malformed are the same answer on purpose: the
    preflight refuses on None, so an unreadable record never reads as satisfied.
    """
    front, _rest = _split_front_matter(text or "")
    match = _VERIFIED_LINE_RE.search(front)
    if not match:
        return None
    value = match.group(1).strip()
    return value if _SHA40_RE.match(value) else None


# ---------------------------------------------------------------------------
# Pre-merge readiness gate (spec §2.6, §12).
#
# The producer of `acceptance_review` is `dia_envelope.select_authoritative_
# review(comments, repo, feature, "final-acceptance")` — the newest valid
# final-acceptance dia-review, or GateError('missing') if none. This gate is
# the consumer: it binds that recommendation to the LIVE PR head and the
# integration-branch/CI/feature-state preconditions, failing closed on any
# mismatch. A ChatGPT `verdict` is only a recommendation; the human's
# in-session `Release` invocation is the acceptance + merge authorization
# (§7) — this gate assumes that invocation already happened and verifies the
# machine-checkable preconditions before the skill performs the merge.
# ---------------------------------------------------------------------------

def assert_release_preflight(
    pr: dict,
    ci_conclusion: str,
    acceptance_review: dict | None,
    feature_status: str,
    *,
    main_branch: str,
    integration_branch: str,
    feature=None,
    verified_revision: str | None = None,
    changed_since_verified=None,
    fa_required: bool = True,
    no_ci_evidence: dict | None = None,
) -> None:
    """Raise `ReleaseError` unless every pre-merge precondition holds; return
    None on success.

    `pr` is `dia_gh.read_pr(pr_number)` re-read live: `{number, state,
    is_draft, merged, head_sha, base_ref, mergeable, merge_state}`. `acceptance_review` is the
    validated final-acceptance dia-review dict (or None if absent).

    Preconditions (all required):
    - the PR is not already merged (the merged case is the resume path, not a
      preflight) and its `state` is `OPEN`;
    - `base_ref` is **not** `main` and **is** the integration branch;
    - CI is green (`ci_conclusion == "success"`), or no required CI is configured
      (`"unconfigured"`) and `required_ci.no_ci` is enabled and `no_ci_evidence` (the validated
      `dia-no-ci` evidence, `dia_envelope.select_no_ci_evidence`) passes for the live PR head.
      Failed, pending, skipped or missing REQUIRED CI is never replaced by that evidence;
    - the Feature is at `Review`, or at `Ready to Merge` on a resume (see
      below) — a pending scope-change would have set it `Blocked`, and any
      other status means it is not releasable;
    - a final-acceptance review exists, its `verdict` is `pass`, and its
      `reviewedRevision` equals the **current** PR head SHA (a moved head =>
      the acceptance is stale);
    - **no Feature content changed since Verify (#443, NR-6).**
      `verified_revision` is the 40-hex head `verify` recorded in
      `Docs/features/<id>/verification.md`, and `changed_since_verified` is
      `git diff --name-only <verified_revision>..<live PR head>`. It passes iff
      that set is empty, or its only entry is the verification record `verify`
      itself commits. Both arguments are keyword-only with a `None` default so
      that an omitted binding FAILS here rather than being silently skipped;
      neither has a permissive fallback.

    `fa_required` is `dia_r4.fa_required(high_risk, task_count)` from the
    trusted caller (kernel A11); anything but an explicit False keeps Final
    Acceptance required. (#798: the retired Fast-Fix lane's `fast_fix` and
    `child_task_count` arguments are gone; every Feature binds its verified
    revision.)"""

    if pr.get("merged") is not False:
        raise ReleaseError(
            f"PR #{pr.get('number')} is already merged — use the resume path (complete outstanding "
            "closures), not release preflight"
        )
    if pr.get("state") != "OPEN":
        raise ReleaseError(f"PR #{pr.get('number')} is not OPEN (state={pr.get('state')!r})")

    base = pr.get("base_ref")
    if base == main_branch and main_branch != integration_branch:
        raise ReleaseError(
            f"refusing to release: PR #{pr.get('number')} targets {main_branch!r} — never merge to main"
        )
    if base != integration_branch:
        raise ReleaseError(
            f"refusing to release: PR #{pr.get('number')} base {base!r} != integration branch "
            f"{integration_branch!r}"
        )

    blocker = merge_blocker(pr)
    if blocker:
        raise ReleaseError(blocker)

    if ci_conclusion == "unconfigured":
        no_ci = dia_envelope.no_ci_settings()
        try:
            if no_ci.get("enabled") is not True or not no_ci_evidence:
                raise dia_envelope.EnvelopeError(
                    "no required CI is configured, so release needs the explicit no-CI path: "
                    "enable required_ci.no_ci (a Product Owner decision) and post valid "
                    "`dia-no-ci` evidence for the current head"
                    if no_ci.get("enabled") is not True
                    else "no `dia-no-ci` evidence was supplied for the current head"
                )
            dia_envelope.check_no_ci_evidence(no_ci_evidence, pr.get("head_sha"), no_ci)
        except dia_envelope.EnvelopeError as exc:
            raise ReleaseError(
                f"refusing to release: no required CI is configured and required_ci.no_ci is not "
                f"satisfied: {exc}"
            ) from exc
    elif ci_conclusion != "success":
        raise ReleaseError(f"refusing to release: CI is {ci_conclusion!r}, not green")

    # Accept `Review` (the normal case) or `Ready to Merge` (a resume: a prior
    # release run already passed this gate and set the Feature Review->Ready
    # to Merge, then was interrupted before the merge landed — re-running must
    # re-validate the gate and proceed, not fail on its own prior write).
    # `Ready to Merge` is ONLY ever set by release after this gate passed, so
    # accepting it here does not weaken the "no unapproved scope change" check
    # (a pending scope-change sets the Feature `Blocked`, still rejected).
    if feature_status not in ("Review", "Ready to Merge"):
        raise ReleaseError(
            f"refusing to release: Feature Status is {feature_status!r}, not 'Review' (or 'Ready to "
            "Merge' on a resume) — an unapproved scope change or wrong lifecycle state blocks release"
        )

    if fa_required is False:  # only the trusted caller's `dia_r4.fa_required` (A11)
        pass
    elif acceptance_review is None:
        raise ReleaseError("refusing to release: no final-acceptance review is present")
    elif acceptance_review.get("reviewType") != "final-acceptance":
        raise ReleaseError(
            f"refusing to release: acceptance review type is {acceptance_review.get('reviewType')!r}, "
            "not 'final-acceptance'"
        )
    elif acceptance_review.get("verdict") != "pass":
        raise ReleaseError(
            f"refusing to release: final-acceptance verdict is {acceptance_review.get('verdict')!r}, "
            "not 'pass'"
        )
    elif acceptance_review.get("reviewedRevision") != pr.get("head_sha"):
        raise ReleaseError(
            f"refusing to release: final-acceptance is stale — reviewed head "
            f"{acceptance_review.get('reviewedRevision')!r} != current PR head {pr.get('head_sha')!r} "
            "(the head moved after acceptance)"
        )

    # No Feature content changed since Verify (#443, NR-6).
    if not _SHA40_RE.match(str(verified_revision or "")):
        raise ReleaseError(
            "refusing to release: no verified revision is bound — "
            f"{verification_record_path(feature)} must record a 40-hex "
            f"`{VERIFIED_REVISION_KEY}:`, got {verified_revision!r}. Run Verify."
        )
    if not isinstance(changed_since_verified, (list, tuple)):
        raise ReleaseError(
            "refusing to release: the changed-path set since the verified revision was not "
            f"supplied (got {changed_since_verified!r}); an unobserved change set is never "
            "treated as empty"
        )
    allowed = verification_record_path(feature)
    substantive = sorted(
        {str(path).replace("\\", "/").strip() for path in changed_since_verified}
        - {allowed, ""}
    )
    if substantive:
        raise ReleaseError(
            f"refusing to release: {len(substantive)} path(s) changed since the verified "
            f"revision {verified_revision} — {substantive}. Only {allowed} (the record "
            "Verify itself commits) may move after verification; anything else is Feature "
            "content that was never verified, so Verify must run again."
        )


def merge_already_done(pr: dict) -> bool:
    """True if the PR is already merged — the `release` skill then skips
    preflight+merge and completes only outstanding closures (resume)."""
    return pr.get("merged") is True


# ---------------------------------------------------------------------------
# Draft -> ready -> merge (spec §2.6, §12).
#
# The Feature PR is created as a Draft (`implement`). The real merge therefore
# needs `dia_gh.mark_pr_ready(pr)` after the gate passes and BEFORE
# `dia_gh.squash_merge(pr)`, then a fresh re-read that re-confirms the PR is
# still safe to merge (nothing raced it back to Draft / a wrong base / merged
# / closed in the window). On a resume where the PR is already non-Draft, the
# ready transition is skipped.
# ---------------------------------------------------------------------------

def pr_needs_ready(pr: dict) -> bool:
    """True if the PR is still a Draft and must be marked ready before merge.
    False on a resume where it is already non-Draft (skip the redundant
    transition)."""
    return pr.get("is_draft") is True


def merge_blocker(pr: dict) -> str | None:
    """The reason a PR must not be marked ready or merged because of GitHub's
    mergeability, or None when it may proceed. Pure; reads `pr["mergeable"]`
    (`dia_gh.read_pr`). Only a conflict is the defect: GitHub starts no
    pull-request CI for a PR it cannot merge. An unknown or absent value fails
    closed. `merge_state` (BEHIND, BLOCKED, UNSTABLE, ...) is deliberately not
    refused: UNSTABLE is a healthy PR whose checks are running, and BLOCKED can
    be a rule waiting for checks."""
    state = pr.get("state")
    if state is not None and state != "OPEN":
        return f"PR #{pr.get('number')} is {state}, not open; mergeability does not apply"
    mergeable = pr.get("mergeable")
    if mergeable == "CONFLICTING":
        base = pr.get("base_ref")
        return (
            f"PR #{pr.get('number')} conflicts with {base!r}; GitHub starts no pull-request CI "
            f"for a PR it cannot merge. Merge {base!r} into the Feature branch, re-run the "
            "affected close tests, record a `verify push` and re-verify (the base is never "
            "merged automatically)"
        )
    if mergeable != "MERGEABLE":
        return (
            f"PR #{pr.get('number')} mergeability has not been computed "
            f"(mergeable={mergeable!r}); re-read it, never treat it as mergeable"
        )
    return None


def assert_pr_mergeable_after_ready(pr: dict, *, main_branch: str, integration_branch: str) -> None:
    """Re-validate the PR re-read AFTER `mark_pr_ready` (or after finding it
    already non-Draft on resume), immediately before `squash_merge`. Fails
    closed unless it is OPEN, unmerged, no longer a Draft, and based on the
    integration branch (never `main`), and GitHub can merge it (`merge_blocker`)."""
    if pr.get("merged") is not False:
        raise ReleaseError(f"PR #{pr.get('number')} became merged before squash-merge — aborting")
    if pr.get("state") != "OPEN":
        raise ReleaseError(f"PR #{pr.get('number')} is not OPEN after mark-ready (state={pr.get('state')!r})")
    if pr.get("is_draft") is not False:
        raise ReleaseError(f"PR #{pr.get('number')} is still a Draft after mark-ready — refusing to merge")
    base = pr.get("base_ref")
    if base == main_branch and main_branch != integration_branch:
        raise ReleaseError(f"PR #{pr.get('number')} targets {main_branch!r} — never merge to main")
    if base != integration_branch:
        raise ReleaseError(
            f"PR #{pr.get('number')} base {base!r} != integration branch {integration_branch!r}"
        )
    blocker = merge_blocker(pr)
    if blocker:
        raise ReleaseError(blocker)


# ---------------------------------------------------------------------------
# Post-merge closure — real boundary (spec §2.6): Project Status and the
# GitHub issue OPEN/CLOSED state are SEPARATE durable facts. A Status of
# `Done` never implies the issue was actually closed, so every closure
# decision is driven by BOTH facts read live. Children close first (Review->
# Done then close), the Feature closes LAST (Ready to Merge->Done then close),
# and every step is individually resumable.
# ---------------------------------------------------------------------------

_NOT_A_START = frozenset({"skipped", "cancelled", "None"})



def ci_basis_label(ci_conclusion: str) -> str:
    """How release/closure text describes the CI basis. Only real CI is "CI success"; the no-CI
    path is labelled as what it is and never as CI."""
    if ci_conclusion == "success":
        return "CI success"
    if ci_conclusion == "unconfigured":
        return dia_envelope.NO_CI_LABEL
    return f"CI {ci_conclusion}"


def ready_ci_state(report: dict, no_ci: dict | None = None) -> dict:
    """Did the ready-time CI start? Pure, over a `ci_conclusion_report` result.

    A required workflow has started when its verdict is `pending`, `success`, or
    `failure` with an authoritative run in which at least one job outcome is not
    `skipped`, `cancelled` or `None` (outcomes are text, so an unset one reads
    "None"): CI ran and is red, which is a CI result and not a lost start. Every
    other case, including an unreadable report, is not started (fail closed).
    It reads only fields `select_ci_verdict` emits, so it cannot disagree with
    Release about what counts as proof.

    With no required workflow (`conclusion == "unconfigured"`) nothing can start: the state is
    started only when `no_ci` (`DiaGh.no_ci_evidence`) is valid, and says so as no-CI
    verification, not CI.
    """
    if isinstance(report, dict) and report.get("conclusion") == "unconfigured":
        valid = isinstance(no_ci, dict) and no_ci.get("valid") is True
        reason = (
            dia_envelope.NO_CI_LABEL
            if valid
            else "no required CI is configured; required_ci.no_ci is not satisfied"
            + (f" ({no_ci.get('reason')})" if isinstance(no_ci, dict) and no_ci.get("reason") else "")
        )
        return {"started": valid, "workflows": {"no-CI": {"started": valid, "reason": reason}}}
    workflows = {}
    raw = report.get("workflows") if isinstance(report, dict) else None
    for name, wf in (raw if isinstance(raw, dict) else {}).items():
        wf = wf if isinstance(wf, dict) else {}
        verdict = wf.get("verdict")
        auth = wf.get("authoritative")
        jobs = auth.get("jobs") if isinstance(auth, dict) else None
        jobs = jobs if isinstance(jobs, dict) else {}
        if verdict in ("pending", "success"):
            started, reason = True, f"{name}: {verdict}"
        elif verdict == "failure" and any(str(v) not in _NOT_A_START for v in jobs.values()):
            started, reason = True, f"{name}: failure with jobs that ran"
        else:
            outcomes = ", ".join(f"{j}={v}" for j, v in jobs.items()) or "no authoritative run"
            detail = f" ({wf.get('reason')})" if wf.get("reason") else ""
            started = False
            reason = f"{name}: not started, verdict {verdict}{detail}; job outcomes: {outcomes}"
        workflows[name] = {"started": started, "reason": reason}
    return {
        "started": bool(workflows) and all(w["started"] for w in workflows.values()),
        "workflows": workflows,
    }


def confirm_ready_ci(
    client,
    pr_number: int,
    *,
    window_s: float = 90.0,
    poll_s: float = 10.0,
    toggles: int = 2,
    gap_s: float = 20.0,
    sleep=time.sleep,
    clock=time.monotonic,
) -> dict:
    """After Verify marks a PR ready, confirm the required CI started at the exact
    head, recovering a lost start in a bounded way. It does not wait for the run
    to finish.

    `client` is duck-typed (never a `DiaGh` import): `ci_conclusion_report(pr)`,
    `read_pr(pr)` (`head_sha`), `mark_pr_draft(pr)`, `mark_pr_ready(pr)`.
    Each window polls up to `int(window_s // poll_s) + 1` times, `poll_s` apart
    (bounded by that count and by `clock`, so a stuck clock still ends). If no
    window sees every required workflow started, and fewer than `toggles`
    recoveries were made, it returns the PR to draft, sleeps `gap_s`, marks it
    ready and polls a fresh window. Total wait is at most
    `(toggles + 1) * window_s + toggles * gap_s` (310 s at the defaults). The head
    is read at the start and checked unchanged before each toggle; a moved head
    stops. Returns `{"started", "toggles", "head", "workflows": {name: reason}}`
    (plus `"reason"` on a moved head); when `started` is False Verify stops and
    reports, and never reports the Feature as verified-and-ready.

    What the tests cannot show: GitHub's same-second race is not reproducible
    locally and its mechanism is not established. On #1072 the ready-time runs
    were cancelled or skipped; on #1158 and #1079, with a few seconds between the
    push and the ready, they started normally. The recovery is designed from what
    was observed (a draft/ready toggle with a gap fixed #1072). If it does not
    recover a real case, Verify stops and reports instead of looping.
    """
    if poll_s <= 0 or window_s < 0 or toggles < 0 or gap_s < 0:
        raise ValueError("poll_s must be > 0; window_s, toggles and gap_s must be >= 0")
    head = client.read_pr(pr_number)["head_sha"]
    polls = int(window_s // poll_s) + 1
    made = 0
    state: dict = {"workflows": {}}
    while True:
        deadline = clock() + window_s
        for i in range(polls):
            report = client.ci_conclusion_report(pr_number)
            if isinstance(report, dict) and report.get("conclusion") == "unconfigured":
                # No CI exists to start, so there is nothing to wait for or toggle.
                state = ready_ci_state(report, client.no_ci_evidence(pr_number))
                return {"started": state["started"], "toggles": made, "head": head,
                        "workflows": {n: w["reason"] for n, w in state["workflows"].items()}}
            state = ready_ci_state(report)
            if state["started"]:
                return {"started": True, "toggles": made, "head": head,
                        "workflows": {n: w["reason"] for n, w in state["workflows"].items()}}
            if i == polls - 1 or clock() + poll_s > deadline:
                break
            sleep(poll_s)
        reasons = {n: w["reason"] for n, w in state["workflows"].items()}
        if made >= toggles:
            return {"started": False, "toggles": made, "head": head, "workflows": reasons}
        live = client.read_pr(pr_number)["head_sha"]
        if live != head:
            return {"started": False, "toggles": made, "head": head, "workflows": reasons,
                    "reason": f"the PR head moved from {head} to {live}; not toggling"}
        client.mark_pr_draft(pr_number)
        sleep(gap_s)
        client.mark_pr_ready(pr_number)
        made += 1


def assemble_closure_snapshot(client, feature_number: int) -> dict:
    """Read the real post-merge closure facts from the DiaGh boundary:
    `{"children": [{number, status, issue_state}, ...], "feature": {status,
    issue_state}}`. Child identity + OPEN/CLOSED `issue_state` come from
    `list_sub_issue_states`; each child's Project `status` from
    `read_field_value(child, "Status")`; the Feature's OPEN/CLOSED state from
    `read_issue(feature)["state"]`; the Feature's Project `status` from
    `read_field_value(feature, "Status")`."""
    children = []
    for s in client.list_sub_issue_states(feature_number):
        n = s["number"]
        children.append({
            "number": n,
            "status": client.read_field_value(n, "Status"),
            "issue_state": s["state"],
        })
    feature_issue = client.read_issue(feature_number)
    return {
        "children": children,
        "feature": {
            "status": client.read_field_value(feature_number, "Status"),
            "issue_state": feature_issue.get("state"),
        },
    }


def _closure_action(kind: str, number: int, status: str, issue_state: str, ready_from: str) -> dict | None:
    """Shared child/Feature closure decision from (Status, issue_state).

    `ready_from` is the Status a not-yet-closed item is expected to be at
    (`Review` for a child, `Ready to Merge` for the Feature). Returns
    `{number, set_done: bool, close: bool}` for an item needing action, or
    None for one already fully closed (`Done` + `CLOSED`). Fails closed on any
    inconsistent combination."""
    if status == ready_from and issue_state == "OPEN":
        return {"number": number, "set_done": True, "close": True}   # normal: Status then close
    if status == "Done" and issue_state == "OPEN":
        return {"number": number, "set_done": False, "close": True}  # resume: Status written, close interrupted
    if status == "Done" and issue_state == "CLOSED":
        return None                                                  # already fully closed
    raise ReleaseError(
        f"{kind} #{number} has an inconsistent post-merge state (Status={status!r}, "
        f"issue={issue_state!r}) — expected {ready_from!r}+OPEN, Done+OPEN, or Done+CLOSED; failing closed"
    )


def plan_child_closures(children: list[dict]) -> list[dict]:
    """Return the ordered (ascending by number) list of closure actions for
    the children that still need action; children already `Done`+`CLOSED` are
    skipped. Every child must be `Review`+OPEN, `Done`+OPEN, or `Done`+CLOSED —
    anything else (e.g. `Review`+CLOSED) fails closed."""
    actions = []
    for c in sorted(children, key=lambda c: c["number"]):
        action = _closure_action("child", c["number"], c["status"], c["issue_state"], "Review")
        if action is not None:
            actions.append(action)
    return actions


def all_children_closed(children: list[dict]) -> bool:
    """True only when EVERY child is `Done` AND `CLOSED` — the gate that must
    hold before any Feature closure action (the Feature is closed last)."""
    return all(c["status"] == "Done" and c["issue_state"] == "CLOSED" for c in children)


def plan_feature_closure(feature_status: str, feature_issue_state: str) -> dict | None:
    """Return the Feature closure action `{set_done, close}` from its live
    (Status, issue_state), or None if already fully closed. `Ready to Merge`+
    OPEN -> Status then close; `Done`+OPEN -> close only (resume); `Done`+
    CLOSED -> None; anything else fails closed. The caller must have confirmed
    `all_children_closed` first."""
    action = _closure_action("Feature", 0, feature_status, feature_issue_state, "Ready to Merge")
    if action is None:
        return None
    return {"set_done": action["set_done"], "close": action["close"]}


# ---------------------------------------------------------------------------
# External obligations (#710 EXT, AR12). `verify` lists every row of the
# Release-1 convergence record that the Feature owns (`EXT-<feature>-<k>`) under
# *External obligations* in `verification.md`, and `release` repeats them in its
# closure summary. Read only: nothing here resolves an obligation.
# ---------------------------------------------------------------------------


def _cells(line: str) -> list[str]:
    body = line.strip()[1:]
    if body.endswith("|"):
        body = body[:-1]
    return [cell.strip() for cell in body.split("|")]


def enumerate_external_obligations(convergence_text: str, feature) -> list[dict]:
    """The convergence record's external-obligation rows owned by `feature`, in
    order, each as `{header: cell}` of its own table (the `Id` cell unwrapped)."""
    own = re.compile(rf"^EXT-{re.escape(str(feature))}-\d+$")
    rows: list[dict] = []
    header: list[str] | None = None
    previous = ""
    for line in (convergence_text or "").splitlines():
        stripped = line.strip()
        if not stripped.startswith("|"):
            header, previous = None, ""
            continue
        cells = _cells(stripped)
        if all(re.fullmatch(r":?-{3,}:?", c) for c in cells if c) and previous:
            header = _cells(previous)
        elif header is not None:
            ident = cells[0].strip("`* ")
            if own.match(ident):
                row = dict(zip(header, cells, strict=False))
                row[header[0]] = ident
                rows.append(row)
        previous = stripped
    return rows
