# Invariants

Neutral template shipped with the engineering workflow. Replace it with the project's own invariants, or point `canonical_documents.invariants_path` at the project's existing file.

An invariant is a rule that must always hold. Tasks cite one as `inv#N`; `scripts/governance/validate_workflow.py` fails any live citation that is not defined here. A definition is a line that starts with a number and a bold rule (`1. **...**`), or a line that starts with `inv#N:`. A prose mention is not a definition.

1. **Every change reaches the integration branch through a reviewed pull request that a human merges.** No agent merges its own work.
