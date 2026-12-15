# Technical Specification — F-01 Foundation and delivery pipeline (#2)

*Based on the PRD: `Docs/features/2/PRD.md` @ `2f0a9ac9db9209f585cfcf4de5cd909905c2c3f9`.*

Lane: High-Risk. Canonical documents read at the same revision: `Docs/Architecture.summary.md`
(sections *Components*, *Request path*, *Data and integrations*, *Runtime owners*),
`Docs/invariants.md`, `Docs/glossary.md`, `Docs/codebase-state.md`.

## Architecture

**Built part (PRD requirements 1–9, tasks T01–T07, T10 part).** Unchanged by this design. It is
the system described in `Architecture.summary.md`: FastAPI app in `backend/app` (core, modules
`org`, `access`, `auth`, `audit`, `files`, `health`), Alembic migrations `8327d793b8c0` and
`d741c2399f22`, React screens in `frontend/src`. Its evidence is the existing suite (57 backend,
20 screen, 6 browser tests) and the checks below, which CI will now run on every pull request.

**New part.** Three pieces, none of which the running application calls; they sit beside it.

1. **CI (T08, PRD req. 10)** — `.github/workflows/ci.yml`, workflow name `CI`, the identity
   already configured in `scripts/governance/dia-workflow-config.json` (`required_ci`: path
   `.github/workflows/ci.yml`, jobs `Backend` and `Frontend`).
   - Triggers: `pull_request` to `develop` with types `opened, synchronize, reopened,
     ready_for_review` (so marking a draft ready starts CI); `push` to `develop` (so `develop`
     shows whether it builds); `workflow_dispatch`. A `concurrency` group per ref cancels a
     superseded run. `permissions: contents: read`.
   - `Backend` (ubuntu-latest, working directory `backend`): Python 3.12 with pip cache;
     `pip install -r requirements-dev.txt`; service `postgres:15` (matches the local server,
     15.8) with database `renew_test`; job environment `ENVIRONMENT=test`,
     `SQLALCHEMY_DATABASE_URI` and `TEST_DATABASE_URI` both pointing at `renew_test`,
     `FILE_STORAGE_DIR` and `BACKUP_DIR` under the runner's temp folder, and a `JWT_SECRET`
     generated in the job (`secrets.token_urlsafe(48)` written to `$GITHUB_ENV`, masked). Steps:
     `ruff check .`, `ruff format --check .`, `mypy app scripts`, **`alembic upgrade head`** as its
     own step (proves the migrations apply to an empty database, inv#4), `pytest --cov=app`.
   - `Frontend` (ubuntu-latest, working directory `frontend`): Node 22 with npm cache;
     `npm ci`, `npm run lint`, `npm run typecheck`, `npm test`, `npm run build`.
   - Not in CI (PO decision in the PRD): Playwright browser tests; they stay a local sign-off.
2. **Containers (T08, PRD req. 11)** — `docker-compose.yml` at the repository root with two
   services; the database stays outside Docker.
   - `api`: `backend/Dockerfile`, `python:3.12-slim`, installs `requirements.txt` only, runs as a
     non-root user, `uvicorn app.main:create_app --factory --host 0.0.0.0 --port 8030`. Settings
     come from `backend/.env` (`env_file`), with `SQLALCHEMY_DATABASE_URI` overridden by
     `COMPOSE_DATABASE_URI` (required, `${COMPOSE_DATABASE_URI:?}`) because inside a container the
     host database is `host.docker.internal`, not `localhost`. `extra_hosts:
     host.docker.internal:host-gateway`. File storage is a named volume. The container never runs
     migrations on start (inv#4).
   - `web`: `frontend/Dockerfile`, two stages — `node:22` runs `npm ci && npm run build`;
     `nginx:alpine` serves `dist/` with `frontend/nginx.conf`: single-page fallback to
     `index.html`, and `/api/` passed to `http://api:8030` (same relative path the screens use,
     TR-FE-03).
   - Host ports are `${API_PORT:-8030}` and `${WEB_PORT:-5180}`, so the stack can be checked on
     other ports while the development servers keep 8030 and 5180.
   - Migrations: `docker compose run --rm api alembic upgrade head`, a separate command, after a
     backup (PRD req. 14).
3. **Backup and restore (T09, PRD req. 12–14)** — Python commands in `app.cli` (PO decision),
   implemented in a new `backend/app/ops/backup.py` (operations code, not a business module).
   - `python -m app.cli backup` → writes a set `BACKUP_DIR/<UTC yyyymmdd-hhmmss>/`:
     `database.dump` (`pg_dump --format=custom --no-owner --no-privileges`), `files/` (a copy of
     `FILE_STORAGE_DIR`), and `manifest.json`: created-at (UTC), database name, server version,
     `pg_dump` version, Alembic revision, exact row count per table, and for every file its
     relative path, size and SHA-256; plus the SHA-256 of `database.dump`. The set is written to
     `<name>.partial` and renamed only when complete, so a failed run never looks like a set.
   - **One snapshot for the dump and the manifest.** The clinic may be writing while the backup
     runs, so the row counts and the Alembic revision must describe exactly the data in the dump.
     The command opens one connection, starts a `REPEATABLE READ, READ ONLY` transaction, calls
     `pg_export_snapshot()`, reads every table's row count and the Alembic revision inside that
     transaction, then runs `pg_dump --snapshot=<id>` and keeps the transaction open until
     `pg_dump` has exited; the transaction is then closed in every case, success or failure.
     Writes are not paused. The file copy is not part of the snapshot: its manifest entries are
     taken from the copied files themselves, so they always agree with the set.
     After a complete set, sets beyond `backup.keep_sets` (default 14, read through
     `get_setting`, inv#9) are removed oldest first; `.partial` folders older than a day are
     removed too. Exit code non-zero on any failure.
   - `python -m app.cli restore <set> --database-uri <uri> --files-dir <dir>` → refuses unless
     the target database has no tables in any non-system schema and the target folder is empty
     or absent; refuses a target equal to the configured `SQLALCHEMY_DATABASE_URI`; checks the
     dump's SHA-256 against the manifest; runs `pg_restore --no-owner --no-privileges
     --exit-on-error`; copies `files/`.
   - `python -m app.cli restore-check [<set>]` → for the given or latest set: creates a scratch
     database `<database>_restore_check` (refuses if it exists), restores into it and a temporary
     folder, compares every table's row count, the Alembic revision, and every file's size and
     SHA-256 with the manifest, prints a pass/fail report (also written as
     `restore-check.json` in the set), and drops the scratch database and folder in all cases.
   - The PostgreSQL client programs are found through the setting `PG_BIN_DIR` (a folder;
     empty means `PATH`). Locally that is `C:\Program Files\PostgreSQL\18\bin` (`pg_dump` 18
     reads a 15 server); in CI the runner's client is on `PATH`.
   - Scheduling: the README documents a daily Windows Task Scheduler entry (`schtasks`) for the
     development machine. The server's schedule and off-server copies are F-23 (deferred in the
     PRD).

## Reuse

- **Check commands** already in the README and passing today: `ruff check`, `ruff format
  --check`, `mypy app scripts`, `pytest --cov=app`; `npm run lint`, `typecheck`, `test`,
  `build`. CI runs exactly these; no new linters.
- **Test harness** `backend/tests/conftest.py`: refuses a database not named `*_test`, rebuilds it
  from the migrations every run. CI names its database `renew_test` so the guard holds unchanged.
- **Settings**: `app.core.config.Settings` (pydantic-settings) gains `BACKUP_DIR` (default
  `var/backups`) and `PG_BIN_DIR` (default empty) beside `FILE_STORAGE_DIR`; the number of sets
  kept is a business limit, so it goes through `get_setting("backup.keep_sets")` with default 14
  in `settings_stub.DEFAULTS` and moves to the registry with F-03 like the others.
- **Command line**: `app.cli` subcommand pattern (`sync-permissions`, `bootstrap`,
  `seed-synthetic`) — three more subcommands, same style.
- **Database access**: one SQLAlchemy connection from `app.core.db` (the engine built from
  `SQLALCHEMY_DATABASE_URI`) holds the exported snapshot and reads the row counts and the
  Alembic revision inside it; `psycopg` (installed) for `CREATE/DROP DATABASE` on the scratch
  database.
- **Vite config** already proxies `/api`; the nginx config copies that rule for the container.
- Not reused: the `FileStorage` interface has no listing method; the backup reads the local
  storage folder directly. That is correct only for the local driver; the object-storage driver
  (F-23) is backed up by the provider. Recorded as a temporary bridge below.

**Build / Reuse / Buy** (backup is a new nontrivial capability). Compared on 2026-12-14:

| Option | Fit | Effort | Cost / licence | Platform | Notes |
|---|---|---|---|---|---|
| **Internal: `pg_dump` / `pg_restore` + file copy + manifest (recommended)** | Daily logical backup and a tested restore is exactly PRD req. 12–13 | Small; uses PostgreSQL's own tools | Free (PostgreSQL licence) | Windows and Linux, same commands | No point-in-time recovery; enough for a single clinic database of this size |
| pgBackRest | Physical backups, WAL archiving, point-in-time recovery | Server-side setup, archive configuration | MIT | Linux only; does not run on Windows | Maintenance status disputed in 2026 |
| Barman | Physical backups and WAL, managed from a backup server | Separate backup server, SSH or streaming setup | GPLv3, EDB-maintained | Linux | More than the PRD asks |
| WAL-G | WAL archiving to object storage | Configuration plus object storage | Apache 2.0 | Linux binaries | Fits a cloud server, not this machine |

Sources (2026-12-14): [PostgreSQL wiki, Ecosystem: Backup](https://wiki.postgresql.org/wiki/Ecosystem:Backup);
[PostgreSQL mailing list, Windows support of pgBackRest](https://www.postgresql.org/message-id/20200225135347.GY3195%40tamriel.snowman.net);
[pgBackRest vs Barman vs WAL-G compared, 2026](https://www.kunalganglani.com/blog/postgresql-backup-tools-compared.md);
[After pgBackRest](https://thebuild.com/blog/after-pgbackrest/).
Recommendation: build internally on `pg_dump`. A materially different option (physical backups
with point-in-time recovery) belongs with the production server and managed PostgreSQL (F-23,
REQ-NFR-011), where the provider's own backups are the likely answer; it is not a question for
F-01.

## Contracts / schema / data changes

- **Database schema:** none. No migration.
- **API:** none. No route added or changed.
- **New files:** `.github/workflows/ci.yml`; `docker-compose.yml`; `backend/Dockerfile`,
  `backend/.dockerignore`; `frontend/Dockerfile`, `frontend/.dockerignore`,
  `frontend/nginx.conf`; `backend/app/ops/__init__.py`, `backend/app/ops/backup.py`;
  `backend/tests/test_backup.py`.
- **Changed files:** `backend/app/cli.py` (three subcommands), `backend/app/core/config.py`
  (`BACKUP_DIR`, `PG_BIN_DIR`), `backend/app/core/settings_stub.py` (`backup.keep_sets: 14`),
  `backend/.env.example` (the two new settings and `COMPOSE_DATABASE_URI`), `.gitignore`
  (`**/var/backups/`), `README.md` (CI, containers, backup, restore, schedule, migration order).
- **Backup set contract** (read by `restore` and `restore-check`): folder name
  `yyyymmdd-hhmmss` (UTC); files `database.dump`, `files/…`, `manifest.json` with keys
  `format_version` (1), `created_at`, `database`, `server_version`, `pg_dump_version`,
  `alembic_revision`, `dump_sha256`, `tables` (`{name: row_count}`), `files`
  (`[{path, size, sha256}]`). A later format bumps `format_version`; `restore` refuses a
  version it does not know.

## Security implications

- **Backups hold everything in the database**, including password hashes and, after migration,
  patient data. `BACKUP_DIR` defaults to `backend/var/backups` (git-ignored, outside any web
  root); the commands never print row contents, only counts and checksums (inv#7, inv#8).
- **Restore cannot overwrite live data:** it refuses a non-empty target database or folder and
  the configured application database (inv#5).
- **CI uses no stored secrets:** the JWT key is generated per run and masked; the database is a
  throwaway service with invented test data only (inv#7, inv#8). `permissions: contents: read`.
- **Containers:** the API image runs as a non-root user; `.dockerignore` keeps `.env`,
  `var/`, `.venv`, `node_modules` and test output out of the images; nothing secret is baked
  into an image — settings come from `backend/.env` at run time.
- **Tenancy and authorization:** unchanged. No route is added; the backup is a whole-database
  operation run by an operator on the server, not through the API (inv#2, inv#3 unaffected).

## Rollback

Each piece is separate and nothing in the running application depends on it:
- CI: revert the commit that adds `ci.yml` (the release gate then reports CI missing, so this
  is only for an emergency).
- Containers: delete the Docker files; development keeps running without Docker.
- Backup: revert `app/ops` and the CLI subcommands; existing backup sets stay on disk and can
  still be restored with `pg_restore` by hand, as the manifest documents what each holds.
No migration, so no database rollback.

## Testing

- **T08 CI:** the workflow itself is the test: both jobs green on the draft PR at its head.
  A deliberate failure check before relying on it: one run with a failing lint is not needed;
  instead confirm in the run log that each step ran (not skipped) and that `alembic upgrade
  head` ran against the empty service database.
- **T08 containers:** locally, `docker compose build`, then `docker compose up` on
  `API_PORT=8130 WEB_PORT=5280` against `renew_dev`: `GET /api/v1/health` through the web
  container returns 200 and the sign-in page loads. Not in CI.
- **T09 backup/restore — `backend/tests/test_backup.py`** against `renew_test` (CI and local),
  with invented data from the synthetic generator:
  1. a backup writes a complete set whose manifest row counts equal the database's, and file
     checksums equal the stored files;
  2. a failing `pg_dump` leaves only a `.partial` folder, no set, and a non-zero exit;
  3. with `keep_sets = 3`, a fourth backup removes exactly the oldest set;
  4. restore refuses a non-empty database, a non-empty folder, and the configured database;
  5. restore refuses a set whose dump checksum does not match;
  6. `restore-check` on a good set passes and drops its scratch database;
  7. `restore-check` on a set with one altered file fails and still drops its scratch database;
  8. **writes during the backup:** a test hook, run after the snapshot is exported and before
     `pg_dump` starts, inserts and deletes rows from a second connection; the manifest counts
     equal the counts at the snapshot, not after the writes, and `restore-check` on that set
     passes;
  9. after a failing `pg_dump` (as in test 2), no backup connection is left open in
     `pg_stat_activity` (the snapshot transaction was closed).
  Tests 4–7 need `CREATE DATABASE` rights; CI's service user has them; locally see EXT-2-2.
- **Unchanged behaviour:** the full backend suite, screen tests, and the browser tests at three
  widths run once at the Feature boundary (Verify).
- **Recorded evidence (PRD req. 13):** one `backup` and one `restore-check` against `renew_dev`
  at Verify, with the report in `Docs/features/2/verification.md`.

## Material scope

`.github/workflows/`, `docker-compose.yml`, `backend/Dockerfile`, `backend/.dockerignore`,
`frontend/Dockerfile`, `frontend/.dockerignore`, `frontend/nginx.conf`, `backend/app/ops/`,
`backend/app/cli.py`, `backend/app/core/config.py`, `backend/app/core/settings_stub.py`,
`backend/.env.example`, `backend/tests/test_backup.py`, `.gitignore`, `README.md`,
`Docs/features/2/`, and at Verify the canonical documents and `Docs/MASTER-PRD.md` (v0.1.2
task statuses). Anything else is a scope change.

## Estimate

### Effort

| | P50 | P90 |
|---|---|---|
| Critical path (excluding PO wait) | 6 h | 11 h |
| Agent compute | 4 h | 8 h |

| Task | Agent compute h P50 / P90 | Elapsed h P50 / P90 |
|---|---|---|
| T1 (F-01-T08-a) CI workflow (`ci.yml`, Backend and Frontend jobs) | 0.75 / 2 | 1 / 3 |
| T2 (F-01-T08-b) Docker compose, Dockerfiles, nginx | 0.75 / 1.5 | 1 / 2 |
| T3 (F-01-T09-a) Backup command, manifest, keep-14 cleanup | 1 / 2 | 1.5 / 2.5 |
| T4 (F-01-T09-b) Restore, restore check, schedule and runbook | 1.5 / 2.5 | 2.5 / 3.5 |

### Proof and validation cardinality

One configuration each: Python 3.12 + PostgreSQL 15 (CI service) and the local Windows machine
(PostgreSQL 15.8, `pg_dump` 18); Node 22. Focused local tests per task: T09-a and T09-b run
`tests/test_backup.py`; T08-a is proven by its own run on the draft PR; T08-b by the local
compose check. Largest expensive node: the CI `Backend` job (~2–3 min). Feature-close
integration: full backend suite, screen tests, browser tests at three widths, one recorded
`backup` + `restore-check` on `renew_dev`. Mandatory selected CI at PR readiness: `CI` /
`Backend` and `CI` / `Frontend` green at the exact head.

### Confidence and unknowns

MEDIUM. Unknowns: whether the local PostgreSQL role may create databases (EXT-2-2); whether the
local server accepts connections from Docker (`listen_addresses` / `pg_hba.conf`, EXT-2-3); the
`pg_dump` version on the CI runner (must be 15 or newer; if not, the job installs
`postgresql-client` from the PostgreSQL repository). Actions minutes are no longer an unknown:
the repository is public (EXT-2-1 met).

### Cheaper safe alternative

Backup and restore as documented manual `pg_dump` / `pg_restore` commands with no restore
check: P50 2 h / P90 4 h for the whole Feature. It leaves the PRD's "scripted, tested restore"
(req. 13) unmet and nothing proves a set is usable, so it is not chosen. Buying a tool is not
cheaper here (see Build / Reuse / Buy).

### Actuals and forecast

Not applicable yet: no T08 or T09 task is past Ready. Built tasks T01–T07 and T10 part predate
this workflow and have no ledger.

### External obligations

| Id | Obligation | Owner | Evidence / status | Blocks |
|---|---|---|---|---|
| `EXT-2-1` | GitHub Actions enabled for the repository, with minutes available | Product Owner | met: repository made public by the PO on 2026-12-14 (Actions minutes free for public repositories); `gh api repos/syamkmr1977/skin-clinic-renew/actions/permissions` → `enabled: true`, `allowed_actions: all` | merge |
| `EXT-2-2` | Local PostgreSQL role in `SQLALCHEMY_DATABASE_URI` may create and drop databases (for `restore-check` and its tests) | Product Owner | open | merge |
| `EXT-2-3` | Docker Desktop running, and the local PostgreSQL accepting connections from Docker for the compose check | Product Owner | open | none |

## Execution recommendation

Four tasks, run **one at a time** (one lane; no `dia-concurrency` block, so the limit is 1):
T1 CI → T2 containers → T3 backup → T4 restore and restore check. T4 depends on T3 (it reads
the backup set and manifest T3 defines). T1 and T2 have no ordering dependency, but no pair of
tasks meets the A8 safe class cleanly: T1 and T3 both shape what the `Backend` job runs (T3's
tests need `pg_dump` on the runner), T2 and T3 both change `backend/.env.example` and
`README.md`, and T3 changes `backend/app/core/` (a High-Risk path). Parallel lanes would save
under an hour on a ~6 h critical path, so serial is the preferred option.

Proof plan: focused local tests per task (`tests/test_backup.py` for T3 and T4; the local compose
check for T2); T1 is proven by its own run on the draft PR, and every later push re-runs both
jobs, so no intermediate `dia-ci-full` run is needed. At the Feature boundary: full backend
suite, screen tests, browser tests at three widths, and one recorded `backup` + `restore-check`
on `renew_dev`. Faster option and trade-off: run T1 and T2 in parallel — saves ~1 h elapsed,
costs a likely `README.md` merge conflict and a second reviewer context.

## Open architecture decisions

| Question | Recommendation | Decision |
|---|---|---|
| Backup and restore as Python commands in `app.cli`, or as PowerShell and bash scripts? | Python commands: same on Windows and Linux, testable with pytest, reuse settings | Python commands (PO, 2026-12-14) |

All decisions are resolved and folded into the sections above.

## Design preflight

| Item | Answer |
|---|---|
| **1. Authority** | Approved PRD `Docs/features/2/PRD.md` req. 10–14 (Master PRD F-01-T08, T09; REQ-NFR-008, REQ-NFR-009) and req. 1–9 for the built part. Hard boundaries: inv#1 (human merge; CI is the evidence the PO merges on), inv#4 (migrations a separate step), inv#5 (restore never overwrites live data), inv#7 and inv#8 (no secrets or real data in CI, images or logs). The `push` trigger on `develop` and the concurrency group are implementation preferences, not blockers. |
| **2. Current runtime owner(s)** | CI: none (no `.github/` folder) — the checks run only by hand from the README. Containers: none. Backup: none — the database and the file folder have no backup today. The built part's owners are live in development, per `Architecture.summary.md` *Runtime owners*. |
| **3. Relevant historical evidence** | The earlier pet-clinic-based app (`skin-clinic-app`) had a CI pipeline pull request ("ci pipeline", its PR #1); read only as evidence, not copied (CLAUDE.md). `required_ci` in the workflow config was set at adoption to `CI` / `Backend`, `Frontend`, which this design must match exactly. |
| **4. Prior failure / superseded approach** | None found for backup. For CI, the adoption playbook warns of a workflow whose `pull_request.types` lacks `ready_for_review`: marking a draft ready would then not start CI, and the release gate would wait for a run that never comes. |
| **5. Why this design does not repeat it** | `ready_for_review` is in the trigger types, and the workflow and job names are exactly those in `required_ci`, so the release gate finds the run at the PR head. |
| **6. Responsibility-boundary test** | No probabilistic component. Every responsibility is deterministic code or a standard tool. One semantic authority each: the manifest is the single statement of what a set holds, and both `restore` and `restore-check` read it; `required_ci` is the single statement of which jobs gate a merge, and `ci.yml` matches it. |

**Responsibility classification**

| Responsibility | Class |
|---|---|
| Running lint, types, tests and build on every PR | HARD ENFORCEMENT |
| Refusing restore into a non-empty or live target | HARD ENFORCEMENT |
| Writing the dump, file copy and manifest | RECONSTRUCTION / MECHANICS |
| Binding the manifest counts to the dump's snapshot | HARD ENFORCEMENT |
| Comparing a restored copy with the manifest | HARD ENFORCEMENT |
| Removing sets beyond the kept number | RECONSTRUCTION / MECHANICS |
| Building and running the containers | RECONSTRUCTION / MECHANICS |

**Displaced owners**

| Owner | Disposition |
|---|---|
| Manual checks from the README | KEEP — still the way to run checks locally; CI runs the same commands |
| Reading the local storage folder directly for backup (instead of `FileStorage`) | TEMPORARY BRIDGE — removed when F-23 adds the object-storage driver, whose files the provider backs up; the backup then skips `files/` for that driver |

**Historical mechanisms**

| Mechanism | Principle it protected | Protected now by | Disposition |
|---|---|---|---|
| Earlier app's CI pipeline | Every change checked before merge | PRD req. 10, `required_ci` | REPLACE — new workflow for this stack, nothing copied |

---

*Frozen revision: filled in once the planning package that binds this spec is approved by the
one planning `dia-decision`.*
