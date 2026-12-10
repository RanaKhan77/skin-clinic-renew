---
name: tech-spec
description: >-
  Writes the technical specification for a Feature: reads the drafted PRD and
  the canonical documents, inspects the codebase for reuse, designs
  architecture/contracts/schema/security/rollback/testing, asks only material
  architecture decisions, and commits tech-spec.md. The design is reviewed and
  approved once, with the requirements and the task plan, at the one planning
  gate. Use for "Write tech spec for #N".
disable-model-invocation: true
---

# Tech Spec

Authoritative source: `Docs/governance/dia-workflow-lean-technical-spec.md` §2.2, §3, §5, §5.1, §6, §7.
`<feature_docs_dir>` is a key of `scripts/governance/dia-workflow-config.json` (default `Docs/features`).
Proportionality (NR-12 / NR-13): follow `skills/_shared/proportionality.md`.
Choose the simplest evolvable design that satisfies the approved requirements;
surface material alternatives, commit to one, and only the selected design
becomes scope; reject speculative implementation.

**Subagents.** Any subagent this skill spawns is told to use absolute paths for every file it reads or writes, and to write nothing outside the Feature worktree: its working directory may be another worktree.

## Trigger

- `Write tech spec for #N`.

## Inputs

- The Feature issue number `N`.

## Mode gate — refuse a Release-derived subject (FR-5)

**First, before reading or writing anything:**
read the Feature issue body (`dia_gh.read_issue(N)["body"]`), resolve the mode
through the existing parser `dia_definition.extract_dia_mode(body)` — no second
parser and no heuristic — and call
`dia_implement.is_release_derived_mode(dia_mode)`.

If it is True, **refuse this command and stop.** Report the reason verbatim:
`<feature_docs_dir>/<id>/tech-spec.md` is a **Release-derived implementation
profile** that already exists. It was produced at definition time, in one pass,
by `Define feature --release-derived` (or by the conversion invocation
`feature-define` declares, `dia_definition.CONVERSION_TRIGGER`), and validated
review-ready before handoff by `dia_definition.validate_derived_profile`. The
profile has exactly **one** owner; `tech-spec` never produces a second one and
**never overwrites** the existing one. Do not run any Operations step below —
in particular never write `<feature_docs_dir>/<id>/tech-spec.md` — and never fall
back to the standalone path.

**There is no ownership gap.** A `changes-requested` planning review on a
derived profile is applied through the **existing** path, so nothing new is
owned here: the profile lives at `tech-spec.md`, it occupies the design slot of
the planning package id, and `skills/_shared/apply-review.md` applies the
approved suggestions before the package is approved. Name that path in the
refusal, so the human is never left without a next action.

**Every other subject is unchanged (FR-18).** A Feature with no `dia-mode`
marker proceeds to Operations below exactly as before.

## Preconditions — no planning gate of its own (#443, NR-8)

`tech-spec` consumes **no** planning decision. A Feature's requirements, design
and task plan are ONE planning package, reviewed once and approved once, and
that review happens after the task plan exists — so there is no earlier PRD
approval to wait for, and no human decision is needed merely to draft the
design. The one thing required here is the drafted PRD itself:

1. Read `<feature_docs_dir>/<id>/PRD.md` on the Feature branch. If it does not
   exist (and the Feature is not Release-derived, which the mode gate above
   already refused), **stop** — run `Define feature` first.
2. If the human has already asked for a correction to the requirements, apply
   it now, before the design: the whole package is reviewed together, so an
   ordinary correction made before the approval costs nothing and needs no
   decision of its own.

## Operations

1. Read the approved PRD (`<feature_docs_dir>/<id>/PRD.md`).
1-pre. **Design preflight.** Before freezing the design, work through the six
   items of `Docs/governance/design-preflight.md` (read it when it exists) and
   answer them in the spec: authority; current owners; relevant evidence; the
   prior failed or superseded approach; why this design does not repeat it; and
   the responsibility-boundary test.
1a. **Read the four canonical documents — mandatory, before designing anything**
   (#443, NR-10): the four canonical documents configured under `canonical_documents` in `dia-workflow-config.json`. They are the applicable
   canonical authority: the architecture the design must fit, the hard rules and
   closed vocabularies it may not silently narrow or widen, the terms it must
   use as defined, and the implemented state it must build on rather than
   assume. Cite in the spec the architecture sections it depends on and the
   applicable invariants as `inv#N` — every cited `inv#N` must exist as a
   DEFINITION in the configured invariants document (`canonical_documents` in `dia-workflow-config.json`), which `validate_workflow.py` check 14
   enforces in CI. There is no audit block, no per-document decision and no
   staleness proof: the read is the obligation.
2. Inspect the codebase and the installed dependencies first: identify reuse
   of existing code, existing patterns, and anything that should
   explicitly NOT be rebuilt from scratch. Record it in the spec's `## Reuse`
   section.
2a. **Build / Reuse / Buy (PRD B1–B3).** When the Feature introduces or
   significantly replaces a nontrivial capability, compare at most three
   credible external candidates (open-source, free or community, affordable
   commercial) against the reuse found in step 2 and an internal build, on
   capability fit, integration effort, total cost of ownership, licensing,
   maintenance, security, deployment and vendor lock-in, citing dated,
   verifiable sources, and recommend one. Record the comparison in the `## Reuse`
   section; a materially different viable option is put to the Product Owner
   as a question in `## Open architecture decisions`, decided in the one
   planning decision. No separate artifact, approval or registry. Bug fixes,
   ordinary extensions and a Feature that introduces no such capability need
   no research: say "not applicable" with the reason. A candidate's surplus
   capability never widens the approved scope.
3. Design architecture, contracts/schema/data changes, security implications,
   rollback plan, and the risk-proportionate testing plan.
4. Ask **only** material architecture decisions — anything discoverable by
   reading the repo is not a question.
5. Write `<feature_docs_dir>/<id>/tech-spec.md` from `Docs/templates/tech-spec.md`,
   filling in every section (state "none" explicitly for sections that
   genuinely don't apply — never leave a section silently blank).
6. Commit `tech-spec.md` to the Feature branch. Nothing is appended to the
   commit message: the planning package id binds the design by its commit SHA,
   so there is no lineage trailer to record and no ancestry to prove.
7. **Before the High-Risk architecture handoff, check the Estimate (#710 r7,
   EST).** Run `dia_definition.validate_estimate_section(<the committed spec
   text>)`. A non-empty result stops here: complete the `## Estimate` section it
   names (every subsection, and the External obligations table in its contract)
   before any High-Risk architecture review or approval is requested. The values
   are advisory and are never checked; `task-plan` checks the same section again
   before the planning package id.

## Outputs

- Committed `<feature_docs_dir>/<id>/tech-spec.md`.

## Stop conditions

- The subject is a Release-derived Feature (the mode gate above) — refuse, and
  route the human to `skills/_shared/apply-review.md` for approved suggestions.
- No `<feature_docs_dir>/<id>/PRD.md` exists to design from.
- A material architecture decision needs the human.
- `dia_definition.validate_estimate_section` reports a missing or malformed
  `## Estimate` at the High-Risk architecture handoff (#710 r7, EST).
- A `scope-change` is required (`skills/_shared/scope-change.md`) — e.g. the
  design reveals the Feature is actually High-Risk when it was assumed
  Standard.

## Resumability

- Idempotent: re-running refreshes `tech-spec.md` against the same PRD; it
  does not duplicate the file or the Feature. A refreshed spec changes the
  design slot of the planning package id, so any standing planning review stops
  covering the package — which is the intended, visible consequence.
- A Release-derived subject is refused rather than resumed: re-running the
  command re-reports the same refusal and never writes the profile.

## Status effects

- None. `tech-spec` never writes Status.
