#!/usr/bin/env bash
# ==============================================================================
# Моніторинг публічного сайту з Telegram-сповіщеннями (для cron, кожні 5 хвилин).
#
# Перевіряє адреси (за замовчуванням: /api/health/ready — API, БД і Redis, та Mini App).
# Коли адреса не відповідає HTTP 200 кілька запусків поспіль, шле повідомлення в
# Telegram один раз, а коли все відновилось — повідомлення про відновлення.
# Поки стан не змінюється, мовчить, тож лог не росте.
#
# Перевірити, що сповіщення доходять:  scripts/healthcheck_alert.sh --test
#
# Налаштування в cron:
#   */5 * * * * /home/user/urban_app/scripts/healthcheck_alert.sh >> /var/log/urban_health.log 2>&1
#
# Змінні (із оточення або з .env; оточення головніше):
#   BOT_TOKEN               токен бота (обов'язково)
#   ALERT_CHAT_ID           куди слати сповіщення; якщо порожньо — MANAGER_CHAT_ID
#   MINI_APP_URL            публічна адреса Mini App, з неї виводиться адреса API
#   HEALTHCHECK_URLS        свій список адрес через пробіл (замість виведених з MINI_APP_URL)
#   HEALTHCHECK_FAIL_THRESHOLD   скільки запусків поспіль має падати перевірка (типово 2)
#   HEALTHCHECK_TIMEOUT     таймаут однієї перевірки, с (типово 10)
#   HEALTHCHECK_STATE_DIR   де зберігати стан (типово ~/.local/state/urban_app)
#
# Обмеження: скрипт працює на самому сервері, тож бачить падіння контейнерів, Caddy,
# БД чи Redis, але не бачить вимкнення електрики чи інтернету на сервері.
# ==============================================================================
set -uo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
ENV_FILE="${HEALTHCHECK_ENV_FILE:-$PROJECT_ROOT/.env}"
TELEGRAM_API_BASE="${TELEGRAM_API_BASE:-https://api.telegram.org}"

log() { echo "$(date '+%Y-%m-%d %H:%M:%S') $*"; }

# Значення зі змінної оточення або з .env (лапки прибираємо)
cfg() {
    local value="${!1:-}"
    if [ -z "$value" ] && [ -f "$ENV_FILE" ]; then
        value=$(grep -E "^$1=" "$ENV_FILE" | head -1 | cut -d= -f2- | tr -d '"' | tr -d "'" || true)
    fi
    printf '%s' "$value"
}

BOT_TOKEN="$(cfg BOT_TOKEN)"
CHAT_ID="$(cfg ALERT_CHAT_ID)"
[ -n "$CHAT_ID" ] || CHAT_ID="$(cfg MANAGER_CHAT_ID)"
MINI_APP_URL="$(cfg MINI_APP_URL)"
URLS="$(cfg HEALTHCHECK_URLS)"
THRESHOLD="$(cfg HEALTHCHECK_FAIL_THRESHOLD)"; THRESHOLD="${THRESHOLD:-2}"
TIMEOUT="$(cfg HEALTHCHECK_TIMEOUT)"; TIMEOUT="${TIMEOUT:-10}"
STATE_DIR="$(cfg HEALTHCHECK_STATE_DIR)"; STATE_DIR="${STATE_DIR:-$HOME/.local/state/urban_app}"
STATE_FILE="$STATE_DIR/health.state"

mkdir -p "$STATE_DIR"
status=up; fails=0; since=0
if [ -f "$STATE_FILE" ]; then
    status=$(grep -E '^status=' "$STATE_FILE" | cut -d= -f2-); status="${status:-up}"
    fails=$(grep -E '^fails=' "$STATE_FILE" | cut -d= -f2-); fails="${fails:-0}"
    since=$(grep -E '^since=' "$STATE_FILE" | cut -d= -f2-); since="${since:-0}"
fi

save_state() { printf 'status=%s\nfails=%s\nsince=%s\n' "$1" "$2" "$3" > "$STATE_FILE"; }

# Токен передаємо через stdin (-K -), щоб він не потрапив у список процесів
send_telegram() {
    if [ -z "$BOT_TOKEN" ] || [ -z "$CHAT_ID" ]; then
        log "[WARN] Не задано BOT_TOKEN або ALERT_CHAT_ID/MANAGER_CHAT_ID: сповіщення не надіслано."
        return 1
    fi
    local code
    code=$(printf 'url = "%s/bot%s/sendMessage"\n' "$TELEGRAM_API_BASE" "$BOT_TOKEN" \
        | curl -sS -m 15 -o /dev/null -w '%{http_code}' -K - \
            --data-urlencode "chat_id=$CHAT_ID" --data-urlencode "text=$1" 2>/dev/null) || true
    [ "$code" = "200" ]
}

# Ручна перевірка, що сповіщення доходять: healthcheck_alert.sh --test
if [ "${1:-}" = "--test" ]; then
    if send_telegram "✅ Urban Bites: перевірка сповіщень. Якщо ви бачите це повідомлення, моніторинг зможе сюди писати."; then
        log "[INFO] Тестове сповіщення надіслано."
        exit 0
    fi
    log "[ERROR] Не вдалося надіслати тестове сповіщення."
    exit 1
fi

if [ -z "$URLS" ]; then
    if [ -z "$MINI_APP_URL" ]; then
        log "[ERROR] Не задано ні HEALTHCHECK_URLS, ні MINI_APP_URL: нічого перевіряти."
        exit 2
    fi
    app="${MINI_APP_URL%/}"
    URLS="${app%/app}/api/health/ready $app/"
fi

failed=""
for url in $URLS; do
    code=$(curl -sS -o /dev/null -m "$TIMEOUT" -w '%{http_code}' "$url" 2>/dev/null) || true
    code="${code:-000}"
    if [ "$code" != "200" ]; then
        failed="${failed:+$failed
}$url → HTTP $code"
    fi
done

now=$(date +%s)

if [ -n "$failed" ]; then
    fails=$((fails + 1))
    # Початок збою запам'ятовуємо з першої невдалої перевірки
    if [ "$status" != "down" ] && [ "$fails" -eq 1 ]; then since=$now; fi
    log "[WARN] Перевірка не пройшла ($fails/$THRESHOLD): $(echo "$failed" | tr '\n' ';')"
    if [ "$status" != "down" ] && [ "$fails" -ge "$THRESHOLD" ]; then
        if send_telegram "🔴 Urban Bites: сайт недоступний
$failed

Перевірте контейнери: docker ps; docker logs urban_app-api-1"; then
            log "[ERROR] Сайт недоступний, сповіщення надіслано."
            save_state down "$fails" "$since"
            exit 0
        fi
        log "[ERROR] Сайт недоступний, але сповіщення не надіслано: повторю наступного запуску."
    fi
    save_state "$status" "$fails" "$since"
    exit 0
fi

# Усе працює
if [ "$status" = "down" ]; then
    minutes=$(( (now - since) / 60 ))
    if send_telegram "🟢 Urban Bites: сайт знову працює (був недоступний приблизно $minutes хв)"; then
        log "[INFO] Сайт відновлено, сповіщення надіслано."
    else
        log "[WARN] Сайт відновлено, але сповіщення не надіслано: повторю наступного запуску."
        exit 0
    fi
fi
save_state up 0 0
