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

## Local run

Start FastAPI in one PowerShell window from the repository root:

```powershell
python -B -m uvicorn intel_radar.api:create_app --factory --app-dir services/api --host 127.0.0.1 --port 8000
```

Then start the production web app from `apps/web` in another PowerShell window:

```powershell
$env:NEXT_TELEMETRY_DISABLED = "1"
npm start -- --hostname 127.0.0.1 --port 3000
```

Open `http://127.0.0.1:3000`. Both servers run on the same host because the API base is fixed to loopback. The API command uses the default read-only SQLite backend when an existing store is present.

The offline API contract checks use Node directly, without npm packages:

```powershell
node tests/api-contract.test.mjs
```

They validate fixed-route URL construction, fetch policy, external link protocols, and watchlist limits.

## Verification evidence and limits

- `npm run typecheck` and `npm run build` passed on Node 22.19.0.
- Production SSR smoke through `npm start`: Feed, Watchlist, and Briefing returned HTTP 200 with a synthetic `NewsItem` held only in memory by a FastAPI test provider. This did not read the runtime SQLite database or call a live source.
- A graphical browser check could not be completed because the separate request to open Google Chrome timed out; SSR smoke does not replace visual inspection.
- For an API smoke without SQLite, create `create_app(items_provider=...)` with an in-memory test `NewsItem`; keep that fixture out of normal runtime configuration.
