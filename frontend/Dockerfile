# ── Stage 1: Install dependencies with BuildKit pnpm cache ───────────
FROM node:22-alpine AS deps

RUN apk add --no-cache libc6-compat \
    && corepack enable \
    && corepack prepare pnpm@10 --activate

ENV PNPM_HOME="/pnpm"
ENV PATH="$PNPM_HOME:$PATH"

WORKDIR /app

COPY package.json pnpm-lock.yaml pnpm-workspace.yaml .npmrc ./

RUN --mount=type=cache,id=pnpm,target=/pnpm/store \
    pnpm install --frozen-lockfile --store-dir=/pnpm/store

# ── Stage 2: Optional dev target ─────────────────────────────────────
FROM deps AS dev
COPY . .
EXPOSE 5173
CMD ["pnpm", "dev", "--", "--hostname", "0.0.0.0", "--port", "5173"]

# ── Stage 3: Production Next.js standalone build ─────────────────────
FROM deps AS builder

ARG NEXT_PUBLIC_API_GATEWAY_URL=http://localhost:8000
ENV NEXT_PUBLIC_API_GATEWAY_URL=${NEXT_PUBLIC_API_GATEWAY_URL} \
    NEXT_TELEMETRY_DISABLED=1 \
    NODE_ENV=production

COPY . .

RUN pnpm build

# ── Stage 4: Ultra-lean production runner ────────────────────────────
FROM node:22-alpine AS runner

ENV NODE_ENV=production \
    NEXT_TELEMETRY_DISABLED=1 \
    PORT=5173 \
    HOSTNAME=0.0.0.0

WORKDIR /app

RUN rm -rf /opt/yarn* /usr/local/bin/yarn /usr/local/bin/yarnpkg \
           /usr/local/lib/node_modules/npm /usr/local/bin/npm /usr/local/bin/npx \
           /usr/local/lib/node_modules/corepack /usr/local/bin/corepack \
    && addgroup --system --gid 1001 nodejs \
    && adduser --system --uid 1001 nextjs

COPY --from=builder --chown=nextjs:nodejs /app/.next/standalone ./
COPY --from=builder --chown=nextjs:nodejs /app/.next/static ./.next/static

USER nextjs

EXPOSE 5173

CMD ["node", "server.js"]
