# Engineering Workflow Kernel

> **Package note.** The rules on this page (K1–K6 and A3–A14) are the workflow's. Project values (repository, branches, owners, CI jobs, the path-selection layout, canonical and authority documents) are read from `scripts/governance/dia-workflow-config.json`. Feature artifacts live under `<feature_docs_dir>/<id>/`, where `feature_docs_dir` is a config key (default `Docs/features`). The `dia-` names (`dia-review`, `dia-decision`, `dia-no-ci`, `dia_*.py`) are the workflow's own artifact names. `scripts/governance/tests/fixtures/config/` holds worked example configs.

**Status: FROZEN DESIGN.** The Product Owner froze this kernel; changes follow change control. Clauses marked *(r5)* are the revision that moved proof before readiness to the exact-head check, made parallel lanes the default within an approved slot, gave the coordinator routine discretion and removed the legacy machinery.

> **Operating status.** This kernel is the operating workflow. K1–K6 are its invariants.

---


## A1. Purpose and test

The workflow exists for two objectives:

1. **Scope integrity:** build nothing outside approved scope, and silently omit nothing inside it.
2. **Implementation quality:** correct, adequately tested software. Consequential regressions, and security or data-access problems, are caught before release.

A mechanism survives only if removing it would let a concrete failure escape before release that no cheaper surviving mechanism catches.

Determinism is used for true invariants. Contextual engineering judgement is used for proportional trade-offs.

## A2. The kernel: six invariants, no exception clauses

| # | Invariant | Protects |
|---|---|---|
| **K1** | **Approved scope, both directions.** A human approves the scope before building starts. The approved scope is the acceptance-criteria (AC) document identified by its commit SHA, and every review brief cites that SHA. Building outside it, or changing an AC, an architecture or security boundary, or the approved proof plan, needs human approval first. At close, every approved AC is either *satisfied with evidence* or *waived by the PO*. An approved AC can never be carried to an issue. Under a Product Owner–directed path (A6), the approved scope may instead be one recorded Product Owner decision, identified by its issue or PR comment, that states the change and its ACs; review briefs cite that comment. | Scope integrity |
| **K2** | **Production code and its tests are independently reviewed.** Every change to production code or to tests, including test-only changes, is reviewed by a fresh-context agent that did not write it, against the approved scope SHA. Authorization, tenancy and data-access changes are always reviewed. No agent adjudicates its own work. | Quality; security; scope |
| **K3** | **No merge over a known blocking defect, and corrections are bounded.** An open trigger finding or a red required check blocks merge until it is fixed or waived by a human. A correction is bounded per problem: if the same problem fails a second time, the Technical Lead must be consulted before a third attempt, and a human must decide before any fourth attempt. Required checks exclude only the entries in the quarantine file (A3). | Quality; termination |
| **K4** | **Exact-head proof.** The merged bytes are the reviewed bytes, and the required CI for the change class is green at that exact head. For a behaviour-changing merge, "green" means two things at that head: the authoritative heavy-CI marker exists, **and every component selected by the A4 path rule over the Feature diff has executed its configured test command from its own directory**. A head is not proven if any selected component's required suite did not run; a component flagged `frontend` is a component like any other. Where a project has no required CI, K4's CI proof is replaced only by the explicit no-CI path described in A4 (verification attested by a Product Owner as independent of the implementation, not CI), never by silence. The exact-head proof runs when the PR is made ready and again on every change to a ready PR; a run whose required jobs were skipped is never proof. Merges go only to the integration branch. | Release proof |
| **K5** | **Honest record.** No fabricated or misrepresented evidence. `accepted` exists only as a PO waiver with a human author. Engineering dispositions are fixed / carried to an issue / noted. No agent acts on human authority without that human's explicit instruction. | Both; auditability |
| **K6** | **One explicit human merge action per merge,** bound to the head. There is no exception, Micro Changes included. | Both |

## A3. Required-check hygiene (inherited reds)

Pre-existing failures must not force a waiver on every Feature.

- **The quarantine file.** The required checks exclude exactly the entries in **one committed quarantine file**. Each entry records:
  - the test file or node;
  - the date added;
  - the owning issue;
  - the evidence that it fails identically at the integration base.
- **Adding an entry** requires a human author (K5). Only failures proven to be inherited are admissible.
- **A failure introduced by the current Feature can never be quarantined.**
- **Entries leave** when their issue is fixed.

The file is visible, it shrinks over time, and it has no other states.

## A4. CI selection: a coarse path rule with per-component execution

*(r5)* **Proof before readiness is local.** Task-branch pushes, Feature-branch pushes, documentation commits and draft-PR updates run no mandatory remote CI; the implementer's focused local tests prove the work (A7). Before merge, the rule is evaluated remotely in three places:
- the exact-head proof over the whole Feature diff, when the PR is made ready and on every change to a ready PR (K4);
- an intentional intermediate proof on a draft PR carrying the full-CI label (`required_ci.full_ci_label`) (A7);
- push runs on `micro/**` branches (A5), when the project configures a push-CI run (`required_ci.push_run`).

No manual workflow dispatch is an assured path. Integration-branch post-merge CI and `main` validation are unchanged.

The rule is path-based and intentionally coarse: **no import-chain, dependency or per-node selection may ever be added to it.** A gap is closed by adding a path clause or a static reader row, not by adding analysis.

**Selection clauses.** They are read from `ci_selection` in the config: `components` (and `component_roots`), `fan_out`, `fan_out_also`, `fan_out_files`, `always`, `integration`, `co_select`, `cross_tree_readers` and the configured test commands.

1. **Changed component.** A path under a component's `paths` (nested prefixes and single files are allowed; a `component_roots` entry makes each `<root>/<name>/` directory a component) selects that component's whole test tree through its configured `focused` command. Tests that need a database are excluded by the `integration` marker pattern, not by directory, so non-DB guards in integration-located directories still run. `co_select` names a fixed pair: a change to one component also selects another. It is one fixed path clause, never analysis, and further pairs come only from evidence under change control.
2. **Fan-out.** A path under any `fan_out` prefix or `fan_out_files` name selects **every** component, with the same marker exclusion. `fan_out_also` prefixes select every component for CI only. `fan_out` also feeds review staleness (A8); `fan_out_also` does not.
3. **Always.** The `always` prefixes and Markdown (`always_doc_suffix`) never select a component. The shared test suite (`test_suite_root`, when configured) and the governance tests run in every selected run and, at the exact head, inside the heavy job (K4).
4. **Frontend.** A component flagged `frontend` is its own suite and is selected by its own paths (a fan-out path selects it only when the component sets `selected_by_fan_out`). Its type check, lint and test commands are part of its configured commands, so the required check fails on any frontend failure. A frontend path selects another component only through a matching reader row (clause 5).
5. **Cross-tree readers.** A changed path outside every component also selects every component whose tests read it, through the static `cross_tree_readers` rows, each backed by the reading tests that `cross_tree_annotations` names. There is no docs-only bypass and no new-path exemption: a new folder is selected by any row its files match.
   - **Anti-staleness rule: the completeness guard** (`scripts/governance/tests/test_f798_cross_tree_readers.py`, in the always set). It is a text scan with reviewed annotations, not analysis. It fails if a component test quotes a repository root outside its component, or enumerates the repository, without an annotation; if an annotated row does not exist or does not select that file's component; or if a literal path the file quotes is not covered by a row it names. A new reader therefore brings its annotation, and if needed its row, in the same change.
6. **Fail closed.** A changed path that matches no clause, or a diff that cannot be determined, selects the **full corpus**: every component's `full` command plus the shared test suite. The rule has no other states.

**Execution rule (D1).** *For every component selected by the path rule, CI invokes that component's configured test command from the component directory.* A root-level test run that omits a component never proves it.

**Heavy run at the Feature head (K4).** *(r5)* It runs at the exact head when the PR is made ready and on every change to a ready PR, and comprises the configured required workflows (`required_ci.workflows`, each with its `required_jobs`) running the selected components' commands. K4 is not satisfied unless every selected component's required suite ran. A project keeps a replay test of its selection rule over recorded diffs, as a test of the rule and not a runtime mechanism.

*(r5)* **No silent skip.** A required job that was skipped is never proof. A skipped CI-mode job is read as no heavy marker, so that head has no heavy proof and release fails, and a skipped required job also fails release. Every release path ends with an event that runs the required workflows at the exact head: Verify marks the PR ready (A9), and release marks a still-draft PR ready and stops as pending (A10).

### No-CI projects

A project may have no required CI. This is a Product Owner decision made at adoption, never a default:

- **Explicit approval only.** The no-CI path exists only when `required_ci.no_ci.enabled` is true, with `required_ci.no_ci.approved` recording the Product Owner decision or adoption PR, and only while `required_ci.workflows` is empty and `push_run` is null. An empty required-CI list never authorises anything: the CI verdict is `unconfigured` (never `success`), and release, Verify's ready-CI check and `micro_merge_ready` refuse on it unless the no-CI path is satisfied.
- **Evidence.** One PR comment by a Product Owner (a login in `human_owner_github_logins`, the same author check as a `dia-decision`) carries one `dia-no-ci` block bound to the exact PR head, naming the actual verifier (a person, or the fresh-context agent or session that ran the checks), the checks it ran (each with its command and result, including every check named in `required_ci.no_ci.checks`), an overall pass verdict, and the attestation `independentOfImplementation: true` with `attestedBy` equal to the comment author. Account membership does not by itself prove independence (a login can be shared): the Product Owner's attestation that the verification was independent of the implementation does, and without genuine independent verification the release is blocked. The engine verifies that the attestation is present and made by an authorized human owner; it cannot independently prove that the named verifier was independent of the implementer. It is selected, provenance-checked and checked unedited the same way `dia-review` comments are, and a stale, failed, edited or other-head comment does not count.
- **Never a substitute.** No-CI evidence is ignored whenever any required CI is configured: required CI that failed, was skipped, is pending or did not run still refuses the merge. Configuring both is a validation failure.
- **Never labelled CI success.** The record and the closure text call it "no-CI verification (verifier and PO attestation of independent verification at the exact head); not CI", and the CI conclusion stays `unconfigured`.
- **Every mode.** The same rules apply to Standard, Selective/Direct and Micro changes; Micro also needs its allowlist check evidence.

## A5. Change classes

### Micro Change: a pure path/type allowlist

**Eligible**, and nothing else:
- `*.css` and `*.scss`;
- static assets (images, fonts, icons) under **explicitly named asset directories** listed in the allowlist;
- ordinary Markdown/docs **outside** the excluded trees below.

**Explicitly excluded**, at minimum:
- `skills/**`;
- `CLAUDE.md`;
- `.claude/**`;
- `Docs/governance/**`;
- the Feature documents (`<feature_docs_dir>/**`);
- the project's authority and roadmap documents;
- the project's canonical documents (`canonical_documents.paths`);
- all code, of any language;
- configuration;
- manifests;
- migrations;
- schemas;
- CI files;
- `scripts/governance/**`.

There is **no classifier or content analyser**: eligibility is decided by path and type alone. The author declares a change Micro, and the allowlist check verifies it. Neither alone is sufficient. **Anything outside the pure allowlist uses the Normal path.**

**The workflow runs no accessibility/contrast check**, and does not claim one. Micro is for changes with no runtime effect; a visual change that matters for accessibility is a Normal change.

**Lifecycle:** request → change → local build/lint where applicable → CI (standard checks for the touched paths) → **one explicit human merge action** (K6).

*(r5)* A Micro Change is pushed on a `micro/<slug>` branch. When the project configures a push-CI run (`required_ci.push_run`), that branch's pushes keep their push run and a Micro pushed on any other branch gets none, so `micro_merge_ready` refuses it; with no push run configured, Micro needs the allowlist check evidence plus the required CI at the head, or the no-CI evidence (A4). The Micro PR is made non-draft, with the existing ready operation (`dia_gh.mark_pr_ready`), before `micro_merge_ready` evaluates its required checks at the head. The allowlist check and the human merge action are unchanged.

If the check fails, or the change turns out to need a non-allowlisted file, it stops and re-enters as a Normal change. Nothing merges on the Micro path.

### Normal

Any non-Micro change that is not High-Risk.

### High-Risk

Any change touching:
- authorization, tenancy or data access;
- the execution substrate;
- schema or migrations;
- a public API contract;
- a security boundary;
- deployment architecture;
- a cross-service protocol;
- `scripts/governance/**`, which is High-Risk by repository rule.

Fast-Fix stops being a named lane: a single-task Normal change *is* its replacement.

## A6. Scope approval (one PO stop; High-Risk adds architecture approval in the same stop)

The scope approval contains:
- the ACs, at a commit SHA;
- an ordered task list;
- the proof plan: CI only, or the named heavy proofs, **including any other component's integration tests, packs or journeys that close integration must run (A9.1)**;
- **the journey question:** which runnable assembled-system journeys are required, listed explicitly, or "none" with a reason;
- for High-Risk, the architecture decision.

An erratum is classed material or non-material by the PO when it arises. A non-material erratum is a recorded note. A material one is a re-approval of the changed ACs at a new SHA. There is no re-package ceremony.

**Product Owner–directed path.** The workflow in this kernel is the default. The Product Owner may explicitly direct a shorter execution path for a change, up to direct execution with no PRD, tech spec, task plan, planning review or final acceptance. The Product Owner names the path; the coordinator does not assemble one from combinations of stages. The decision is recorded where it is stable and linkable (an issue or PR comment) and states the intended change, its acceptance criteria, the boundaries it must not cross where relevant, and the existing evidence relied on, if any; the PR links it. K1–K6 always apply, and so does any product, security or Release-derived acceptance obligation that applies to the change: K2 a fresh agent reviews the diff against the decision; K3 a known defect blocks merge and corrections stay bounded; K4 the PR is made ready and the exact-head CI is green; K5 focused tests run, still-valid evidence is reused, and anything not run is stated as not run; K6 the Product Owner merges. Omitting final acceptance where A11 would require it is an exception only the Product Owner's directed-path decision makes, and the decision says so. The coordinator may recommend a path and name material risks; the Product Owner decides. If the work becomes materially different from what was approved, the coordinator stops and asks. The workflow skills and their checks are unchanged: a directed path does not invoke the skills for the omitted stages, and no omitted stage is reimposed through another gate. Direct execution uses the same primitives as the standard path: an isolated worktree, a fresh-context reviewer, `dia_gh.create_draft_pr` and `dia_gh.mark_pr_ready`, and the generic PR merge (as for Micro).

## A7. Task loop *(r5)*

1. **Implement.** Work in an isolated worktree on the task branch. The brief cites the scope SHA, the task body and the Feature head, and may carry knowledge the coordinator has already verified. Work test-first: where behaviour changes, write the tests first and see them fail. Implement, then run the focused local tests, including the relevant consumer and contract tests. Task-branch pushes run no remote CI (A4).
2. **Review (K2).** The brief carries only:
   - the scope SHA;
   - the task body;
   - the Feature head;
   - any knowledge the coordinator has already verified.

   The trigger classes are unchanged (PASS stays PASS), and the brief states three of them explicitly:
   - *out of approved scope*;
   - *the tests do not exercise the change*;
   - *a fail-open default is a correctness defect, not a residual*.

   The reviewer re-executes tests only when a specific material doubt arises.
3. **Correction.** The fix is narrow. The focused local tests relevant to the fix run (a broader run needs a stated reason), then a delta review by a fresh-context reviewer. No remote CI runs on the correction push. The correction brief adds one question: ***does this change do more than fix the named finding?***

   A full review instead of a delta review is the coordinator's judgement, used when the fix touches new modules.

   Bound (K3): the second failure of the same problem triggers TL consultation; a human decides before any fourth attempt.
4. **Integrate.** Integration is serial: rebase on the Feature head. Only a review bound to the current task head integrates, and integration refuses a moved Feature head. No remote CI runs on the Feature-branch push; the Feature is proven at PR readiness (K4).

*(r5)* **Intentional intermediate proof.** The coordinator may label the draft PR with the full-CI label (`required_ci.full_ci_label`) when the approved proof plan names it or a stated doubt needs remote evidence (for example Linux-only behaviour). Every later head then runs the heavy proof until the label is removed.

*(r5)* **Agent pushes and detection (L7).** Implementation agents never push or write GitHub state; the coordinator owns those writes. A PreToolUse hook (`scripts/governance/dia_agent_guard.py`, matcher `Bash|PowerShell|Monitor|mcp__.*`) denies a subagent's pushes and GitHub writes in their documented command forms. It is a practical guard, **not a security boundary**. Its known bypasses remain: a script file the agent wrote, command forms the parser does not see, tools it does not inspect, and no local sandbox on native Windows. They are covered by detection under the **trusted-branch assumption**: the integration and Feature branches are operated only by the Product Owner and authorized Claude agents. Detection happens at three points:
- integration, which refuses a moved Feature head;
- Verify, which checks that the Feature head at Verify start equals the last head the coordinator itself pushed;
- release, whose preflight binds the verified revision.

There is no per-wake remote-head polling.

## A8. Parallel implementation (default when safe; no claims machinery)

*(r5)* **Parallel by default, within the approved slot.** The planning decision approves a lane limit. Within it, two tasks that meet the safe class below run concurrently, in separate worktrees with separate implementation agents, and their reviews may run concurrently. Routine admission needs no Product Owner stop. The coordinator states its A8 judgement for an admitted pair in the lane's first commit message. A task starts only when its dependencies are integrated. **A dependency-free task graph is never by itself proof of independence:** every safe-class condition must hold.

| Class | Rule |
|---|---|
| **Safe parallel.** The coordinator decides, within the approved slot. | All of these hold: no ordering dependency in the approved task list; different components, or clearly disjoint modules; no task changes a shared interface or contract, schema/migration, authz/tenancy/data-access path, shared config/dependency or shared test fixture; no task is falsifier-first or design-determining. |
| **Ambiguous.** | **Default serial.** Use the TL only when the coordinator can state a material elapsed-time saving. |
| **Mandatory serial.** | Any shared boundary listed above, any ordering dependency, or a task whose outcome can change another task's approach. |

**Mechanical staleness (D4).** *Any task whose review began before another task's integration, and which has not yet integrated itself, is stale if the two tasks touch the same component or either touches a `fan_out` path.* It receives a delta re-review against the new Feature head before integration. No other task is stale. There is no judgement term.

**If any task in a Feature ran in parallel, Feature-close integration is mandatory.**

## A9. Feature close

1. **Integration run (D5, bounded)**, when activated (A11). It runs once at the Feature head. After a fix, only the files touched by the fix are re-run. Standard named test containers are used, never names that tests themselves create and destroy.

   **The set:**
   - **changed components**: their whole test trees, **with** DB/integration-marked tests included, each executed from its own directory;
   - **the shared test suite** (`ci_selection.test_suite_root`), **with** DB/integration-marked tests included;
   - **components reached only through the fan-out**: executed from their directories **with the same marker exclusion as A4 CI**;
   - **any other component's integration tests, packs or journeys**: run **only** when explicitly named in the approved proof plan (A6), together with the journeys and heavy proofs the scope approval names.

   **Minimum necessary close testing.** For every Feature (Normal, High-Risk and parallel), the set above is the outer bound, not a list to run in full. Within it, Verify runs the minimum distinct tests needed to establish the approved ACs, the changed contracts, the security boundaries and the cross-task integration. It does not repeat a proof already established by trustworthy evidence on unchanged code and environment, or one the mandatory exact-head CI provides.
   - **Evidence reuse:** task-stage results (focused tests, the K2 review) are cited instead of re-run when the files they covered are unchanged since.
   - **The CI gap:** the integration-marked tests that bear on the changed code are run, because the exact-head CI excludes them.
   - **High-Risk:** each additional security or integration test is chosen for a named risk, with the reason in `verification.md`.
   - **Parallel:** the integration seams the tasks share are tested, not the whole component tree.
   - **CI-dependent evidence** is stated as such in `verification.md` and is never labelled proven while that run is pending.
   - A docs-only Feature needs no local close tests.
   - The tests named in the approved proof plan (A6), its journeys and heavy proofs still run.

   **No dependency or import analysis selects anything.**

   **Activation and selection are distinct.** Whether close integration runs at all is decided by A11. The shared test suite participates in the integration set *after activation*. Its permanent existence must not itself make Normal Feature-close integration unconditional.
2. **Per-AC checklist.** One row per approved AC (at the scope SHA), each ending in exactly one of two states:
   - **satisfied**, citing the test/commit/CI evidence;
   - **PO-waived**, citing the PO comment.
3. **Findings triage.**
   - **Input:** every non-trigger finding from every review round of every task, assembled mechanically from the review comments. No per-finding comments, IDs or schema.
   - **Engineering dispositions:**
     - **fixed** — lawful only for an *in-scope defect*; it cites the commit;
     - **carried to an issue** — it cites the issue; never for an approved AC;
     - **noted (no defect)** — a recorded reading with no change needed.
   - **Improvements always go to an issue.**
   - **Anything that would waive an AC, an approved behaviour or a security/data-access property goes to the PO** as a waiver (`accepted`, K5).
4. **Canonical docs**, only if the Feature changed what a canonical document describes. The CI doc gate is evaluated **on the Feature PR head only**, never as a per-task stop.
5. **Record the verified revision.**
6. *(r5)* **Mark the PR ready**, as Verify's last step (`dia_gh.mark_pr_ready`). Readiness starts the mandatory exact-head CI (K4).

## A10. Release

1. **Final acceptance**, when activated (A11), at the exact head.
2. **Exact-head CI (K4)**, including the per-component execution of every selected component. *(r5)* Release gates on the readiness CI: the required checks at the exact head, started when the PR was made ready or by its latest change. A heavy run already at that head from an intentional intermediate proof stays authoritative. A still-draft PR is marked ready and release stops as pending; a skipped draft run never counts.
3. **One human merge action (K6).** Squash-merge, then closures.

## A11. Activation rules

| Control | Activates when |
|---|---|
| Architecture approval | High-Risk |
| Independent review (K2) | Any production-code or test change (Normal, High-Risk). Never Micro, which by allowlist contains neither. |
| Delta re-review | Every correction; parallel staleness per A8 |
| Feature-close integration (A9.1 bounded set) | High-Risk: always. Any Feature where a task ran in parallel: always. Normal: activates when a **changed component contains DB/integration-marked tests**, a journey is listed, the approved proof plan names heavy proof or another component's integration tests/packs/journeys, **or any task ran in parallel**. The shared test suite is not an activation trigger; once activated, it participates in the A9.1 set. |
| Final acceptance | High-Risk, or any Feature with more than one task |
| Heavy CI marker plus per-component execution of selected components | Any behaviour-changing merge. Micro and docs-only: standard checks. |
| Canonical-doc gate | Feature PR head, when canonical docs are affected |
| PO decision | Scope/architecture approval; a Product Owner–directed path (A6); any waiver (`accepted`); K3 fourth-attempt decisions; TL escalations of genuine authority questions; every merge action (K6) |
| TL Challenge/Resolution | See A12 |

*(r5)* **Coordinator autonomy and forecast escalation.** Within approved scope and assurance, routine engineering choices cause no Product Owner stop: lanes within the approved slot, ordering, focused test selection and intentional intermediate proof. Material scope, architecture or security-boundary changes always go to the Product Owner through `skills/_shared/scope-change.md`. A forecast effort overrun stops and reports, with the cheapest lawful options, when the forecast reaches the approved P50 × 1.25 **and** P50 + 30 minutes, or reaches the approved P90. The forecast is checked at each integration: the ledger's actuals plus the remaining estimate, against the approved Estimate bands. Below that, an overrun is recorded, not a stop. Line-count forecasts are advisory: they never block implementation and never by themselves require Product Owner approval. Every existing kernel stop is unchanged: scope approval, waivers, the K3 fourth attempt, TL escalations of authority questions, quarantine authorship (A3) and every merge action (K6).

## A12. Technical Lead Challenge / Resolution

**Role.** A fresh-context advisor, never the implementer or the reviewer of what it advises on. It never writes code. Its brief carries the kernel page, the scope SHA and the evidence. It **never** carries the PO's throughput directives.

**Framing:**
- **Optional at Normal.**
- **One named pass at High-Risk close** (findings triage).
- **Mandatory** at the K3 second-failure point.

**Invocation points (exactly four):**
1. Proof planning at scope approval: recommended at High-Risk, optional at Normal.
2. Feature-close findings triage: the named pass at High-Risk, optional at Normal.
3. A K3 second failure of the same problem: mandatory.
4. An ambiguous parallel case with a stated material saving: optional.

**May recommend:**
- proceed;
- run specified focused tests;
- run broader integration proof (within the approved proof plan);
- correct narrowly;
- carry a non-AC item to an issue;
- note as no defect;
- parallel or serial;
- an independent specialist review;
- escalate to the PO.

**May never:**
- reduce assurance below *implementer focused local tests, including relevant consumer and contract tests, plus the mandatory selected CI at PR readiness* (or, for a no-CI project, the A4 no-CI evidence);
- waive or reinterpret a kernel invariant;
- change scope or architecture;
- authorize a merge;
- become a per-task pass;
- create a lifecycle state or schema.

**Record**, in one short comment:
- the decision point;
- its recommendation and rationale;
- what it deliberately declined;
- **adopted / overridden / ignored** (with a one-line reason when overridden or ignored);
- the cited saving.

**It replaces:**
- the 45-min validation preview rule;
- the proof-surface cap and "certification creep" rules (with the approved proof plan);
- PO pre-sorting and PO acceptance of mechanical residuals;
- independence reasoning for ambiguous parallel cases;
- the shadow-trial overlay.

**Deleted outright, with no TL involvement:**
- repair-intent;
- the AMBER reassessor;
- `decide_review_scope` / correction-scope facts.

**Not replaced:** the correction cap stays (K3).

**Removal or narrowing signals over the first Features:**
- a defect is found at FA or later in an area where the TL narrowed proof;
- recommendations are near-uniformly "proceed" with no cited saving;
- more than 4 invocations in a Feature;
- its cost exceeds its cited savings;
- the PO frequently overrides it;
- its advice is unrecorded or ignored without a note.

## A13. Minimal ledger (exists before the pilot)

The ledger takes only harness timestamps and GitHub timestamps. **It is not a schema with attachment rules.**

Per task and per Feature:
- agent durations by role;
- CI wall per push;
- stops, with cause and wait;
- TL invocations, with adopted/overridden/ignored and the saving;
- defects, by detector and stage, including any FA-class finding on single-task Normal changes;
- bisect time if a close-integration failure must be localised.

## A14. Re-growth watchlist (where the next audit looks)

1. The A4 path rule acquiring import or per-node selection.
2. TL invocation points growing beyond four.
3. Findings triage growing categories, IDs or records.
4. The Micro allowlist gaining content-analysis checks or code exceptions.
5. The ledger becoming a schema.
6. Staleness becoming judgement rather than the path comparison.
7. *(r5)* The A4 cross-tree reader rows (`cross_tree_readers`) becoming inference (import, dependency or content analysis) instead of static rows backed by annotated reading tests, or going stale because the completeness guard was weakened.
