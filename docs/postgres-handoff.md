# Intel Radar handoff checklist

Status legend: **Verified on Anttia** means an offline/local check ran here; **Code, not run** means source exists but its runtime was not exercised; **Needs access/dependency** means a named environment or approval is required.

## Verified on Anttia

- [x] Python API unit suite before PostgreSQL real-server smoke: `python -B -m unittest discover -s services/api/tests -t services/api` — 100 tests pass.
- [x] FastAPI PostgreSQL selection/lifecycle contract uses TestClient with fake connections; health stays lazy, each data request closes its connection, and DB errors return a generic 503 without SQLite fallback.
- [x] PostgreSQL migration contract: `services/api/migrations/0001_initial.sql` defines `sources`, `news_items`, a unique `canonical_url`, and `TIMESTAMPTZ`; pgvector is intentionally absent.
- [x] Real isolated PostgreSQL smoke: portable EDB 18.7-2 x64 ZIP verified against its official SHA256; PostgreSQL 18.7 ran only on `127.0.0.1:55439` from a new cluster under `.local-postgres-smoke-20261127/`.
- [x] Python 3.13.7 AMD64 used local, hash-verified PyPI wheels: `psycopg[binary]==3.3.9` (`cp313-win_amd64`) and Windows dependency `tzdata==2026.6`. They live only in the ignored smoke venv; no global install or project dependency manifest change.
- [x] `0001_initial.sql` was applied to the new `intel_radar_smoke` database using `psql -v ON_ERROR_STOP=1`; connection identity verified database, role, loopback address, non-default port, cluster path and SCRAM password hashing.
- [x] Four real-DB integration tests passed: insert/idempotent canonical dedup/provenance/order; rollback after a prior row in the same batch; Unicode watchlist; UTC 16:59/17:00 day boundary in UTC+07; FastAPI PostgreSQL routes, lazy health and connection closure.
- [x] After stopping PostgreSQL, one TestClient test passed: `/health` remains HTTP 200 and a data route returns generic 503 with no SQLite fallback. `pg_ctl status` confirmed no server running.
- [x] Next API contract checks and browser watchlist helper tests pass in Node; Python local preview remains available.
- [x] The UI/API health endpoint was smoke-tested on loopback in the prior slice.

## Code present, not run against its target runtime

- [x] `services/api/intel_radar/postgres_store.py` passed a real PostgreSQL 18.7 run in addition to fake-connection tests; the runtime repository remains driver-free and connection-injected.
- [x] Fake connection tests verify SQL contract, input boundaries, idempotence, rollback behavior, read projection, and refusal of `autocommit=True`. They are unit contract tests, not PostgreSQL certification.
- [x] `create_app()` defaults to read-only SQLite. `backend="postgres"` requires an injected `postgres_connection_factory`; app creation and `/health` do not open connections, and a selected PostgreSQL backend never falls back to SQLite.
- [ ] PostgreSQL feed reads are currently capped at 500 newest rows (`PostgresNewsRepository.list_items()` default). Watchlist and briefing project only over those rows, so matching records older than the cap will not appear until pagination/query-side filtering is implemented.
- [x] `apps/web` has exact package versions and a registry lockfile; `npm ci --offline --ignore-scripts`, typecheck and production build passed. Visual browser inspection is still unverified because Chrome approval timed out.

## Needs dependency or explicit environment access

- [ ] Decide whether to add a pinned psycopg dependency to a project Python manifest; the verified 3.3.9 wheel install was confined to the ignored temporary venv.
- [ ] Keep PostgreSQL runtime configuration operator-injected; no DSN or credential configuration is checked into the project.
- [x] A one-off disposable test database and isolated cluster were used for migration/integration smoke and the two successful live imports; no production or SQLite runtime database was opened. The cluster is stopped and retained under the ignored workspace directory for inspection.
- [x] One authorized read-only request was made to each exact allowlisted source, without auth/cookie, redirects, or retries. Python Blog: HTTP 200, 50 parsed and saved to isolated PostgreSQL. GitHub Changelog: HTTP 200, 10 parsed and saved. FastAPI releases: HTTP 200, no rows inserted. Post-run code review and the existing valid release fixture identify the failure: parsed items had adapter ID `github:fastapi/fastapi`, while the configured PostgreSQL source ID was `fastapi-releases`, so repository validation rejected the batch. The live item count was not captured by the wrapper (it reported 0 on any exception), and the response body was not retained; do not infer the count or claim a parser rejection.
- [x] Fixed source identity propagation for allowlisted GitHub releases and updated offline integration expectations. Full suite passes; no live retry was made. The synthetic fixture proves the configured ID now matches the repository's source ID contract.
- [x] APScheduler 3.11.3, tzlocal 5.4.5, and Windows tzdata 2026.6 are pinned with hashes in `services/api/requirements-scheduler.txt`; installed in the isolated scratch venv. The adapter constructs an in-memory daily `BlockingScheduler` with `max_instances=1`, coalescing, and 30-second grace. The CLI constructs/starts it only with both `--foreground --live`; dry-run does not construct it. No background service/task is installed.
- [x] shadcn/ui-style primitives were authored under `apps/web/src/components/ui/` with Radix, CVA, class merge, and Lucide, without code generation. Strict TypeScript and production build passed. Keyboard focus and skip-link styling are included; graphical verification remains unverified below.
- [ ] Graphical Chrome verification of Feed, Watchlist, and Briefing did not run: the official request to open a separate Chrome window timed out. No existing Chrome tab was used.
- [ ] Deploy only after the target deployment environment, secret handling, migration procedure, and approval are established.

## Local API run command

Current default (read-only SQLite if an existing trusted runtime store is present):

```powershell
python -B -m uvicorn intel_radar.api:create_app --factory --app-dir services/api --host 127.0.0.1 --port 8000
```

This command does not select PostgreSQL. To select PostgreSQL, an operator must supply a wrapper/bootstrap that creates `create_app(backend="postgres", postgres_connection_factory=<operator-owned callable>)` with a chosen driver and secret mechanism. No DSN or credential is read by this project code, and no PostgreSQL setting is inferred from the machine.

The writer repository requires a connection with `autocommit=False` so commit/rollback covers the whole source batch. The API's injected PostgreSQL mode is read-only and closes its connection after each request.

## PostgreSQL acceptance evidence (2026-11-27)

- PostgreSQL 18.7-2 was downloaded as the official EDB ZIP from a PostgreSQL.org-linked download page. SHA256 sidecar and local ZIP both matched `74f3740a2e7844118857f297c2067d226f8f2b0652de96022ce54bb27cd60a79` before extraction. No installer was used.
- Runtime: Windows x64 / AMD64, Python 3.13.7 64-bit. Hash-checked PyPI wheels: `psycopg-3.3.9-py3-none-any.whl` (`d2d7d04a1ce6dab4f5b27316bea3b52585cafa2f2d631e5b09dd69823f5c26f6`), `psycopg_binary-3.3.9-cp313-cp313-win_amd64.whl` (`417c3fe0ac2079a82a8c72ba214a65c66c22036a5d2d8c24c77c5708a58938b9`), and Windows dependency `tzdata-2026.6-py2.py3-none-any.whl` (`0a10eec6e13ef16b627fabed9a5f2ba61a62b1c67f327305f4e7e412a70b4aec`). All were installed offline with `--require-hashes` into the ignored workspace venv.
- New cluster path: `.local-postgres-smoke-20261127/cluster/pgdata`. It ran as a foreground process listening only on `127.0.0.1:55439`, with SCRAM-SHA-256; SQL verified its data directory, database, user, address and port. The role used by the app was non-superuser.
- Migration command used `psql -X -h 127.0.0.1 -p 55439 -U intel_radar_app -d intel_radar_smoke --no-password -v ON_ERROR_STOP=1 -f services/api/migrations/0001_initial.sql`.
- Four PostgreSQL integration checks passed against synthetic rows; a fifth TestClient check passed after the server stopped (`/health` 200, data route 503, SQLite provider untouched). No migration/data in the existing SQLite runtime was opened.
- Stop evidence: `pg_ctl status -D .local-postgres-smoke-20261127/cluster/pgdata` reported `no server running`; no listener remained on port 55439. The ignored cluster and binaries remain for inspection; temporary plaintext credential files were removed after the PostgreSQL and live-source checks.
- pgvector remains absent by design; no extension was created.

## Scheduler, UI, and live-source evidence (2026-11-27)

- `python -B -m unittest discover -s services/api/tests -t services/api` passed 103 tests after adding the APScheduler adapter tests. The installed APScheduler runtime was instantiated without `start()` and reported one job with `max_instances=1`, coalescing enabled, and 30-second misfire grace.
- In `apps/web`, `npm run typecheck` passed and `npm run build` completed successfully with Next.js 16.4.6 / Node 22.19.0. The first build attempt was blocked by sandbox write permissions for `.next/trace`; the later approved scoped build succeeded.
- Live GET results (exactly one request per allowlisted URL): Python Blog 200 / 50 parsed / 50 inserted; GitHub Changelog 200 / 10 parsed / 10 inserted; FastAPI releases 200 / 0 inserted. The release payload parsed, but batch validation rejected the mismatched source ID. The wrapper did not capture the parsed item count on failure; no count is claimed. Last-good verification confirmed row counts were not reduced. Offline fixture tests now cover the corrected source-ID mapping. No live retry was made.
- The isolated PostgreSQL test database contains synthetic test rows and the two authorized public-source imports. Runtime SQLite was not opened, and no live fetch was scheduled. The temporary API/web servers and PostgreSQL cluster were stopped after checks.

No service installation, Docker, project-wide driver installation, pgvector, commit, push, or deploy was used. The temporary PostgreSQL process is stopped; its ignored synthetic test cluster remains in the workspace. Temporary plaintext credential files were removed after verification.
