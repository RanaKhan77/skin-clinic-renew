---
name: task-plan
description: >-
  Breaks a Feature's technical specification into a small set of vertical/
  tracer-bullet task issues: creates tasks as native sub-issues with native
  blocking dependencies and a stable dia-task key, computes the task-plan
  fingerprint and the planning package id, and reconciles against existing
  tasks by key (never by title) so re-runs never duplicate. Completing the
  package is what makes the one planning review possible. Never releases tasks
  to Ready. Use for "Plan tasks for #N".
disable-model-invocation: true
---

# Task Plan

Authoritative source: `Docs/governance/dia-workflow-lean-technical-spec.md` §2.3, §3, §5, §5.1, §6, §7, §8, §9.
`<feature_docs_dir>` is a key of `scripts/governance/dia-workflow-config.json` (default `Docs/features`).
Proportionality (NR-12 / NR-13): follow `skills/_shared/proportionality.md`.
Every task traces to an approved requirement or a necessary meaningful
safety/correctness property; no speculative governance, future-scale or
cleanup task.

**Subagents.** Any subagent this skill spawns is told to use absolute paths for every file it reads or writes, and to write nothing outside the Feature worktree: its working directory may be another worktree.

## Trigger

- `Plan tasks for #N`.

## Inputs

- The Feature issue number `N`.

## Preconditions — no planning gate of its own (#443, NR-8)

`task-plan` consumes **no** planning decision. The requirements, the design and
the task plan are ONE planning package, reviewed once and approved once, and the
task plan is the last component to exist — so there is no earlier approval to
wait for here. Required instead:

1. `<feature_docs_dir>/<id>/tech-spec.md` exists on the Feature branch (for a
   Release-derived Feature it is the derived profile). If not, **stop** — run
   `Write tech spec for #N` first.

A High-Risk Feature's architecture is approved in the same one planning
decision as its scope (kernel A6); there is no separate architecture stop
before task planning.

## Operations

1. Decompose the approved tech spec into a **small** set of vertical/
   tracer-bullet tasks: independently verifiable, one-context-sized, with
   explicit acceptance criteria. Avoid unnecessary granularity.
2. Assign each planned task a **stable key** (e.g. `T1`, `T2`, ...). Read the
   Feature's existing native sub-issues
   (`dia_gh.list_sub_issue_states(N)` + `dia_gh.read_issue(number)["body"]`
   for each), and call
   `dia_definition.reconcile_tasks_by_key(existing_tasks, planned_keys)`, where
   `existing_tasks` is `[(issue_number, issue_body), ...]` (pairs, never dicts), to
   determine, per key, whether a task already exists (reuse its issue
   number) or must be created (`None`). **Never match by title text.** A
   `DefinitionError` (duplicate key across two existing tasks, or an
   element that is not such a pair) is a stop
   condition — it cannot be resolved automatically.
3. For each key with no existing issue: create the task issue
   (`dia_gh.create_issue`, called as `DiaGh.from_config().create_issue(...)`,
   which returns **one integer issue number**; if a creation call fails or its
   outcome is ambiguous, repeat the step 2 key reconciliation against the live
   issues before creating anything again; match by the stable key, never by
   title, reuse the issue that carries it, and stop on a duplicate key, which
   step 2 already treats as a stop condition), embedding the stable key in its body via
   `dia_definition.build_dia_task_block(key)`, plus the task's description
   and explicit acceptance criteria. **Also render the task's single risk
   declaration into the body before it is fingerprinted (#443, NR-1):**
   `dia_definition.build_dia_risk_block(case)`, where `case` is one of
   `docs-config` / `ordinary` / `high-risk` and nothing else. Declare
   `high-risk` for a genuinely ambiguous task — a declaration can only ever
   raise the resolved case, never lower it, and the review may reject a
   `dia-risk` that understates the work. For `high-risk`, state in the task's
   acceptance criteria the **stronger focused and adversarial** checks its
   actual contract, boundary or failure risk calls for; name obligations, not
   techniques.
   Where the task exposes a decision the rest of the Feature waits on, also
   render the optional `dia_definition.build_dia_schedule_block(True)`;
   absence means `false`.
   **Also copy the task's estimate bands into its body (PRD E1):** its
   agent-compute P50 / P90 and its elapsed P50 / P90 hours, taken from the
   tech spec's `## Estimate` per-task rows. These are the approved estimates;
   they are never edited during implementation (actuals go to the ledger,
   `<feature_docs_dir>/<id>/ledger.md`), and changing them is a re-plan.
3a. **The execution recommendation and the lane limit (PRD P1, L2).** Write an
   *Execution recommendation* paragraph into `tech-spec.md`: the recommended
   lanes (parallel by default when safe), the proof plan including any
   intentional intermediate remote proof (`dia-ci-full`), the preferred faster
   option and its trade-offs; the Product Owner chooses once, in the planning
   decision. Judge each pair of tasks against the A8 safe class (no ordering
   dependency; different services or clearly disjoint modules; no shared
   interface or contract, schema or migration, authz/tenancy/data-access path
   or other security boundary, shared configuration, dependency or test
   fixture; neither falsifier-first nor design-determining). When at least two
   tasks can meet the A8 safe class, write the design-slot `dia-concurrency`
   block in `tech-spec.md` as 2 (`dia_definition.build_dia_concurrency_block(2)`);
   3 only with a stated reason. Otherwise omit it: absence means 1. The
   concurrency limit is never a task marker. Commit `tech-spec.md` before
   step 6, so the package id binds both.
4. Link every task as a native sub-issue of the Feature
   (`dia_gh.link_sub_issues`), and record native blocking dependencies
   (`dia_gh.link_blocked_by`) per the approved dependency graph. A dependency
   cycle or forward reference is a stop condition. **Each task must be visibly
   categorised as a task (Feature #305 / T3, PRD req 14):** a `[TASK]` title
   prefix and the `implementation-task` label
   (`dia_gh.create_issue(..., labels=["implementation-task", ...])`). After
   linking, confirm each task is a native sub-issue of **exactly one** Feature
   via `dia_visibility.verify_task_parent(task, feature, [dia_gh.get_parent_issue(task)])`
   — a reused task with a missing or conflicting parent **fails closed** (stop
   condition), and scratch (`[SCRATCH]`) resources are kept separate.
5. Set every created task's Status to **Planning** — `task-plan` never
   releases a task to Ready; release happens only at `implement`'s preflight
   (a later workstream), which is how approval and release stay cleanly
   separated (spec §9).
6. Compute the task-plan fingerprint and then the **planning package id**.
   **First, check the Estimate (#710 r7, EST, F3)** of every new
   Standard-lifecycle and Release-derived planning package:
   `dia_definition.validate_estimate_section(<the tech-spec.md text>,
   implementation_started=<any task of the Feature past Ready>)`. A non-empty
   result stops here — no package id, no planning review and no `dia-decision`
   — until the section is complete. The values are advisory and never checked;
   a package approved before r7 is not re-checked (C3). Then
   read each task's current number/key/complete body via
   `dia_gh.read_issue`, and the full edge set via
   `dia_gh.read_dependency_edges(N)`; call
   `dia_definition.compute_task_plan_fingerprint(tasks, edges)`, then
   `dia_definition.compute_planning_package_id(prd_sha, spec_sha, fingerprint)`
   over the current `PRD.md` and `tech-spec.md` commit SHAs (`"none"` for a
   Release-derived Feature's absent Feature-local PRD). That package id —
   **not** a document, ledger, or event store — is what the `Review planning`
   envelope's `reviewedRevision` binds to, and it is the only reason the review
   can bind task BODIES, which live in GitHub issues and which no git revision
   can see.
7. **Carry the relevant canonical context into each task contract.** Include,
   per task, the applicable architecture context and the `inv#N` citations the
   task must uphold — and **validate that each cited invariant number actually
   exists** in the configured invariants document (`canonical_documents` in `dia-workflow-config.json`)
   (`validate_workflow.validate_invariant_refs(refs, invariants_text)`; an
   invalid reference is a stop condition, and the same check fails CI). Do
   **not** paste all four full canonical documents into a task body — the
   relevant sections are sufficient.

## Release-derived conversion — re-plan sequencing (FR-4 condition 10)

Applies **only** to a Feature whose `dia-mode` marker is Release-derived —
`dia_definition.extract_dia_mode(body)` then
`dia_implement.is_release_derived_mode(dia_mode)` — and only once it has been
converted through the conversion invocation `feature-define` declares
(`dia_definition.CONVERSION_TRIGGER`); no other installed skill owns that
trigger. A standalone Feature never enters this section.

Nothing above changes. The derived profile **is**
`<feature_docs_dir>/<id>/tech-spec.md`, so it occupies the design slot of the
planning package id and is correct for both modes: **`task-plan` requires no
code change of any kind (FR-11)**, no new primitive and no new gate. What
follows is a sequencing obligation over the primitives this skill already
calls.

After a conversion, the pre-conversion planning approval may never authorize
implementation. Perform these four steps **in this exact order**, skipping
none:

1. **Re-plan** the decomposition against the approved derived profile —
   Operations 1 above, genuinely re-run. A pre-conversion plan is never carried
   over merely because it still parses.
2. **Reconcile by key** — `dia_definition.reconcile_tasks_by_key` over the
   Feature's existing native sub-issues (Operations 2 above). Identity is
   preserved: an existing task issue is reused by its stable `dia-task` key,
   never recreated and never matched by title.
3. **Recompute the package id** — recompute
   `dia_definition.compute_task_plan_fingerprint` over the current tasks and
   edges, then `compute_planning_package_id` over it (Operations 6 above). The
   fingerprint hashes task bodies and dependency edges only, so a conversion
   that changed neither leaves it **byte-identical** — but the package id does
   not: a conversion necessarily moves the PRD slot to the literal `"none"`
   (precondition 5) and puts the derived profile in the design slot, so a
   pre-conversion approval can never cover the post-conversion package. That is
   why no timestamp ordering, no comment-history comparison and no separate
   implement-time ordering gate exists any more (#443, NR-8).
4. **Re-review and re-decide** — request a **new** `Review planning for #N`
   bound to the recomputed package id, and obtain the **one** human
   `dia-decision` on that new review. The pre-conversion review is not
   reusable, and `implement` refuses a package no review covered.

Steps 1-2 are not machine-observable and are performed **here**, by this skill,
and nowhere else: the refusal reason `replan-sequence-incomplete`
(`dia_definition.CONVERT_REPLAN_SEQUENCE_INCOMPLETE`, precondition 10) names the
omission but cannot detect it for you.

Skipping any step leaves implementation blocked. It is never resolved by
re-running `implement`.

## Outputs

- Task issues (created or reused), each carrying a `dia-task` key, its
  `dia-risk` case and its agent-compute and elapsed P50 / P90 bands.
- The *Execution recommendation* paragraph and, when two tasks can meet the
  A8 safe class, the `dia-concurrency` block in `tech-spec.md`.
- Native sub-issue links (Feature → tasks) and native blocking dependencies.
- The **planning handoff**, the last thing shown to the human, in exactly this
  shape. The detailed review steps stay in
  `Docs/governance/chatgpt-playbooks/planning-review-guide.md` and are not
  repeated here:

  ```text
  Feature #<N> is ready for planning review.

  Planning package ID (use as reviewedRevision): <64-hex package id>

  Do these in order; each is yours:
  1. Request the independent planning review, following
     Docs/governance/chatgpt-playbooks/planning-review-guide.md.
  2. Post ChatGPT's complete reply, unchanged, as a comment on Feature #<N>.
  3. After you have considered and resolved its findings, post your separate
     dia-decision as a comment on Feature #<N>.
  4. Only when the planning gate accepts that decision (`Status of #<N>` shows
     it), invoke it yourself: Implement Feature #<N> (/implement <N>).

  If the PRD, the tech spec or any task changes, the previous review and
  decision no longer cover the package: repeat steps 1 to 3 with the new ID.
  ```

  The handoff omits the task-plan fingerprint and the commit SHAs unless one
  explains an actual blocker. It never states or suggests the review's verdict
  or suggestion IDs, never implies that a ChatGPT verdict (`pass`, `approved` or
  any other) alone authorizes implementation, and never invokes `implement` or
  any other skill: the human types each command.

## Stop conditions

- No `<feature_docs_dir>/<id>/tech-spec.md` exists to decompose.
- A dependency cycle or forward reference in the planned graph.
- A duplicate `dia-task` key across two existing tasks (ambiguous
  reconciliation).
- A `scope-change` is required (`skills/_shared/scope-change.md`) — e.g. the
  planned decomposition reveals work outside the approved tech spec.

## Resumability

- Re-runs reconcile against existing task issues by the **stable key**
  embedded in each body (`dia_definition.reconcile_tasks_by_key`), never by
  title-only matching, so tasks are never duplicated across re-invocations.

## Status effects

- Tasks: **(create) → Planning** only. `task-plan` never sets a task to
  Ready — that is owned exclusively by `implement`'s preflight (spec §9).
