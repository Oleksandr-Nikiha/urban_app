#!/usr/bin/env bash
# Збирає фронтенди й розкладає статику туди, звідки її віддає caddy.
#
# Навіщо: назовні не можна виставляти dev-сервер Vite — він віддає вихідні тексти,
# файли проєкту через /@fs/, HMR і підставляє значення VITE_*-змінних
# (зокрема підписаний VITE_DEV_INIT_DATA, який є валідними обліковими даними).
# Dev-сервери лишаються для розробки на localhost, а публічний домен отримує лише статику.
#
#   ./scripts/deploy_frontend.sh                 # усі застосунки
#   ./scripts/deploy_frontend.sh pos admin       # лише вибрані
#
# Застосунки (каталог у $WEB_ROOT = шлях на сайті /urban-bites/<...>):
#   app          Telegram Mini App          (frontend)
#   cafe         Urban Bakery & Coffee      (web-shop, BRAND=croissants)
#   restaurants  Urban Pizza & Sushi        (web-shop, BRAND=pizza)
#   group        портал Urban Club          (web-group, корінь /urban-bites/)
#   pos          POS-термінал               (web-pos)
#   admin        веб-адмінка                (web-admin)
set -euo pipefail
cd "$(dirname "$0")/.."

WEB_ROOT=/var/www/urban-bites
ALL_APPS=(app cafe restaurants group pos admin)

declare -A CONTAINER=(
    [app]=urban_app-frontend-1
    [cafe]=urban_app-web-croissants-1
    [restaurants]=urban_app-web-pizza-1
    [group]=urban_app-web-group-1
    [pos]=urban_app-web-pos-1
    [admin]=urban_app-web-admin-1
)
# Обидва сайти закладів збираються з одного web-shop, тож їм потрібні окремі каталоги збірки
declare -A BUILD_CMD=(
    [app]="npm run build"
    [cafe]="npx tsc --noEmit && npx vite build --outDir dist-croissants --emptyOutDir"
    [restaurants]="npx tsc --noEmit && npx vite build --outDir dist-pizza --emptyOutDir"
    [group]="npm run build"
    [pos]="npm run build"
    [admin]="npm run build"
)
declare -A DIST=(
    [app]=frontend/dist
    [cafe]=web-shop/dist-croissants
    [restaurants]=web-shop/dist-pizza
    [group]=web-group/dist
    [pos]=web-pos/dist
    [admin]=web-admin/dist
)

apps=("$@")
[ ${#apps[@]} -eq 0 ] && apps=("${ALL_APPS[@]}")
for a in "${apps[@]}"; do
    [ -n "${CONTAINER[$a]:-}" ] || { echo "Невідомий застосунок: $a (доступні: ${ALL_APPS[*]})"; exit 2; }
done

TOKEN=$(grep '^BOT_TOKEN=' .env | cut -d= -f2-)
SECRET=$(grep '^SECRET_KEY=' .env | cut -d= -f2-)

for a in "${apps[@]}"; do
    c=${CONTAINER[$a]}
    echo "→ [$a] збірка в $c"
    if ! docker ps --format '{{.Names}}' | grep -qx "$c"; then
        echo "ПОМИЛКА: контейнер $c не запущено (для сайтів закладів потрібні профілі Compose pizza/croissants/group)"
        exit 1
    fi
    # VITE_DEV_INIT_DATA навмисно порожній: у бандл не має потрапити нічого схожого на облікові дані
    docker exec -e VITE_DEV_INIT_DATA= -e VITE_API_BASE_URL=/urban-bites/api "$c" \
        sh -c "${BUILD_CMD[$a]}" >/dev/null

    d=${DIST[$a]}
    [ -f "$d/index.html" ] || { echo "ПОМИЛКА: немає $d/index.html після збірки"; exit 1; }

    echo "→ [$a] перевірка бандла на секрети"
    if [ -n "$TOKEN" ] && grep -rqF "$TOKEN" "$d/"; then
        echo "ПОМИЛКА: у бандлі $a знайдено BOT_TOKEN — розгортання скасовано"; exit 1
    fi
    if [ -n "$SECRET" ] && grep -rqF "$SECRET" "$d/"; then
        echo "ПОМИЛКА: у бандлі $a знайдено SECRET_KEY — розгортання скасовано"; exit 1
    fi
    if grep -rqE 'auth_date=[0-9]{10}' "$d/"; then
        echo "ПОМИЛКА: у бандлі $a знайдено initData — розгортання скасовано"; exit 1
    fi

    target="$WEB_ROOT/$a"
    echo "→ [$a] копіювання в $target"
    sudo mkdir -p "$target"
    sudo rsync -a --delete "$d/" "$target/"
done

# SELinux у Enforcing: без правильного контексту caddy отримає 403
if command -v getenforce >/dev/null && [ "$(getenforce)" != "Disabled" ]; then
    sudo chcon -R -t httpd_sys_content_t "$WEB_ROOT"
fi
sudo chmod -R a+rX "$WEB_ROOT"

echo "✓ розгорнуто: ${apps[*]} → $WEB_ROOT"
