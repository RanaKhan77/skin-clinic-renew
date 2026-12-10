# Shared procedure: proportionality (NR-12 / NR-13)

**This is a reference instruction, not an installed skill.** It carries no
`disable-model-invocation` frontmatter, is never typed by a human, and is never
invoked directly — every lifecycle phase links it and applies it inline.

Authoritative source: `Docs/governance/dia-engineering-workflow-kernel.md` and
`Docs/governance/dia-workflow-lean-technical-spec.md`.

**Followed by:** `feature-define`, `tech-spec`, `task-plan`, `implement`,
`verify`, `release`, every ChatGPT review playbook, and the shared
`scope-change` and `implementation-repair` procedures — at every phase of a
Feature's life, and by every model, reviewer, coordinator and implementer
operating in it. Every phase also follows the r5 operating page
`skills/_shared/r4-operating-mode.md`.

## The governing design rule

Whatever is proposed — a workflow control, a mechanism, an abstraction, a test,
a document, a process step — wherever in the lifecycle it is proposed, and
whoever proposes it, one question decides whether it belongs: it must materially
reduce recurring development effort, or prevent a meaningful engineering
risk at proportionate cost. If its recurring proof and maintenance cost exceeds
the risk it mitigates, it does not belong.

## The minimum sufficient standard

A Feature implements the minimum sufficient solution that fully satisfies the
approved Product requirements, the intended user experience, and the meaningful
security, authorization, data-integrity and correctness properties. Nothing more
is in scope.

Additional complexity belongs in the current Feature only when at least one is
true: it is explicitly required by the approved Product requirements; it is
necessary for the committed user experience; omitting it creates a meaningful
security, authorization, data-integrity or correctness failure in the committed
use case; or concrete evidence shows a material near-term engineering risk.
Otherwise it is deferred until real product usage demonstrates the need.

## Evolvable architecture without speculative implementation

Architecture must remain evolvable — clean boundaries, and the ability to extend
the Feature later without avoidable rework. Evolvability is not permission to
pre-build speculative governance, abstractions, scaling machinery, compatibility
layers, exhaustive edge-case handling, operational sophistication or future
requirements. The standard is evolvable architecture without speculative
implementation, deliberately not "future-proof architecture", because
future-proof is read as permission to build uncommitted future needs.

## The ordered optimisation targets

Where several solutions satisfy the approved requirements and the meaningful
safety properties, the workflow optimises, in order, for (1) the correct
committed Product outcome, (2) excellent user experience, (3) speed to user
value, (4) evolvable architecture, and (5) proportionate safety. Governance,
exhaustive edge-case coverage, scaling sophistication and other maturity work
come later unless explicitly required now.

## Design broadly, implement narrowly

During Tech-Spec development, where there are materially different viable
technical approaches, the meaningful alternatives are surfaced before one is
committed to, and compared only on what is useful for choosing — delivery effort
and elapsed time, speed to user value, user-experience impact, meaningful
security and correctness risk, recurring engineering cost, architectural
cleanliness and evolvability, and likely near-term extension cost — with a
recommendation of the proportionate approach. Where one approach is clearly the
simplest proportionate solution it is chosen without artificial option analysis.
Exploring an option does not make it Feature scope; only the selected approach
becomes implementation scope. This is the whole of design broadly, implement
narrowly: a modest increase in current effort is justified where it creates a
materially better architectural boundary or substantially reduces credible
near-term rework; speculative generality, hypothetical future scale and
sophistication without concrete need are not.

## The model-drift clause

AI-generated completeness concerns, hypothetical edge cases, formal symmetry,
existing machinery and "might be useful later" arguments do not by themselves
create Product requirements or implementation scope. Models and reviewers are
bound by the same governing design rule as every other addition: formal
completeness and speculative future usefulness are insufficient.

Reviews must challenge complexity rather than merely avoid adding it. Where an
AI-generated design, task plan or implementation carries speculative or
disproportionate complexity, the responsible review must require simplification
whenever a materially simpler solution satisfies the same approved requirements
and meaningful safety properties.

## Scope authority

Scope expands only through explicit Product Owner scope-change authority — never
because a model judges the extra work useful. Follow
`skills/_shared/scope-change.md`. No phase is an exception: Feature Verify,
final acceptance and Release create no new Product scope or maturity
requirement, and a review finding is a recommendation, not scope.

## Delegation is not a second authority

A delegation brief transmits authority; it does not create any. It may carry the
approved authority, the execution boundaries, deterministic facts, and explicit
Product Owner decisions. Beyond that it adds nothing: a delegation brief must not
add testing, assurance, proof, review, rediscovery or scope obligations that the
approved risk-proportionate workflow does not require.

Deterministic facts already established by the coordinator are supplied, not
routinely re-derived; an independent agent may verify a supplied fact when
resolving a material uncertainty, and should say so.

Four rules follow, stated as prohibitions because stating them as
non-obligations does not work. "Not required" reads as "permitted", and an agent
told a broad check is not required will still run it:

- **The repo-wide suite is not run during task implementation or task review.**
  An agent runs the checks its task's risk case requires and the suites its own
  change touches — the repo-wide suite is the Feature-boundary/CI assurance, not
  a per-task obligation, and it runs once, at Feature Verify and in CI. A
  task-level base-vs-head comparison of the whole suite is the same obligation
  wearing a different name, and is not run either.
- **Behavioural RED is read, not re-executed, by default.** The diff and the
  commit order show whether the RED commit is tests-only and whether its
  assertions are behavioural. Execute it only to resolve a material uncertainty
  that reading cannot settle, and say why.
- **Identical re-execution of a node the evidence already shows green at the
  reviewed revision is not a review obligation.**
- **A reviewer is not given the implementer's reasoning.** Its input is the
  approved authority, the artifact, and deterministic facts. The implementer's
  report, its self-assessment, its judgement calls and its disclosures are not
  reviewer input — labelling them "context" rather than "findings to adjudicate"
  does not make them admissible. A reviewer that must adjudicate a question
  reaches it from the authority and the diff, or it is not an independent
  conclusion.

This is not a new requirement class. It is the minimum instruction-level
expression of the scope rule above and of the model-drift clause, applied to the
one place where extra obligations are easiest to invent: the words one agent
hands another.

## What this page is, and what it is not

This is a decision rule and a development philosophy — the enforcement mechanism
is this page, the one line each phase carries, and a static string assertion that
both are present. This page adds none of: an MVP score, a complexity metric, an
architecture scorecard, a maturity model, an edge-case register, a deferral
register, a governance register, a reviewer checklist artifact, a justification
document, a further reviewer, a further approval, a new state machine, a
registry, an attestation, an evidence record, or a proof mechanism. Any of those,
introduced to enforce this page, would be the accretion this page exists to
prevent.
