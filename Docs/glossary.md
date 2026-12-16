# Glossary

What each project term means, so a requirement, a task, a test and a screen use the same word for
the same thing. One entry per line, `**Term**: definition.`

- **Renew**: Renew Aesthetics, the clinic this platform is built for; first branch Trivandrum (code TVM).
- **Current application**: Medica360, the system being replaced. A reference for workflow, screens and print layouts only; its data never enters code, tests or documents.
- **Master PRD**: `Docs/MASTER-PRD.md` (MPRD-REN), the single working requirements document. Requirement IDs are `REQ-<AREA>-<NNN>`; features `F-NN`; tasks `F-NN-TNN`.
- **Feature**: a unit of change tracked as one GitHub issue with a pull request, and split into task issues. A Master PRD feature (F-NN) becomes one Feature issue.
- **Product Owner**: the person who approves plans and merges pull requests into `develop` and `main`.
- **Organisation**: a tenant; every organisation-owned row carries `organisation_id`, and users see only their own organisation.
- **Branch**: a clinic location within an organisation; branch-owned rows carry `branch_id`, and users see only the branches assigned to them.
- **Active branch**: the branch a signed-in user is working in now, chosen at sign-in or from the top bar.
- **Actor**: the signed-in user (or the system) on whose behalf a request runs; carries organisation, branches and permissions.
- **Permission**: a code such as `files.view` that allows one kind of action; declared in `core/permissions.py`.
- **Role**: a named set of permissions given to users. Six are seeded per organisation: Organisation admin, Manager / Owner, Receptionist, Doctor, Junior doctor / procedure staff, Pharmacist. A user holds the union of their roles' permissions.
- **Permission matrix**: the Users & roles editor with one column per role and the permissions grouped by module; saved together, with versions.
- **Last-administrator guard**: the server rule that refuses any change leaving an organisation without an active, unblocked user who can manage users and roles.
- **Department**: a part of a branch (code unique in the branch); users can be given departments of their branches.
- **Outside location**: a branch of kind `outside_location`, where a doctor consults away from the clinic; allowed only while the setting `locations.outside_enabled` is on.
- **All branches**: a user flag giving every branch of the organisation, present and future, instead of a list.
- **Blocked user**: a user who cannot sign in and whose sessions stop; their past records keep their name. Users are never deleted.
- **Temporary password**: a password an administrator sets for a user, who must change it at the next sign-in before doing anything else.
- **Licence warning**: the note on the admin screens when active users or branches exceed the licence; nothing is blocked.
- **Branding**: an organisation's display name, logo, accent colour and bill header lines; a branch may override each.
- **Setting**: a rate, limit, switch, format or text the system uses, declared once in the settings registry with its key, §11 area, scope, type, default, range or choices and permission; read through `get_setting`.
- **Settings registry**: the one declaration of every setting (`modules/settings/catalogue.py`); a key read in code but not declared fails the registry check test.
- **Setting scope**: the one level at which a setting's value is kept: organisation, branch, role or user. An unset branch value uses the organisation-wide value, then the default; a user with several roles gets the most generous role value; anything else unset uses the default.
- **Later-stage setting**: a registered setting whose feature is not built yet; shown with the "Later stage" badge and not changeable until that feature is built.
- **Installation-only setting**: a setting read without an organisation (for example the per-address sign-in limit and the number of backup sets kept); set by the server installation, shown read-only and never changed per organisation.
- **Number series**: the running numbers of one kind of record (patient number per branch, a bill series per bill category, receipt, purchase entry, item code, employee code), with a pattern, padding and reset rule; numbers never repeat, are never lowered and have no gaps.
- **Reset rule**: when a number series restarts at 1: `never` (for example patient numbers) or `financial_year` (for example bills), in which case the pattern must show the financial-year label.
- **Financial-year label**: the year shown in a number, such as `2026-27`; it moves on the first day of the financial year's start month (1 April by default) in the branch's time zone.
- **Print header**: the clinic name, logo and header lines (from branding, the branch's value else the organisation's) and the branch's address, phone, email, GSTIN and drug licence numbers, at the top of every print.
- **Scoped query**: a database query limited to the actor's organisation and branches by `core/scoping.py`.
- **Deactivate**: clear `is_active` instead of deleting a record; the record stays for history and audit.
- **Audit log**: the record of every create, change, cancel and sign-in, with user, time, branch, record and before and after values.
- **Version**: the counter on an editable record; a save made from an older copy is refused so one user cannot overwrite another.
- **Idempotency key**: a value a screen sends with a create or payment so that a repeated click returns the first result instead of creating a second record.
- **Legacy trace**: the columns `legacy_source`, `legacy_table`, `legacy_id` that tie a migrated row to its source row in the current application.
- **Stored file**: a private file (photo, consent page, report) kept under a system-generated key and opened only through a signed, expiring link.
- **Viewing copy**: a resized copy of an uploaded image with its location and device details removed; the original needs a separate permission.
- **Synthetic data**: invented organisations, users, patients and bills used for development and tests; never real data.
- **App shell**: the signed-in frame of the screens: side menu filtered by permission, top bar with branch and sign-out.
- **Prototype**: the approved screen design `Renew-Prototype.html` (approved 10 Dec 2026) that screens follow.
- **Desktop, tablet, mobile**: screen widths of 1280 px and wider, 768 to 1279 px, and below 768 px. Browser tests run at desktop during development; tablet in one later pass; mobile web testing is paused (a separate mobile app is planned).
- **Backup set**: one dated folder made by the `backup` command: the database dump, a copy of the stored files and a manifest; 14 sets are kept by default.
- **Manifest**: the `manifest.json` of a backup set, stating what it holds (row count per table, Alembic revision, every file's size and checksum), all taken from the same moment as the dump.
- **Restore check**: restoring the latest backup set into a scratch database and folder and comparing them with its manifest; pass or fail, recorded in the set.
- **Required CI**: the `CI` workflow's `Backend` and `Frontend` jobs, which must pass at a pull request's exact head before it can be released.
