---
name: implement
description: >-
  Autonomously implements an approved Feature under the r5 workflow: runs
  preflight (branch/draft-PR, Feature Planning->Ready->In Progress, initial
  frontier release), then, as the single coordinator, runs an event loop over
  dependency-unblocked tasks within the approved lane limit: each task gets a
  lane in the Feature's one reservation, an isolated fresh-context
  implementation agent working test-first, a distinct fresh-context reviewer,
  and serial integration, until every task is in Review (Feature->Review) or a
  stop condition is hit. No remote CI on task or Feature-branch pushes.
  Resumable from GitHub/Git checkpoints; reuses the existing Feature branch
  and PR. Use for "Implement Feature #N".
disable-model-invocation: true
---

# Implement

**Canonical instructions:** [`skills/implement/SKILL.md`](../../../skills/implement/SKILL.md)

When this skill is invoked, read and execute the canonical skill file above in full.
Do not substitute steps from chat context or memory.
