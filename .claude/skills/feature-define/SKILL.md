---
name: feature-define
description: >-
  Starts a new Feature: accepts typed requirements or a file path, inspects
  the product/codebase, asks one product decision at a time (each with a
  recommended answer), creates the parent Feature issue and Feature branch,
  and writes the PRD. With --fast, routes a small request: a Micro change when
  the Micro allowlist check passes, otherwise a single-task Normal Feature (the
  Fast-Fix lane is retired and no Fast-Fix marker is written). With
  --release-derived, records a Release-derived mode marker and writes a
  review-ready Release-derived implementation profile directly at
  <feature_docs_dir>/<id>/tech-spec.md, creating no PRD. Also converts an existing
  Feature to Release-derived, under ten fail-closed preconditions, on the
  explicit invocation "Convert feature #N to release-derived". Use for "Define
  feature", "Define feature --fast", "Define feature --release-derived", and
  "Convert feature #N to release-derived".
disable-model-invocation: true
---

# Feature Define

**Canonical instructions:** [`skills/feature-define/SKILL.md`](../../../skills/feature-define/SKILL.md)

When this skill is invoked, read and execute the canonical skill file above in full.
Do not substitute steps from chat context or memory.
