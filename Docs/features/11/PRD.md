# PRD — F-02 Organisation, users, roles and permissions (#11)

Master PRD feature **F-02** (`Docs/MASTER-PRD.md` §17, MPRD-REN v0.1.2). Lane: **High-Risk** (the
change surface includes access control and organisation isolation: `backend/app/core/`,
`modules/access`, `modules/org`, `modules/auth` and `backend/alembic/`).

**Canonical documents.** Read at `develop` `fd593215b62c27f5f35bda7f282d651570da9429` (after the
F-01 merge): `Docs/invariants.md`, `Docs/Architecture.summary.md`, `Docs/glossary.md`,
`Docs/codebase-state.md`. Architecture sections relied on: *Components* (Core, Modules `org` and
`access`, Screens), *Request path*, *Data and integrations* (Settings through
`app.core.settings_stub.get_setting` until F-03), *Runtime owners* (who may call an endpoint,
which rows a user may see, change history). Invariants that apply: inv#2, inv#3, inv#4, inv#5,
inv#6, inv#7, inv#8, inv#9, inv#11, inv#13, inv#14.

## Problem

F-01 left the tables for organisations, branches, users, roles, permissions and user branches,
server-side access checks and branch scoping, but no way to manage any of it: users, roles and
branches exist only through the `bootstrap` command and seeds, only six permission codes exist,
there are no departments, no licence details and no branding beyond an organisation logo. Every
later feature needs real roles and branch assignments to be tested and used, and the clinic's
administrator needs to run them without a developer.

## Who is affected

- The organisation administrator, who manages branches, departments, users, roles and
  permissions.
- Every staff member, whose menu, actions and visible records follow their roles and branches.
- The Manager / Owner, who views the same administration without changing it (§3.2).
- Every later feature (F-03 onward), which adds its own permission codes and defaults to the
  matrix built here.

## Expected outcome

An administrator manages branches and outside locations, departments, users (with several roles,
branches and departments), and the permissions of every role, from the Admin screens; a change
takes effect at the user's next action; a blocked user cannot sign in; a receptionist of one
branch cannot open another branch's record; no organisation sees another's data; the
administrator is warned, not blocked, when users or branches exceed the licence.

## Product requirements

1. **Branches (T01; REQ-ACC-001).** An administrator creates, edits and deactivates branches with
   code (unique in the organisation), name, address, GSTIN, state, phone and email. Branches are
   never deleted (inv#5). Every change is audited with before and after values (inv#6).
2. **Outside locations (T01; REQ-LOC-007, D-32).** A branch has a kind: `clinic` or
   `outside_location` (the values F-01 already stores). An outside location can be added only while the setting
   `locations.outside_enabled` is on (default **off**); with it off the kind is refused on the
   server and not offered on the screen. F-02 records the kind only; outside-location patients
   and consultations are F-19.
3. **Departments (T01; REQ-ACC-001).** Each branch has departments (code unique in the branch,
   name, active). An administrator creates, edits and deactivates them; never deleted (inv#5).
   Development and test data use invented department names only; the current application's
   departments arrive through migration (F-05; inv#8).
4. **Users (T02; REQ-ACC-002).** An administrator creates and edits users of their organisation
   with full name, username, mobile, email, one or more roles, one or more branches (or "all
   branches", REQ-ACC-004) with a default branch, and zero or more departments of those
   branches. Username and mobile are unique across the system (sign-in names no organisation,
   as built in F-01). A user is never deleted.
5. **Block and unblock (T02; REQ-ACC-006).** An administrator blocks or unblocks a user. A blocked
   user cannot sign in, and any session they hold stops working at its next request; their past
   records still show their name (AC-ACC-02). An administrator cannot block themselves.
6. **Password reset and forced change (T02; REQ-ACC-006, REQ-ACC-010).** An administrator sets a
   temporary password for a user (meeting the strength rule, stored only as a hash; inv#7); the
   user must change it at their next sign-in before doing anything else. A signed-in user can
   change their own password from the shell (the change-password link F-01 left waiting).
   Resets and changes are audited without the password.
7. **Roles and the permission matrix (T03; REQ-ACC-003).** The six roles of §3.1 (Organisation
   admin, Manager / Owner, Receptionist, Doctor, Junior doctor / procedure staff, Pharmacist)
   are seeded per organisation with the defaults of the §3.2 matrix, for the modules that exist
   so far: each module's full, view and approve levels are separate permission codes. An
   administrator can add, rename and deactivate roles and change any role's permissions; a user
   can hold several roles and holds the union of their permissions. Later features add their
   own codes and defaults (inv#9).
8. **Permission change without a release (T03; AC-ACC-03).** A change to a role's permissions or
   to a user's roles takes effect at the user's next request, with no release and no new
   sign-in.
9. **Lock-out guard (T03).** The server refuses any change (to roles, permissions, user roles or
   blocking) that would leave the organisation without an active, unblocked user who can manage
   users and roles.
10. **Branch isolation (T06; REQ-ACC-004, AC-ACC-01).** A user sees and acts only on the
    branches assigned to them (or all branches when given); a request for a record of another
    branch, even by typing its address, is refused as not found.
11. **Organisation isolation (T06; REQ-ACC-005, AC-ACC-04).** No screen, API response, report or
    export of one organisation includes another organisation's data; the administration
    endpoints of F-02 are checked for it.
12. **Licence details and warning (T04; REQ-ACC-009, D-01).** Each organisation records its
    licence holder, the number of users and branches allowed and the support end date. When the
    active, unblocked users or the active branches exceed the allowed numbers, the administrator
    sees a warning on Admin › Users and roles and Admin › Branches and locations; nothing is
    blocked. The warning shows only while the setting `licence.warn_over_limit` is on (default
    **on**). Licence details are set through the API in F-02; their editing tab comes with F-03.
13. **Branding (T04; REQ-ACC-008).** Each organisation has a logo, display name, accent colour
    and bill header lines, and each branch may override them. The shell shows the active
    branch's (else the organisation's) name and logo. Branding is set through the API in F-02;
    the Branding tab of Settings comes with F-03. The accent colour is stored now and applied
    through `theme.css` variables, never as a colour set by a screen (inv#13).
14. **Admin screens (T05; prototype).** Following the approved prototype:
    - **Admin › Branches and locations:** list with search and filters (all, branches, outside
      locations, inactive), add and edit, departments of a branch, the licence warning.
    - **Admin › Users and roles:** user list with search and role and blocked filters, add and
      edit (roles, branches, departments), block and unblock, password reset, the licence
      warning, and the **Permissions by role** editor: one column per role, permissions grouped
      by module, labelled checkboxes, saved together and audited (the approved difference from
      the prototype's read-only table, decided in definition).
    The menu shows these screens only to users with the matching permission; the server checks
    every action (inv#3). Loading, empty and error states; keyboard access; desktop, tablet and
    mobile widths; screenshots beside the prototype for sign-off (inv#13).
15. **Audit and concurrency.** Every create and change in F-02 is audited with before and after
    values (inv#6); editable records carry `version` and a save from an outdated copy is refused
    (inv#11); creates honour an idempotency key (inv#11).

## Must include

- Tests for AC-ACC-01 to AC-ACC-04 and for requirements 2, 5, 6, 9 and 12 (T06).
- The schema changes (departments, user departments, licence and branding fields, branch kind
  values) through one or more Alembic migrations only (inv#4, inv#14).
- New permission codes declared in `app/core/permissions.py` and synced into the `permission`
  table; every new route declares its access rule (inv#3).
- The two settings read through `app.core.settings_stub.get_setting` with the keys
  `locations.outside_enabled` and `licence.warn_over_limit`, so F-03 takes them over unchanged.
- At Verify: canonical documents updated for what F-02 changes, and a Master PRD version marking
  the F-02 task statuses.

## Must not change

- Sign-in, lock-out, tokens and sessions of F-01 (REQ-ACC-010) except as requirements 5 and 6
  add: a blocked user's session stops, and a temporary password forces a change.
- The F-01 tests (84 backend, 20 screen, 6 browser) stay green; existing permission codes keep
  their meaning.
- The `bootstrap`, `sync-permissions`, `backup`, `restore` and `restore-check` commands keep
  working.
- Ports 8030 and 5180; the earlier app and its servers.
- `develop` and `main`: only the Product Owner merges or pushes them (inv#1).
- No real data, no production environment, no DNS.

## Product decisions (all resolved in definition, folded into the requirements above)

| Question | Recommendation | Decision |
|---|---|---|
| REQ-ACC-007 (subscription lapse to read-only) in F-02? | Defer: Renew buys a licence (D-01); the lapse would touch every later module | Deferred (Product Owner, 2026-12-15) |
| The prototype shows "Permissions by role" read-only; the PRD makes roles editable | Replace it with an editor: role columns, permissions grouped by module, saved together and audited, with a lock-out guard | Approved (Product Owner, 2026-12-15) |
| Which F-02 parts get a Settings switch (CLAUDE.md)? | Two: `locations.outside_enabled` (default off), `licence.warn_over_limit` (default on), through the settings stub until F-03; none for parts the current application already has | Approved (Product Owner, 2026-12-15) |
| Where are licence and branding edited? | F-02 builds the data, API, warning and shell name and logo; the Branding and Licence tabs come with F-03's Settings screen | Approved (Product Owner, 2026-12-15) |
| Department names | Invented in development; the real ones arrive through F-05 migration (CLAUDE.md, inv#8) | Followed from the hard rules; no question needed |

## Deferred / out of scope

- REQ-ACC-007 subscription lapse to read-only (D-01): not built; a later PRD version can add it
  for other clinics.
- The Branding and Licence editing tabs: F-03 (Settings).
- Doctors by location (prototype's Branches and locations, REQ-LOC-002) and outside-location
  patients and consultations: F-19.
- Real branches, departments, users and roles of Renew: migration F-05.
- Manager approval flows (discount, cancellation): the features that own those actions.

---

*Frozen revision: <commit SHA, filled in once the planning package is approved>.*
