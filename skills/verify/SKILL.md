---
name: verify
description: >-
  Closes a Feature under the r5 workflow: checks the Feature head is the one
  the coordinator last pushed, runs Feature-close integration when it is
  required, writes the per-AC checklist and one findings-triage comment,
  updates canonical documents a Feature changed, reports estimate against
  actual from the ledger, records the verified revision, and, last, marks the
  PR ready so the mandatory exact-head CI starts. In-scope gaps are repaired
  through the shared implementation-repair procedure; out-of-scope ones stop
  for the human. Writes no Status. Use for "Verify Feature #N".
disable-model-invocation: true
---

# Verify

Authoritative source: `Docs/governance/dia-engineering-workflow-kernel.md` A9, A11, A13 and the r5 operating page `skills/_shared/r4-operating-mode.md`.
`<feature_docs_dir>` below is a key of `scripts/governance/dia-workflow-config.json` (default `Docs/features`).
Proportionality (NR-12 / NR-13): follow `skills/_shared/proportionality.md`.
Test the approved Feature and its meaningful safety properties; run broad
checks once at the boundary; Verify creates no new Product scope or maturity
requirement.

## Trigger

- `Verify Feature #N`.

## Inputs

- The Feature issue number `N`.

## Preconditions

- Every child task is at `Review`: `dia_implement.assemble_task_graph(client,
  N)` and `dia_implement.feature_is_complete(tasks)`. Otherwise stop; there is
  nothing to verify yet.
- **Mode.** Resolve it with `dia_definition.extract_dia_mode(<issue body>)` and
  `dia_implement.is_release_derived_mode(dia_mode)`. It selects the checklist
  row source in step 3 and nothing else.

## Operations

1. **Feature-head check (PRD L7, tech spec §6).** Fetch the Feature branch and
   read its live head. It must equal the last head the coordinator itself
   pushed. Integration, ledger and Verify commits follow one another, and every
   coordinator push is recorded in the hand table of
   `<feature_docs_dir>/<id>/ledger.md`: `implement` records each integration head,
   and Verify records each head it pushes (**Recording Verify's pushes**,
   below). Take the last recorded coordinator push, an integration head or a
   `verify push`, whichever is newer, and run `git diff --name-only <last
   recorded coordinator push>..<live head>`: it may list only
   `<feature_docs_dir>/<id>/ledger.md` and Verify's own last commit,
   `<feature_docs_dir>/<id>/verification.md` (step 9, bound by `verifiedRevision`).
   Anything else is an unattributed Feature-branch change: stop and report. So
   a Verify re-run passes this check after its own earlier pushes. This is the
   one head check Verify makes; the release preflight covers anything after
   `verifiedRevision`.
2. **Feature-close integration (A9.1), only when required.** It runs when
   `dia_r4.close_required(high_risk, ran_parallel,
   dia_ci_select.marked_services(<Feature diff paths>, root=<Feature worktree>),
   journeys_listed, proof_plan_names_heavy)` holds, which is when any one of
   these is true: `high_risk` is anything but an explicit False (High-Risk, or
   a risk that was not resolved); a task ran in parallel; the Feature diff
   changes a component (a `components` or `component_roots` entry of
   `ci_selection` in `dia-workflow-config.json`) that holds any integration
   test (a file matching `ci_selection.integration.file_globs` whose text
   matches `integration.pattern`), so `marked_services` is non-empty whether or
   not the changed files are tests; the approved proof plan lists journeys; or it names heavy
   proofs. Otherwise it is skipped. Compute the `dia_ci_select.close(<Feature
   diff paths>, root=<Feature worktree>)` set as the outer bound; its output
   lists the selected `components` and the configured `commands` to run, and
   when it fails closed (an unknown path or the full set) it lists every
   component's full command. Within it, run once at the Feature head, each
   component with its configured command, only the
   minimum necessary tests of kernel A9.1: cite still-valid task-stage evidence
   (focused tests, the K2 review) on unchanged files instead of re-running it;
   run the integration-marked tests bearing on the changed code, which the
   exact-head CI excludes; for High-Risk, add each security or integration test
   for a named risk; for parallel tasks, test the shared integration seams, not
   the whole component tree; state CI-dependent evidence as pending, never as
   proven; a docs-only Feature needs no local close tests. Always run the
   journeys and heavy proofs the approved proof plan names. Record in
   `verification.md` what ran, what was cited as reused, what is left to the
   exact-head CI and, for High-Risk, the named risk behind each added test.
   After a fix, re-run only the files the fix touched. Verify never
   re-runs the remote corpus; the mandatory exact-head CI at readiness (step 9)
   is that proof.
3. **Per-AC checklist.** Write `<feature_docs_dir>/<id>/verification.md` from
   `Docs/templates/verification.md`: one row per approved acceptance criterion
   of `<feature_docs_dir>/<id>/PRD.md` at the scope SHA, each ending as
   **satisfied** (citing the test, commit or CI evidence) or **PO-waived**
   (citing the Product Owner comment). An approved AC is never carried to an
   issue. **Release-derived Features (FR-14).** A Release-derived Feature has no
   Feature-local `PRD.md`, and its absence is correct rather than a gap. The
   rows come from the approved derived profile at
   `<feature_docs_dir>/<id>/tech-spec.md` instead, through the existing parsers:
   `dia_definition.extract_dia_derived(profile_text)` (one row per consumed
   identifier in the binding's `implements` map) and
   `dia_definition.split_profile_sections(profile_text)` (one row per **Must
   include** item and one regression row per **Must not change** item), with
   upstream authority read only at the bound epoch
   (`dia_definition.read_authority_at_epoch(repo_root, binding, path)`), never
   at the repository tip (FR-17). A Feature with no `dia-mode` marker keeps the
   `PRD.md` row source (FR-18).
4. **Gaps.** An in-scope gap (work the approved PRD or spec already requires)
   is repaired through `skills/_shared/implementation-repair.md`. Verify holds
   no reservation, so the attempts per gap are counted in memory for this
   verification run with `dia_implement.CorrectionBudget`. The repair runs
   directly; it does not model-invoke the disabled `implement` skill. An out-of-scope or contradictory gap stops for
   human approval through `skills/_shared/scope-change.md`.
5. **Findings triage (A9.3).** Assemble every non-trigger finding from every
   review round of every task mechanically from the task issues'
   `dia-task-review` comments (`dia_envelope.parse_task_review`). Post **one**
   triage comment on the Feature giving each one exactly one disposition:
   **fixed** (an in-scope defect; cite the commit), **carried to an issue**
   (cite it; never for an approved AC) or **noted** (no defect). Improvements
   always go to an issue. Anything that would waive an AC, an approved behaviour
   or a security or data-access property goes to the Product Owner as a waiver:
   `accepted` exists only with a human author (K5), and Verify never posts it.
   No per-finding comments, ids or records.
6. **Canonical documents.** Reread the four canonical documents configured under `canonical_documents` in `dia-workflow-config.json`
   against what the Feature implemented, and commit an update to each one whose
   content the Feature genuinely changed; leave the others alone and say so.
   `validate_workflow.py` check 14 fails CI on any live `inv#N` citation that is
   not defined in the configured invariants document (`canonical_documents` in `dia-workflow-config.json`).
7. **External obligations.** If the project keeps an obligations record, read it
   at the Feature head and take
   `dia_release.enumerate_external_obligations(ledger_text, N)`, plus the
   Feature's own Estimate rows
   (`dia_definition.external_obligation_rows(<tech-spec.md text>)`). List each
   obligation once in `verification.md` under **External obligations**, as
   `| Id | Obligation | Owner | Required before | Evidence / status | Blocks |`.
   A spec-defined obligation with no ledger row, or an `implementation`
   obligation still `open`, is an in-scope traceability gap (step 4). Verify records an
   obligation; it never resolves or waives one.
8. **Estimate against actual (PRD E2), never a gate.** Refresh the ledger's
   machine section with `py scripts/governance/dia_profile.py ledger --feature
   N --pr <Feature PR>` and commit it; an unreadable figure stays
   `unavailable`. Then write an **Estimate against actual** section in
   `verification.md`, from the ledger only, per task and for the Feature:
   agent compute against compute (the approved agent-compute P50/P90 against
   the summed agent durations) and elapsed against elapsed (the approved
   elapsed P50/P90 against lane start to integration, Product Owner waiting
   shown separately). Never compare one with the other: a gap between wall time
   and compute is labelled overlap or waiting, never estimation error.
9. **Record the verified revision, then mark the PR ready.** After every repair
   above has landed, write the Feature-branch head you verified into the
   report's front matter:

   ```python
   text = dia_release.apply_verified_revision(text, <40-hex Feature-branch head>)
   ```

   One `verifiedRevision: <40-hex>` line, rewritten on a re-run. Commit
   `verification.md` last and push it: `release` permits only this file to
   change after the verified revision. Then, as Verify's last step, read the PR
   (`pr = dia_gh.read_pr_settled(<PR>)`, which re-reads a bounded number of
   times while GitHub has not computed mergeability) and call
   `dia_release.merge_blocker(pr)`. If it returns a reason, **stop before marking
   ready** and report it: the PR conflicts with the base (or its mergeability is
   still not computed), GitHub starts no pull-request CI for a PR it cannot
   merge, and the base must be merged into the Feature branch and the affected
   verification re-run. Verify never merges the base by itself. Otherwise, if
   `dia_release.pr_needs_ready(pr)`, mark it
   ready with `dia_gh.mark_pr_ready(<PR>)`. Readiness starts the mandatory
   selected CI at the exact head (K4), and every later change to the ready PR
   runs it again; marking ready changes no content, so the binding above holds.
   If no required CI is configured (`dia_gh.ci_conclusion` is `unconfigured`),
   there is no run to start and the ready step does not wait for CI: an empty
   required-CI list never authorises anything. Only when the project has
   explicitly enabled `required_ci.no_ci` (a Product Owner decision) is the
   alternative open: have the configured `no_ci.checks` run at the exact head by
   a verifier independent of the implementation (a person, or a fresh-context
   agent or session) and have the Product Owner post ONE `dia-no-ci` PR comment
   for that head (the actual verifier, checks, results, and the attestation
   `independentOfImplementation: true` with `attestedBy` equal to the comment
   author, a login in `human_owner_github_logins`). Account membership does not
   by itself prove independence (a login can be shared): the Product Owner's
   attestation does, and without genuine independent verification the release
   is blocked. The engine verifies that the attestation is present and made by an authorized human owner; it cannot independently prove that the named verifier was independent of the implementer. That evidence is
   never labelled CI success (`dia_release.ci_basis_label`) and never stands in
   for configured required CI that failed, was skipped, is pending or did not
   run. If the path is not enabled, stop and report that `required_ci.no_ci`
   must be decided. The rule is the same for Standard, Selective/Direct and
   Micro. Otherwise confirm the run started: `out = dia_release.confirm_ready_ci(client, <PR>)`
   (`client` is the `dia_gh.DiaGh` instance) polls for the required CI runs at the
   exact head and, if only draft-time or cancelled runs exist, returns the PR to
   draft and marks it ready again, at most twice and with a gap. If
   `out["started"]` is False, **stop and report** the head and `out["workflows"]`
   (the runs found and why they do not count); never report the Feature as
   verified-and-ready. Give the result (the toggles made, if any, and `out["workflows"]`)
   in Verify's final report to the human, not in `verification.md`: that file is
   committed before readiness, and a later commit to the ready PR would restart the
   CI just confirmed (with no-CI evidence, a later head needs fresh evidence).
   Verify confirms only that the run started and does not wait for it to finish.

### Recording Verify's pushes

Verify records each head it pushes, so its next run can attribute it (step 1).
Every Verify commit that changes anything other than the ledger or
`verification.md` (an in-scope repair, a canonical-document update) is followed
by one row in the ledger's hand table, kind `verify push`, naming that commit's
40-hex head; commit the ledger and push both together. A ledger-only commit and
the final `verification.md` commit need no row: step 1 accepts both by path,
and `release` permits only `verification.md` to change after the verified
revision.

## Outputs

- `<feature_docs_dir>/<id>/verification.md`: the per-AC checklist, External
  obligations, Estimate against actual, and one `verifiedRevision:` line.
- One findings-triage comment on the Feature.
- Any canonical-document updates and in-scope repair commits on the Feature
  branch, and the refreshed ledger with a `verify push` row for each.
- The PR marked ready.

## Stop conditions

- The live Feature head is not the last head the coordinator pushed (step 1).
- `dia_release.merge_blocker(pr)` returns a reason at step 9: the PR is
  `CONFLICTING` with the base, or its mergeability is still not computed after
  `read_pr_settled`. Do not mark it ready; the base must be merged into the
  Feature branch and the affected verification re-run (never merged
  automatically).
- `dia_release.confirm_ready_ci(client, <PR>)` returns `started: False` at
  step 9: the required CI did not start for the ready head (or the head moved),
  or no required CI is configured and valid `dia-no-ci` evidence for the head is
  not yet posted.
  Report the head and the reasons; the Feature is not verified-and-ready.
- A non-empty **Escalation** section in a Release-derived profile, or a
  non-empty `escalations` field in its `dia-derived` binding: stop via
  `skills/_shared/scope-change.md`.
- An out-of-scope or contradictory gap (→ `scope-change`).
- A repair needs a Technical Lead record or a human decision under K3 that
  does not exist yet (`skills/_shared/implementation-repair.md`).
- A contradictory requirement that cannot be resolved without a human
  decision.

## Resumability

- Idempotent: the report is regenerated from live state each run; a re-run
  after a repair reflects the new state and rewrites the one
  `verifiedRevision:` line. A PR already ready is not marked again.
- A re-run passes the head check in step 1: its earlier pushes are recorded
  as `verify push` rows, or are ledger or `verification.md` commits.

## Status effects

- **None.** `verify` writes no Status, and no task is ever closed or set Done
  by `verify`.
