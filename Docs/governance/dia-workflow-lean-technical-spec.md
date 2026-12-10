# Lean Engineering Workflow — Technical Specification

> **Package note.** The rules on this page are unchanged from the workflow this package was extracted from. Project values (repository, branches, owners, CI jobs, path-selection layout, canonical and authority documents) are read from `scripts/governance/dia-workflow-config.json`; the `dia-` names (`dia-review`, `dia-decision`, `dia-no-ci`, `dia_*.py`) are the workflow's own artifact names, not a project name. Feature artifacts live under the `feature_docs_dir` config key (default `Docs/features`): `<feature_docs_dir>/<id>/`.

> **Status:** the package's technical contract. The seven skills, the review/decision schemas and the helpers below are what the engine implements.
> **Repository:** the configured `repository` · **Integration branch:** the configured integration branch (`integration_branch`) · **Never target `main`.**

This document gives the implementation-ready contracts of the workflow. It introduces **none** of: GitHub Actions orchestration; a workflow App or new identity; always-on agents; event stores, custom refs, signatures, or databases; approval fields or derived state; a Feature Ledger, audit summaries, implementation-evidence comments, or rework-return; backward compatibility or migration; Spec Kit; additional human gates or installed skills.

Section numbers below map to the requested contract list.

---

## 1. What the package ships

The engine and helpers under `scripts/governance/` (the single GitHub helper `dia_gh.py`, `dia_envelope.py`, `dia_implement.py`, `dia_lock.py`, `dia_release.py`, `dia_ci_select.py`, `dia_config.py`, the validator `validate_workflow.py` and the installers), the seven skills under `skills/`, the shared procedures under `skills/_shared/`, the document templates under `Docs/templates/`, the ChatGPT playbooks under `Docs/governance/chatgpt-playbooks/`, and one configuration file, `scripts/governance/dia-workflow-config.json`, which holds every project-specific value: `repository`, `integration_branch`, `main_branch`, the eight `statuses`, `merge_method:"squash"`, the GitHub Project id and number, `required_ci`, `ci_selection`, `canonical_documents`, `release_authority`, `high_risk_paths`, `docs_config_paths` and `feature_docs_dir`. The config carries no transitions map, approval fields or evidence markers.

---

## 2. The seven installed skills — contracts

All seven carry `disable-model-invocation: true` and are the entire command surface. Each skill's SKILL.md must state: inputs, preconditions, operations, outputs, stop conditions, resumability. Models per the frozen plan.

### 2.1 `feature-define` — `Define feature [--fast | --release-derived]` (Opus)
- **Inputs:** typed requirements or a file path; `--fast` flag selects the Fast Fix lane (§2.8, §11); `--release-derived` flag selects the Release-derived lane (§11). The two flags are mutually exclusive, and the `dia-mode` vocabulary is a **closed** set of exactly `fast-fix` and `release-derived` (inv#74) — absence of the marker is the ordinary Standard/High-Risk state, never an inferred mode.
- **Preconditions:** on the configured integration branch (`integration_branch`) or a Feature branch; `gh` authenticated.
- **Operations:** inspect product/codebase; ask one decision/ambiguity/intent question at a time, each with a recommended answer (look facts up in the repo rather than asking); create the parent Feature issue; create the Feature branch (§12).
  - **Standard/High-Risk:** write `<feature_docs_dir>/<id>/PRD.md`.
  - **`--fast`:** write a **machine-locatable Fast-Fix mode marker** into the parent Feature issue body — a fenced ` ```dia-mode ` block `{ "v":1, "mode":"fast-fix" }` — capture **bounded requirements inline** in the same issue body, and create **no PRD, no tech spec, and no child task plan**.
  - **`--release-derived`:** write the mode marker `{ "v":1, "mode":"release-derived" }` into the parent Feature issue body **and**, in the same command, write a review-ready **Release-derived implementation profile** at `<feature_docs_dir>/<id>/tech-spec.md` — carrying a `dia-derived` binding block that names one immutable **Release authority epoch** and the identifiers the Feature implements, plus its Subordination, Authority binding, Escalation and Canonical Document Impact Plan sections. Create **no `PRD.md`, ever**: the approved product requirements are the frozen Release authority at the bound epoch. The profile is the mode's **closed** definition-time artifact set, and the canonical audit is seeded *and* resolved here (§2.2 never runs for this mode).
  - **Conversion (`Convert feature #N to release-derived`):** the only non-creation entry path, entered only by explicit human invocation and gated by fail-closed preconditions (identity and history preserved; implementation not started; the marker and profile established; `PRD.md` moved rather than deleted and never retained beside the profile). Artifact absence never implies conversion.
- **Outputs:** Feature issue (with `dia-mode` block for `--fast` / `--release-derived`); branch; `PRD.md` (Standard/High-Risk only); `tech-spec.md` as the derived profile (`--release-derived` only).
- **Stop conditions:** unresolved product decision; a scope question requiring human input; a conversion precondition that fails.
- **Resumability:** re-invocation detects an existing Feature/PRD/profile (or `dia-mode` block) and continues rather than duplicating.
- **Status:** Feature (create) **→ Planning** is owned by `feature-define` (§9). The Project must carry the eight Status options before the workflow runs (§14).

### 2.2 `tech-spec` — `Write tech spec for #N` (Opus)
- **Inputs:** Feature #N.
- **Mode gate:** **refuse a `release-derived` subject and stop**, before the PRD gate and before reading or writing anything. That Feature's `tech-spec.md` is a Release-derived implementation profile already produced at definition time (§2.1); it has exactly one owner and is never overwritten by a second writer. Approved Tech-Spec-review suggestions on a derived profile are applied through the existing `task-plan` precondition path, which the refusal names. Every other subject is unchanged.
- **Preconditions:** **consume the approved PRD-review `dia-decision` (§6, §7)** — stop if missing/rejected/malformed/stale.
- **Operations:** read approved PRD; inspect codebase; identify reuse; design architecture/contracts/schema/security/rollback/testing; ask only material decisions; write `<feature_docs_dir>/<id>/tech-spec.md`.
- **Outputs:** committed `tech-spec.md`.
- **Stop conditions:** PRD-decision gate fails; a material architecture decision needs the human; a `scope-change` is required.
- **Resumability:** idempotent — re-runs refresh the spec against the same approved PRD revision.
- **Status:** none.

### 2.3 `task-plan` — `Plan tasks for #N` (Opus)
- **Inputs:** Feature #N.
- **Preconditions:** **consume the approved tech-spec-review `dia-decision`.** This precondition is **identical for a `release-derived` Feature** — the derived profile lives at `tech-spec.md`, so the existing `reviewType = "tech-spec"` gate binds to it unchanged and no new review type, envelope or freshness rule is introduced. After a governed conversion, the pre-conversion approval does not carry: the plan must be **re-planned, reconciled by stable key, re-fingerprinted, re-reviewed and re-decided**, in that order, before implementation resumes.
- **Operations:** decompose into a small set of vertical/tracer tasks (independently verifiable, one-context-sized, explicit acceptance criteria); create task issues linked as native sub-issues with native blocking dependencies; compute and store the **task-plan fingerprint** (§8) — for the subsequent `Review task plan` envelope. Creates tasks in **Planning only**.
- **Outputs:** task issues; dependency edges; fingerprint.
- **Stop conditions:** dependency cycle/forward-reference; tech-spec-decision gate fails; a `scope-change` is required.
- **Resumability:** re-runs reconcile against existing task issues by the **stable task key** embedded in each body (§8), never by title-only matching, so tasks are never duplicated.
- **Status:** tasks create **→ Planning**. **Never releases to Ready** (release is `implement` preflight, §9).

### 2.4 `implement` — `Implement Feature #N` (Sonnet High)
> **Supersession note (Feature #710, Package B — parallel lanes).** The "one task at a time" reading of this section is superseded: the one reservation per Feature now holds up to `maxParallelTasks` task **lanes** (default 1; 2 or 3 only through an approved `dia-concurrency` design slot, and only once `dia_implement.PACKAGE_B_QUALIFIED` holds). A task starts beside other lanes only when `dia_implement.parallel_safe` proves it `PROVEN_DISJOINT` from every non-waiting lane; integration into the Feature branch stays strictly one at a time through the durable integration queue, exact-head and by compare-and-swap, with a re-anchor (merge, never rebase) and a fresh review whenever a lane's base moved; the protected-state bracket compares against an expected state over the coordinator's write-ahead journal. At one lane this reduces exactly to the serial loop below. The executable contract is `skills/implement/SKILL.md` ("Parallel lanes") and `skills/_shared/r4-operating-mode.md`; the lifecycle table in the execution-model bullet below is historical (#443 NR-5 collapsed it).
- **Inputs:** Feature #N. **First reads the parent Feature issue for a `dia-mode` block** (§2.1) to select the Fast-Fix vs Standard/High-Risk path.
- **Preconditions:**
  - **Standard/High-Risk:** **consume the approved task-plan-review `dia-decision`** (fresh vs current fingerprint).
  - **Fast-Fix (`dia-mode: fast-fix`):** **no** PRD/spec/task-plan review and **no** task-plan `dia-decision` are required.
- **Operations (preflight then loop):**
  - **Standard/High-Risk preflight:** validate the task-plan decision; create/use the Feature branch; create **one draft PR** targeting `integration_branch`, refusing `main` (§12); set Feature **Planning→Ready→In Progress**; set initial dependency-valid tasks **Planning→Ready**.
  - **Standard/High-Risk loop per frontier task:** Task **Ready→In Progress**; implement bounded scope; run focused tests (§13); **fresh-context internal review** (Spec + Standards axes); apply the shared `implementation-repair` procedure (§3) for in-scope defects within the correction budget (§10); set Task **→Review** (issue stays open); recompute the frontier and promote newly-unblocked **Planning→Ready** tasks (§9); continue without asking the human; run broader tests at the Feature boundary or when risk requires.
  - **Fast-Fix path (§2.8):** treat the **parent Feature as the single implementation work item** (no child tasks); create the draft PR; implement; run proportionate + focused tests; perform the fresh-context review; apply `implementation-repair` within budget; move the **Feature Planning→Ready→In Progress→Review**. **Before/while implementing, if the actual surface is High-Risk (§11) or no longer bounded/isolated, STOP and require conversion to Standard/High-Risk** (§2.8) — do not continue in Fast-Fix.
  - **Standard/High-Risk execution model (Feature #318, executable — not prose).** The Standard/High-Risk loop above runs as six coordinator-owned phases — **acquire → delegate → review → validate → integrate → release** — over **one atomic, non-expiring reservation per Feature** (`refs/dia/reservation/<feature>`, created by a single create-if-absent `create_ref`; the 422 on a second create IS the mutual exclusion). Each phase boundary is a recorded lifecycle transition, and the lifecycle is code:
    - `dia_implement.RESERVATION_TRANSITIONS` — the legal transition table (`acquired → context-built → red-checkpointed → impl-checkpointed → under-review → review-passed → coordinator-validated → integrated → released`, with `correction-requested` returning to `impl-checkpointed`). Anything absent from it raises `ImplementError`.
    - `dia_implement.apply_reservation_transition` — pure; `dia_lock.transition` persists the result by **compare-and-swap** (`git push … --force-with-lease`). A lost CAS raises `LockError("cas-lost")` and is terminal: never retried, never force-overwritten. **The reservation blob is written by both routes** — `git hash-object -w --stdin` into the local object store *and* the REST `git/blobs` endpoint — because `create_ref`/`delete_ref` are REST calls needing the object server-side while the CAS is a `git push` from the checkout needing it locally. Git objects are content-addressed, so the two SHAs must match; they are compared and a divergence fails closed, since it could only mean the routes saw different bytes. Creating the blob server-side only produced `fatal: bad object` on every live transition (found by the R33d pilot, not by review — no stub can see it, because a stub gives both routes one store; hence the opt-in real-boundary test).
    - **Correction invalidates review (PRD R16–R18).** The `correction-requested` edge unconditionally clears `reviewPassed`, retires the outgoing `reviewerAgentId` into the durable `retiredReviewerAgentIds`, clears `coordinatorRerunResult` and increments `correctionAttempts`. `dia_implement.assert_review_usable` then treats a review as usable only when it passed AND covered the revision now on the branch; `dia_implement.assign_fresh_reviewer` refuses the coordinator, the implementation agent, the current reviewer and every retired reviewer.
    - **Correction budget.** `dia_implement.assert_correction_permitted` reserves an attempt before the repair (`CorrectionBudget.MAX_ATTEMPTS = 2` per `problem_id`) and escalates via `should_escalate` instead of attempting a third.
    - **Gate before integration and before `Review`.** `dia_implement.assert_integration_permitted(record, current_task_revision=…)` refuses unless the state is exactly `coordinator-validated`, the review passed, a `coordinatorRerunResult` is recorded, **and** the review covered the revision now on the branch (so a repair made without a lifecycle transition still blocks). The `Review` half is a real code path, not prose: `dia_lock.move_task_to_review` evaluates the gate and only then calls `dia_gh.set_status(task, "In Progress", "Review")`; on refusal no Status is written. The gate additionally requires an **assigned, non-retired, pairwise-distinct reviewer** (`assert_reviewer_assigned`), so a corrected task whose successor reviewer was never appointed cannot reach `Review` — appointing one is a coordinator step that nothing can force, which is why it is re-checked where its absence would do harm. A bare `set_status` for that transition is prohibited, but honestly bounded: `dia_gh.set_status` remains callable, so this is the intended path rather than the only reachable one — prevention is best-effort and **detection** (the empty-allowed-drift protected-state bracket) is the guarantee, per R42–R44.
    - **Review outcomes have one validating writer.** `reviewPassed`/`reviewedTaskRevision` are guarded and written only by `dia_implement.record_review_outcome`, which requires an assigned, non-retired reviewer; `correctionAttempts` is guarded, written only by the correction edge, and **read** by the integration gate (it may never sit below the number of recorded retirements).
    - **Guarded reservation fields, at the DURABLE layer.** `reviewerAgentId`, `retiredReviewerAgentIds`, `workerTermination`, `reviewPassed`, `reviewedTaskRevision` and `correctionAttempts` (`dia_implement.RESERVATION_GUARDED_FIELDS`) each have exactly one validating writer. Guarding a transition's `updates` alone was **not** sufficient and was overstated for two correction rounds: `dia_lock.transition` used to serialise the caller's base record, so a rebuilt, subsetted or merely incomplete record erased a retirement durably, with a valid CAS and no hostile intent. Two properties now carry the claim: `transition` reads the durable blob, refuses with `LockError("guarded-field-drift")` when the supplied record disagrees on any guarded field (absence counts), and applies the transition to the **durable** record rather than the supplied one; and `dia_lock.apply_guarded_write(client, feature, expected_oid, writer, **kwargs)` — the only durable path for a guarded field — takes **no caller-supplied base record**, applying the pure validating writer (`assign-reviewer` / `review-outcome` / `worker-termination`) to the durable blob. Every durable or Status writer in `dia_lock` consults the durable record first; `acquire` is the sole exception, because it is the CREATE and its 422 is what stops it overwriting an existing reservation.
- **Outputs:** commits; draft PR; Status updates.
- **Stop conditions (only these):** material PRD/spec change required; human product/architecture decision required; destructive/high-consequence action needs authorization; external dependency blocks; same material problem unresolved after two consecutive attempts; final review gate reached; **(Fast-Fix) surface is High-Risk or no longer bounded → convert.**
- **Resumability:** §12.
- **Status:** Feature **Planning→Ready→In Progress→Review** (both paths); Task **Planning→Ready**, **Ready→In Progress→Review** (Standard/High-Risk only).

### 2.5 `verify` — `Verify Feature #N` (Opus)
- **Inputs:** Feature #N.
- **Preconditions:** all tasks in Review.
- **Operations:** build a PRD→spec→tasks→implementation→tests traceability report (`<feature_docs_dir>/<id>/verification.md`); for in-scope gaps (work already required by the approved PRD/spec), correct via the shared **`implementation-repair` procedure** (§3) — **not** by model-invoking the disabled `implement` skill — within the verification-repair budget (§10); refresh the report. Out-of-scope gaps stop for human approval (§8-plan).
- **Outputs:** `verification.md`; any repair commits.
- **Stop conditions:** out-of-scope gap; contradictory requirement; repair budget exhausted on the same gap.
- **Resumability:** report regenerated from live state each run.
- **Status:** none directly (the calling repair path owns any Task change).

### 2.6 `release` — `Release Feature #N` (Sonnet Med)
- **Inputs:** Feature #N; **explicit in-session merge authorization** (which is itself the human acceptance decision, §7).
- **Preconditions:** the **final-acceptance PASS** (a recommendation) bound to the **current PR head SHA**; no unapproved scope change; required CI green.
- **Operations (release preflight then merge):** re-read PR head; **re-assert base == `integration_branch`, refuse `main`** (§12); verify CI + the final-acceptance envelope is a PASS bound to the current head; set Feature **Review→Ready to Merge**; **squash-merge**; **only after merge:** set each child task **Review→Done** and close; set Feature **Ready to Merge→Done** and close last; post one concise closure summary.
- **Outputs:** merge commit; closures; closure summary.
- **Stop conditions:** head moved after authorization; CI not green; final-acceptance stale/absent; base ≠ integration branch.
- **Resumability:** idempotent — re-run detects an already-merged PR and completes only outstanding closures.
- **Status:** Feature **Review→Ready to Merge→Done**; Task **Review→Done** (post-merge only).

### 2.7 `feature-status` — `Status of #N` (Sonnet Low)
- **Inputs:** Feature #N. **Read-only.**
- **Operations:** report current Status, ready frontier, next action.
- **Outputs:** text. **Sets no Status; performs no mutation** (contains no mutation operation — §5-status, AC17).

### 2.8 Fast-Fix contract (executable)

Fast Fix is a bounded, isolated, low-risk lane with **no separate planning artifacts and no `Verify Feature` command**:

1. **`Define feature --fast`** records the machine-locatable `dia-mode` marker (`{ "v":1, "mode":"fast-fix" }`) on the parent Feature issue, captures bounded requirements inline in the issue body, creates the Feature branch, and creates **no PRD, no tech spec, and no child task plan**.
2. **`Implement Feature #N`** recognizes the recorded mode and **does not require** any PRD/spec/task-plan review or a task-plan `dia-decision`. It treats the **parent Feature as the single implementation work item**, creates the draft PR, implements, tests (proportionate + focused), performs the fresh-context Spec+Standards review, and moves the **Feature Planning→Ready→In Progress→Review**.
3. **Fast Fix skips the separate `Verify Feature #N` command** (there is no multi-task traceability graph to reconcile; the fresh-context review covers conformance).
4. It **still requires** a final **ChatGPT acceptance review bound to the current PR head** and the **explicit in-session `Release` authorization** (which is the human acceptance decision, §7). `Release Feature #N` runs unchanged.
5. **Conversion guard:** if, at any point, the actual surface is **High-Risk (§11)** or **no longer bounded/isolated**, `implement` **stops** and requires conversion to Standard or High-Risk (record the reason on the issue, **remove** the `dia-mode` marker, and proceed via the planning gates) before continuing. This guard may transition **only** back to the normal Standard/High-Risk path: it removes the marker and replaces it with nothing. It may **never** replace the marker with another mode value, `release-derived` included — that would be a conversion after implementation had already started, reached without any of the governed conversion preconditions.
6. **Standard and High-Risk behaviour is unchanged** by this contract.

Fast-Fix human accounting: **3 Claude** commands (`Define feature --fast`, `Implement`, `Release`) **+ 1 ChatGPT** (`Final acceptance review`); the only decision gate is the `Release` authorization.

---

## 3. Shared procedures (reference instructions, not installed skills)

Embedded instruction blocks the seven skills follow inline. They never carry `disable-model-invocation`, are never typed by the human, and never cause the model to auto-invoke a disabled skill.

| Procedure | Followed by | Contract |
|---|---|---|
| `apply-review` | `tech-spec`, `task-plan` (and any planning re-gate) | Read the immutable review + the human `dia-decision` reply from GitHub (§5–§7); validate strictly; apply **only** approved suggestion IDs to PRD/spec/tasks; record lineage (§7). |
| `scope-change` | `implement`, `verify`, `tech-spec`, `task-plan` on discovery | Present the scope-change table; move the caller's Feature/Task **→Blocked**; on human approval update authoritative docs/tasks and the caller restores the prior Status (§9) and resumes. |
| `implementation-repair` | `implement` (per-task) and `verify` (in-scope traceability repair) | Bounded, **in-scope** correction only: edit the material set, run focused tests, refresh evidence; **no scope expansion**; obey the correction budget (§10). Lets `verify` repair without invoking the `implement` skill. The **calling** skill owns any Status change. |

---

## 4. `dia_gh.py` — minimal public API

Trimmed from `github_workflow_client.py`, preserving its hardened transport (UTF-8-strict `gh_json`; scalar-only GraphQL variable rule; repository/Project-scoped reads; live field-option resolution). Constructed via `GitHubWorkflowClient.from_config(config)` equivalent (`DiaGh.from_config(config)`); **never** literal repo/Project values inline.

```
class DiaGh:
  # transport (retained verbatim behaviour)
  gh_json(*args) -> Any                       # UTF-8 strict; fail-closed on empty/malformed
  gh_graphql(query, variables=None, headers=None) -> dict   # scalars only; dict/list rejected
  resolve_authenticated_actor() -> str        # gh api user --jq .login (no fallback)

  # issues
  read_issue(n) -> dict
  create_issue(title, body_file|body, assignee=None) -> int
  comment_on_issue(n, body_file|body) -> str
  close_issue(n, reason="completed") -> None
  list_issue_comments(n) -> list[dict]         # paginated; provenance fields retained (§6)

  # sub-issues / dependencies
  link_sub_issues(parent_id, child_ids) -> list[str]
  list_sub_issue_states(parent_n) -> list[dict]   # child number + Status (frontier input, §9)
  get_parent_issue(n) -> int | None
  link_blocked_by(blocked_issue, blocking_issue) -> None   # create native blocked-by dependency
  read_dependency_edges(feature_n) -> list[list[int]]      # normalized [blocked, blocking] edges
                                                           #   across the Feature's task graph (§8)

  # comments (provenance for §6)
  read_comment(comment_id) -> dict   # {id, body, authorLogin, issueUrl, createdAt, updatedAt};
                                     #   issueUrl carries repo+issue provenance (API association)

  # project (single configured Project)
  project_item_id(n) -> str
  read_field_value(n, field_name) -> str | None   # configured-Project-scoped
  set_field_by_name(n, field_name, value) -> None # live option resolution; validates membership
  # -- Project status inventory (read-only) --
  export_project_items() -> list[dict]   # [{itemId, contentNumber, statusName}] for every item
  status_field_options() -> list[dict]   # [{id, name}] current Status single-select options

  # PR + branch (new thin wrappers over `gh`)
  find_feature_pr(head_branch) -> int | None     # locate the Feature PR by head branch
  read_pr(pr_number) -> dict                      # {number, state, isDraft, merged, headSha, baseRef}
  create_draft_pr(head, base, title, body_file) -> int   # refuses base == main_branch
  mark_pr_ready(pr_number) -> None
  squash_merge(pr_number) -> None                # refuses base != integration_branch (re-checked)
  ci_conclusion(pr_number) -> str                # Checks via REST

  # narrow status mutation (internal; NOT a user-facing command — §5-status)
  set_status(issue, expected_current, new_status) -> None  # live read + optimistic-concurrency;
                                                           #   fail-closed on mismatch / unknown status
```

**Guards baked in:** `create_draft_pr`/`squash_merge` refuse `main` (both call `reject_main(base)`); `set_field_by_name`/`set_status` never set an option that does not exist (fail-closed); `set_status` fails closed on an expected-current mismatch (optimistic concurrency, §5-status); no method performs a merge without an explicit caller request; no method targets `main`. These are **thin wrappers only** — no lifecycle derivation, no generic orchestration engine.

---

## 5. `dia-review` / `dia-decision` schemas & validation

One immutable ChatGPT review comment carries the human-readable table **plus** a fenced ` ```dia-review ` JSON block. The human posts a **separate reply** with a ` ```dia-decision ` block **for the three planning gates only** (PRD, tech-spec, task-plan); **final acceptance takes no `dia-decision`** (§7).

**`dia-review` v1 (required fields, closed set):**
```json
{ "v": 1,
  "reviewType": "prd | tech-spec | task-plan | task | discovered-bugs | final-acceptance",
  "subject": <feature-or-task-issue-number>,
  "reviewedRevision": "<doc-commit-sha | pr-head-sha | task-plan-fingerprint>",
  "verdict": "pass | changes-requested | blocked",
  "suggestions": [ { "id": "S<n>", "classification": "blocking | scope-change | optional" } ] }
```
Validation (fail-closed): `v==1`; `reviewType` ∈ set and equals the requested type; `subject` equals the requested issue; `reviewedRevision` present and non-empty; `verdict` ∈ set; `suggestions[].id` unique and matching `^S\d+$`; `classification` ∈ set; **any unknown key or missing required field ⇒ malformed ⇒ cannot gate.**

**`dia-decision` v1 (planning gates only):**
```json
{ "v": 1,
  "reviewCommentId": <github-comment-id>,
  "decision": "accept | reject",
  "approvedSuggestionIds": ["S1"],
  "rejectedSuggestionIds": ["S2"] }
```
Validation (fail-closed): `v==1`; `reviewCommentId` resolves to a `dia-review` comment on the same subject (provenance, §6); `decision` ∈ set; every id in `approved`/`rejected` exists in that review's `suggestions[]`; `approved ∪ rejected` == the review's id set exactly (no unknown, no missing); the two id sets are disjoint. `decision:"accept"` with empty id lists is valid when the review had no suggestions. A ChatGPT `verdict` is never approval; only a valid `accept` `dia-decision` authorizes application; only the in-session `Release` authorization authorizes release.

---

## 6. Comment provenance, pagination, fail-closed input handling

- **Locating envelopes:** page through **all** comments (via `list_issue_comments`, fully paginated), **deduplicate by comment ID**, and scan each for a fenced block tagged `dia-review` / `dia-decision`; parse **only** that block as JSON. Prose is never parsed.
- **Exactly one envelope per comment:** a comment carrying zero or more than one matching envelope block of the relevant type is rejected (ambiguous ⇒ fail closed).
- **Repository + subject provenance:** every review and decision comment must belong to the **configured repository** and the **expected issue/PR** (via the API's own comment→issue association from `read_comment().issueUrl`, never a constructed URL). A `dia-decision`'s `reviewCommentId` must reference the **exact** review comment it decides.
- **Decision author:** the planning-decision author (`read_comment().authorLogin`) must equal a login in `human_owner_github_logins`. **Acknowledged limitation:** because Claude and the human share the same authenticated GitHub session, this is a **procedural** check, not cryptographic identity separation — the spec does not claim otherwise.
- **Immutability by timestamp:** comments intended to be immutable (the `dia-review` and the `dia-decision`) must have **unchanged `createdAt`/`updatedAt`** (equal, or unchanged since consumption). An edited timestamp ⇒ the gate is invalid.
- **Newest-authoritative, no silent fallback:** the **newest** candidate `dia-review` of the requested type on the subject is authoritative. If that newest candidate is **malformed, edited, duplicated, or provenance-invalid**, the gate **fails closed** — it must **never** fall back to an older valid review.
- **Malformed/duplicate/missing:** any JSON parse error, duplicate key, unknown field, missing required field, or absent envelope ⇒ **fail closed** (gate does not pass); the skill stops and reports, never guesses.
- **Encoding:** all reads go through `gh_json` (UTF-8 strict) so non-ASCII review content never corrupts parsing.

---

## 7. Review → decision → approved-change lineage

1. ChatGPT posts an immutable `dia-review` bound to `reviewedRevision`.
2. For a planning gate, the human posts a `dia-decision` reply referencing `reviewCommentId`.
3. `apply-review` applies **only** `approvedSuggestionIds`; the resulting commit message / PR description records the lineage **reviewed revision → review comment id → decision comment id → resulting commit SHA**.
4. **Gate acceptance:** the gate passes only when the resulting commit's changes are **exactly** the approved suggestion set. Any additional unapproved material change (material = requirements, acceptance criteria, architecture, public contracts, security posture, approved scope) invalidates the gate; non-material edits (wording/refactor/comments) do not.
5. **Re-review** is required only when the applied result introduces a **material** change not already represented and approved in that review (routed via `scope-change`). Applying approved items alone never forces re-review.
6. **Final acceptance:** takes **no** `dia-decision`. The `final-acceptance` `dia-review` PASS is a recommendation bound to the **current PR head SHA**; the human's explicit in-session `Release Feature #N` authorization **is** the human acceptance decision. `release` re-binds to the live head before merging.

---

## 8. Task-plan fingerprint — deterministic normalization

`task-plan` and any `Review task plan` bind to a SHA-256 fingerprint, computed on demand, stored **only** inside the review envelope (no task-plan document/ledger/event store). It fingerprints **only** the task number, the stable task key, the complete normalized issue body, and the directed dependency edges — **acceptance criteria are not separately extracted or hashed** because they are already part of the canonical issue body:

```
fingerprint = sha256( canonical_json({
  "tasks": [ { "n": <issue-number>,
               "key": "<stable-task-key>",          # e.g. W1..W6; embedded in the issue body
               "body": normalize(complete_issue_body) }
             ... ],                                   # ordered by issue-number ascending
  "edges": [ [<blockedIssue>, <blockingIssue>], ... ] # directed; list sorted lexically
}) )
```
`normalize(text)`: strip leading/trailing whitespace; collapse internal whitespace runs to a single space; normalize line endings to `\n`; **NFC** Unicode; preserve semantic case. `canonical_json`: **UTF-8, sorted keys, no insignificant whitespace.** Tasks ordered by issue number; edges sorted lexically. The fingerprint is stable across re-reads of unchanged tasks and changes iff a task number, stable key, normalized body, or a dependency edge changes.

**Stable task key:** each task issue body embeds a machine-locatable key (a fenced ` ```dia-task ` block `{ "v":1, "key":"W1" }`). `task-plan` resumption reconciles existing tasks by this **stable key**, never by title-only matching, so re-runs never duplicate tasks.

---

## 9. Status transitions & owning skills

Eight values; Feature and task semantics distinct. **Every permitted transition has explicitly named owning skills; no unlisted component may perform it.** A state may have more than one named owner. **ChatGPT never changes Status.** No generic set-status, derived state, or reconciliation.

**Feature transitions:**

| From → To | Owning skill | Trigger |
|---|---|---|
| (create) → Planning | `feature-define` | Feature created |
| Planning → Ready | `implement` (preflight) | approved task-plan decision consumed |
| Ready → In Progress | `implement` (preflight) | loop begins |
| In Progress → Review | `implement` | all tasks reached Review |
| Review → Ready to Merge | `release` | merge authorization + final-acceptance PASS bound to head |
| Ready to Merge → Done | `release` (post-merge) | squash-merge completed |
| any → Blocked | originating skill (via `scope-change`) | scope/human decision pending |
| Blocked → prior state | originating skill | decision resolved |

**Task transitions:**

| From → To | Owning skill | Trigger |
|---|---|---|
| (create) → Planning | `task-plan` | task created (never Ready here) |
| Planning → Ready | `implement` | preflight release / newly unblocked (predecessors in Review) |
| Ready → In Progress | `implement` | task selected |
| In Progress → Review | `implement` | implementation-complete (bounded impl + focused tests + internal review) |
| any → Blocked | originating skill (via `scope-change`) | scope/human decision pending |
| Review → Done (+ close) | `release` (post-merge only) | Feature PR merged |

**Invariant:** a task is never closed or set Done before the Feature PR merges; a completed task rests **open in Review**. Backlog = deferred/not-admitted work; never auto-promoted.

### 5-status. Status enforcement (honest and lean)

- The transition-ownership tables above are **skill contracts** (which skill instructions perform which transition), retained as documentation.
- All Status writes go through one **narrow internal helper**: `set_status(issue, expected_current, new_status)` — it performs a **live configured-Project read** of the current Status and an **optimistic-concurrency check**: if the live value ≠ `expected_current`, or `new_status` is not a configured option, it **fails closed** and mutates nothing.
- **No generic user-facing set-status command** is exposed; `set_status` is an internal helper, not a skill.
- The spec **does not claim runtime identification of the calling Claude skill** — enforcement is by (a) optimistic concurrency at write time and (b) **static validation** that only the approved skill instructions contain a Status-mutation call.
- **No transitions engine and no reconciliation.**

---

## 10. Correction budgets & scope-change

- **Per task/finding:** at most **two consecutive** `implementation-repair` attempts on the same material problem; on the second failure, stop and escalate.
- **Verification-repair:** a **separately bounded** cycle — at most two consecutive repair attempts per identified traceability gap — independent of the per-task budget.
- **Per-problem, not global:** a new distinct finding resets its own budget.
- **Escalate only when:** the same material problem persists past its budget; a scope decision is required; or a §2.4 stop condition applies.
- **Scope-change table** (via the `scope-change` procedure) — no silent scope change; nothing proceeds until human approval and the authoritative docs/tasks are updated:

  | Proposed change | Why required | Consequence if omitted | PRD/spec impact | Task impact |

- **Discovered bugs** classified (fix-in-task / small-blocker-in-task / significant-blocker→one linked issue+stop / unrelated→separate issue / enhancement→deferred / scope-changing→stop). No issue-spam.

---

## 11. Mode selection — Fast Fix / Release-derived / Standard / High-Risk

**Mode and risk/lane are separate axes.** Mode (absent / `fast-fix` / `release-derived`) says which planning artifacts a Feature produces; risk/lane (Standard vs High-Risk) says how much adversarial scrutiny it gets. A Release-derived Feature can be Standard or High-Risk, and the High-Risk architecture-approval decision is unaffected by mode.

- **Fast Fix:** explicit `Define feature --fast` (full contract in §2.8). Skips the PRD/tech-spec/task-plan ChatGPT reviews, the multi-task plan, **and the `Verify Feature` command**; still: bounded requirements, draft PR, Sonnet High implementation, proportionate + focused tests, Claude fresh-context review, **one final ChatGPT acceptance review bound to the final PR head**, human merge authorization, `release`. **Converts to Standard/High-Risk** (stops for the planning gates) if the actual surface is High-Risk or no longer bounded/isolated (§2.8).
- **Release-derived:** explicit `Define feature --release-derived`, for a Feature that implements a bounded slice of an **already-approved, frozen Release authority set** bound to one immutable **Release authority epoch**. It removes a duplicated *artifact*, not a control: **no Feature-local `PRD.md` and no PRD review**, because the product requirements are already approved upstream; but it **keeps** the Tech-Spec gate (over the derived profile at `tech-spec.md`, via the existing `tech-spec` review type), the task-plan gate, `Verify`, the final acceptance review and the `Release` authorization, and it is **fully audited** under inv#CDA-1 — it is never exempt. Subordination is held by two mechanisms with an honest boundary: **structural** violations (unknown namespace, identifier undefined at the epoch, mode/binding disagreement, a `PRD.md` standing beside the profile) fail closed in workflow code; **semantic** authority violations — a profile citing a real identifier while locally altering what it authorises — are for the independent Tech-Spec reviewer, surfaced through the profile's mandatory Escalation section. Converts *into* the mode only by explicit governed migration (§2.1); the Fast-Fix conversion guard may never convert *to* it (§2.8).
- **Standard:** the default end-to-end path (six Claude commands + four ChatGPT reviews).
- **High-Risk (classification by actual change surface):** governance-workflow code; security/authorization; tenancy; migrations; shared architecture; cross-cutting state-machine/replay behaviour. Adds Opus architecture work; **one explicit human architecture-approval decision** after the tech-spec gate; stronger adversarial/integration testing; a variable number of `Review implementation task` ChatGPT reviews on risky tasks. Classification is driven by the actual diff surface, not by file count alone; escalation is automatic when a guarded/shared surface is touched.

---

## 12. Branch, draft-PR target, no-main, release preflight

- **Branch creation:** `feature/<slug>` from `integration_branch` (`integration_branch`). `feature-define`/`implement` create or reuse it; never branch from or target `main`.
- **Draft-PR target validation:** `create_draft_pr` sets `base == integration_branch` and **refuses `main`** at creation. One draft PR per Feature, opened early in `implement`.
- **No-main safeguard (two points):** enforced at draft-PR creation **and** re-asserted in `release` immediately before merge (`squash_merge` refuses any base ≠ `integration_branch`).
- **Release preflight:** re-read live PR head SHA; confirm base; confirm CI green (or, only for a project whose Product Owner enabled `required_ci.no_ci` and that has no required workflow, one valid `dia-no-ci` evidence comment at the exact head, authored by a Product Owner who attests independent verification (account membership does not by itself prove independence), which is verification evidence and never CI success); confirm the final-acceptance PASS is bound to the current head; confirm no unapproved scope change; only then mark ready and squash-merge.

---

## 13. Checkpoint/resume & test contracts

### 13.1 Resume
> **Supersession note (Feature #710, B1).** The reservation blob now holds a **v2** record with a `lanes` list, the concurrency limits and the integration queue (a v1 blob is read through a single-lane bridge). Resume reconciles **every** lane with `dia_implement.reconcile_lanes(record, observed_world)` — deterministic, per-lane, failing closed with `reservation-not-attributable` — and integrates nothing until every lane has reconciled. The coordinator's write-ahead journal at `<git-common-dir>/dia/coordinator/<feature>.json` carries the open protected-state brackets across a crash; a missing or corrupt journal leaves them indeterminate, and those lanes stop for a lane-local `lane-bracket-window` decision. `reconcile_reservation` below is the single-lane view of the same rule.

Interrupted implementation resumes by re-running `Implement Feature #N`. Durable checkpoints already in GitHub/Git: committed per-task work on the Feature branch; task Status (In Progress = resume mid-task; Review = skip); the draft PR (existence + head SHA). On resume `implement` reads task Statuses + branch, skips Review tasks, resumes any In Progress task, recomputes the frontier (§9), and proceeds. **No always-on runner.**

**Standard/High-Risk resume is reservation-driven (Feature #318).** The authoritative checkpoint is the reservation blob behind `refs/dia/reservation/<feature>` — still no repo state file and still no runner, because the record rides in Git as a blob a ref points at. Re-acquisition is the same single `create_ref`; the ref already exists, so the create loses with 422 and the session recognises **itself** by `sessionId` and resumes. `dia_implement.reconcile_reservation(record, observed_world)` then produces the re-entry plan and is **deterministic** (PRD R38): the same record plus the same observed facts always yield the same conclusion, independent of timing, of ordering, and of which session performs it. The plan reuses the recorded `implementationAgentId`, `reviewerAgentId`, `worktree` and `taskBranch`, and states explicitly that **no `create_ref`, no second worktree, no second implementation agent and no new task** are required or permitted — so a resumed run cannot duplicate any of them. A record that cannot be attributed, or an observed world that contradicts it (absent ref, missing worktree, more than one active reservation), **fails closed** (`IsolationError("reservation-not-attributable")`) rather than being guessed at. A reviewer retired by a correction leaves `freshReviewerRequired: true`, so a resume after a correction cannot silently reuse the invalidated review.

### 13.2 Risk-proportionate tests
- **Per task:** focused unit/contract tests for the task's material set, during implementation.
- **Feature boundary:** broader/integration tests once (or earlier if a task touches a High-Risk surface).
- **Docs-only / config-only:** lint + schema-validate only.
- **High-Risk:** adversarial + integration tests, **real producer→consumer contract tests** (no fabricated-evidence tests), plus a dedicated ChatGPT high-risk review.
- **Full suite:** only at the final Feature boundary for Standard/High-Risk, or when a shared/guarded surface changed. Never a full rerun for a test-only or docs-only change.

### 13.3 Component test contracts (new)
- `dia_gh` transport: UTF-8 strict; scalar-only GraphQL guard; no-`main` guards on `create_draft_pr`/`squash_merge`.
- `dia-review`/`dia-decision` validators: malformed/unknown-field/duplicate/missing ⇒ fail-closed; `approved ∪ rejected == review-id-set` rule; disjoint id sets.
- Provenance (§6): repository + subject mismatch rejected; `reviewCommentId` must reference the exact review; **exactly one envelope per comment**; **decision author == a configured human owner (`human_owner_github_logins`)**; immutable-timestamp check; **newest candidate authoritative with no fallback** to an older valid review when the newest is malformed/edited/duplicated/provenance-invalid; full pagination + dedupe by comment ID.
- Task-plan fingerprint (§8): determinism + change-sensitivity; stable-key resumption (no title-only matching / duplication).
- Frontier-from-Review promotion (never from closure).
- **Status contract (replaces "unlisted caller is refused"):** `set_status` **expected-current mismatch fails closed**; **unknown Status fails closed**; **static validation confirms only the approved skill instructions contain a Status-mutation call**; **`ChatGPT` playbooks and `feature-status` contain no mutation operation.**
- Correction-budget enforcement (per-task and verification-repair).

### 13.4 `validate_workflow.py`
Static checks: exactly seven installed skills each `disable-model-invocation: true`; the three shared procedures are not installed skills; config has the 8 statuses + `squash` + no-`main` guard; **no user-facing generic set-status command exists**; **only approved skill instructions call `set_status`**; `feature-status` contains no mutation; artifact set matches §1.

---

## 14. Project setup

The GitHub Project (v2) named in the config must carry exactly the eight Status options of `statuses` before any skill writes Status; `dia_gh.set_status` fails closed on an unknown option. `export_project_items()` and `status_field_options()` (§4) read the current items and options and are read-only. The workflow assumes the ChatGPT GitHub connector can post the review comment and that Claude can retrieve both the review and the separate `dia-decision` reply; if it cannot, stop and report the gap, with no workaround. Adoption steps are in `Docs/governance/adoption-playbook.md`.

---

## 15. Acceptance criteria

| # | Criterion |
|---|---|
| AC1 | Exactly seven installed skills carry `disable-model-invocation`; `apply-review`/`scope-change`/`implementation-repair` are shared procedures, not skills; no procedure model-invokes a disabled skill |
| AC2 | Status enforcement is honest and lean: transition tables are skill contracts; all writes go through internal `set_status(issue, expected_current, new_status)` with live reads + optimistic concurrency (expected-current mismatch and unknown Status both fail closed); no user-facing generic set-status; static validation confirms only approved skill instructions call `set_status`; `feature-status`/ChatGPT contain no mutation; no transitions engine or reconciliation; no claim of runtime skill identification |
| AC3 | `dia-review`/`dia-decision` validated strictly and fail-closed; gating facts parsed only from envelopes, never prose |
| AC4 | `dia-decision` required for PRD/tech-spec/task-plan gates only; final acceptance takes no `dia-decision` — the `Release` authorization is the acceptance |
| AC5 | Consuming commands stop on missing/rejected/malformed/stale review or decision |
| AC6 | Reviews bind to revision/PR-head/fingerprint; gate accepts the resulting commit only when its changes are exactly the approved set; final acceptance binds to current PR head |
| AC7 | Task-plan fingerprint hashes only task number + stable key + complete normalized issue body + directed edges (no separate acceptance-criteria hash); deterministic, change-sensitive, stored only in the envelope; stable-key resumption avoids duplication |
| AC8 | Dependencies satisfied when a predecessor reaches **Review** (not closure); tasks never Done before PR merge; newly-unblocked tasks auto-promoted |
| AC9 | Correction budget = ≤2 consecutive per task/finding + separate verification-repair cycle |
| AC10 | `implement` resumable from GitHub/Git checkpoints; no always-on runner |
| AC11 | No-`main` enforced at draft-PR creation and before merge; squash merge; closures post-merge only |
| AC12 | Zero manual ChatGPT↔Claude text transfer; connector capability confirmed at adoption |
| AC13 | Two artifacts per Feature (PRD, tech-spec) + verification report + closure summary; no Ledger/audit/evidence/rework-return |
| AC14 | Honest interaction accounting (Standard 6+4; Fast Fix 3+1; Release-derived 5+3; High-Risk variable) |
| AC15 | Existing `gh` auth of a configured human owner (`human_owner_github_logins`); no App/Actions/refs/signatures/database/event-store |
| AC16 | Fast Fix executable: `--fast` records a `dia-mode` marker + inline requirements, no PRD/spec/task-plan; `implement` recognizes it, treats the Feature as the single work item, skips `Verify`, still requires final-acceptance-bound-to-head + Release authorization; converts to Standard/High-Risk if surface is high-risk/unbounded |
| AC17 | The eight Status options exist on the configured Project; `dia_gh` exposes read-only inventory of items and options and writes Status only through `set_status` |
| AC18 | `dia_gh.py` covers dependency create/read (normalized edges), PR find-by-head + read (number/state/draft/merged/headSha/base), comment read with provenance (id/body/author/issueUrl/created/updated), and the Project status inventory — all thin wrappers, no lifecycle derivation |
| AC21 | Release-derived executable: `Define feature --release-derived` records a `dia-mode` marker and writes a review-ready derived profile at `tech-spec.md` with **no Feature-local `PRD.md`, ever**; `Write tech spec for #N` refuses that subject; the existing `tech-spec` review type, gate and freshness rules are reused unchanged; identifier references are resolved against one immutable Release authority epoch and fail closed with a reported reason; governed conversion is the only other entry path and artifact absence never implies it; the Fast-Fix guard may never yield it; standalone and Fast-Fix behaviour is unaffected; and the mode is **fully audited** (inv#CDA-1), never exempt |
| AC19 | Provenance: exactly one envelope per comment; repository + expected subject; `dia-decision` references the exact review; planning-decision author == a configured human owner (`human_owner_github_logins`) (procedural, shared-auth acknowledged); immutable created/updated timestamps; newest candidate authoritative with no fallback to an older valid review; all pages read + dedupe by comment ID |

---
