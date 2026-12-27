# ADR-083: The public demo runs on one server and resets from a local copy

[ADR index](README.md)

**Status:** Accepted

**Date:** 2026-12-27

**Phase:** 5.2 (public demo)

## Context

The demo was spread over four free services: Vercel for the pages, Render for the API and worker,
Neon for the database and Upstash for Redis. The API slept after 15 minutes without traffic, so the
first visitor waited more than a minute for the login page to work. The nightly reset (ADR-052)
depended on a Neon-only API call, and two GitHub schedules existed only to work around sleeping
instances. The owner now rents one server for all of his public demos.

## Decision

Run the whole demo as one Compose stack, `infra/demo/compose.yaml`: Caddy with the assembled pages
and the same-origin `/api` proxy, the API, the worker, PostgreSQL and Redis. It publishes no port;
the server's own reverse proxy terminates TLS and forwards the demo's hostname to it.

PostgreSQL holds two databases. `flrc_golden` is pristine: only the API's startup migrates and
seeds it. `flrc` is what visitors change. A reset asks PostgreSQL to copy `flrc_golden` under a
temporary name (`CREATE DATABASE … TEMPLATE`), swaps the names of the copy and `flrc` in one
transaction, ends every session and then drops the old one. Settings refuse a pristine URL outside `ENV=demo`, on another server, or equal to the live database.

The rest of ADR-052 stands: the midnight boundary, the Redis lock, state and date keys, the
`503 demo_resetting` gate and the operations routes. The API no longer sleeps, so its own loop
starts every reset and the GitHub reset and keepalive workflows are removed.

## Alternatives considered

- Move only the API and worker, keep Neon and Upstash: no code change, but the demo would still
  depend on two outside services for one server's worth of data.
- Truncate and reseed: minutes instead of about a second, and it generates new fixture data nightly.
- Restore a `pg_dump` file: a second copy of the fixture to keep in step with the schema.
- Reuse the school stack (ADR-055): the demo has different settings, no backups, no branding
  overlay and extra public pages, and it shares ports 80 and 443 with other sites.

## Consequences

- No cold start, and one place to look when something breaks.
- A failure or crash at any step leaves a complete live database, and the loop tries again after ten
  minutes.
- Nothing may stay connected to `flrc_golden`; PostgreSQL refuses to copy a database in use.
- Merging to `main` no longer deploys the demo; an operator rebuilds it
  ([operations/public-demo.md](../operations/public-demo.md)).
- If the server is lost, so is the demo until it is set up again. Its data is synthetic and the
  seed recreates it.

## Supersedes / Superseded by

Supersedes ADR-064's hosting (the assembled layout stays) and the Neon restore and GitHub schedule
in ADR-052.
