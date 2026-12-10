# Architecture summary

Neutral template shipped with the engineering workflow. Replace this file with the project's own, or point `canonical_documents.paths` in `scripts/governance/dia-workflow-config.json` at the project's existing architecture document.

Purpose: a short, current description of how the system is built, read by `tech-spec` before it designs and by `verify` before it closes a Feature. Keep it to what is true of the running system today.

Suggested shape:

- **Components:** each deployable or library, with its path and one line of responsibility.
- **Data and integrations:** where state lives and which external systems are called.
- **Runtime owners:** which component owns each responsibility today.
