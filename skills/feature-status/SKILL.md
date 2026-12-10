---
name: feature-status
description: >-
  Read-only: reports a Feature's current Status, its dependency-valid ready
  frontier, and the single recommended next action. Performs no mutation of
  any kind. Use for "Status of #N".
disable-model-invocation: true
---

# Feature Status

Authoritative source: `Docs/governance/dia-workflow-lean-technical-spec.md` §2.7, §9.
`<feature_docs_dir>` is a key of `scripts/governance/dia-workflow-config.json` (default `Docs/features`).

## Trigger

- `Status of #N`.

## Inputs

- The Feature issue number `N`. **Read-only.**

## Preconditions

- None. This skill only reads.

## Operations

Using **read-only** `dia_gh` calls and the pure `dia_implement` helpers, with
**no mutation of any kind**:

1. Read the live Feature Status: `dia_gh.read_field_value(N, "Status")`.
2. Assemble the task snapshot: `dia_implement.assemble_task_graph(client, N)`
   (identity + configured-Project Status + dependency edges).
3. Report the dependency-valid ready frontier:
   `dia_implement.compute_newly_unblocked(tasks)` (Planning tasks whose
   predecessors are all at Review), plus which tasks are already Ready / In
   Progress / Review.
4. Resolve the Feature **mode**, read-only: read the Feature issue body with
   `dia_gh.read_issue(N)` and pass it to **`dia_definition.extract_dia_mode`**
   (Feature #431 / FR-14). That helper is the **single mode contract** — do not
   add a second parser, and never infer a mode from prose, from a filename or
   from the absence of an artifact (no heuristic). `None` means the ordinary
   Standard/High-Risk Feature; a malformed or unknown marker **raises**
   `DefinitionError`, which is reported as the failure it is rather than
   guessed past.
5. Assemble the **read-only** lifecycle snapshot (Feature Status; task graph;
   PRD/spec presence; the authoritative state of the ONE planning gate via
   `dia_envelope`, bound to the planning package id recomputed now with
   `dia_definition.compute_planning_package_id` over the live PRD commit,
   tech-spec commit and task-plan fingerprint — `planning_gate`,
   `planning_package_id` and `package_changed`; the resolved mode
   (`dia_mode`); `high_risk`; `verification_done`; PR existence/head/draft/base + CI (`success | failure | pending | none | unconfigured`; `unconfigured` means no required CI is configured and is never success); scope
   blocks; final-acceptance binding) and
   call **`dia_implement.resolve_next_action(snapshot)`** (Feature #305 / T7).
   It returns **exactly one** `NextAction` of five kinds — `claude-command` |
   `chatgpt-review` (with the bound planning package id) | `human-decision` |
   `blocked` | `complete` — covering the full lifecycle (drafting, planning
   gate, implement/resume frontier, verification, PR readiness (a PR still a
   draft after Verify routes to `Release Feature #N`, which marks it ready and
   stops as pending; a PR not based on the integration branch is blocked),
   final-acceptance/stale-head recovery, CI, release, merge/closure resume,
   Done). Print that one action verbatim.

6. **Correction trajectory (#710 r7, M4), read-only.** Per task, print its
   rounds and `byTrigger` from
   `dia_envelope.count_task_review_rounds(dia_gh.list_issue_comments(<task>),
   trusted_logins={<the coordinator identity>, *human_owner_logins},
   repository=repository, subject=<task>)`; per Feature, print the total rounds and
   the planning acceptances from
   `dia_envelope.count_planning_decisions(dia_gh.list_issue_comments(N),
   repository=repository, subject=N, human_owner_logins=human_owner_logins)`.
   These counts are reported, never acted on here; an unreadable history is
   reported as such.

Render all of this as text for the human. **This skill performs NO mutation**
— it only reads and resolves. Step 4 adds one more **read**; nothing else about
this skill's authority changes.

### Three snapshot fields that must never be omitted

`dia_implement.resolve_next_action` is a **pure function over the snapshot this
skill assembles**. It reads what it is given and cannot go and look for
anything, so an omitted field is not a neutral omission — it silently selects
that field's default.

- **`dia_mode`** — the resolved Feature mode. Omit it and a Release-derived
  Feature is reported as though it were a standalone one: it has no
  Feature-local `PRD.md` by design (FR-5), so the report would demand a PRD
  that must not exist, which is exactly what FR-14 forbids. There is still
  exactly **one** planning gate for it — the same one every Feature has — but
  its package id carries the literal `"none"` in the PRD slot and the derived
  profile in the design slot.
- **`high_risk`** (the r5 operating page `skills/_shared/r4-operating-mode.md`)
  — True when any task resolved `high-risk`; omitted, Final Acceptance stays
  required.
- **`verification_done`** — read `<feature_docs_dir>/<id>/verification.md` at the
  live head of the Feature branch and take
  `dia_release.extract_verified_revision(text)`. It is True only when that
  returns a revision and `git diff --name-only <verified revision>..<live
  head>` is empty or lists only that file (the same binding `release` checks
  in its step 3); a missing file, no revision or any other change makes it
  False. Fetch the Feature branch first (`git fetch origin <feature-branch>`)
  so both commits are local; the diff cannot run without them. Omitted or anything but True, the resolver recommends
  `Verify Feature #N`; it never routes an unverified Feature to `Release
  Feature #N`.

A High-Risk Feature's architecture is approved inside the one planning
decision (kernel A6), so there is no separate architecture-approval field.
The High-Risk architecture approval (FR-19) is therefore preserved, and this
skill records it as not independently enforced: it reports the planning gate it
read and adds no architecture review type, envelope or approval mechanism. Mode
and risk lane are independent axes.

## Outputs

- A text report of: current Feature Status, per-task Statuses, the ready
  frontier, and the recommended next action.

## Stop conditions

- None — it always terminates after printing.

## Resumability

- Trivially re-runnable; it holds no state and reads live each time.

## Status effects

- **None. `feature-status` performs NO mutation** — it never sets a Status,
  creates or closes an issue, comments, creates or merges a PR, or performs
  any other write; it calls only read-only helpers. It is read-only by
  contract (AC17 / spec §2.7, §5-status).
