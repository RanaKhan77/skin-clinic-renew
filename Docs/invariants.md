# Invariants

Rules that must always hold in the Renew new build. A PRD, tech spec, task or review cites one as
`inv#N`; `scripts/governance/validate_workflow.py` fails any citation that is not defined here.
Source: the hard rules in `CLAUDE.md` and the Master PRD (`Docs/MASTER-PRD.md`). Numbers are never
reused; a rule that is withdrawn stays listed as withdrawn.

1. **Every change reaches the integration branch through a reviewed pull request that a human merges.** No agent merges its own work, and no agent pushes to, rewrites or deletes `develop` or `main`.
2. **Every read and write of organisation- or branch-owned data is limited to the signed-in user's organisation and branches.** Queries go through `app.core.scoping.scoped`; a service never builds an unscoped query for user-facing data (REQ-ACC-004, REQ-ACC-005).
3. **Every API route declares exactly one access rule, and the server checks it.** The rule is `require("<permission>")`, `require_any("<permission>", ...)`, `signed_in()` or `public()`; `tests/test_permissions_declared.py` fails a route without one. Hiding a menu entry is never the only check (REQ-ACC-003, REQ-NFR-002).
4. **Schema changes go through Alembic migrations only.** Never `create_all` or a raw `ALTER`; migrations run as an explicit step (`alembic upgrade head`), never on application start-up (REQ-NFR-008).
5. **Records are deactivated, not deleted.** `is_active` is cleared instead; a clinical or financial row is physically deleted only where the Master PRD designs it (REQ-NFR-004).
6. **Every insert, update and delete of an audited model writes an audit row in the same transaction, with the user, time, branch, record, and before and after values.** Secret columns are masked (REQ-AUD-001).
7. **Secrets are never stored or shown in clear.** Passwords are stored only as one-way hashes (Argon2id); API keys and gateway credentials only encrypted, with the key outside the database; secrets are never logged and never committed (REQ-DM-010).
8. **No real patient or clinic data in code, tests, seeds, fixtures, logs, screenshots, documents or commits.** Test data is invented; real clinic data reaches the database only through the migration features F-05 and F-22 (REQ-NFR-003).
9. **Business values are data, not code.** Rates, tax, thresholds, statuses, limits and formats come from master data, settings or lookups; nothing is hard-coded or special-cased for test data.
10. **Money, rates and quantities are exact decimals, and billing totals round to the nearest rupee, half to even.** Money decimal(12,2), rates and percentages decimal(7,3), quantities decimal(12,3); never floating point (REQ-DM-003).
11. **An outdated copy never overwrites a newer one, and a repeated submission never creates a second record.** Editable records carry `version` (a stale save is refused with 409); create and payment endpoints honour an `Idempotency-Key` (REQ-NFR-006).
12. **Files are private.** They are stored under system-generated keys, served only after a permission check through signed links that expire, and images are viewed through a copy without location data (REQ-NFR-003).
13. **The look lives only in `frontend/src/styles/theme.css` and the shared components in `frontend/src/components`.** Screens never set their own colours, sizes or fonts; every data view has loading, empty and error states; controls are labelled and reachable by keyboard (REQ-NFR-001, REQ-NFR-007).
14. **Times are stored in UTC, and every table carries the shared columns.** id, created/updated at and by, `is_active`; editable tables `version`; branch-owned tables `branch_id`; migrated tables `legacy_source`, `legacy_table`, `legacy_id` unique together (REQ-DM-002, REQ-DM-005).
15. **The application refuses to start without its database setting.** The connection is the single setting `SQLALCHEMY_DATABASE_URI`; there is no built-in default.
