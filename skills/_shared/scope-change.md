# Shared procedure: scope-change

**This is a reference instruction, not an installed skill.** It carries no
`disable-model-invocation` frontmatter, is never typed by a human, and is
never invoked directly — it is followed inline by the skills listed below
whenever they discover something outside the currently approved scope.

Proportionality (NR-12 / NR-13): follow `skills/_shared/proportionality.md`.
Scope expansion requires explicit Product Owner authority; a model's judgement
that extra work is useful is not scope authority.

Authoritative source: `Docs/governance/dia-workflow-lean-technical-spec.md` §3, §9, §10.

**Followed by:** `feature-define`, `tech-spec`, `task-plan` (and, in later
workstreams, `implement`/`verify`) on discovery of a proposed change outside
the approved PRD/tech-spec/task-plan.

## Procedure

1. **Never change scope silently.** Nothing proceeds — no doc edit, no task
   creation, no implementation — until the human explicitly approves.
2. **Present the scope-change table**, one row per proposed change:

   | Proposed change | Why required | Consequence if omitted | PRD/spec impact | Task impact |
   |---|---|---|---|---|
   | <change> | <reason> | <what happens if skipped> | <PRD/spec sections affected> | <tasks affected> |

   **The Estimate (#710 r7, EST).** A request that escalates — a forecast
   overrun, an upstream escalation, or a change to approved authority — carries the
   Estimate's subsections in prose: Effort, Proof and validation cardinality,
   Confidence and unknowns, Cheaper safe alternative, Actuals and forecast, and
   External obligations. They inform the human decision and never gate it.

3. **Block.** Move the caller's Feature or Task to **Blocked** via the
   narrow internal helper:
   `dia_gh.set_status(issue, expected_current=<current status>, new_status="Blocked")`.
   This is the *only* sanctioned way to write Status here — never a direct
   Project-field write, and never a generic set-status command.
4. **Wait for explicit human approval** of the specific proposed change(s) in
   the table — a caught exception, a ChatGPT recommendation, or an inferred
   "probably fine" is never sufficient (only an explicit human decision
   authorizes proceeding).
5. **On approval:** update the authoritative PRD/tech-spec/task content to
   reflect exactly what was approved (nothing broader), then restore the
   prior Status:
   `dia_gh.set_status(issue, expected_current="Blocked", new_status=<the status the caller was in before blocking>)`.
   The **originating skill** (the one that discovered the change and called
   this procedure) is the one that resumes — there is no generic transition
   engine or reconciliation step involved.
6. **On rejection or no response:** the issue remains Blocked; do not guess
   an alternative or partially apply the change.

## Upstream escalation tokens (FR-16a)

A Release-derived Feature's profile is **subordinate** to the frozen Release
authority it binds. When a finding says the bounded slice cannot be delivered
without changing that upstream authority, the independent reviewer writes an
**upstream escalation token** — `MASTER PRD CHANGE REQUIRED` or
`ARCHITECTURE ESCALATION REQUIRED` — in the finding's own explanatory text, and
the profile records it in its Escalation section and in the `escalations` field
of its `dia-derived` binding.

**The token is explanatory text plus the profile's own record. It is never a
schema value.** `dia-review` `classification` stays exactly the existing closed
vocabulary — `blocking`, `scope-change`, `optional`
(`dia_envelope.CLASSIFICATIONS`). **No `escalation` classification is
introduced**, `dia_envelope.py` is unchanged, and a suggestion declaring
`escalation` as its `classification` is refused by the existing strict parser
(`dia_envelope.EnvelopeError`) as a malformed envelope — never accepted as a
new kind of finding.

Route an escalation-tokened finding by its machine `classification`, unchanged:

| Machine `classification` | Escalation token | Routing |
|---|---|---|
| `blocking` | present | The gate cannot be approved as it stands. Follow the Procedure above and **stop**: only the human decides whether to change the upstream authority — which establishes a **new**, explicitly approved Release authority epoch — or to narrow the Feature. |
| `scope-change` | present | Exactly the Procedure above; the escalation is one row of the scope-change table, with the upstream authority named under **PRD/spec impact**. |
| `blocking` / `scope-change` | absent | Unchanged — today's behaviour, untouched. |
| `optional` | — | Never an escalation: an optional suggestion cannot authorize an upstream change. |

Two things are never done here. The escalation is never resolved locally by
editing the profile to say something the bound authority does not — that is the
subordination the profile declares. And an already-bound authority epoch is
never re-pointed at the repository tip to make the finding go away; an approved
upstream change establishes a new epoch, explicitly approved (FR-7).

## Discovered-bug classification (spec §10, frozen plan §8)

When the discovery is a bug rather than a scope proposal, classify instead of
raising a scope-change:

| Finding | Action |
|---|---|
| Bug introduced by current implementation | Fix inside the current task |
| Small pre-existing bug directly blocking the task | Fix inside the task; record concisely |
| Significant pre-existing blocker | Create one linked bug issue; **stop** for prioritization |
| Unrelated pre-existing bug | Create a separate issue; do **not** implement |
| Enhancement | Record as deferred; do **not** implement |
| Scope-changing discovery | Follow the scope-change procedure above |

Never create a separate issue for every minor implementation defect.
