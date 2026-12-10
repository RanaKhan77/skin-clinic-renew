---
name: release
description: >-
  Releases an accepted Feature after explicit in-session human merge
  authorization: re-reads the live PR head, runs the pre-merge readiness gate
  (no-main / integration-base, CI green at the ready head, final-acceptance
  PASS bound to the current head when required, Feature at Review; a
  still-draft PR is marked ready and the release stops as pending),
  squash-merges, then closes child tasks
  (Review->Done) and the Feature last (Ready to Merge->Done), and posts one
  closure summary. Idempotent/resumable if interrupted after merge. Use for
  "Release Feature #N".
disable-model-invocation: true
---

# Release

Authoritative source: `Docs/governance/dia-workflow-lean-technical-spec.md` §2.6, §5-§7, §9, §12; kernel A10, A11 and the r5 operating page `skills/_shared/r4-operating-mode.md`.
`<feature_docs_dir>` is a key of `scripts/governance/dia-workflow-config.json` (default `Docs/features`).
Proportionality (NR-12 / NR-13): follow `skills/_shared/proportionality.md`.
Assess the committed outcome, UX and required safety/correctness; do not
demand unapproved governance, maturity, edge-case or scaling work.

## Trigger

- `Release Feature #N`, **with the human's explicit in-session merge
  authorization** — which is itself the human acceptance + merge decision
  (§7). Without that in-session authorization, do not proceed; a ChatGPT
  `verdict` or a native `APPROVED` review is never authorization.

## Inputs

- The Feature issue number `N`.
- The explicit in-session human `Release` authorization (see Trigger).

## Preconditions

- The human's in-session `Release` authorization is present (it is the
  acceptance + merge decision, §7).
- A single Feature PR exists for the Feature's head branch.
- Everything else machine-checkable (PR OPEN/unmerged, integration base, CI
  green, Feature at `Review`, final-acceptance PASS bound to the current
  head) is enforced by the pre-merge gate in Operations — the skill never
  merges before that gate passes.

## Operations

### Resume check (idempotent)

1. Find the Feature PR (`dia_gh.find_feature_pr(head_branch)`) and read it
   (`dia_gh.read_pr(pr)`). If `dia_release.merge_already_done(pr)` is `True`,
   **skip preflight and merge** and go straight to Closures (below) —
   completing only outstanding closures. This makes an interrupted release
   safe to re-run.

### Pre-merge readiness gate (only when not already merged)

2. Re-read the live PR head (`pr = dia_gh.read_pr_settled(pr)` immediately
   before deciding, so the head SHA is current and GitHub's mergeability is
   computed). If `dia_release.merge_blocker(pr)` returns a reason (the PR is
   `CONFLICTING` with the base, or its mergeability is still not computed),
   stop before any status write, ready transition or merge, and report it: the
   base must be merged into the Feature branch and the affected verification
   re-run (never merged automatically).
3. **The Verify binding (#443, NR-6).** Read
   `<feature_docs_dir>/<id>/verification.md` at the live PR head and take
   `verified_revision = dia_release.extract_verified_revision(text)`. `None`
   means Verify never recorded a revision: stop, and the answer is to run
   `Verify Feature #N`, not to supply a substitute. Then compute the changed-path set over the
   real range: `git diff --name-only <verified_revision>..<live PR head SHA>`.
   The Feature mode (`dia_definition.extract_dia_mode(<issue body>)`) changes
   nothing here: every Feature binds its verified revision, and a
   `DefinitionError` (a malformed or unrecognised marker) stops the release.
3a. **Readiness ordering (A10, PRD C6).** If `dia_release.pr_needs_ready(pr)`
   (the PR is still a draft, for example after an interrupted Verify), mark it
   ready with `dia_gh.mark_pr_ready(pr)` and the release stops as `pending`:
   readiness starts the mandatory exact-head CI, and a draft run whose jobs
   were skipped never counts. Report the PR head and re-run `Release Feature
   #N` once that CI has finished. Nothing else is decided on this run, and the
   gate below is unchanged.
4. Read CI — `report = dia_gh.ci_conclusion_report(pr)` and
   `ci_conclusion = report["conclusion"]` (the same verdict
   `dia_gh.ci_conclusion(pr)` returns) — the live Feature Status
   (`dia_gh.read_field_value(N, "Status")`), and the newest valid
   final-acceptance review:
   `comments = dia_gh.list_issue_comments(N)`;
   `review, _ = dia_envelope.select_authoritative_review(comments, repository, N, "final-acceptance")`.
   - `GateError('missing')` → stop: "final-acceptance absent" (when Final
     Acceptance is required, step 5).
   - `EnvelopeError` → stop: "final-acceptance malformed".

   CI is the job-level, exact-head proof (K4): every required job succeeded in
   the authoritative run at the live PR head, started by readiness or by the
   latest change to the ready PR; a heavy run already at that head from an
   intentional intermediate proof stays authoritative. Release runs no local
   replay of the test corpus; a head without that remote proof is refused. Keep
   `report`'s per-workflow diagnostics for the closure summary.

   **No required CI configured (`ci_conclusion == "unconfigured"`).** An empty
   required-CI list never authorises anything. Only when the project has
   explicitly enabled `required_ci.no_ci` (a Product Owner decision) does ONE
   `dia-no-ci` PR comment for the exact head stand in: it names the actual
   verifier, the checks and results, and carries the Product Owner's attestation
   `independentOfImplementation: true` with `attestedBy` equal to the comment
   author, who must be a login in `human_owner_github_logins` (the closed schema
   of `dia_envelope`). Account membership does not by itself prove independence
   (a login can be shared): the Product Owner's attestation that the verification
   was independent of the implementation does, and without genuine independent
   verification the release is blocked. The engine verifies that the attestation is present and made by an authorized human owner; it cannot independently prove that the named verifier was independent of the implementer. Read it with
   `no_ci = client.no_ci_evidence(<PR>)` and pass
   `no_ci_evidence=no_ci["evidence"] if no_ci["valid"] else None` to
   `assert_release_preflight` below. It is never labelled CI success
   (`dia_release.ci_basis_label(ci_conclusion)` gives the label to quote), and it
   never substitutes for configured required CI that failed, was skipped, is
   pending or did not run: with any required workflow configured the evidence is
   ignored. Standard, Selective/Direct and Micro use this same rule.
5. Call
   `dia_release.assert_release_preflight(pr, ci_conclusion, review, feature_status, main_branch=..., integration_branch=..., feature=N, verified_revision=verified_revision, changed_since_verified=<that list>, fa_required=dia_r4.fa_required(<any task resolved high-risk>, <task count>), no_ci_evidence=<as above, or omit>)`.
   It fails closed unless: the PR is OPEN and unmerged; `base_ref` is **not**
   `main` and **is** the integration branch; CI is green; the Feature is at
   `Review` (or `Ready to Merge` on a resume); when Final Acceptance is
   required (A11: High-Risk, or more than one task; anything but an explicit
   False keeps it required) the final-acceptance `verdict` is `pass` bound to
   the **current** PR head SHA (a moved head ⇒ stale ⇒ stop); **and no Feature
   content changed since Verify** — the changed-path set is empty, or its only
   entry is `<feature_docs_dir>/<id>/verification.md`. Stop and report on any
   `ReleaseError`. A change landing after Verify requires `Verify Feature #N`
   again. There is no override and no bypass label.
5a. **External obligations by stage (#710 r7, OBL).** Read the obligations
   `verification.md` lists at the live PR head:
   `dia_release.enumerate_external_obligations(<verification.md text>, N)`, and
   read each row's stage and status from its `Blocks` and `Evidence / status`
   cells. Stop when any obligation whose `Blocks` is `merge` or
   `implementation` has a status that does not begin with `met:`. A
   `deployment`, `distribution` or `none` obligation never blocks the merge,
   Feature completion or Release (#690 PC-2, D6.7).

### Merge (only after the gate passes)

6. Set Feature **Review → Ready to Merge**
   (`dia_gh.set_status(N, "Review", "Ready to Merge")`) — **only if the live
   Feature Status is still `Review`**. If it is already `Ready to Merge` (a
   resume after this write but before the merge landed), skip this step; the
   gate already re-validated everything.
7. **Re-confirm the PR is mergeable.** Re-read the PR
   (`dia_gh.read_pr_settled(pr)`) and call
   `dia_release.assert_pr_mergeable_after_ready(pr, main_branch=..., integration_branch=...)`
   — it fails closed unless the re-read PR is OPEN, unmerged, **not a Draft**,
   on the integration branch (never `main`), and not conflicting (its
   mergeability computed, `dia_release.merge_blocker`). A PR converted back to draft
   since step 3a stops here; the next run marks it ready again and stops as
   `pending`.
8. **Squash-merge** via `dia_gh.squash_merge(pr)` — which itself re-reads the
   PR base and refuses any base ≠ `integration_branch` (and `main`). This is
   the single real merge; it happens only here, only after every gate passed,
   and with the human's in-session authorization.

### Closures (post-merge only; children first, Feature last)

Only the merge above (or an already-merged PR detected in the Resume check)
gets here — **no closure action is ever produced before the PR is confirmed
merged.**

9. **Read the real closure facts fresh** — whether this was reached after a
   new merge or an already-merged resume, do **not** reuse any pre-merge
   variable. Call `snap = dia_release.assemble_closure_snapshot(client, N)`,
   which reads, live: each child's OPEN/CLOSED issue state
   (`dia_gh.list_sub_issue_states(N)`) **and** its Project Status
   (`dia_gh.read_field_value(child, "Status")`), plus the Feature's OPEN/
   CLOSED issue state (`dia_gh.read_issue(N)["state"]`) and Project Status
   (`dia_gh.read_field_value(N, "Status")`). Project Status `Done` never
   implies the issue was actually closed — both facts are always checked.
10. **Children first.** For each action in
   `dia_release.plan_child_closures(snap["children"])` (ascending): if
   `set_done`, set **Review → Done** (`dia_gh.set_status(child, "Review", "Done")`);
   if `close`, `dia_gh.close_issue(child)`. (`Review`+OPEN → both; `Done`+OPEN
   → close only, recovering an interruption after the Status write; `Done`+
   CLOSED → skipped; anything else fails closed.)
11. **Confirm every child is fully closed before touching the Feature.**
    Re-assemble (`snap = dia_release.assemble_closure_snapshot(client, N)`)
    and require `dia_release.all_children_closed(snap["children"])`. If not,
    stop — the Feature is closed **last**, only after every child is `Done`
    **and** `CLOSED`.
12. **Feature last.** Compute
    `action = dia_release.plan_feature_closure(snap["feature"]["status"], snap["feature"]["issue_state"])`.
    If not `None`: if `set_done`, set **Ready to Merge → Done**
    (`dia_gh.set_status(N, "Ready to Merge", "Done")`); if `close`,
    `dia_gh.close_issue(N)`. (`Ready to Merge`+OPEN → both; `Done`+OPEN →
    close only on resume; `Done`+CLOSED → nothing; anything else fails closed.)
13. Post **one** concise closure summary comment on the Feature
    (`dia_gh.comment_on_issue(N, ...)`): the merge commit, the closed tasks,
    the final state, the CI diagnostics from step 4 (each workflow's
    authoritative run id, `created_at`, `run_attempt` and job conclusions, and
    the runs it superseded or ignored; or, with no CI configured, the label
    `dia_release.ci_basis_label(ci_conclusion)` and the `dia-no-ci` verifier
    and checks, never the words "CI success"), and every external obligation
    `verification.md` lists (#710 EXT), each printed with its stage (`Blocks`)
    and status; `deployment` and `distribution` obligations are labelled
    **carried, not satisfied** — Release authorises the merge only (#710 r7,
    OBL).

## Outputs

- The squash-merge commit on `integration_branch`.
- Child task closures (Review→Done + closed) then the Feature closure.
- One closure-summary comment.

## Stop conditions

- The PR is still a draft: it is marked ready and the release stops as
  `pending` (step 3a); re-run once the exact-head CI has finished.
- The PR head moved after authorization (final-acceptance now stale).
- The PR is `CONFLICTING` with the base, or its mergeability is not computed
  after `read_pr_settled` (`dia_release.merge_blocker`, steps 2 and 7): merge
  the base into the Feature branch and re-verify; never merged automatically.
- CI is not green at the exact head, or no CI is configured and valid
  `dia-no-ci` evidence for the head is absent (or `required_ci.no_ci` is not
  enabled).
- The final-acceptance review is absent (when required), malformed, or not a
  `pass`.
- An unmet external obligation: an obligation listed in `verification.md`
  whose `Blocks` is `merge` or `implementation` and whose status is not
  `met:` (step 5a, #710 r7 OBL).
- `base_ref` is `main` or any non-integration branch (never merge to `main`).
- The Feature is not at `Review` (an unapproved scope change / wrong state).
- `<feature_docs_dir>/<id>/verification.md` records no `verifiedRevision`, or
  something other than that file changed between it and the live PR head — the
  Feature was not verified as it now stands. Run `Verify Feature #N`.
- The Feature's `dia-mode` marker is malformed or unrecognised
  (`DefinitionError`) — an unresolvable mode is refused, never defaulted.
- The re-read PR is a Draft (or wrong base / closed / merged) at the merge
  step (`assert_pr_mergeable_after_ready` fails closed).
- A post-merge child or the Feature is in an inconsistent (Status, issue-
  state) combination (`plan_child_closures` / `plan_feature_closure` fail
  closed), or a child is not fully closed when the Feature closure is reached
  (`all_children_closed` is `False`).

## Resumability

- Idempotent, at every step: a re-run after an interrupted release detects the
  already-merged PR (`merge_already_done`), skips preflight and merge, and —
  reading Project Status **and** issue OPEN/CLOSED state fresh from the
  boundary — completes only the outstanding closures. A child or Feature that
  had its Status set to `Done` but was never closed (interrupted mid-step) is
  recovered by closing it (no redundant Status write); one already `Done` +
  `CLOSED` is skipped. No always-on runner.

## Status effects

- Feature: **Review → Ready to Merge** (pre-merge), **Ready to Merge → Done**
  (post-merge, closed last).
- Task: **Review → Done** (post-merge only, then closed). **No task or the
  Feature is ever set Done or closed before the squash-merge lands.**
