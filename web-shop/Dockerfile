# Універсальний сайт закладу. Бренд задається build-аргументом BRAND.
# --- Стадія 1: збірка фронтенду ---
FROM node:20-alpine AS build

WORKDIR /app

COPY package.json package-lock.json ./
RUN npm ci

COPY . ./

ARG VITE_API_BASE_URL=/api
ENV VITE_API_BASE_URL=$VITE_API_BASE_URL

# Який заклад збирати: папка brands/<BRAND> (pizza, croissants, ...)
ARG BRAND=pizza
ENV BRAND=$BRAND

RUN npm run build

# --- Стадія 2: легкий веб-сервер Caddy ---
FROM caddy:2-alpine

COPY Caddyfile /etc/caddy/Caddyfile
COPY --from=build /app/dist /srv

EXPOSE 80

HEALTHCHECK --interval=30s --timeout=3s --start-period=5s \
    CMD wget -qO- http://localhost/index.html > /dev/null || exit 1

CMD ["caddy", "run", "--config", "/etc/caddy/Caddyfile", "--adapter", "caddyfile"]

