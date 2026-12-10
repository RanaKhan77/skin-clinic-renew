---
name: release
description: >-
  Releases an accepted Feature after explicit in-session human merge
  authorization: re-reads the live PR head, runs the pre-merge readiness gate
  (no-main / integration-base, CI green at the ready head, final-acceptance
  PASS bound to the current head when required, Feature at Review; a
  still-draft PR is marked ready and the release stops as pending),
  squash-merges, then closes child tasks
  (Review->Done) and the Feature last (Ready to Merge->Done), and posts one
  closure summary. Idempotent/resumable if interrupted after merge. Use for
  "Release Feature #N".
disable-model-invocation: true
---

# Release

**Canonical instructions:** [`skills/release/SKILL.md`](../../../skills/release/SKILL.md)

When this skill is invoked, read and execute the canonical skill file above in full.
Do not substitute steps from chat context or memory.
