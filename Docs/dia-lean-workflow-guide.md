# Lean Engineering Workflow: Developer Guide

Authoritative source: `Docs/governance/dia-workflow-lean-technical-spec.md` (the technical contract) and `Docs/governance/dia-engineering-workflow-kernel.md` (the kernel). This guide is a developer-facing summary; those documents govern in case of conflict.

> **Package note.** Project values (repository, branches, owners, CI jobs, path-selection layout, canonical and authority documents) are read from `scripts/governance/dia-workflow-config.json`. The `dia-` names (`dia-review`, `dia-decision`, `dia-no-ci`, `dia_*.py`) are the workflow's own artifact names, not a project name. Feature artifacts live under `<feature_docs_dir>/<id>/`, where `feature_docs_dir` is a config key (default `Docs/features`). To adopt the workflow in a new project, follow `Docs/governance/adoption-playbook.md`.

This is the skills-based workflow: seven Claude skills with a mandatory coordinator and isolated task-agent execution model.

> **The lean workflow is the canonical workflow for Feature development in a project that has adopted it.**

## 1. Purpose

The lean workflow delivers a Feature through **seven composable Claude
skills** driven by the existing `gh` authentication of a configured human owner (`human_owner_github_logins`), plus
ChatGPT review-only gates and explicit human decision points. It uses
**8 GitHub statuses**, **2 core documents per Feature** (`PRD.md`,
`tech-spec.md`) plus a verification report, one draft PR, and structured
ChatGPT review comments.

Design goals : fast Feature delivery, minimal human intervention at
a small number of deliberate gates, autonomous multi-task implementation
between those gates, low artefact/API overhead, and risk-proportionate
ceremony — "the workflow must cost less than the Feature it delivers." It
introduces no App, no GitHub Actions orchestration, no always-on runner, no
database, no event store (spec header).

The implementation loop uses a **mandatory coordinator / isolated task-agent execution
model** for the Standard/High-Risk implementation loop: one coordinator
session per Feature, a fresh-context implementation agent per task in an
isolated worktree, and a distinct fresh-context reviewer — all serialised
through one atomic, non-expiring reservation per Feature. See §6 and §8.

## 2. When the workflow must be used

**Mandatory** for Feature-level engineering work in a project that has adopted the workflow and is
tracked through the GitHub Issue/Project lifecycle — i.e. any change large
enough to warrant its own Feature issue and go through `Define feature`. Every Feature runs through one of these lanes, selected at
`Define feature` time and re-checked during implementation (spec §11). Mode
(absent / `fast-fix` / `release-derived`) and risk (Standard vs High-Risk) are
**separate axes**: a Release-derived Feature can be Standard or High-Risk.

- **Standard** — the default end-to-end path.
- **Fast Fix** — explicit `Define feature --fast`, for a bounded, isolated,
  low-risk change (spec §2.8).
- **Release-derived** — explicit `Define feature --release-derived`, for a
  Feature implementing a bounded slice of an already-approved, frozen Release
  authority set bound to one immutable **Release authority epoch** (spec §2.1,
  §11). It writes **no Feature-local `PRD.md`**; its single definition-time
  artifact is a Release-derived implementation profile at `tech-spec.md`. It
  keeps every gate the Standard lane has except the PRD one.
- **High-Risk** — triggered when the actual change surface touches
  governance-workflow code, security/authorization, tenancy, migrations,
  shared architecture, or cross-cutting state-machine/replay behaviour (spec
  §11). Escalation is automatic when a guarded/shared surface is touched,
  not a one-time classification choice.

If a Fast-Fix Feature turns out to touch a High-Risk surface, or grows beyond
a single bounded/isolated unit, `implement` **must** stop and require
conversion to Standard/High-Risk (spec §2.8, §11).

## 3. When it is unnecessary

The workflow governs Feature-tracked engineering delivery, not every action
in the repository. It is not needed for:

- Ad-hoc investigation, local debugging, or read-only exploration that
  produces no shipped change.
- Work that never needs a GitHub Feature issue or a Status transition (the
  workflow's entire mechanism — skills, reservation, statuses — is anchored
  to a Feature issue number; there is nothing for it to do without one).
- Documentation-only or config-only edits so small they don't warrant a
  Feature (use ordinary judgement and the project's normal commit/PR
  process instead).

The workflow's non-goals are also a boundary on what it is *for*: it does not run polling/webhooks, is not an always-on platform,
and does not attempt to enforce anything outside a Feature's own Standard/
High-Risk/Fast-Fix lane.

## 4. Quick start

| Lane | Claude commands | ChatGPT reviews | Human decision gates |
|---|---|---|---|
| **Standard** | `Define feature`, `Write tech spec for #N`, `Plan tasks for #N`, `Implement Feature #N`, `Verify Feature #N`, `Release Feature #N` (6) | `Review planning for #N`, `Final acceptance review for #N` (2) | 1× `dia-decision` reply (the one planning package) + the `Release` authorization |
| **Fast Fix** | `Define feature --fast`, `Implement Feature #N`, `Release Feature #N` (3) | `Final acceptance review for #N` (1) | the `Release` authorization only |
| **Release-derived** | `Define feature --release-derived`, `Plan tasks for #N`, `Implement Feature #N`, `Verify Feature #N`, `Release Feature #N` (5) | `Review planning for #N`, `Final acceptance review for #N` (2) | 1× `dia-decision` reply + the `Release` authorization; the package's PRD slot is the literal `none` — the product requirement was approved upstream at the bound epoch |
| **High-Risk** | Standard's 6 | Standard's 2 + N × `Review implementation task #N` on risky tasks | Standard's gates + 1 explicit architecture-approval decision; **no further human planning approval** |

(spec §2.8, §11)

Minimal Standard-lane sequence a developer actually types:

```text
Define feature
Write tech spec for #N
Plan tasks for #N
Review planning for #N                  (ChatGPT; human posts the ONE dia-decision)
Implement Feature #N
Verify Feature #N
Final acceptance review for #N          (ChatGPT; no dia-decision — see §10)
Release Feature #N                      (with explicit in-session authorization)
```

`Status of #N` is available read-only at any point to see current Status,
the ready frontier, and the recommended next action (skill `feature-status`).

## 5. Standard versus high-risk work

Both lanes use the same seven skills and the same coordinator/isolated-agent
execution model for implementation (§6, §8). High-Risk **adds**, it does not
replace (spec §11):

- Opus-level architecture work during `tech-spec`.
- **One explicit human architecture-approval decision** before task planning,
  and therefore before the one planning review and decision (a genuine
  additional human gate, not automated).
- Stronger adversarial/integration/mutation testing (spec §13.2).
- A **variable number** of `Review implementation task #N` ChatGPT reviews on
  the risky tasks, instead of relying on the single final-acceptance review
  alone — so High-Risk interaction count is deliberately **not fixed**:
  Standard's 6 Claude + 2 ChatGPT commands, plus 1 architecture-approval
  decision, plus N risky-task reviews .

Standard tasks use the **same** coordinator/isolated-agent separation
architecture as High-Risk tasks — the difference is rigour, not the
execution model.

## 6. Coordinator, implementation-agent and review-agent responsibilities

This model applies to the **Standard/High-Risk implementation loop**
(`implement`'s per-task loop); Fast-Fix implements the Feature directly as a
single bounded work item without the coordinator/agent split described
below (spec §2.8; `skills/implement/SKILL.md` "Fast-Fix path").

**The coordinator** is the root Claude session running `Implement Feature
#N`. Exactly one coordinator exists per Feature at a time. Only the
coordinator may: select the eligible task, mutate GitHub Status/issue/PR
state, modify the official Feature branch, integrate task commits, decide a
task passed its completion gate, move a task to `Review`, or initiate
verification/release (`skills/implement/SKILL.md` "Roles and authority").

**The implementation agent** is a separate, fresh-context agent spawned per
task, running in an **isolated worktree on its own task branch**. It writes
code, tests, and durable checkpoint commits there and nothing else — it
never touches GitHub, the official Feature branch, or the PR. Its context bundle (`dia_implement.build_implementation_context`)
is deliberately bounded to the approved PRD/tech-spec revisions, the frozen
task body/checklist/matrix/critical-contracts, dependency facts, repository
paths, the current checkpoint, the worktree, and the task branch — the
coordinator's conversational history is **never** part of it.

**The reviewer** is a third, distinct, read-only fresh-context agent — never
the coordinator, never the implementation agent, never a retired reviewer
from an earlier correction on the same task. It reviews two axes: **Spec**
and **Standards**.

**Isolation is non-waivable.** When the required capability cannot be
established, the only permitted responses are pause, abort, or correct the
environment/scope — never running the implementation inside the coordinator
session, and no flag or prompt may offer that option (`skills/implement/SKILL.md`).

**What is actually guaranteed:** a sub-agent inherits the coordinator
session's credentials and filesystem, so mutation of official state cannot
be made technically impossible. **Detection**, not prevention, is the
enforceable guarantee — the coordinator brackets every delegated run with a
protected-state capture (`dia_lock.observe_protected_state` /
`dia_implement.diff_protected_state`) and fails the task closed on any
drift at all (empty allowed-drift set). A mutation made and perfectly
reverted inside the run leaves no drift and is not detected — the spec does
not claim otherwise.

## 7. Commands and lifecycle

All seven installed skills carry `disable-model-invocation: true` — they run
only when a human types the exact trigger phrase, never by model inference
(spec §2, AC1).

| Command | Skill | Model | Responsibility |
|---|---|---|---|
| `Define feature` / `Define feature --fast` / `Define feature --release-derived` | `feature-define` | Opus | Requirements intake, one question at a time; creates the Feature issue + branch; writes `PRD.md` (Standard/High-Risk), or a `dia-mode` marker + inline requirements (Fast-Fix), or a `dia-mode` marker + a Release-derived implementation profile at `tech-spec.md` and **no `PRD.md`, ever** (Release-derived) |
| `Convert feature #N to release-derived` | `feature-define` | Opus | The **only** non-creation entry path into the Release-derived mode: explicit human invocation, fail-closed preconditions (Feature/task identity and Git history preserved, implementation not started, marker and profile established, `PRD.md` moved not deleted and never retained beside the profile). Artifact absence never implies conversion |
| `Write tech spec for #N` | `tech-spec` | Opus | Designs architecture/contracts/security/rollback/testing; writes `tech-spec.md`. **Refuses a Release-derived subject** — that profile already exists and has one owner |
| `Plan tasks for #N` | `task-plan` | Opus | Decomposes into vertical/tracer tasks as native sub-issues with dependencies; computes the task-plan fingerprint |
| `Implement Feature #N` | `implement` | Sonnet High | Consumes the one approved **planning** decision at the current planning package id (or the `dia-mode` marker for Fast-Fix); runs preflight + the coordinator-owned implementation loop (§6, §8) |
| `Verify Feature #N` | `verify` | Opus | Builds the PRD→spec→tasks→implementation→tests traceability report; repairs in-scope gaps via `implementation-repair` |
| `Release Feature #N` | `release` | Sonnet Med | After explicit human authorization: pre-merge gate, squash-merge, post-merge closures, one closure summary |
| `Status of #N` | `feature-status` | Sonnet Low | Read-only: Status, ready frontier, recommended next action; performs no mutation |

(spec §2)

Three **shared procedures** are followed inline by the skills above — they
are never typed by a human and are not installed skills (spec §3):

| Procedure | Used by | Purpose |
|---|---|---|
| `apply-review` (`skills/_shared/apply-review.md`) | `implement`, and the Release-derived conversion (consume-decision step) | Reads the ChatGPT `dia-review` + the human `dia-decision` reply from GitHub and applies only the approved suggestion IDs; the planning package id is the whole freshness model, so nothing is recorded about the application itself |
| `scope-change` (`skills/_shared/scope-change.md`) | `feature-define`, `tech-spec`, `task-plan`, `implement`, `verify` | Presents the scope-change table; blocks the caller's Feature/Task on discovery of out-of-plan work until explicit human approval |
| `implementation-repair` (`skills/_shared/implementation-repair.md`) | `implement` (per-task), `verify` (in-scope traceability gaps) | Bounded, in-scope correction within the correction budget; never scope expansion |

ChatGPT review commands (posted as one immutable comment per review, read by
Claude, never edited by a human) are documented in
`Docs/governance/chatgpt-playbooks/README-lean.md`:

| Command | Playbook | Needs a `dia-decision`? |
|---|---|---|
| `Review planning for #N` | `review-planning.md` | yes (the one planning gate) |
| `Review implementation task #N` | `review-implementation-task.md` | no (optional/High-Risk) |
| `Review discovered bugs for #N` | `review-discovered-bugs.md` | no (optional) |
| `Final acceptance review for #N` | `final-acceptance-review.md` | no — the `Release` authorization is the acceptance decision |

ChatGPT never changes Status and never mutates the repository — it is
review-only in every playbook (spec §5, README-lean.md "Authority").

## 8. Branch, worktree, reservation and correction behaviour

**Branch.** `feature/<slug>` is created from the integration branch
(`integration_branch`) — never from or targeting `main` (spec §12).
`feature-define`/`implement` create or reuse it.

**Draft PR.** `implement` opens **one** draft PR per Feature early in
preflight, base = integration branch, refusing `main` at creation
(`dia_gh.create_draft_pr`). A resumed run reuses the existing PR only after
`dia_implement.validate_reusable_draft_pr` confirms it is OPEN, still a
draft, unmerged, and on the integration branch — otherwise it stops rather
than creating a second PR (spec §12; `skills/implement/SKILL.md` preflight).
No-`main` is re-checked a second time, immediately before merge, in
`release` (`dia_gh.squash_merge` refuses any base other than the integration
branch).

**Reservation (Standard/High-Risk only).** The atomic
mutual-exclusion primitive is `refs/dia/reservation/<feature>`, created by a
single `dia_gh.create_ref` call. GitHub's create-ref is create-if-absent:
the identical create repeated returns HTTP 422 "Reference already exists" —
that 422, a single server-side atomic operation, **is** the whole mutual-
exclusion guarantee (no check-then-create anywhere). The ref is keyed **per
Feature, not per task**, which is the mechanical form of "at most one active
reservation" (`scripts/governance/dia_lock.py` module
docstring; tech-spec.md "The atomic primitive").

The ref points at a JSON blob (the reservation record); state transitions
are persisted by **compare-and-swap** over the git wire protocol (`git push
… --force-with-lease`), never by `PATCH /git/refs` (probed and rejected —
it does not enforce fast-forward outside `refs/heads`). A lost CAS raises
`LockError("cas-lost")` and is **terminal** — never retried, never
force-overwritten (`dia_lock.py` docstring; `skills/implement/SKILL.md`).

The reservation is **non-expiring**: no TTL, lease, renewal, grace period,
or automatic takeover at any age. A contending session
gets exactly `held` or `ambiguous`, never the lock; a session recognising
its own `sessionId` resumes instead. The lifecycle is an explicit,
executable transition table
(`acquired → context-built → red-checkpointed → impl-checkpointed →
under-review → review-passed → coordinator-validated → integrated →
released`, with `correction-requested` returning to `impl-checkpointed`) —
anything not in `dia_implement.RESERVATION_TRANSITIONS` raises
`ImplementError`.

Six reservation fields (`reviewerAgentId`, `retiredReviewerAgentIds`,
`workerTermination`, `reviewPassed`, `reviewedTaskRevision`,
`correctionAttempts`) are **guarded** — each has exactly one validating
writer and can never be passed inside a plain transition's `updates`
(`dia_implement.RESERVATION_GUARDED_FIELDS`; `skills/implement/SKILL.md`).

**Correction budget.** At most **two consecutive** `implementation-repair`
attempts per distinct `problem_id`; the second failure on the same material
problem stops and escalates (spec §10). The budget is per-problem, not
global — a new distinct finding gets its own two attempts. `verify`'s
in-scope traceability repairs use a **separately bounded** cycle (also ≤2
consecutive attempts per gap), independent of `implement`'s per-task budget
(spec §10; `skills/verify/SKILL.md`).

A correction **unconditionally invalidates the review that preceded it**:
the `correction-requested` transition clears `reviewPassed`, retires the
outgoing `reviewerAgentId` into `retiredReviewerAgentIds` (append-only), and
increments `correctionAttempts`. A fresh, non-retired reviewer must then be
appointed before the task can reach `Review` again — the prior reviewer's
result is never reused, in this round or any later one
(`skills/_shared/implementation-repair.md`).

## 9. Required artefacts and GitHub status transitions

**Artefacts** :

| Artefact | Location | Owning skill | Template |
|---|---|---|---|
| `PRD.md` | `<feature_docs_dir>/<id>/PRD.md` | `feature-define` (Standard/High-Risk only; **never** for Release-derived) | `Docs/templates/PRD.md` |
| `tech-spec.md` | `<feature_docs_dir>/<id>/tech-spec.md` | `tech-spec` (standalone) — or `feature-define` at definition time, as the Release-derived implementation profile | `Docs/templates/tech-spec.md` |
| `verification.md` | `<feature_docs_dir>/<id>/verification.md` | `verify` | `Docs/templates/verification.md` |
| Task issues (native sub-issues + dependencies) | GitHub | `task-plan` | — |
| Draft/final PR | GitHub | `implement` / `release` | — |
| Closure summary comment | GitHub (on the Feature issue) | `release` | — |

Fast-Fix Features carry no `PRD.md`, `tech-spec.md`, or task issues — only
the `dia-mode` marker and inline requirements on the Feature issue body
(spec §2.8).

**Canonical documents.** The project's canonical documents (the `canonical_documents.paths` config key; neutral templates ship as `Docs/Architecture.summary.md`, the configured invariants file (`canonical_documents.invariants_path`), `Docs/glossary.md` and `Docs/codebase-state.md`) are enforced inputs and completion outputs of every Standard/High-Risk Feature. There is no separate audit machinery; correctness is carried by the following.

| Where | Obligation |
|---|---|
| `feature-define` / `tech-spec` | Read all four while designing; cite the architecture sections and applicable `inv#N`. |
| `task-plan` | Carry the applicable `inv#N` citations into each task contract. |
| CI (`validate_workflow.py` check 14) | A cited `inv#N` that is not **defined** in the configured invariants file (`canonical_documents.invariants_path`) fails — live, on every lean skill, shared procedure, playbook and template. |
| `verify` | Reread all four against the finished Feature and update the ones that genuinely changed. |
| final acceptance | May reject materially stale or wrong canonical documentation — a semantic judgement, never automated. |

Fast-Fix Features are exempt.

**Statuses.** Exactly eight values, same set for Feature and task issues
with distinct semantics: **Backlog · Planning · Ready · In Progress ·
Review · Blocked · Ready to Merge · Done** (spec §9; config
`scripts/governance/dia-workflow-config.json`). The configured GitHub Project
must carry exactly these Status options before the workflow runs (spec §14).

Feature transitions and owning skills (spec §9):

| From → To | Owning skill |
|---|---|
| (create) → Planning | `feature-define` |
| Planning → Ready | `implement` (preflight) |
| Ready → In Progress | `implement` (preflight) |
| In Progress → Review | `implement` |
| Review → Ready to Merge | `release` |
| Ready to Merge → Done | `release` (post-merge) |
| any → Blocked | originating skill, via `scope-change` |
| Blocked → prior state | originating skill |

Task transitions and owning skills:

| From → To | Owning skill |
|---|---|
| (create) → Planning | `task-plan` (never releases to Ready) |
| Planning → Ready | `implement` (preflight release / newly unblocked) |
| Ready → In Progress | `implement` |
| In Progress → Review | `implement` |
| any → Blocked | originating skill, via `scope-change` |
| Review → Done (+ close) | `release` (post-merge only) |

**Invariant:** a task is never closed or set Done before the Feature PR
merges — a completed task rests **open in Review**. Dependencies are
satisfied when a predecessor reaches **Review**, never by issue closure
(spec §9). Every Status write goes through the single
narrow helper `dia_gh.set_status(issue, expected_current, new_status)`,
which fails closed on either an expected-current mismatch or an unknown
Status option — there is no generic, user-facing set-status command (spec
§9 "5-status").

## 10. Verification, acceptance and release

**`Verify Feature #N`** runs once every child task is at `Review`. It builds
one traceability report (`verification.md`) tracing each approved PRD
requirement through the tech-spec element, the implementing task, the
delivering commit(s), and the exercising test(s). Gaps are classified:
**in-scope** gaps (work already required by the approved PRD/spec) are
corrected via `implementation-repair` and the report refreshed;
**out-of-scope or contradictory** gaps stop for human approval via
`scope-change` — never silently implemented (spec §2.5).
Fast-Fix Features skip `Verify` entirely — the fresh-context review inside
`implement` covers conformance (spec §2.8).

**Final acceptance** is the one review that takes **no** `dia-decision`.
`Final acceptance review for #N` is a combined conformance + product-
acceptance + critical-Standards ChatGPT review bound to the **current PR
head SHA**. A `pass` verdict is a **recommendation** and leaves the Feature
in `Review` — it does not itself change Status. The human's explicit
in-session `Release Feature #N` invocation **is** the acceptance decision
(spec §5, §7).

**`Release Feature #N`**, only after that explicit authorization:

1. Re-reads the live PR head, CI conclusion, and the newest valid
   final-acceptance review.
2. Runs the pre-merge readiness gate (`dia_release.assert_release_preflight`):
   PR OPEN and unmerged; base is the integration branch, never `main`; CI
   green; Feature at `Review`; final-acceptance `pass` bound to the
   **current** head SHA (a moved head is stale and stops the release).
3. Sets Feature `Review → Ready to Merge`, marks the draft PR ready, and
   **squash-merges** — the single real merge, only after every gate passed.
4. Post-merge, **children first**: sets each completed task `Review → Done`
   and closes it; confirms every child is closed; **then** sets the Feature
   `Ready to Merge → Done` and closes it last.
5. Posts one closure-summary comment.

(spec §2.6, §12; `skills/release/SKILL.md`)

## 11. Failure handling and recovery

**Resumability is checkpoint-based, not runner-based** — there is no
always-on process. An interrupted `Implement Feature #N` resumes by simply
being re-run; the durable checkpoints already live in GitHub/Git: committed
task-branch work, task Status (`In Progress` = mid-task, `Review` = skip),
the draft PR's existence/head SHA, and — for Standard/High-Risk — the
reservation ref itself, which `dia_implement.reconcile_reservation` turns
into a deterministic re-entry plan that reuses the recorded agent IDs,
worktree, and task branch rather than creating any of them again (spec
§13.1; `skills/implement/SKILL.md` "Resumability").

**Stop conditions** are explicit and finite per skill (not "stop whenever
unsure"). Common ones across `implement` (spec §2.4, and the fuller
fuller list in `skills/implement/SKILL.md`):

- A material PRD/spec change or a human product/architecture decision is
  required.
- A destructive/high-consequence action needs authorization.
- An external dependency blocks progress.
- The same material problem is unresolved after two consecutive
  `implementation-repair` attempts (`CorrectionBudget.exhausted`) —
  escalate, never attempt a third time.
- A pre-merge lifecycle-integrity violation is detected (e.g. a child task
  already `Done` before the Feature PR merged).
- The reservation cannot be acquired (`LockError("held")` — another session
  holds it, no takeover at any age; `LockError("ambiguous")` — the record
  cannot be attributed, never guessed at).
- Isolation cannot be established, or official-state drift is detected
  during a delegated run (`assert_no_agent_phase_drift`) — the task fails
  closed and is not integrated or moved to `Review`.
- **Worker termination cannot be confirmed** — the reservation is
  **retained**, blocking release, clearing, replacement, any new task, and
  any new worker until a human resolves it. Clearing it requires **both**
  explicit human destructive authorization **and** independently confirmed
  termination; authorization alone can never override an unconfirmed
  worker (`dia_lock.py` docstring "Recovery is human").
- A `scope-change` is required — the Feature/Task moves to `Blocked` and
  waits for explicit human approval (never inferred, never a ChatGPT
  recommendation) before resuming (`skills/_shared/scope-change.md`).

**Review/decision gates fail closed, always.** `apply-review`'s consumption
of a `dia-review`/`dia-decision` pair stops on `missing`, `rejected`,
`malformed`, or `stale` — a caught `GateError` is never treated as
permission to continue (spec §5.1, §6).

## 12. One concise end-to-end example

A Standard Feature, "Add export-to-CSV for the audit log":

1. **`Define feature`** — Claude (Opus) asks a few one-at-a-time questions
   (e.g. "Which columns are required?" with a recommended default), creates
   the parent Feature issue (`#N`, labelled and titled `[FEATURE]`), the
   branch `feature/audit-log-csv-export` from the configured integration branch (`integration_branch`), and
   commits `<feature_docs_dir>/audit-log-csv-export/PRD.md`. Status: create →
   `Planning`.
2. **`Write tech spec for #N`** — Claude reads the drafted PRD and the
   canonical documents, inspects the codebase for reuse, and commits
   `tech-spec.md` (architecture, contracts, security, rollback, testing). No
   gate of its own.
3. **`Plan tasks for #N`** — decomposes into a small set of vertical
   tasks (e.g. `T1` export endpoint, `T2` UI trigger), each a native
   sub-issue with a `dia-task` key and dependency edges, all left in
   `Planning`. Computes the task-plan fingerprint and then the planning
   package id over the PRD commit, the tech-spec commit and that fingerprint.
4. **`Review planning for #N`** (ChatGPT) — one combined review of the
   requirements, the design and the task plan, posting one immutable comment
   with a findings table and a `dia-review` envelope (`reviewType:
   "planning"`, bound to the package id). The human owner (a login in `human_owner_github_logins`)
   posts **one** `dia-decision` reply: the Feature's one final planning
   approval. Approval alone does not release tasks to `Ready`.
5. **`Implement Feature #N`** — preflight recomputes the package id and
   validates the one planning decision against it, creates the draft PR against the configured integration branch (`integration_branch`), sets
   Feature `Planning → Ready → In Progress`, and releases `T1`
   (no dependencies) to `Ready`. The coordinator then loops per task:
   acquire the Feature's reservation → delegate to a fresh implementation
   agent in an isolated worktree (writes a RED checkpoint, then the
   implementation) → a distinct fresh reviewer checks Spec + Standards →
   the coordinator validates (re-runs evidence, the completion gate) →
   integrates the task branch and moves the task to `Review` → releases the
   reservation and starts `T2` (now unblocked) the same way. Once every
   task is `Review`, Feature `In Progress → Review`.
8. **`Verify Feature #N`** — builds `verification.md` tracing each PRD
   requirement to spec, task, commit, and test; any in-scope gap is
   repaired in place and the report refreshed.
9. **`Final acceptance review for #N`** (ChatGPT) — one combined
   conformance/acceptance/Standards pass bound to the current PR head SHA.
   No `dia-decision` is posted for this one.
10. **`Release Feature #N`**, with the human's explicit in-session
    authorization — re-validates the gate, squash-merges into
    the configured integration branch (`integration_branch`) (never `main`), then closes `T1`/`T2`
    (`Review → Done`) and finally the Feature (`Ready to Merge → Done`),
    posting one closure summary.

## 13. Developer checklist

Before running a command, confirm:

- [ ] You are on the configured integration branch (`integration_branch`) or an existing Feature branch, and
      `gh` is authenticated (all skills assume this).
- [ ] You are invoking the **exact trigger phrase** for the skill you want
      (`Define feature`, `Write tech spec for #N`, …) — these skills never
      auto-invoke.
- [ ] For `implement` (Standard/High-Risk): the planning gate's ChatGPT
      review **and** your one `dia-decision` reply both exist, are unedited,
      and reference each other correctly, and the review covers the package id
      recomputed now — a malformed or stale pair stops the command, it does
      not skip the gate.
- [ ] You picked the right lane at `Define feature` time: default to
      Standard; use `--fast` only for genuinely bounded/isolated/low-risk
      work; expect automatic High-Risk escalation if the diff touches a
      guarded surface.
- [ ] You never authorize (and no one asks you to authorize) implementation
      running inside the coordinator session for a Standard/High-Risk task —
      isolation is non-waivable; the only responses to a failed isolation
      check are pause, abort, or correct the environment/scope.
- [ ] `Release Feature #N` is only ever invoked with **explicit, current**
      merge authorization from you — a ChatGPT PASS or a native GitHub
      `APPROVED` state is never sufficient on its own.
- [ ] After an interruption, you simply **re-run the same command**
      (`Implement Feature #N`, `Release Feature #N`, …) — do not manually
      patch Status, branches, or the reservation ref by hand.
- [ ] If a worker-termination cannot be confirmed after an interruption,
      expect the Feature to stay blocked until a human explicitly authorizes
      clearing the reservation — this is intentional, not a bug.
- [ ] Use `Status of #N` whenever you're unsure what state a Feature is in
      or what to do next — it is always safe (read-only, no mutation).
