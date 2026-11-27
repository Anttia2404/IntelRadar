# Intel Radar Web — local candidate

This is a Next.js App Router and strict TypeScript source scaffold. It reads the FastAPI API only from the server at the fixed address `http://127.0.0.1:8000`. Search terms and day filters are query values to fixed API routes; they cannot select a host or URL. Requests omit credentials, reject redirects, use `cache: no-store`, and time out after four seconds. Source links render only absolute HTTP(S) URLs without credentials. React escapes displayed source text.

The UI uses local shadcn/ui-style primitives in `src/components/ui/` with Radix Tabs/Slot, CVA variants, and Lucide icons. These components were authored into new paths rather than generated over existing files. Keyboard focus styles and a skip link are included.

The page provides Vietnamese Intelligence Feed, Watchlist, and Daily Briefing views. It uses API records only; there are no runtime fixtures. Timestamps display in `Asia/Ho_Chi_Minh`. Loading, empty, and API error states are included. The existing Python preview remains a separate tool.

## Dependency versions and security status

Exact versions are pinned in `package.json` and `package-lock.json`, resolved through `registry.npmjs.org`:

- Next.js 16.4.6 requires Node `>=20.9.0`; this host's Node 22.19.0 is compatible.
- React and React DOM 19.3.1 satisfy Next.js's declared React peer range.
- Tailwind CSS and `@tailwindcss/postcss` 4.3.5.
- TypeScript 5.9.3, `@types/react` 19.3.3, `@types/react-dom` 19.3.0, and `@types/node` 22.19.21.

`npm audit --registry=https://registry.npmjs.org --json` reported zero advisories for the resolved dependency tree at verification time. Installation used `--ignore-scripts`; the npm cache and build output stay inside this app and are ignored by Git.

## Install and verify on Windows

From PowerShell in `apps/web`:

```powershell
$env:NEXT_TELEMETRY_DISABLED = "1"
npm ci --ignore-scripts --registry=https://registry.npmjs.org --cache .npm-cache
npm run typecheck
npm run build
```

This uses the checked-in lockfile and does not update npm system-wide.

## One-command local daily use

After installing the pinned dependencies, build once in `apps/web` with `npm.cmd run build` (repeat after updating the source). From the repository root, run:

```powershell
python -B services/api/run_local_app.py
```

Open `http://127.0.0.1:3000/`. The foreground launcher starts FastAPI on `127.0.0.1:8000` and Next.js on `127.0.0.1:3000`; press Ctrl+C to stop both. If either port is occupied, it exits without stopping or changing the process that owns it.

No sources are fetched at startup. On the Feed, click **Cập nhật nguồn** to make one bounded GET per each of the three fixed public sources. Results show HTTP status, parsed count, and newly inserted count, then the Feed reloads from the local store. Network errors are reported per source and previously saved items are kept.

Daily data is persisted in the separate, Git-ignored `.local-intel-radar/intel-radar-daily.sqlite3`. This path is distinct from the existing `services/api/runtime/intel-radar.sqlite3`; the daily launcher never opens or migrates that legacy store. To choose another dedicated relative path under `.local-intel-radar`, set `INTEL_RADAR_DAILY_DB_PATH` before launch. The path is not accepted from HTTP requests. Do not point it at existing data unless you intend to use that Intel Radar store.

The daily launcher uses SQLite for refresh and reads. The separately verified PostgreSQL API/repository remains opt-in through `create_app(backend="postgres", postgres_connection_factory=...)`; this local refresh button does not write to PostgreSQL. The first PostgreSQL schema file is manually applied SQL, not an Alembic-managed migration.

## Local run with safe demo data

From the repository root, change to this app directory and build if `.next` is absent or dependencies changed:

```powershell
Set-Location apps/web
$env:NEXT_TELEMETRY_DISABLED = "1"
npm run build
```

For the clearly labeled synthetic demo, start a no-database, in-memory API in one PowerShell window from the repository root:

```powershell
python -B services/api/run_ui_demo_api.py
```

The terminal prints `Intel Radar DEMO API: 127.0.0.1:8000 — 3 synthetic in-memory items; no database or network`. Every card is labeled `DEMO` and `KHÔNG PHẢI TIN THẬT`; the API uses only an in-memory provider and does not open either database.

Then start the production web app from `apps/web` in another PowerShell window:

```powershell
$env:NEXT_TELEMETRY_DISABLED = "1"
npm start -- --hostname 127.0.0.1 --port 3000
```

Open `http://127.0.0.1:3000`. Both apps bind only to loopback. Stop both terminals with Ctrl+C. This demo path does not read or write the runtime SQLite or PostgreSQL stores.

For saved project data, use the read-only SQLite API instead of the demo launcher. From the repository root:

```powershell
python -B -m uvicorn intel_radar.api:create_app --factory --app-dir services/api --host 127.0.0.1 --port 8000
```

The API defaults to SQLite and opens only an existing trusted store when a data route is requested; it does not create a missing store. PostgreSQL requires an explicitly injected connection factory and never falls back to SQLite. The demo launcher intentionally uses only synthetic in-memory records.

For the separate offline Python preview, start a third terminal at the repository root:

```powershell
python -B services/api/run_local_ui.py
```

Open `http://127.0.0.1:8765` and choose **Dùng dữ liệu mẫu**. Verify the status says **Dữ liệu mẫu - KHÔNG PHẢI TIN THẬT**, the Save button stays disabled, and saved Watchlist keywords remain browser-local. The preview's demo mode does not open or write the SQLite store. Stop with Ctrl+C.

The PostgreSQL repository is available through explicit connection injection. The first schema migration is the manually applied SQL file `services/api/migrations/0001_initial.sql`; there is no Alembic dependency or automatic migration runner. An isolated PostgreSQL test run verified this migration and repository/API path. APScheduler is implemented as an opt-in foreground adapter and pinned with hashes in `services/api/requirements-scheduler.txt`; it is not started by the API or UI. The scheduler defaults to dry-run; live refresh requires both `--foreground --live`.

The offline API contract checks use Node directly, without npm packages, from the repository root:

```powershell
node apps/web/tests/api-contract.test.mjs
```

They validate fixed-route URL construction, fetch policy, external link protocols, and watchlist limits.

## Verification evidence and limits

- `npm run typecheck` and `npm run build` passed on Node 22.19.0.
- Production SSR smoke through `npm start`: Feed, Watchlist, and Briefing returned HTTP 200 with a synthetic `NewsItem` held only in memory by a FastAPI test provider. This did not read the runtime SQLite database or call a live source.
- Desktop and 390×844 browser checks covered Feed, Watchlist filtering and empty state, Daily Briefing, visible keyboard focus, and keyboard tab navigation. The Python preview demo and Watchlist add/remove/reload flow were also checked with synthetic data. These checks used an isolated in-app browser tab, not an existing Chrome profile.
- For an API smoke without SQLite, create `create_app(items_provider=...)` with an in-memory test `NewsItem`; keep that fixture out of normal runtime configuration.
