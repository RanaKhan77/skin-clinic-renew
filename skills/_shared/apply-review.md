# Shared procedure: apply-review

**This is a reference instruction, not an installed skill.** It carries no
`disable-model-invocation` frontmatter, is never typed by a human, and is
never invoked directly — it is followed inline by the skills listed below at
their consume-decision step.

Authoritative source: `Docs/governance/dia-workflow-lean-technical-spec.md` §3, §5, §5.1, §6, §7.

**Followed by:** every command that consumes the one planning decision
(`implement`, and the Release-derived conversion `feature-define` performs).

**Steps 1-3 are for every consumer. Steps 4-6 are for the planning phase
only.** Applying approved suggestions edits PRD/tech-spec/task content, which
moves a component of the planning package and therefore its id. That is correct
*before* the final review and approval — the changed package then gets its own
review and its own one approval. It is never correct *after*: `implement`
consumes the decision to confirm it may proceed on the approved package, so it
stops at step 3 and edits no planning document. A consumer that needs a
suggestion applied has found a package that is not yet approved, and returns to
the planning phase.

## Procedure

1. **Locate the envelopes.** Read every comment on the subject issue via
   `dia_gh.list_issue_comments(subject)` — already fully paginated and
   deduplicated by comment ID.
2. **Consume the decision.** Call
   `dia_envelope.consume_planning_decision(comments, repository, subject, "planning", current_package_id, human_owner_logins)`,
   where `current_package_id` is
   `dia_definition.compute_planning_package_id(prd_sha, spec_sha, task_plan_fingerprint)`
   computed **now** over the Feature's live PRD commit, tech-spec commit and
   task-plan fingerprint (the literal `"none"` for a component the package
   genuinely does not have). This function alone performs every required check:
   - locates the **newest** `dia-review` of type `planning` on `subject`
     (never an older one, even if it were valid — spec §6);
   - strictly validates the envelope (exact field set, enum values, unique
     well-formed suggestion IDs);
   - verifies repository + subject provenance via the API's own
     comment→issue association (never a constructed URL);
   - verifies the review comment is **immutable** (`created_at == updated_at`);
   - checks `reviewedRevision` against `current_package_id` — plain equality;
     a mismatch is `stale`, because a package the review did not cover can
     never be approved;
   - locates the **newest** `dia-decision` referencing that exact review
     comment ID;
   - verifies the decision comment's author is a configured human owner
     (procedural check — Claude and the human share one authenticated GitHub
     session; this is not cryptographic identity separation);
   - verifies the decision comment is immutable;
   - cross-checks `approvedSuggestionIds ∪ rejectedSuggestionIds` equals the
     review's suggestion-id set exactly, with no overlap;
   - requires `decision == "accept"`.
3. **Stop on any `GateError`.** Its `.reason` is exactly one of `missing`,
   `rejected`, `malformed`, or `stale`. Report the reason verbatim and do
   **not** proceed — a caught `GateError` is never treated as permission to
   continue.
4. **Apply only the approved IDs.** On success, `result["approved_suggestion_ids"]`
   is the exhaustive, exact list to apply — edit the PRD/tech-spec/task
   content for **only** those suggestions. Rejected and unlisted suggestions
   are never applied.
5. **Gate acceptance.** The resulting commit's changes must be **exactly**
   the approved suggestion set — any additional, unapproved material change
   invalidates the gate and must instead go through `scope-change`
   (`skills/_shared/scope-change.md`). Non-material edits (wording, internal
   refactors, comments) do not.
6. **No forced re-review, and no proof that none was needed.** Applying
   already-approved, non-material items does not by itself require a fresh
   review, and nothing is recorded to demonstrate that. The package id is the
   whole mechanism: a material change moves a component, the id changes, and
   the changed package needs its own review and its own one final approval
   (#443, NR-8). There is no commit trailer, no authorized-delta and no
   ancestry check.
