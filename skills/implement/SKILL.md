---
name: implement
description: >-
  Autonomously implements an approved Feature under the r5 workflow: runs
  preflight (branch/draft-PR, Feature Planning->Ready->In Progress, initial
  frontier release), then, as the single coordinator, runs an event loop over
  dependency-unblocked tasks within the approved lane limit: each task gets a
  lane in the Feature's one reservation, an isolated fresh-context
  implementation agent working test-first, a distinct fresh-context reviewer,
  and serial integration, until every task is in Review (Feature->Review) or a
  stop condition is hit. No remote CI on task or Feature-branch pushes.
  Resumable from GitHub/Git checkpoints; reuses the existing Feature branch
  and PR. Use for "Implement Feature #N".
disable-model-invocation: true
---

# Implement

Authoritative source: `Docs/governance/dia-engineering-workflow-kernel.md` (K1–K6, A4, A7, A8, A11, A13) and the r5 operating page `skills/_shared/r4-operating-mode.md`.
`<feature_docs_dir>` is a key of `scripts/governance/dia-workflow-config.json` (default `Docs/features`).
Proportionality (NR-12 / NR-13): follow `skills/_shared/proportionality.md`.
Implement the selected design and the task's stated requirements; no
"while we're here" sophistication, no speculative abstraction.

## Trigger

- `Implement Feature #N`.

## Inputs

- The Feature issue number `N`.

## Preconditions

1. **The one planning decision.** Consume the approved planning decision
   (`skills/_shared/apply-review.md`): the requirements, design and task plan
   were reviewed once, as one package, and approved once (#443, NR-8). Read
   comments via `dia_gh.list_issue_comments(N)` and recompute the package id:

   ```python
   fingerprint = dia_definition.compute_task_plan_fingerprint(tasks, edges)
   package_id = dia_definition.compute_planning_package_id(prd_sha, spec_sha, fingerprint)
   dia_envelope.consume_planning_decision(
       comments, repository, N, "planning", package_id, human_owner_logins)
   ```

   `prd_sha` is the commit SHA of the current `<feature_docs_dir>/<id>/PRD.md`, or
   the literal `"none"` for a Release-derived Feature; `spec_sha` is that of
   `tech-spec.md` (the derived profile for a Release-derived Feature); the
   fingerprint covers the current sub-issues and dependency edges
   (`dia_gh.list_sub_issue_states`, `dia_gh.read_dependency_edges`). A
   `GateError` **stops** with its `.reason`; `stale` means the package moved
   and needs its own planning review and decision.
2. **External obligations.** On every invocation, including a resume, and
   before any Status write, acquire or agent: read the approved spec at the
   package's `spec_sha` (`git show <spec_sha>:<feature_docs_dir>/<id>/tech-spec.md`)
   and call `dia_implement.open_implementation_obligations(<that text>)`. A
   non-empty result STOPS: report each obligation's id, owner and evidence.
   Rows blocking `merge`, `deployment`, `distribution` or `none` never stop
   implementation.
3. **Mode.** Resolve it once with `dia_definition.extract_dia_mode(<issue
   body>)`. A Release-derived Feature
   (`dia_implement.is_release_derived_mode(dia_mode)`) passes the same planning
   gate; only the bundle inputs differ (Per-task loop, step 2).

## Roles and authority

This session is the **coordinator**. Exactly one coordinator exists per
Feature, and only it selects tasks, writes GitHub Status, issue or PR state,
modifies the official Feature branch, integrates task commits, records
reviews, moves a task to `Review`, and starts verification.

**Implementation agents** are separate fresh-context agents, each in an
isolated worktree on its own task branch. The implementation agent writes
code, tests and commits there and nothing else: no GitHub write, no push, no
Feature-branch or PR change. **Reviewers** are distinct fresh-context,
read-only agents. Isolation is non-waivable: running a task's implementation
inside this coordinator session is never permitted, and when isolation cannot
be established the only choices are to pause, to abort, or to correct the
environment or the scope.

**The guard and detection (PRD L7).** A PreToolUse hook
(`scripts/governance/dia_agent_guard.py`, wired in `.claude/settings.json`)
denies a subagent's pushes and GitHub writes; the coordinator is unaffected.
A canary run showed it firing
for the coordinator and for foreground, background and worktree subagents in
both default and bypass-permissions mode, so no mode is prohibited. It is a
practical guard, not a security boundary: its known bypasses are covered by
detection under the trusted-branch assumption (`dia_lock.integrate` refuses a
moved Feature head; Verify and the release preflight bind the verified
revision).

**Proof economy (PRD S2).** The coordinator does not re-execute a proof that
an agent's recorded run or an authoritative CI run at the same head already
provides; it re-executes only to resolve a stated doubt, and says which. It
passes knowledge it has already verified (file inventories, scan results,
relevant prior findings) to implementation agents through the bundle's
`dependencyFacts` and `repositoryPaths` or the agent prompt, and to reviewers
through the brief's `evidence` slot; no facts file or context key is added.

**CI (A4, K4).** Task-branch and Feature-branch pushes run no remote CI;
proof before readiness is the implementers' focused local tests. When the
approved proof plan names it, or a stated doubt needs remote evidence (for
example Linux-only behaviour), label the draft PR `dia-ci-full`
(`dia_gh.set_labels(<PR>, [dia_ci_mode.FULL_CI_LABEL])`); that is the
intentional intermediate proof. The mandatory exact-head CI starts when Verify
marks the PR ready.

## Operations

### Preflight (once per Feature; idempotent on resume)

1. Create or reuse the Feature branch (`feature/<slug>`) from
   `integration_branch`, never from or targeting `main`.
2. Resolve the PR: `dia_gh.find_feature_pr(head_branch)`, then
   `dia_implement.resolve_draft_pr_action(existing_pr)`. `"create"` →
   `dia_gh.create_draft_pr(head, integration_branch, title, body_file)`.
   `"reuse"` → `dia_implement.validate_reusable_draft_pr(client, existing_pr)`
   (open, unmerged, integration-based; draft or not, so a resume after Verify
   works). An `ImplementError` stops: never reuse an unsafe PR and never create
   a second one.
3. Read the live Feature Status and branch on it: `Planning` →
   `dia_gh.set_status(N, "Planning", "Ready")` then
   `dia_gh.set_status(N, "Ready", "In Progress")`; `Ready` → only the second
   write; `In Progress` → neither.
4. `tasks = dia_implement.assemble_task_graph(client, N)`: task identity from
   `dia_gh.list_sub_issue_states(N)`, each task's Status from
   `dia_gh.read_field_value(task, "Status")` (the Project Status, not the
   OPEN/CLOSED issue state) and the dependency edges; it fails closed on
   duplicates, unknown Status or a foreign endpoint. Then
   `dia_implement.check_pre_merge_lifecycle(tasks)`.
5. For each task in `dia_implement.compute_newly_unblocked(tasks)`:
   `dia_gh.set_status(task, "Planning", "Ready")`.

### The reservation and lanes

The Feature has one reservation ref holding up to
`dia_implement.effective_parallel_limit(record)` task lanes: the approved
`dia-concurrency` slot read by
`dia_lock.read_authorized_limit(repo_root, feature=N, spec_sha=<spec_sha>)`,
1 when absent. Every write is a compare-and-swap; a lost CAS
(`LockError("cas-lost")`) is terminal for that write, never retried blindly
and never force-overwritten. Pass back the record `dia_lock` returned; never
rebuild one. A lane moves `active → correcting → active`; the `correcting`
edge clears the review and writes the K3 pair (`correctionProblemId`,
`correctionAttempts`).

- **First lane:** `dia_lock.acquire(client, feature=N,
  record=dia_lock.build_reservation_record(feature=N, coordinator_id=…,
  session_id=…, owner=…, acquired_at=…, authorized_max_parallel_tasks=<the
  limit>, lane=dia_lock.build_lane(task=T, task_key=<key>,
  implementation_agent_id=<fresh id>, worktree=<absolute path>,
  task_branch=<branch>, base_revision=<Feature head now>,
  reviewer_agent_id=<planned reviewer id>)))`. The lane is born with its
  planned reviewer, a fresh identity distinct from the coordinator and the
  implementation agent; step 3 confirms or replaces it.
  `LockError("held")` (another session; no takeover at any age) and
  `LockError("ambiguous")` stop. A resume by the same session re-enters its
  lanes.
- **Another lane:** `dia_lock.add_lane(client, feature=N, record=record,
  expected_oid=oid, lane=<built the same way>)`, only after the admission rule
  below.
- **Worker liveness** is observed when needed and never stored: clearly
  active stops, clearly inactive proceeds, anything else is indeterminate,
  which stops this attempt as recoverable and retains the reservation.

### Admission (A8, PRD L2, L3)

Parallel is the default when safe, within the approved limit; routine
admission needs no Product Owner stop. Candidates come from
`dia_implement.select_next_tasks(tasks, feature_status,
schedule_facts=<dia_definition.extract_dia_schedule per Ready task>,
lanes=record["lanes"], limit=<free slots>)`: held lanes resume first, then
Ready tasks by critical path. A task starts only when every dependency is
integrated (a predecessor at exactly `Review`).

A second task is admitted beside a live lane only after every A8 and L3
condition holds, judged by the coordinator: no ordering dependency in the
approved task list; different services or clearly disjoint modules; neither
task changes a shared interface or contract, schema or migration,
authz/tenancy/data-access path or other security boundary, shared
configuration, dependency or test fixture; neither is falsifier-first or
design-determining. A dependency-free task graph is never by itself proof of
independence. An ambiguous pair stays serial unless the coordinator states a
material saving, when the Technical Lead may be asked (operating page, point
4). State the A8 judgement for an admitted pair in the lane's first commit
message. If any task ran in parallel, Feature-close integration is mandatory
(A8, A11).

### Per-task loop

1. **Start the lane.** With the lane recorded (it carries the planned
   `reviewerAgentId`), create the worktree and task branch with
   `git worktree add` at the lane's `baseRevision` first: the preflight
   observes `worktree_created`. Then run
   `dia_implement.assert_lane_preflight(capabilities, record=record, task=T)`
   (it runs `dia_implement.assert_isolation_preflight` first) and
   `dia_implement.validate_agent_roles(dia_implement.lane_view(record, T))`;
   stop on any reason. If the task is `Ready`, set
   `dia_gh.set_status(T, "Ready", "In Progress")` (not on a resume). No lane
   comment is posted. Append the ledger row
   `| <UTC time> | lane start | coordinator | — | task=<T> |`
   (the task's recorded window starts here).
2. **Delegate.** Build the bundle with
   `dia_implement.build_implementation_context(...)` (the approved PRD and
   tech-spec revisions and bodies, the frozen task body, the fingerprint,
   `dependency_facts`, `repository_paths`, the checkpoint, the worktree and the
   task branch). **Release-derived Features only:** the key set, the builder
   and its closed keyword-only signature do **not** change — only the *inputs*
   the coordinator chooses. Resolve them with
   `dia_implement.implementation_authority_inputs(dia_mode=dia_mode,
   tech_spec_revision=<the approved derived profile's commit SHA>,
   tech_spec_body=<its text>, authority_reader=lambda binding, path:
   dia_definition.read_authority_at_epoch(repo_root, binding, path))` and pass
   the four returned inputs unchanged: `prdRevision` carries the bound Release
   authority epoch and `prdBody` the configured product requirements document
   (`canonical_documents` in `dia-workflow-config.json`) read at that
   epoch. A missing authority is a refusal (`dia_implement.AuthorityMappingError`),
   never an empty slot. The brief is `skills/_shared/task-implementation-brief.md`
   filled with `dia_implement.fill_task_implementation_brief(<page>,
   {"feature", "task", "taskKey", "worktree", "taskBranch", "phase"})`, phase
   `implementation`. Spawn one background implementation agent seeded only
   with the bundle, the brief and any verified knowledge. It works test-first
   (tests committed failing before the implementation where behaviour
   changes), runs its focused local tests, including the relevant consumer and
   contract tests, and reports its head, its RED pointer and its runs. It chooses the smallest sufficient tests from the actual
   diff; the brief's planner (if the project provides one) is optional assistance for a demonstrated repeat-testing problem, and any reuse or
   deferral it records goes in `feedbackRuns`; no test the task requires is skipped.
3. **Review (K2).** When the agent ends, confirm its termination (worker
   liveness) and read its head; a result for a superseded head is discarded
   (`dia_implement.current_result`). Confirm the lane's planned reviewer, or
   replace it with another fresh identity (for example for a later review
   round): `dia_implement.assign_reviewer(dia_implement.lane_view(record, T),
   <reviewer id>)`, persisted by `dia_lock.transition(..., to_state="active",
   updates={"reviewerAgentId": <id>})`. The reviewer is spawned as a new
   fresh-context agent under that identity. Its brief is
   `skills/_shared/task-review-brief.md` filled with
   `dia_implement.fill_task_review_brief(<page>, <its slots>)`: the task body,
   the approved authority and its scope SHA, the Feature head, the diff, the
   evidence (the implementer's recorded runs and RED pointer, plus verified
   coordinator knowledge), the inherited failures, and the scope (`full` for a
   first review). Never the implementer's reasoning.
4. **Record the review.** Post the reviewer's `dia-task-review` block
   verbatim as the round's one comment on the task issue, then:

   ```python
   comments = dia_gh.list_issue_comments(T)
   outcome = dia_implement.classify_task_review(
       <its body>, lane=dia_implement.lane_view(record, T),
       overrides=dia_envelope.select_classification_overrides(
           comments, review_comment_id=<id>, human_owner_logins=…,
           repository=…, subject=T),
       coordinator_findings=dia_envelope.select_coordinator_findings(
           comments, feature=N, task=T, revision=<reviewed head>))
   record, oid = dia_lock.record_review(
       client, feature=N, record=record, expected_oid=oid, task=T,
       outcome=outcome, comment_id=<id>, contract={"feature": N, "taskKey": <key>})
   ```

   An inconsistent review or a `SCOPE_ESCALATION` is discarded: no correction,
   no attempt spent, a fresh reviewer (at the requested scope). A summary over
   the length limit is a warning, never a void. A PASS with only non-trigger
   findings opens no correction (Verify triages them): it is enqueued with
   `dia_lock.enqueue(...)`.
5. **Correct (K3).** Only a trigger finding opens a correction, on
   `outcome["problemId"]` (`skills/_shared/implementation-repair.md`):
   `dia_implement.assert_correction_permitted(dia_implement.lane_view(record,
   T), problem_id=…, tl_record=…, human_decision=…)`, then persist
   `dia_lock.transition(..., to_state="correcting", problem_id=…)` before any
   edit. Attempts 1 and 2 on a problem are ordinary; attempt 3 (the third
   attempt, after the second failure of the same problem) needs the recorded
   Technical Lead consultation first, and attempt 4 a human decision. The
   same agent corrects narrowly (`SendMessage`, phase `correction`) and runs
   the focused tests relevant to the fix; a broader run needs a stated reason.
   A fresh reviewer then reviews the delta (scope `correction-delta`; `full`
   is the coordinator's judgement when the fix touches new modules), with the
   question *does this change do more than fix the named finding?*
6. **Integrate.** When `dia_implement.integration_step(record,
   busy_tasks=…, feature_head=…, feature_status=…)` names the lane:
   - `reanchor` → `dia_lock.reanchor(client, feature=N, record=…,
     expected_oid=…, task=T, worktree=<its worktree>, feature_head=<head>,
     worker_liveness=…)` merges the Feature head into the task branch and
     clears the review; a conflict goes to the lane's agent, then
     `repaired=True`. A fresh delta review (scope `reanchor-delta`) follows.
   - `integrate` → `dia_lock.integrate(client, feature=N, record=…,
     expected_oid=…, task=T, repo_root=<Feature worktree>,
     feature_branch=…, worker_liveness=…)`. The coordinator passes no task
     revision: `integrate` reads `refs/heads/<taskBranch>` in `repo_root`
     itself and refuses before any write unless that tip equals the lane's
     `reviewedTaskRevision`. It applies the durable review gate
     (`dia_lock.assert_integration_permitted`: exactly **two** conditions, not
     three — the review passed, and it covers the revision now on the branch),
     merges onto the
     live Feature head with tree equality, pushes by compare-and-swap, moves
     the task to `Review`, and removes the lane (the last one releases the
     reservation). It refuses a moved Feature head. Every lane in its
     `rereview` result was made stale (`dia_r4.stale`) and gets a fresh delta
     re-review against the new Feature head before it integrates.
7. **Record actuals and check the forecast.** After each integration append
   rows to the hand table of `<feature_docs_dir>/<id>/ledger.md` (UTC time, kind,
   role, duration, note) on the Feature branch: the new Feature head the
   integration pushed (Verify checks against it), the task's actual elapsed time
   (lane start to integration, with Product Owner waiting as its own row) and
   its actual agent compute (the harness-reported implementation, review and
   correction agent durations, with tokens when reported). The ledger is the
   only record of actuals: the coordinator never edits a task body or the tech
   spec to record them. The integration row has kind `integrate` and ends the
   task's recorded window. Every row about a task carries `task=<T>` in its
   note, and agent rows carry harness-reported tokens as `tokens=<integer>`.
   Then compare the ledger actuals plus the remaining
   estimate with the approved bands, compute against compute and elapsed
   against elapsed: at or above the operating page's escalation threshold,
   stop and report with the cheapest lawful options; below it, the overrun is
   only recorded. The stop, the Product Owner's answer, its ledger row
   (`forecast decision`) and how a resumed Implement treats later
   integrations follow the operating page's **Forecast-stop decision**.
8. **Promote.** Re-assemble the graph and, for each task in
   `dia_implement.compute_newly_unblocked(tasks)`, set `Planning → Ready`.

### Scheduling: the event loop (PRD L1, L5)

On every wake (the first run, a resume, or a notification that an agent,
review, local test run or CI run ended), take the one next step:

| Priority | Condition | Step |
|---|---|---|
| 1 | `dia_implement.reconcile_lanes(record, observed_world)` raises | Stop and report |
| 2 | An implementation agent ended | Dispatch its reviewer (loop step 3) |
| 3 | A review returned | Record it (step 4); enqueue a PASS or open a correction (step 5) |
| 4 | `integration_step` names the queue head | Re-anchor or integrate it (step 6), then steps 7–8 |
| 5 | A free lane and an admissible Ready task | Start it (Admission, then step 1) |
| 6 | Every task at `Review` and no lane left | Feature completion |
| 7 | Otherwise | Wait for the next notification; if none can arrive, stop and report why |

The coordinator never waits while another dependency-safe step can progress:
agents run as background agents, local test runs as background commands, and
CI is watched with `Monitor`. Integration stays serial and precedes starting
new work. Results are bound to heads: an agent result, review or CI run for a
superseded head is discarded. The coordinator does not re-read the remote
Feature head on each wake; a moved head is caught by `integrate`, Verify and
the release preflight.

**Recovery.** A crashed or interrupted agent is re-spawned under its recorded
identity in its recorded worktree (`reconcile_lanes`); a failed, cancelled or
superseded CI run is re-run or ignored by head; a resumed coordinator rebuilds
everything from the reservation, Git and GitHub. Nothing is duplicated.

**Limit and holds.** `dia_lock.lower_limit(...)` lowers the lane limit at any
time, preempting nothing; raising it is never a coordinator action: it needs a
changed `dia-concurrency` slot and a new planning decision. A
Feature-scope decision sets the Feature `Blocked`
(`skills/_shared/scope-change.md`), and `dia_implement.coordinator_step_permitted`
then allows only finishing running agents and recording reviews already under
way.

### Feature completion

When `dia_implement.feature_is_complete(tasks)` (every child task is
**exactly** `Review`), set **Feature In Progress → Review** with
`dia_lock.complete_feature(client, feature=N)`. `implement` ends here; Verify,
Final Acceptance and release follow. No task is closed or set `Done` here.

## Outputs

- Commits on the Feature branch, integrated from each task branch, and the
  ledger rows.
- The created-or-reused PR (still a draft until Verify).
- One reservation ref per Feature while tasks run, holding their lanes.
- On each task issue: one verbatim `dia-task-review` comment per review round.
- Task Status: Planning→Ready, Ready→In Progress, In Progress→Review.
  Feature Status: Planning→Ready→In Progress→Review.

## Stop conditions (only these)

- A material PRD/tech-spec change, or a human product, architecture or
  security-boundary decision, is required (`skills/_shared/scope-change.md`).
- A materially different viable Build / Reuse / Buy option appears for a
  capability the approved design builds: it is a planning matter, through
  `skills/_shared/scope-change.md`, never a local switch.
- A destructive or high-consequence action needs authorization.
- An external dependency blocks progress, including an `open` obligation that
  blocks `implementation` (`open_implementation_obligations`, Preconditions
  step 2).
- A pre-merge lifecycle-integrity violation (`check_pre_merge_lifecycle` or
  `assemble_task_graph` fails closed).
- An existing PR cannot be safely reused (`validate_reusable_draft_pr`).
- The reservation cannot be acquired (`LockError("held")` or `"ambiguous"`),
  or `reconcile_lanes` cannot attribute it.
- Isolation cannot be established (`assert_lane_preflight` or
  `validate_agent_roles` raises).
- Worker liveness is indeterminate: recoverable; the reservation is retained.
- `integrate` refuses a moved Feature head (`feature-head-mismatch`) or loses
  the Feature-branch compare-and-swap (`feature-branch-cas-lost`): stop and
  report; it is never forced.
- K3: attempt 4 on the same problem needs a human decision.
- The forecast reaches the operating page's escalation threshold.
- Feature completion (Feature → Review): this invocation ends.

## Resumability

Re-run `Implement Feature #N`. The reservation ref, the committed work on the
task and Feature branches, the task Statuses and the PR are the checkpoints:
`dia_lock.acquire` recognises its own `sessionId` and returns the record,
`reconcile_lanes` re-enters every lane with its recorded agent, worktree and
branch, and `select_next_tasks` resumes held lanes first. The same durable
state always yields the same plan, whichever session computes it.

## Status effects

- Feature: **Planning → Ready → In Progress → Review** (owned by `implement`).
- Task: **Planning → Ready**, **Ready → In Progress → Review**. A task is
  never closed and never set to Done here; that is `release`'s job, post-merge
  only.
- Only the coordinator writes Status; agents and reviewers write none.
