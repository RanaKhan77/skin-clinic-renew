# Lean workflow — ChatGPT review playbooks (shared contract)

*Authoritative source: `Docs/governance/dia-workflow-lean-technical-spec.md` §5, §6, §7.
Executable contract: `scripts/governance/dia_envelope.py` (the producer/consumer;
these playbooks describe exactly what that module accepts; they never define a
second, competing parser or validator).*

The four lean playbooks are:

| Command | Playbook | `reviewType` | `dia-decision`? |
|---|---|---|---|
| `Review planning for #N` | `review-planning.md` | `planning` | yes (the one planning gate) |
| `Review implementation task #N` | `review-implementation-task.md` | `task` | no |
| `Review discovered bugs for #N` | `review-discovered-bugs.md` | `discovered-bugs` | no |
| `Final acceptance review for #N` | `final-acceptance-review.md` | `final-acceptance` | no |

The human's steps for the planning review and its decision (what to collect, the request text, posting the review, the review comment id, the decision) are in `planning-review-guide.md`.

**One planning review, one final approval.** A Feature's planning
package — its requirements, its design and its task plan — receives **one**
combined independent planning review and **one FINAL** human planning approval.
The three separate planning commands and their `prd`, `tech-spec` and
`task-plan` review types are retired. The review binds to the **planning package id**
(`dia_definition.compute_planning_package_id`), so an ordinary correction made
before the approval needs no human decision of its own, and a correction that
materially changes the package changes its id and gets its own review before its
one approval. High-Risk adds no further human planning approval.

**Release-derived Features add axes, not review types.**
`review-planning.md` carries mode-conditional axes that apply only when the
Feature's `dia-mode` marker says `release-derived`, and says what stands in for
the Feature-local `PRD.md` a release-derived Feature does not have: the approved
derived `tech-spec.md` profile and the frozen Release authority it binds, which
occupy the design slot of the package id while the PRD slot is the literal
`none`. The four review types above, the `dia-review` / `dia-decision` schemas
and the `blocking | scope-change | optional` classification vocabulary are
unchanged — an upstream escalation is written in the finding text and in the
profile's own escalation section, and no `escalation` classification is
introduced.

## Authority — every playbook is review-only

ChatGPT is an independent reviewer only.

- ChatGPT **reads** repository/issue/PR context and **posts one review comment**.
  It **never** mutates Project Status, never marks a PR ready, never merges,
  never closes an issue, never writes implementation code, and never
  authorizes release.
- A ChatGPT `verdict` is a **recommendation**, never an approval. Only a valid
  human `dia-decision` reply authorizes applying suggestions (the planning gate);
  only the human's explicit in-session `Release Feature #N` invocation is the
  final acceptance + merge authorization.

## Review comment format (every playbook)

Every review comment contains **both**:

1. A concise **human-readable findings table** (prose/tables are explanatory
   only — no machine decision is ever read from them).
2. **Exactly one** fenced ` ```dia-review ` JSON envelope (the sole source of
   machine facts). More than one `dia-review` block in a single comment, or a
   block with a duplicate JSON key / unknown or missing field, is rejected
   fail-closed by the consumer.

**`dia-review` v1 — closed schema (required fields only, no extras):**
```
{ "v": 1,
  "reviewType": "planning | task | discovered-bugs | final-acceptance",
  "subject": <feature-or-task-issue-number>,
  "reviewedRevision": "<planning-package-id | doc-commit-sha | pr-head-sha>",
  "verdict": "pass | changes-requested | blocked",
  "suggestions": [ { "id": "S<n>", "classification": "blocking | scope-change | optional" } ] }
```

## Human decision reply — the planning gate only (`planning`)

For the one planning gate, the **human owner** posts a **separate reply**
carrying **exactly one** ` ```dia-decision ` envelope. `task`,
`discovered-bugs`, and `final-acceptance` take **no** `dia-decision`.

**`dia-decision` v1 — closed schema:**
```
{ "v": 1,
  "reviewCommentId": <the dia-review comment's id>,
  "decision": "accept | reject",
  "approvedSuggestionIds": ["S1"],
  "rejectedSuggestionIds": ["S2"] }
```
`approvedSuggestionIds ∪ rejectedSuggestionIds` must equal the review's
suggestion-id set **exactly** (no unknown, no missing) and be disjoint; an
`accept` with empty lists is valid only when the review had no suggestions.

## Provenance & authoritative selection (enforced by `dia_envelope`)

- **Repository + subject:** the review/decision comment must belong to the
  configured repository and the expected issue/PR (via the API's own
  comment→issue association, never a constructed URL).
- **Decision author:** the planning `dia-decision` must be authored by the
  configured human owner (a login in `human_owner_github_logins`) — a procedural check (Claude and the
  human share one authenticated GitHub session; not cryptographic identity).
- **Exact `reviewCommentId`:** a `dia-decision` binds to the exact `dia-review`
  comment it decides.
- **Immutable:** review and decision comments must be unedited (unchanged
  created/updated timestamps).
- **Newest-authoritative, no fallback:** the consumer pages through **all**
  comments, deduplicates by comment ID, and takes the **newest** relevant
  candidate of the requested type/target as authoritative. If that newest
  candidate is malformed, duplicated, edited, or provenance-invalid, the gate
  **fails closed** — it never falls back to an older valid one. Different
  review/gate types never contaminate one another's selection.

Do not restate these rules as executable logic anywhere — `dia_envelope` is the
one implementation, and the Claude-side skills (`apply-review`, `release`) call
it. These playbooks only tell ChatGPT what shape to emit so that the real
consumer accepts it.
