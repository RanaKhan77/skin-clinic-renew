# Example Invariants

Synthetic fixture for the governance test suite. Rules are defined by an ordered
number followed by a bold lead, or by an explicit `inv#` line.

1. **NEVER** let a probabilistic component make an access decision.
2. **ALWAYS** record the identifiers an answer was derived from.
8. **NEVER** reach a data store except through the one execution gateway.
12. **ALWAYS** keep a closed vocabulary closed unless a reviewed change widens it.
21. **ALWAYS** state the limit of what a check proves.
24. **NEVER** record a secret or a raw failure message in a log or a report.
25. **NEVER** add an endpoint where an existing one already serves the need.
27. **ALWAYS** make a refusal carry a machine-readable reason.
34. **ALWAYS** keep the test coverage floor from falling.
57. **ALWAYS** bind a review to the exact revision it reviewed.
74. **ALWAYS** change a closed vocabulary only through a governance-reviewed edit.

**Live smoke confirmation (inv#103a):** a change that touches a live boundary is
confirmed once against the running system before release.
