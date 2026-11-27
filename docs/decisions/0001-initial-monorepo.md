# ADR-0001: Initial monorepo and implementation boundaries

- Date: 2026-11-26
- Status: Accepted

## Context

Intel Radar's MVP includes a Vietnamese-first web interface and a backend ingestion pipeline. The repository currently contains planning documents only. The documented stack is Next.js with TypeScript strict, Tailwind CSS, and shadcn/ui for the web; Python with FastAPI and APScheduler for the API/worker; PostgreSQL for persistence, with pgvector only if semantic search later justifies it; and Docker Compose for local development. The first implementation needs to validate contracts and behavior without external services, credentials, or cost.

## Decision

- Keep one repository with `apps/web/` for the Next.js frontend and `services/api/` for the Python API and ingestion worker.
- Keep service-specific code inside its application boundary. Add a shared contract package only when a concrete cross-application contract needs to be consumed by both sides; do not introduce a shared package preemptively.
- Preserve the documented stack: Next.js, strict TypeScript, Tailwind CSS, shadcn/ui, Python, FastAPI, APScheduler, PostgreSQL, and Docker Compose. Use pgvector only if a later approved use case requires semantic search.
- Implement the first vertical slice offline: normalized item model, source adapter contract, local fixtures, and tests. Do not make HTTP/RSS integration part of this foundation slice.
- Defer PostgreSQL and APScheduler to the tasks that introduce persistent storage and scheduled ingestion. This is sequencing, not removal from the planned stack.

## Consequences

- The initial backend contract can be tested with local fixtures and no network access.
- Frontend/backend boundaries remain explicit while shared types are added only when required by a real integration.
- Later tasks must add persistence, scheduling, RSS/Atom ingestion, and their tests when those capabilities are introduced.
- Runtime framework and dependency versions must be selected and recorded when implementation begins; this ADR does not claim that those packages are already installed.