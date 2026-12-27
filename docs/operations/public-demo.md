# Operating the public demo

This document describes the public demo's hosting, pseudonymous visitors and reset baseline. Read this when maintaining the demo; visitors should start with [Using the demo](../getting-started/using-the-demo.md). Never apply these reset/seed procedures to a school's database.

## Hosting pieces

The whole demo is one Compose stack on one server, [`infra/demo/compose.yaml`](../../infra/demo/compose.yaml) ([ADR-083](../adr/083-the-public-demo-runs-on-one-server-and-resets-from-a-local.md)).

| Piece         | Repository contract                                                                                                                                           |
| ------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Reverse proxy | Not part of the stack. The server's own proxy joins the external `web` Docker network, terminates TLS and forwards the demo's hostname to `flrc-demo-web:80`. |
| `web`         | `infra/demo/Dockerfile` and `Caddyfile`: teacher at `/`, admin at `/admin`, landing at `/demo`, privacy and terms pages, and the `/api/*` proxy.              |
| Assembly      | `infra/demo/assemble.mjs` combines both SPA outputs and the static pages. It checks the admin asset base and rejects bundled development panel URLs.          |
| `api`         | Backend image; startup migrates and seeds, then serves. Health `/api/healthz`. Its loop runs the nightly reset.                                               |
| `worker`      | Same image, command `./bin/start-worker-web.sh`, health `/health`.                                                                                            |
| `postgres`    | Two databases on one server: `flrc` (live, changed by visitors) and `flrc_golden` (pristine).                                                                 |
| `redis`       | Session store, visitor/rate counters, reset lock/status and Celery broker.                                                                                    |
| Identity      | Google Web OAuth callback at the public origin's `/api/auth/callback`.                                                                                        |

The public landing URL is [https://flrc.suatsulun.com/demo](https://flrc.suatsulun.com/demo). The stack publishes no port, so PostgreSQL, Redis and the API are reachable only from its own network.

Leave production panel URL overrides unset: builds default to `/admin/` and `/`. The backend's frontend and admin origins are both `PUBLIC_ORIGIN`. Never send visitors to Vite localhost URLs or a separate admin origin.

## Set up and deploy

1. Create the shared network once: `docker network create web`.
2. Copy `infra/demo/.env.example` to `infra/demo/.env`, restrict it to its owner (`chmod 600`) and fill every value. The Google OAuth client's consent screen must be published to production.
3. Start it: `docker compose -f infra/demo/compose.yaml up -d --build --wait`. An empty installation seeds four school years first, which can take a few minutes.
4. Point the reverse proxy at `flrc-demo-web:80`.

To deploy a newer revision, update the checkout and run step 3 again. Merging to `main` does not deploy the demo.

## Demo settings

The Compose file fixes every setting that is not a secret or the public origin. See `apps/backend/src/flrc/config.py` and [Configuration](../reference/configuration.md) for the full settings contract.

| Setting                      | Demo requirement                                                                                                     |
| ---------------------------- | -------------------------------------------------------------------------------------------------------------------- |
| `ENV`                        | `demo` for API and worker                                                                                            |
| `DEMO_PUBLIC_LOGIN`          | `true` for verified Google visitors                                                                                  |
| `ALLOWED_GOOGLE_DOMAIN`      | Synthetic domain for generated local accounts; not a visitor's real email domain                                     |
| `SESSION_SECRET`             | Stable private signing/HMAC secret; never the development default                                                    |
| `SESSION_TTL_SECONDS`        | Between 900 and 86400 with public visitors; use 86400 for a full-day session budget                                  |
| `DEMO_VISITOR_LIMIT_PER_DAY` | Default 500 new visitor-account attempts                                                                             |
| `DATABASE_URL_GOLDEN_DIRECT` | The pristine database, on the same server as `DATABASE_URL_DIRECT` but a different database; never a school database |
| `DEMO_RESET_TIMEZONE`        | Default `Europe/Istanbul`                                                                                            |
| `OPS_TOKEN`                  | Private random operations token, at least 32 characters with sufficient diversity                                    |

Public login is refused outside `ENV=demo` and requires the pristine database. The [visitor model](../adr/051-public-demo-visitors-are-pseudonymous-temporary.md) grants temporary admin/coordinator roles, protects other visitor accounts, and restricts managed accounts to the synthetic domain. Sessions are bounded by both configured session TTL and the account's 24-hour absolute lifetime. The daily visitor counter currently uses UTC dates; the reset schedule uses Istanbul time. Counter-store failure is fail-open in demo mode, unlike school operation-limit failures.

## Golden baseline and nightly reset

`apps/backend/bin/start-api.sh` in demo mode migrates the pristine database, runs `flrc seed --demo` against it, then migrates the live one. `seed --demo` only populates an empty academic database; it **does not refresh existing populated data**.

The API lifespan starts `modules/demo/reset.py:self_heal_loop`. It checks every 60 seconds whether today's reset is missing, so the reset starts within a minute of midnight, retries after ten minutes if it failed, and catches up after downtime. A new installation resets once right after it starts. A Redis lock/state marker has a 15-minute TTL. While resetting, non-exempt API data requests receive 503 `demo_resetting` with `Retry-After: 10`.

A reset copies the pristine database under a temporary name, closes the live one's connections, and swaps the two names in one transaction (`modules/demo/restore.py`). It then disposes the API connection pool, removes session/index/visitor/rate-counter keys, drops the old database and records the successful local date. It does not flush all Redis keys or promise to cancel previously queued Celery work.

PostgreSQL refuses to copy a database that has open connections. Close any `psql` session on `flrc_golden` before midnight, or the reset fails and is retried.

## Operations endpoints

Demo-only `POST /api/ops/demo/reset` and `GET /api/ops/demo/status` require `X-Ops-Token`. These token-authenticated operations bypass browser Origin checks. The reset request answers 202, or 409 when one is already running; the status shows the last successful date and the last error. Public `GET /api/demo` exposes next reset/lifetime information, not operations state or credentials; it returns `null` outside demo mode. Never publish operations tokens in a browser build or shell transcript.

## Refresh the baseline

1. If only migrations are needed, deploy the new revision: startup migrates both databases and keeps the synthetic academic data.
2. For a completely fresh seed, stop the `api` and `worker` services, then drop and recreate **only** `flrc_golden` in the demo's own `postgres` service and start both services again. Startup migrates and seeds the empty database. Do not run `flrc reset` against a populated database merely because its name looks familiar.
3. Request an operations reset, inspect status for today's successful date/no error, then verify a fresh Google visitor, both panels, representative grade grids and a class PDF (the demo refuses background report sets).

If the baseline was accidentally edited with real data, contain the demo immediately and follow [Incident response](incident-response.md); a future nightly reset is not sufficient disclosure handling.
