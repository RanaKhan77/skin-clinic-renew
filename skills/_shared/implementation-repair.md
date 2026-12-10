# Shared procedure: implementation-repair

**This is a reference instruction, not an installed skill.** It carries no
`disable-model-invocation` frontmatter, is never typed by a human, and is
never invoked directly — it is followed inline by the skills listed below.

Proportionality (NR-12 / NR-13): follow `skills/_shared/proportionality.md`.
Scope expansion requires explicit Product Owner authority; a model's judgement
that extra work is useful is not scope authority.

Authoritative source: `Docs/governance/dia-engineering-workflow-kernel.md` K2, K3, A7.3.

**Followed by:** `implement` (per task, inside its lane) and `verify` (in-scope
traceability repair) — `verify` uses this procedure directly rather than
model-invoking the disabled `implement` skill.

## When a correction opens

**Only a trigger finding opens a correction.** A trigger is a finding in the
closed set `dia_envelope.CORRECTION_TRIGGERS` (`blocking`,
`production-correctness`, `security-privacy`, `unmet-acceptance-criterion`,
`invariant-violation`, `architecture-contradiction`, `false-evidence`), as the
reviewer classified it, a Product Owner override reclassified it, or a
`dia-coordinator-finding` added it — `dia_implement.classify_task_review`
computes that effective outcome. **A PASS with only non-trigger findings opens
no correction**: the review is recorded as a pass and Verify triages the
findings at Feature close. An inconsistent review or a `SCOPE_ESCALATION` opens
no correction and spends no attempt: a fresh reviewer is appointed instead. In
`verify`, the correction is for an in-scope traceability gap.

## Procedure

1. **Name the problem.** Under `implement` the `problem_id` is the effective
   outcome's `problemId`: the trigger class of its highest-ranked trigger
   finding (a coordinator finding contributes its own trigger), so a renumbered
   finding never resets the count; `problemIds` keeps the per-finding list for
   reporting. Otherwise choose a short, stable identifier for the specific
   defect (a failing test name, the violated acceptance criterion) — not the
   task number alone and not the raw error text.
2. **Apply K3, per problem, from the durable pair.** The reservation's
   `correctionProblemId` + `correctionAttempts` say which problem is being
   corrected and how many attempts it has spent; nothing is rebuilt from
   history and there is no in-memory count on this path. Call
   `dia_implement.assert_correction_permitted(record, problem_id=…,
   tl_record=…, human_decision=…)` before repairing anything
   (`dia_r4.k3_gate`):
   - attempts 1 and 2 on a problem are ordinary;
   - attempt 3 needs a recorded Technical Lead consultation (`tl_record`, its
     comment id; operating page, invocation point 3) before any repair;
   - attempt 4 or later needs a human decision (`human_decision`, its comment
     id);
   - a different problem starts again at attempt 1.

   Without the record it needs, it raises `IsolationError("k3-bound")` and no
   repair is attempted.
3. **Reserve before repairing.** Persist the `correcting` transition, naming
   the problem: `dia_lock.transition(..., to_state="correcting",
   problem_id=<problem>)`. That edge clears `reviewPassed` and
   `reviewerAgentId` and writes the pair (incrementing for the same problem,
   starting at 1 for a new one), so the attempt is consumed even if the
   coordinator crashes mid-repair and no usable review survives a correction.
   Pass back the record `dia_lock` returned; never rebuild one.
4. **Make a narrow, in-scope correction.** The implementation agent fixes the
   trigger findings and nothing else, in its own worktree. A correction that
   changes production behaviour starts with its own failing test, committed
   first. No scope expansion: anything outside the task's approved scope goes
   through `skills/_shared/scope-change.md`.
5. **Run the focused tests relevant to the fix.** A broader run needs a stated
   reason. No remote CI runs on the correction push.
6. **Fresh delta review.** Appoint a fresh-context reviewer
   (`dia_implement.assign_reviewer`, which rejects the coordinator and the
   implementation agent) at scope `correction-delta`: the triggering findings,
   the diff from the prior reviewed revision, and the invariants and contracts
   that delta reaches. The reviewer verifies the fix, checks the same defect
   class across the change, and asks: *does this change do more than fix the
   named finding?* A full review instead is the coordinator's judgement when
   the fix touches new modules. Before relying on the result,
   `dia_implement.assert_review_usable(record, current_task_revision=…)`: a
   review is usable only when it passed and covered the revision now on the
   branch.
7. **If resolved:** the calling skill continues its loop.
8. **If unresolved:** the next attempt goes through step 2 again. When K3
   needs a Technical Lead record or a human decision that does not exist yet,
   stop and request it; the request carries the Estimate items in prose (#710
   r7, EST) — Effort, Proof and validation cardinality, Confidence and
   unknowns, Cheaper safe alternative, Actuals and forecast, External
   obligations — as `skills/_shared/scope-change.md` requires.
9. **Status ownership.** This procedure never writes Status itself — the
   calling skill owns any Task or Feature Status transition that results.

**In `verify`,** which holds no reservation, the count per traceability gap is
verify's own, in memory for that run (`skills/verify/SKILL.md`, step 4): two
attempts per gap, then stop; a third needs the Technical Lead record and a
fourth a human decision, as above.
