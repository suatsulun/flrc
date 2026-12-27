# flrc-demo-web: the assembled public demo pages and the same-origin /api proxy
# in one Caddy container (ADR-083). Build context is the repository root:
# docker build -f infra/demo/Dockerfile .

FROM node:26-bookworm-slim@sha256:367679cf9792759492a486e4aa4b421764d71a9546a6dae8aab81a99eb797b3e AS build
# Node no longer bundles Corepack; install the pinned pnpm explicitly (ADR-026).
RUN npm install --global pnpm@11.25.0
# Non-interactive, no git hooks, and patient with a slow registry mirror.
ENV CI=true LEFTHOOK=0 TURBO_TELEMETRY_DISABLED=1 npm_config_fetch_retries=5 npm_config_fetch_timeout=300000
WORKDIR /repo
COPY . .
# --ignore-scripts skips the root `prepare` hook, which needs a git checkout.
RUN --mount=type=cache,id=flrc-pnpm-store,target=/pnpm/store,sharing=locked \
    printf 'verify-deps-before-run=false\n' > .npmrc \
    && pnpm install --frozen-lockfile --ignore-scripts \
       --store-dir=/pnpm/store --prefer-offline --network-concurrency=8
RUN pnpm --workspace-root exec turbo run build --filter=@flrc/demo-web

FROM caddy:2-alpine@sha256:5f5c8640aae01df9654968d946d8f1a56c497f1dd5c5cda4cf95ab7c14d58648
COPY infra/demo/Caddyfile /etc/caddy/Caddyfile
COPY --from=build /repo/infra/demo/dist /srv/www
RUN caddy validate --config /etc/caddy/Caddyfile
EXPOSE 80
