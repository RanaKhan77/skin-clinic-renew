# Renew Skin Clinic — new build

Patient and treatment platform for Renew Aesthetics, built from scratch. Features merge into
`develop`; `main` holds released code.

- Requirements, features and tasks: [Docs/MASTER-PRD.md](Docs/MASTER-PRD.md)
- Tables and columns, with the source field of the current application: [Docs/DATA_DICTIONARY.md](Docs/DATA_DICTIONARY.md)
- Working rules for contributors and coding assistants: [CLAUDE.md](CLAUDE.md)

Stack: React 19, TypeScript, Vite, Tailwind 4 · FastAPI, SQLAlchemy 2, Alembic, Pydantic 2 ·
PostgreSQL (outside Docker).

## Backend (local, without Docker)

Needs Python 3.12 and a PostgreSQL server with two empty databases, for example `renew_dev` and
`renew_test`.

```powershell
cd backend
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
copy .env.example .env          # then fill in the database addresses and JWT_SECRET
.\.venv\Scripts\alembic.exe upgrade head          # migrations are always a separate step
.\.venv\Scripts\python.exe -m app.cli bootstrap --org-code REN --org-name "Renew Aesthetics" `
    --branch-code TVM --branch-name "Trivandrum" --username admin --full-name "Administrator"
.\.venv\Scripts\python.exe -m uvicorn app.main:create_app --factory --port 8030 --reload
```

`bootstrap` asks for the administrator's password at the prompt; it is never an argument.
API documentation (development only): http://127.0.0.1:8030/api/v1/docs

Checks, as the pipeline runs them:

```powershell
.\.venv\Scripts\ruff.exe check . ; .\.venv\Scripts\ruff.exe format --check .
.\.venv\Scripts\mypy.exe app scripts
.\.venv\Scripts\python.exe -m pytest --cov=app     # uses TEST_DATABASE_URI (*_test), rebuilt every run
.\.venv\Scripts\python.exe scripts\gen_data_dictionary.py   # after any model change
```

## Backup

One command backs up the database (a full `pg_dump`) and the private file storage into a dated
set `BACKUP_DIR/<UTC yyyymmdd-hhmmss>/` with `database.dump`, `files/` and `manifest.json` (row count
per table, Alembic revision, and size and SHA-256 of the dump and of every file). The counts and the
dump come from one database snapshot, so the clinic can keep working while it runs.

```powershell
.\.venv\Scripts\python.exe -m app.cli backup
```

- Settings: `BACKUP_DIR` (default `var/backups`, git-ignored) and `PG_BIN_DIR` (folder of
  `pg_dump`; empty means PATH, locally `C:\Program Files\PostgreSQL\18\bin`). How many sets are
  kept is the setting `backup.keep_sets` (default 14); older sets are removed only after a new set
  is complete.
- A run that fails leaves only a `<name>.partial` folder and exits non-zero; unfinished folders
  older than a day are removed by a later run. The output shows counts and checksums only.
- A set holds everything in the database, including password hashes: keep `BACKUP_DIR` private.

**Migration order:** always back up first, then apply migrations:

```powershell
.\.venv\Scripts\python.exe -m app.cli backup
.\.venv\Scripts\alembic.exe upgrade head
```

### Restore

Restores one set into an **empty** database and an empty or absent folder. Create the database
first (for example `CREATE DATABASE renew_restored TEMPLATE template0`), then:

```powershell
.\.venv\Scripts\python.exe -m app.cli restore 20261201-020000 `
    --database-uri postgresql://USER:PASSWORD@localhost:5432/renew_restored --files-dir D:\renew\restored-files
```

- The set is a set name in `BACKUP_DIR` or a path to a set folder.
- Refused, with nothing written: a target database with any table (or other relation) outside the
  system schemas, a target folder that is not empty, the configured application database
  (`SQLALCHEMY_DATABASE_URI`, under any spelling of its address), a manifest `format_version`
  this version does not know, and a `database.dump` whose SHA-256 differs from the manifest.
- The database is restored in one transaction (`pg_restore --no-owner --no-privileges` writes the
  script, `psql` runs it and stops at the first error), so a failed restore leaves the target
  database as it was; the files are copied only after the database restore succeeded. Needs
  `pg_restore` and `psql` in `PG_BIN_DIR`. Errors show SQLSTATE codes, never row contents.
- To bring the clinic back on a restored database, point `SQLALCHEMY_DATABASE_URI` and
  `FILE_STORAGE_DIR` at it, then run `alembic upgrade head` if the code is newer than the set.

### Restore check

Proves a set can be restored. It restores the latest set (or the one named) into a scratch database
`<database>_restore_check` on the configured server and a temporary folder, compares every table's
row count, the Alembic revision and every file's size and SHA-256 with the manifest, prints PASS or
FAIL with each difference, writes `restore-check.json` into the set, and drops the scratch database
and folder in every outcome. It refuses to run if the scratch database already exists (remove it
yourself after checking what it is). Needs a database role that may create and drop databases.

```powershell
.\.venv\Scripts\python.exe -m app.cli restore-check                     # the latest set
.\.venv\Scripts\python.exe -m app.cli restore-check 20261201-020000     # a chosen set
```

### Daily schedule (development machine)

A daily Windows Task Scheduler entry at 02:00 that runs the backup and then the restore check. The
settings, `PG_BIN_DIR` included, come from `backend\.env`; adjust the path to your checkout. The
log goes to the private, git-ignored backup folder.

```powershell
schtasks /Create /TN "Renew backup" /SC DAILY /ST 02:00 /F /TR `
  "cmd /c cd /d D:\clinic\skin_clinic\skin-clinic-renew\backend && .venv\Scripts\python.exe -m app.cli backup >> var\backups\backup.log 2>&1 && .venv\Scripts\python.exe -m app.cli restore-check >> var\backups\backup.log 2>&1"
schtasks /Query /TN "Renew backup"          # check it; /Run runs it now, /Delete removes it
```

The server's schedule and copies kept off the server are F-23.

## Screens (local)

Needs Node 22 or later. The screens call the API only at `/api/v1`; in development Vite passes
it to the API on port 8030.

```powershell
cd frontend
npm ci
npm run dev            # http://localhost:5180 (the API must be running)
npm run lint ; npm run typecheck ; npm test ; npm run build
```

Browser checks at desktop, tablet and mobile widths (both servers running, a test account with
invented data):

```powershell
npx playwright install chromium        # once
$env:E2E_LOGIN="..."; $env:E2E_PASSWORD="..."; $env:E2E_SCREENSHOTS="C:\temp\shots"; npm run e2e   # desktop only; $env:E2E_WIDTHS="tablet" or "all" for other widths
```

The UI gallery at http://localhost:5180/dev/ui shows every shared component (development only).

Ports for this build: API 8030, web 5180 (the earlier app keeps 8022 and 5175).

## Containers (Docker compose)

`docker-compose.yml` runs two services: `api` (the backend image, a non-root user) and `web`
(nginx serving the built screens and passing `/api/` to `api`). The database stays outside
Docker. The `api` service reads `backend/.env`, except the database address, which comes from
`COMPOSE_DATABASE_URI`: inside a container the host's PostgreSQL is `host.docker.internal`, not
`localhost` (the server must accept connections from Docker: `listen_addresses` and
`pg_hba.conf`). Uploaded files are kept in the named volume `files`.

```powershell
$env:COMPOSE_DATABASE_URI="postgresql+psycopg://USER:PASSWORD@host.docker.internal:5432/renew_dev"
docker compose build
docker compose up -d            # screens on http://localhost:5180, API on http://localhost:8030
```

- `COMPOSE_DATABASE_URI` is required: without it `docker compose` stops with a message. Keep it
  in your shell, never in a committed file.
- Host ports are `API_PORT` (default 8030) and `WEB_PORT` (default 5180). While the development
  servers use those ports, choose others, for example `$env:API_PORT=8130; $env:WEB_PORT=5280`.
- The containers never run migrations on start. Apply them as a separate command, after a
  backup (see *Backup*):

```powershell
.\.venv\Scripts\python.exe -m app.cli backup      # from backend/, first
docker compose run --rm api alembic upgrade head
```

## Pipeline

GitHub Actions workflow `CI` (`.github/workflows/ci.yml`) runs on every pull request to `develop`
(opened, updated, reopened, or a draft marked ready for review), on every push to `develop`, and
by hand. A pull request is releasable only when both jobs pass at its head:

- **Backend** — Python 3.12 and a throwaway `postgres:15` service with an empty `renew_test`
  database: `ruff check .`, `ruff format --check .`, `mypy app scripts`, `alembic upgrade head`
  (its own step, proving the migrations apply to an empty database), then `pytest --cov=app`.
- **Frontend** — Node 22: `npm ci`, `npm run lint`, `npm run typecheck`, `npm test`,
  `npm run build`.

The pipeline uses no repository secret, `.env` file or real data: the JWT key is generated in the
job for each run and masked, and the tests use invented data only. The browser checks
(Playwright, three widths) are not part of the pipeline; they stay a local sign-off step for
screen features (see *Screens (local)* above).
