# Node 26 (current). Vite 8 needs Node >= 20.19 or >= 22.12.
FROM node:26-alpine AS base
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci

# ── Development: Vite dev server with HMR (source is bind-mounted by docker-compose) ──
FROM base AS development
COPY . .
EXPOSE 5173
CMD ["npm", "run", "dev"]

# ── Build: typecheck + production bundle ──────────────────────────────────────────────
FROM base AS build
COPY . .
RUN npm run build

# ── Production: static files behind nginx ─────────────────────────────────────────────
FROM nginx:alpine AS production
COPY --from=build /app/dist /usr/share/nginx/html
COPY nginx.conf /etc/nginx/conf.d/default.conf
EXPOSE 3000
