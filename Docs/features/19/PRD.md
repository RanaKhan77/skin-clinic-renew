# PRD — F-03 Settings registry, number series and print settings (#19)

Master PRD feature **F-03** (`Docs/MASTER-PRD.md` §17, MPRD-REN v0.1.2). Lane: **High-Risk** (the
change surface includes `backend/app/core/` settings read by sign-in and every module,
`backend/alembic/`, and the numbering of patients and bills).

**Canonical documents.** Read at `develop` `fd593215b62c27f5f35bda7f282d651570da9429`:
`Docs/invariants.md`, `Docs/Architecture.summary.md`, `Docs/glossary.md`,
`Docs/codebase-state.md`. Architecture sections relied on: *Components* (Core, Screens),
*Request path*, *Data and integrations* (Settings read through
`app.core.settings_stub.get_setting` until F-03 replaces it with the same signature), *Runtime
owners* (who may call an endpoint, which rows a user may see, change history). Invariants that
apply: inv#1, inv#2, inv#3, inv#4, inv#5, inv#6, inv#7, inv#8, inv#9, inv#11, inv#13, inv#14.

## Problem

Every rate, limit, switch, format and text the system uses must be a setting (§11, inv#9), but
today settings are a stub: `settings_stub.get_setting` returns fixed defaults from a dictionary,
nothing can be changed without a release, nothing records who changed what, and nothing stops
code from reading a setting that was never declared. There is no number series for patients,
bills or receipts, and nothing to build a print header from. Patient registration (F-06),
billing (F-11), prints and every later feature need all three.

## Who is affected

- The organisation administrator, who sets the clinic's rules, formats and print texts.
- The Manager / Owner, who may be given the Billing and Reports settings (§11 settings
  ownership).
- Every staff member, whose screens follow the settings and whose new patients, bills and
  receipts get their numbers from the series.
- Every later feature, which reads its settings from the registry and takes its numbers from the
  series engine.

## Expected outcome

Every setting of §11 is declared once, in one registry, with its default, scope, type, allowed
range and permission; an administrator changes a setting on Admin › Settings and it applies from
the moment it is saved, audited, without a release; patient and bill numbers come from
per-branch series whose format is set in Settings and which never go backwards; and the print
header, paper sizes and footer texts come from settings and the branch, never from a template.

## Product requirements

1. **One settings registry (T01; REQ-SET-001, REQ-SET-004).** Every setting is declared once in
   code with: key, area (a §11 area), label and help text, scope (organisation, branch, role or
   user), type, default, allowed range or choices, the permission needed to change it, and
   whether its feature is built yet. For a role-scoped setting the registry also says which
   value is the most generous (for example the highest discount limit).
2. **Every §11 setting is registered (T01; done-when).** All settings of Master PRD §11 are in
   the registry with the §11 starting value as default, together with the settings F-01 and
   F-02 already read (security and session limits, file limits, backup sets,
   `locations.outside_enabled`, `licence.warn_over_limit`), each in the nearest §11 area. The
   current application's values arrive later through migration (F-05; inv#8). A setting whose
   feature is not built yet is marked **Later stage**: it is shown but cannot be changed until
   that feature is built (decided in definition).
3. **One scope per setting (T01; REQ-SET-001).** A setting lives at exactly one scope. Its value
   is stored for the organisation, or per branch, role or user; a value that is not set uses the
   registry default. A branch-scoped setting not set for a branch first uses the
   organisation-wide value when one is set. A user holding several roles gets the most generous
   value of a role-scoped setting (decided in definition).
4. **Reading a setting (T01; REQ-SET-003).** The registry replaces `settings_stub.get_setting`
   with the same signature, so existing callers do not change; it returns the value for the
   organisation, branch, role or user in scope. A change applies from the time it is saved and
   never rewrites existing bills, journeys or other records.
5. **Changing a setting (T01; REQ-SET-001, REQ-SET-003).** Only a user with the setting's
   permission can change it; the organisation administrator has all of them and the Manager may
   be given Billing and Reports (§11). The server refuses a value of the wrong type, outside the
   allowed range or not among the choices, a change to a Later-stage setting, and a save from an
   outdated copy (inv#11). Every change is audited with the old and new values (inv#6); a secret
   setting (for example an API key) is stored encrypted and never shown or audited in clear
   (inv#7).
6. **Registry check (T02; REQ-SET-004).** An automated test fails when the code reads a setting
   key that is not in the registry, and when a registry entry is inconsistent (default outside
   its own range, unknown area, scope or permission).
7. **Security defaults follow §11 (T01; REQ-ACC-010).** Password at least 8 characters with
   letters and numbers; lock-out after 5 failed sign-ins for 15 minutes; 30 minutes idle before
   the session locks. These replace F-01's interim defaults of 10 characters and 15 minutes
   idle (decided in definition); existing passwords are not affected.
8. **Number series (T03; REQ-REG-002, D-04, §11 Numbering).** One engine issues numbers for the
   series of §11: patient number per branch, bill series per bill category, receipt, purchase
   entry, item code and employee code. Each series has a prefix (by default the branch code), an
   optional financial-year prefix that moves on each 1 April (for example 2026-27), padding and
   a reset rule (yearly for bills, never for patients). Numbers continue after the last number
   loaded by migration (F-05). A number is taken in the same save as the record it belongs to,
   so a failed save uses no number, two saves never get the same number, and there are no gaps.
9. **Number series administration (T03; decided in definition).** An administrator can change a
   series' prefix, financial-year prefix, padding and reset rule, and can raise its next number,
   but never lower it. A change applies only to numbers issued after it and is audited.
10. **Print settings and the print header (T04; REQ-PRT-002, REQ-PRT-003, REQ-PRT-006).** The
    print header is resolved from one source per field: clinic name, logo and header lines from
    F-02 branding (the branch's value, else the organisation's); address, phone, email, GSTIN and
    drug licence numbers from the branch. F-03 adds, as settings, the paper size for each print
    (A4 by default; the pharmacy bill may be switched to A5) and the declaration and terms text.
    Later print features (F-11, F-15) take the header, paper size and footer texts from here;
    nothing is written into a template. Nothing is stored twice (decided in definition).
11. **Admin › Settings (T05; REQ-SET-002; prototype).** The Settings screen follows the
    prototype's look (tab bar, switch and value rows, saves automatically) and is grouped by the
    §11 areas, one tab each (the approved difference from the prototype's tabs; the prototype's
    own "Prototype" tab is dropped). Each setting shows its value, its default, and who last
    changed it and when; Later-stage settings carry the "Later stage" badge. Branch-, role- and
    user-scoped settings are set per branch, role or user. The **Organisation and print** tab
    also edits F-02's branding (logo, display name, accent colour, header lines) for the
    organisation and each branch, the licence details, and the print settings. The
    **Numbering** tab shows each series with its next number and edits it under requirement 9.
    A user sees only the tabs and settings they may view, and the server checks every change
    (inv#3). Loading, empty and error states; keyboard access; desktop, tablet and mobile widths;
    screenshots beside the prototype for sign-off (inv#13).
12. **Isolation, audit and concurrency.** Setting values and number series of one organisation
    are never read or changed by another, and branch-scoped values follow the user's branches
    (inv#2); every change is audited (inv#6); editable records carry `version` and creates honour
    an idempotency key (inv#11).

## Must include

- Tests for requirements 1 to 12, including: a value outside its range refused; a branch value
  falling back to the organisation value, then the default; several roles taking the most
  generous value; a Later-stage setting refused; concurrent number requests never sharing a
  number; a series never lowered; the financial-year prefix moving on 1 April; the registry
  check failing on an undeclared key; other organisations' settings and series answering not
  found.
- The schema (setting values, number series) through Alembic migrations only (inv#4, inv#14).
- New permission codes declared in `app/core/permissions.py` and synced; every new route
  declares its access rule (inv#3).
- `settings_stub` removed, with every existing caller reading through the registry unchanged.
- At Verify: canonical documents updated for what F-03 changes (Settings in *Data and
  integrations* and *Runtime owners*), and a Master PRD version marking the F-03 task statuses
  and the §11 security defaults as built.

## Must not change

- The `get_setting` signature and the behaviour of its callers in F-01 and F-02, apart from the
  security defaults of requirement 7.
- Sign-in, lock-out, tokens and sessions of F-01, and F-02's administration, except that their
  limits are now read from the registry.
- The F-01 and F-02 tests stay green.
- Ports 8030 and 5180; the earlier app and its servers.
- `develop` and `main`: only the Product Owner merges or pushes them (inv#1).
- No real data, no production environment, no DNS.

## Product decisions (all resolved in definition, folded into the requirements above)

| Question | Recommendation | Decision |
|---|---|---|
| Which settings go into the registry in F-03? | All §11 settings now; those whose feature is not built show as Later stage and cannot be changed until then | Approved (Product Owner, 2026-12-15) |
| How is the Settings screen grouped (REQ-SET-002 vs the prototype's six tabs)? | By the §11 areas, one tab each, in the prototype's look; Branding moves into Organisation and print; the Prototype tab is dropped | Approved, including the difference from the prototype (Product Owner, 2026-12-15) |
| How do the four scopes work? | One scope per setting; unset uses the default; branch falls back to the organisation-wide value; several roles take the most generous value | Approved (Product Owner, 2026-12-15) |
| What may an administrator do to a number series? | Change the format and raise the next number, never lower it; audited; numbers taken in the same save as the record, so no gaps | Approved (Product Owner, 2026-12-15) |
| Where does the print header come from? | One source per field: F-02 branding and branch fields; F-03 adds paper size per print and the declaration and terms text; edited on Organisation and print | Approved (Product Owner, 2026-12-15) |
| F-01's interim security defaults (10 characters, 15 minutes idle) differ from §11 (8, 30) | Use §11's values as the registry defaults; the clinic can raise them | Approved (Product Owner, 2026-12-15) |
| Settings switch for F-03 (CLAUDE.md)? | None: the current application has settings, number series and print settings | Followed from the rule; no question needed |

## Dependencies

- F-01 (merged into `develop`).
- **F-02 (#11)**: the branding and licence fields, branch fields and roles that requirements 3,
  10 and 11 use. Decision 5 makes this dependency explicit; the Master PRD lists F-03 as
  depending on F-01 only. The parts that need F-02 are planned to start after F-02 is merged
  into `develop`.

## Deferred / out of scope

- Producing PDFs and the print templates themselves: F-11 (bills, REQ-PRT-001, 004 to 008) and
  F-15 (pharmacy).
- The current application's setting values, last numbers and print texts: migration F-05.
- Changing a Later-stage setting: with the feature that uses it.
- Patient registration and bills that consume the series: F-06 and F-11.

---

*Frozen revision: <commit SHA, filled in once the planning package is approved>.*
