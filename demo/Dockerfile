# Статика всіх фронтендів в одному образі Caddy: та сама розкладка /urban-bites/..., що й на живому сайті
# (див. scripts/deploy_frontend.sh). Контекст збірки — корінь репозиторію:
#     docker build -f demo/Dockerfile .
# Зазвичай це робить docker-compose.demo.yml.

# Кожен застосунок збирається окремою стадією: BuildKit будує їх паралельно.
# VITE_DEV_INIT_DATA порожній навмисно: у бандл не має потрапити нічого схожого на облікові дані.

FROM node:22-alpine AS tma
WORKDIR /app
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
ENV VITE_API_BASE_URL=/urban-bites/api VITE_DEV_INIT_DATA=
RUN npm run build

FROM node:22-alpine AS admin
WORKDIR /app
COPY web-admin/package.json web-admin/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY web-admin/ ./
ENV VITE_API_BASE_URL=/urban-bites/api
RUN npm run build

FROM node:22-alpine AS pos
WORKDIR /app
COPY web-pos/package.json web-pos/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY web-pos/ ./
ENV VITE_API_BASE_URL=/urban-bites/api
RUN npm run build

FROM node:22-alpine AS group
WORKDIR /app
COPY web-group/package.json web-group/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY web-group/ ./
ENV VITE_API_BASE_URL=/urban-bites/api
RUN npm run build

# Обидва сайти закладів збираються з одного web-shop, бренд задає BRAND
FROM node:22-alpine AS shop-base
WORKDIR /app
COPY web-shop/package.json web-shop/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY web-shop/ ./
ENV VITE_API_BASE_URL=/urban-bites/api

FROM shop-base AS shop-pizza
ENV BRAND=pizza
RUN npm run build

FROM shop-base AS shop-croissants
ENV BRAND=croissants
RUN npm run build

# --- Фінальний образ: Caddy віддає статику й проксює /urban-bites/api на FastAPI ---
FROM caddy:2-alpine
COPY demo/Caddyfile /etc/caddy/Caddyfile
COPY --from=group /app/dist /srv/urban-bites
COPY --from=tma /app/dist /srv/urban-bites/app
COPY --from=shop-croissants /app/dist /srv/urban-bites/cafe
COPY --from=shop-pizza /app/dist /srv/urban-bites/restaurants
COPY --from=pos /app/dist /srv/urban-bites/pos
COPY --from=admin /app/dist /srv/urban-bites/admin

EXPOSE 80
HEALTHCHECK --interval=10s --timeout=3s --start-period=5s \
    CMD wget -qO- http://127.0.0.1/urban-bites/ > /dev/null || exit 1
