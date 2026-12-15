# Codebase state

What is built and wired today, as opposed to what is planned. `verify` updates it when a Feature
changes it. Last updated at Feature #2 (F-01) Verify, on the F-01 branch.

## Built and live

Nothing is in production yet. Everything below runs in development only (API 8030, screens 5180).

## Built, on the F-01 branch (not yet merged into `develop`)

- **Foundation (F-01-T01, T02):** FastAPI, SQLAlchemy 2, Alembic, Pydantic 2 backend; React 19,
  Vite, Tailwind 4 screens; shared base columns and decimal column types; refuses to start without
  `SQLALCHEMY_DATABASE_URI`. Migrations `8327d793b8c0` (organisation and access) and
  `d741c2399f22` (stored files).
- **Sign-in (T03):** username or mobile and password, Argon2id hashes, lock-out after repeated
  failures, short access tokens with an httpOnly refresh cookie, idle lock.
- **Scoping and permissions (T04):** `scoped` queries; every route declares an access rule, and a
  test fails any route without one.
- **Audit (T05):** automatic before-and-after audit rows for every write, plus explicit events for
  sign-in, failed sign-in and lock-out.
- **Files (T06):** private storage, viewing copy without location data, signed expiring links.
- **Screens (T07):** sign-in, app shell with permission-filtered menu, home, not-found, and the
  shared UI parts with the gallery at `/dev/ui` (development only).
- **Test tools (T10, part):** pytest harness on `renew_test`, Vitest, Playwright at three widths;
  generator of invented organisations, branches and users.
- **CI (T08 a):** workflow `CI`, jobs `Backend` and `Frontend`, green on draft PR #7.
- **Containers (T08 b):** Docker compose with `api` and `web`; database outside Docker; no migration on start.
- **Backup and restore (T09):** `backup`, `restore`, `restore-check` commands; 14 sets kept by default (setting); daily Windows scheduled task documented for the development machine.
- **Checks:** 84 backend tests (57 before F-01's T08/T09 plus 27 backup and restore tests), 20 screen tests, 6 browser tests.

## Built, not wired

- `core/settings_stub.py`: settings return fixed defaults until the settings registry (F-03).
- Doctor and state links on users and branches wait for their masters (F-04).
- Change-password link in the shell waits for user management (F-02).
- Sign-in rate limit is per process; a shared store is needed if the API runs as several processes (F-23).
- File storage is local disk; the server's object-storage driver comes with F-23.
- Behind the `web` container the API sees nginx's address, so the per-address sign-in limit and the audit address are shared by all users there (as with the Vite proxy); proxy-header trust comes with F-23.
- The development database login is the `postgres` superuser; a limited application login comes with F-23.

## Known gaps

- Backups stay on the same machine; off-server copies and the server schedule come with F-23.
- HTTPS and the production environment come with F-23.
- Patient, bill and stock generators come with F-06, F-11, F-14.
