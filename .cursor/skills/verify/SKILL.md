---
name: verify
description: >-
  Closes a Feature under the r5 workflow: checks the Feature head is the one
  the coordinator last pushed, runs Feature-close integration when it is
  required, writes the per-AC checklist and one findings-triage comment,
  updates canonical documents a Feature changed, reports estimate against
  actual from the ledger, records the verified revision, and, last, marks the
  PR ready so the mandatory exact-head CI starts. In-scope gaps are repaired
  through the shared implementation-repair procedure; out-of-scope ones stop
  for the human. Writes no Status. Use for "Verify Feature #N".
disable-model-invocation: true
---

# Verify

**Canonical instructions:** [`skills/verify/SKILL.md`](../../../skills/verify/SKILL.md)

When this skill is invoked, read and execute the canonical skill file above in full.
Do not substitute steps from chat context or memory.
