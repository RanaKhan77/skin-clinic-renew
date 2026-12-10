# Example Product Requirements

Synthetic fixture. It is fictional and exists only so the governance test suite
has a product requirements document to read at a fixed authority epoch.

## Scope

The example product answers questions from enterprise data. Requirements are
grouped into hard requirements (`PRD-H..`) and usability requirements
(`PRD-U..`). A requirement is defined by the line that opens with its
identifier; a later mention in prose is a reference, not a definition.

## Hard requirements

**PRD-H03 - Authorization is enforced by deterministic code**

Access decisions are made by code that can be reviewed in a diff, never by a
probabilistic component. A request that cannot be authorized is refused with a
stated reason.

**PRD-H04 - Every answer is traceable**

Each answer carries the identifiers of the records it was derived from so a
reviewer can reproduce it.

## Usability requirements

**PRD-U05 - Answers cite their source**

An answer names the source record it relies on, in the form the reader expects.

**PRD-U06 - Refusals explain themselves**

A refusal states what was asked, what blocked it, and what the reader can do next.

## Journey mapping

**J1 - Direct fact (finance)** *(H03, U20)*

The journey above references the bare forms H03 and U20. The bare form is only
ever a parenthetical reference and is never itself a definition.

Requirements not listed here do not exist in this synthetic corpus. A number that
does not appear above (for example the next free hard requirement) is undefined.
