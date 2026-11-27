# Offline Intel Radar CLI

The CLI reads one caller-selected RSS, Atom, or GitHub releases JSON file already
inside this repository. It performs no HTTP requests, writes no database or
output file, and prints UTF-8 JSON to stdout. Test fixtures are synthetic and
are not product data.

Run these commands in PowerShell from the repository root. Supply an explicit
timezone-aware collection timestamp; it is recorded as the caller's value.

## RSS feed

    python -B services/api/run_intel_radar.py --input services/api/tests/fixtures/sample.rss --format rss --source-id sample-rss --source-name "Sample RSS" --collected-at 2026-11-26T09:00:00+07:00 --mode feed

## Atom feed

    python -B services/api/run_intel_radar.py --input services/api/tests/fixtures/sample.atom --format atom --source-id sample-atom --source-name "Sample Atom" --collected-at 2026-11-26T09:00:00+07:00 --mode feed

## Watchlist

    python -B services/api/run_intel_radar.py --input services/api/tests/fixtures/sample.rss --format rss --source-id sample-rss --source-name "Sample RSS" --collected-at 2026-11-26T09:00:00+07:00 --mode watchlist --keyword "café" --keyword AI

## GitHub releases JSON

This reads the local synthetic fixture with an explicitly configured repository; it does not contact GitHub.

    python -B services/api/run_intel_radar.py --input services/api/tests/fixtures/github_releases.json --format github-releases --owner octo --repo radar --collected-at 2026-11-26T09:00:00+07:00 --mode feed

## Daily briefing

    python -B services/api/run_intel_radar.py --input services/api/tests/fixtures/sample.rss --format rss --source-id sample-rss --source-name "Sample RSS" --collected-at 2026-11-26T09:00:00+07:00 --mode briefing --day 2026-11-26 --timezone +07:00

For Atom input, select --format atom and supply --source-id, --source-name, and --collected-at.
For a local GitHub REST List releases JSON response, use
format github-releases with owner and repository options; prereleases are
excluded by default and can be included with --include-prereleases. Drafts
remain excluded. The adapter builds release links on
https://github.com/OWNER/REPOSITORY/releases/tag/ and does not trust payload
html_url or download assets.

Input paths may be absolute or repository-relative, but must remain under the
workspace and may not traverse a symlink/junction/reparse point. Files over
1 MiB are rejected. RSS/Atom also enforce their parser item limit; GitHub JSON
enforces a release count limit. The local GitHub payload is assumed to belong
to the configured owner/repository; the offline CLI cannot verify its origin.

This is an offline foundation only. It does not fetch RSS or call GitHub, so
freshness and API rate-limit handling require a separate approved network task.
IANA timezones require local timezone data; UTC and fixed offsets such as
+07:00 work without it.
