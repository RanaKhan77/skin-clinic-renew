---
name: feature-define
description: >-
  Starts a new Feature: accepts typed requirements or a file path, inspects
  the product/codebase, asks one product decision at a time (each with a
  recommended answer), creates the parent Feature issue and Feature branch,
  and writes the PRD. With --fast, routes a small request: a Micro change when
  the Micro allowlist check passes, otherwise a single-task Normal Feature (the
  Fast-Fix lane is retired and no Fast-Fix marker is written). With
  --release-derived, records a Release-derived mode marker and writes a
  review-ready Release-derived implementation profile directly at
  <feature_docs_dir>/<id>/tech-spec.md, creating no PRD. Also converts an existing
  Feature to Release-derived, under ten fail-closed preconditions, on the
  explicit invocation "Convert feature #N to release-derived". Use for "Define
  feature", "Define feature --fast", "Define feature --release-derived", and
  "Convert feature #N to release-derived".
disable-model-invocation: true
---

# Feature Define

Authoritative source: `Docs/governance/dia-workflow-lean-technical-spec.md` §2.1, §2.8, §11, §12.
`<feature_docs_dir>` is a key of `scripts/governance/dia-workflow-config.json` (default `Docs/features`).
Proportionality (NR-12 / NR-13): follow `skills/_shared/proportionality.md`.
Requirements state committed Product outcomes; do not invent speculative
Product scope or technical completeness.

**Subagents.** Any subagent this skill spawns is told to use absolute paths for every file it reads or writes, and to write nothing outside the Feature worktree: its working directory may be another worktree.

## Trigger

- `Define feature` (Standard or High-Risk lane).
- `Define feature --fast` (a small change: Micro or a single-task Normal Feature).
- `Define feature --release-derived` (Release-derived mode — a bounded slice of
  an already-approved, frozen Release authority).
- `Convert feature #N to release-derived` (the governed conversion of an
  **existing** Feature — the only non-creation entry into the mode). A distinct
  verb rather than another `Define feature` flag, because create and convert
  have different preconditions and different failure modes, and the transcript
  must never blur the two.

## Inputs

- Typed requirements, or a path to a source document.
- The `--fast` flag, if present, asks for the cheapest lawful path for a small
  change (step 6).
- The `--release-derived` flag, if present, selects Release-derived mode. It
  requires the single Release authority epoch (one immutable 40-hex commit
  SHA), the Release Feature ID and milestone, the authority paths, and the
  identifiers this slice implements. `--fast` and `--release-derived` are
  mutually exclusive — the Feature mode set is closed at exactly one value.
- (`Convert feature #N to release-derived`) the existing Feature number `N`,
  its Feature branch, its task issue numbers, and the same Release-derived
  inputs the `--release-derived` flag requires. Nothing else is an input —
  in particular, **no artifact state is an input**, because absence never
  implies conversion.

## Preconditions

- Currently on the configured integration branch (`integration_branch` in
  `dia-workflow-config.json`) or an existing
  Feature branch. `gh` is authenticated.

## Operations

1. Inspect the product and codebase relevant to the request. Look facts up in
   the repository rather than asking the human for anything discoverable.
2. Ask **one** decision/ambiguity/product-intent question at a time — never a
   batch. Each question must offer a **recommended answer**. Never ask about
   anything answerable by reading the repo.
3. Create the parent Feature issue (`dia_gh.create_issue`) **visibly
   categorised as a Feature (Feature #305 / T3, PRD req 14):** a `[FEATURE]`
   title prefix and `labels=["governance", "enhancement"]` (or the
   module-appropriate categorisation labels). Confirm with
   `dia_visibility.verify_feature_categorisation(title, label_names)` — it
   fails closed if the Feature is not visibly categorised. The call is
   `DiaGh.from_config().create_issue(...)` and returns **one integer issue
   number** (not a tuple, and no URL). If the call fails or its outcome is
   ambiguous, look for it before retrying (`gh issue list --state all --search
   "<title>" --json number,title,body,labels,createdAt`). Reuse an issue only
   if its title matches the exact title and its body and labels match the
   Feature being defined. If more than one issue is a candidate, stop for
   reconciliation: do not pick one, and do not create another. Never create a
   second issue for the same Feature.
4. Create the Feature branch (`feature/<slug>`) from the integration branch —
   never from or targeting `main` (spec §12).
5. **Standard / High-Risk:** write `<feature_docs_dir>/<id>/PRD.md` from
   `Docs/templates/PRD.md`, filling in the problem, audience, outcome,
   numbered requirements, must-include/must-not-change, and the open-decision
   log from step 2. Commit it to the Feature branch.
6. **`--fast`:** the Fast-Fix lane is retired (#798) and no Fast-Fix marker is
   ever written (`dia_definition.build_dia_mode_block` refuses it; historical
   markers stay readable). Route the request by path instead, before steps 3–5:
   - **Micro** when every path it needs is on the Micro allowlist
     (`dia_ci_select.micro_ok`; the `micro` check then runs on the actual
     diff): no Feature issue, branch or artifacts; follow the Micro lifecycle
     of the r5 operating page `skills/_shared/r4-operating-mode.md` (a
     `micro/<slug>` branch, the PR made ready before `micro_merge_ready`, one
     human merge action). `micro_merge_ready` needs the micro check evidence
     and either real CI or, only when the project has explicitly enabled
     `required_ci.no_ci` and no CI is configured (`unconfigured`), ONE
     `dia-no-ci` comment for the exact head, authored by a Product Owner who
     attests independent verification and names the actual verifier; that evidence is
     never labelled CI success and never replaces configured CI that failed,
     was skipped, is pending or did not run. Its push-CI requirement applies
     only when `required_ci.push_run` is configured.
   - **Normal** otherwise: continue with steps 3–5 and 8–9 as a Feature whose
     task plan is a single task.
7. **`--release-derived`:** do **not** create a `<feature_docs_dir>/<id>/PRD.md`.
   This mode has **no `<feature_docs_dir>/<id>/PRD.md`** — none, ever — because the
   bound frozen Release authority *is* the requirements authority and a
   Feature-local copy would be a second one, free to drift. Instead:

   a. Embed the mode marker in the **Feature issue body** with
      `dia_definition.build_dia_mode_block("release-derived")`.
   b. Read the four canonical documents exactly as step 9 requires. A
      release-derived Feature never later runs `Write tech spec for #N`, so the
      read that a standalone Feature performs at `tech-spec` happens here, and
      the architecture context and `inv#N` citations go into the profile rather
      than into a PRD.
   c. Render the profile with `dia_definition.build_derived_profile(...)` and
      commit it to `<feature_docs_dir>/<id>/tech-spec.md` — the path
      `dia_definition.derived_definition_artifacts(<N>)` reports as this
      mode's **complete** artifact set. Fill every section of the
      `Docs/templates/tech-spec.md` Release-derived part; copy no large
      upstream passage.
   d. **Before handoff**, run `dia_definition.validate_derived_profile(...)`.
      It must pass. The profile is this mode's single design artifact and is
      reviewed inside the **one planning review** (#443, NR-8) — there is no
      separate Tech-Spec review gate, and `Write tech spec for #N` never runs
      for this mode — so the profile must be **review-ready** at definition
      time, the same bar a standalone tech spec meets. A profile missing the
      `dia-derived` binding, any required section, the escalation section, or
      carrying an unresolvable identifier or an open escalation, is refused
      here and not handed off. Then run
      `dia_definition.validate_estimate_section(<the profile text>)` (#710 r7,
      EST, A1): the profile's `## Estimate` is authored like every other closed
      section, and a non-empty result stops here, before step e — no
      architecture-approval request is made for a profile without a valid
      Estimate. A valid profile reaches the normal architecture-approval point.
   e. **Sequencing after handoff.** In order: a High-Risk Feature first
      receives the explicit human **architecture-approval** decision bound to
      the current profile revision; then `Plan tasks for #N`; then **one**
      `Review planning for #N` over the whole planning package (its PRD slot
      is the literal `none`); then **one** human `dia-decision`; then
      implementation. `dia_implement.resolve_next_action` is the authority on
      which of these is current. Do not route the profile to a Tech-Spec
      review, a PRD review or a task-plan review — none of the three exists
      any more (#443, NR-8).
8. Set the Feature Status **(create) → Planning** — the sole owning skill for
   this transition (spec §9). The `Planning` option exists in the configured
   Project (`statuses` in `scripts/governance/dia-workflow-config.json`), so
   the write is always made: there is no `Backlog` resting state.
9. **Canonical documents are an enforced input (Standard/High-Risk and
   Release-derived).**
   Read all four canonical documents (configured under `canonical_documents` in
   `dia-workflow-config.json`), record
   the repository revision they were read at, and cite the relevant architecture
   sections and applicable invariants as `inv#N` in the PRD. Every cited `inv#N`
   must exist as a DEFINITION in the configured invariants document (`canonical_documents` in `dia-workflow-config.json`); `validate_workflow.py`
   check 14 fails CI otherwise. There is no audit skeleton, no per-document
   decision and no staleness hash — the audit is retired and nothing replaces it
   (#443, NR-10). (`--release-derived` does **not** skip it: it performs the
   read in this same command, per step 7b, and cites its architecture context
   and `inv#N` in the profile rather than in a PRD. A Micro change has no
   Feature artifacts and needs no read.)
10. **`Convert feature #N to release-derived` (the governed conversion, FR-4).**
    Steps 3-4 do **not** run: conversion **creates no Feature, no branch and no
    task**. It acts on the existing ones and preserves their Git history. Run
    `dia_definition.conversion_preflight(...)` and stop on the reason it
    reports. Its ten preconditions, each fail-closed and each refusing
    independently (`dia_definition.CONVERSION_PRECONDITIONS`):

    | # | Precondition | Refusal |
    |---|---|---|
    | 1 | Feature `#N` already exists (and is a Feature, not a task) | `not-an-existing-feature` — directs to `Define feature --release-derived` |
    | 2 | **The command was explicitly typed.** Evaluated first and outermost, so no repository or GitHub state is ever read as consent | `no-explicit-invocation` |
    | 3 | **Implementation has not started**, by three objective signals (S6): no task past `Planning` (`dia_implement.assemble_task_graph`); no reservation ref (`dia_lock.reservation_ref(N)` via the client's `read_ref`); and no implementation commit — no commit in `merge-base(integration, feature-branch)..feature-branch` touching a path **outside** `<feature_docs_dir>/<id>/` (`dia_definition.implementation_commits_outside_profile`) | `task-past-planning`, `reservation-ref-present`, `implementation-commit-on-branch`, or `implementation-signal-unreadable` |
    | 4 | Issue number, branch and task issue numbers are unchanged | `identity-not-preserved` |
    | 5 | An existing `PRD.md` is moved into the profile with **`git mv <feature_docs_dir>/<id>/PRD.md <feature_docs_dir>/<id>/tech-spec.md`** so its history is preserved — never deleted, never left standing beside the profile | `prd-deleted-not-moved`, `prd-second-authority-retained` |
    | 6 | The issue-body `dia-mode` marker and the committed `dia-derived` binding agree (`validate_derived_binding`) | `mode-binding-disagreement`, `release-derived-mode-not-established` |
    | 7 | A planning review **plus** a human `dia-decision` covering the package the derived profile forms at the current profile revision (`dia_definition.assert_derived_tech_spec_decision`, which calls `dia_envelope.consume_planning_decision` at review type `"planning"` with the PRD slot as the literal `"none"`) | `GateError` — `missing` / `rejected` / `malformed` / `stale`; stop |
    | 8 | A High-Risk Feature still receives the existing human **architecture-approval** decision, before task planning — and therefore before the one planning decision, whose package id includes the task-plan fingerprint (FR-19; `resolve_next_action` checks `arch_approved` ahead of `task_plan_present`) | `architecture-approval-missing` |
    | 9 | A **pre-conversion planning approval never authorizes implementation** | structural: a conversion moves the PRD slot to `"none"` and the design slot to the derived profile, so the package id differs (#443, NR-8) |
    | 10 | Task planning is **re-run** against the approved profile, tasks reconciled by stable key, the package id recomputed, and a **new** planning review + human `dia-decision` obtained | a `task-plan` skill-instruction obligation no machine check can observe |

    Ordinary planning-document commits (PRD, tech spec, evidence) live inside `<feature_docs_dir>/<id>/` and therefore never
    count as implementation; any code, skill, test or governance-document commit
    does. Conditions 9-10 are declared here but are not decided here, so a
    passing preflight is an **entry** permission and never an implementation
    permission (`conversion_authorizes_implementation` is always False). After
    a successful conversion, resume at step 7b-7d to produce the profile, then
    follow the step 7e sequencing. Condition 10's re-planned package is what
    the one planning review and the one human `dia-decision` cover; there is
    no separate Tech-Spec review gate to hand the profile to.

## Outputs

- The Feature issue (with the `dia-mode` block for `--release-derived`), or,
  for a Micro `--fast` request, no Feature at all.
- The Feature branch.
- `<feature_docs_dir>/<id>/PRD.md` (Standard/High-Risk only), including the recorded
  canonical-doc base revision, cited architecture sections, and applicable
  `inv#N`.
- `<feature_docs_dir>/<id>/tech-spec.md` (`--release-derived` only) — the
  review-ready Release-derived implementation profile, carrying the
  subordination statement as its first section, the `dia-derived` authority
  binding, and every required section including the explicit escalation
  section. **No `<feature_docs_dir>/<id>/PRD.md` is created for this mode.**

## Stop conditions

- An unresolved product decision that cannot be inferred from the repository.
- A scope question that genuinely requires human input.
- A `scope-change` is required (`skills/_shared/scope-change.md`) — e.g. an
  inferred assumption (Roadmap ID, Module, initial Priority/Risk/Size, or a
  `--fast` classification) turns out to need explicit human scope
  confirmation beyond the initial one-question-at-a-time flow.
- (`--release-derived`) `dia_definition.validate_derived_profile` refuses: the
  authority epoch does not resolve, a consumed identifier has no definition in
  its authoritative document at that epoch, the binding is malformed or
  disagrees with the issue-body marker, a required section or the escalation
  section is absent or empty, or an escalation is open. Report the reason it returns; never hand off anyway.
- (`--release-derived`) `dia_definition.validate_estimate_section` reports a
  missing or malformed `## Estimate` (#710 r7, EST) — before the architecture
  handoff, never after it.
- (`--release-derived`) the slice would redefine, weaken, override or supersede
  a bound authority. That is an **upstream escalation** — record it in the
  profile's Escalation section and stop; it is not a Feature-local decision.
- (`Convert feature #N to release-derived`) any of the ten preconditions
  refuses. Report `dia_definition.ConversionError.reason` (or the `GateError`
  reason) verbatim and stop; never convert anyway, and never work around a
  refusal by creating a new Feature. Conversion **after** implementation has
  started is out of scope for v1.

## Resumability

- Re-invocation on an existing Feature/PRD (or an existing `dia-mode` block,
  via `dia_definition.extract_dia_mode`) continues drafting rather than
  duplicating the issue, branch, or PRD.
- `--release-derived` re-invocation re-renders the profile from the same
  inputs; `build_derived_profile` is deterministic, so an unchanged Feature
  produces byte-identical output and no churn.

## Status effects

- Feature: **(create) → Planning** (owned by `feature-define`).

## Notes on `--fast`

`--fast` no longer selects a lane of its own. A single-task Normal Feature is
the replacement for the retired Fast-Fix lane, and Micro covers the pure
allowlist changes (kernel A5). If, during `--fast` intake, the request touches a
High-Risk surface, it is a High-Risk Feature, defined with `Define feature`.

## Notes on Release-derived

`--release-derived` is for a Feature that implements a bounded slice of an
already-approved, frozen Release authority. It removes the redundant
Feature-local product document and nothing else.

**This flag is the only creation-time entry path into the mode.** Nothing is
inferred: a Feature becomes release-derived only from an explicit, valid
`dia-mode` marker. **Artifact absence never implies the mode** — a missing
`PRD.md`, a missing `tech-spec.md`, or the absence of any other artifact is
never, in any circumstance, read as a conversion. A Feature with no marker and
no PRD is an incomplete standalone Feature, exactly as it is today. An existing
Feature can become release-derived only through the explicit governed
conversion, never here.

## Notes on conversion

`Convert feature #N to release-derived` is the **only** non-creation entry into
the mode, and the **only** thing that enters it is a human typing that exact
command. It is an invocation on this skill, not a new skill: the installed
catalogue stays at exactly seven, which `validate_workflow` check 1 asserts by
equality.

Conversion **preserves identity and history**: the same issue, the same branch,
the same task issue numbers, and a `git mv` rather than a delete-and-rewrite, so
the PRD's commits still reach the surviving document through `git log --follow`.
It invalidates prior planning **lineage**, not prior planning **identity**.

Conversion is bounded to Features whose implementation has not started, and
that is a matter of fact, not judgement: three objective signals decide it, and
each refuses on its own.

**Mode is orthogonal to risk.** Release-derived is a *mode*; Standard and
High-Risk are a *risk lane*. A Release-derived Feature may be High-Risk, and
selecting the mode removes, weakens, relocates and alters **no** risk-driven
control — a High-Risk Release-derived Feature still receives the existing
human architecture-approval decision before task planning, and therefore
before the one planning review and decision that approve the package (#443,
NR-8).

**The profile is subordinate, and only structurally checked.** Workflow code
verifies structure only: epoch resolution and identifier existence at that
epoch. Whether the design *complies with* what an identifier says is semantic,
and it is the independent planning reviewer's to block — which is why the
escalation section is explicit rather than buried in prose.
