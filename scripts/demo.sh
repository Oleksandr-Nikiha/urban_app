#!/usr/bin/env bash
# Демо-стенд Urban Bites однією командою (docker-compose.demo.yml): без Telegram-бота й зовнішньої БД.
#
#   ./scripts/demo.sh            # зібрати й запустити (то саме, що `up`)
#   ./scripts/demo.sh admin      # вхід в адмінку: токен і готовий рядок для консолі браузера
#   ./scripts/demo.sh status     # що запущено
#   ./scripts/demo.sh check      # димова перевірка: усі сторінки відповідають, у базі є заклади, штат і замовлення
#   ./scripts/demo.sh logs [svc] # логи (api, web, seed ...)
#   ./scripts/demo.sh down       # зупинити, дані лишаються
#   ./scripts/demo.sh reset      # зупинити й стерти дані: наступний `up` наповнить базу з нуля
#
# Порт задається DEMO_PORT (типово 8080) і відкритий лише на localhost.
set -euo pipefail
cd "$(dirname "$0")/.."

PORT="${DEMO_PORT:-8080}"
BASE="http://localhost:${PORT}/urban-bites"
COMPOSE=(docker compose -f docker-compose.demo.yml)

# Ті самі вигадані значення, що в docker-compose.demo.yml: стенд ні з чим справжнім не з'єднаний
DEMO_BOT_TOKEN="123456:demo-bot-token-not-a-real-bot"
DEMO_ADMIN_TELEGRAM_ID=900000001

info() {
  cat <<INFO

✅ Демо запущено: ${BASE}/

  Сайт закладу (піца)   ${BASE}/restaurants/
  Сайт закладу (кафе)   ${BASE}/cafe/
  Портал Urban Club     ${BASE}/
  POS-термінал          ${BASE}/pos/
  Веб-адмінка           ${BASE}/admin/     (вхід: ./scripts/demo.sh admin)

  PIN-коди POS (демо, відомі всім):
    Оксана (офіціант)  4821      Денис (касир)    1357
    Ірина (менеджер)   2468      Олександр (адмін) 7391

  Зупинити: ./scripts/demo.sh down    Почати з нуля: ./scripts/demo.sh reset
INFO
}

admin_login() {
  curl -fsS -o /dev/null "${BASE}/api/health" 2>/dev/null || { echo "Демо не запущено: ./scripts/demo.sh up" >&2; exit 1; }
  python3 - "$BASE" "$DEMO_BOT_TOKEN" "$DEMO_ADMIN_TELEGRAM_ID" <<'PY'
import hashlib, hmac, json, sys, time, urllib.request

base, bot_token, telegram_id = sys.argv[1], sys.argv[2], int(sys.argv[3])
# Вікно Telegram Login Widget підписується так, як це робить сам Telegram
data = {"id": telegram_id, "first_name": "Демо", "auth_date": int(time.time())}
check = "\n".join(f"{k}={data[k]}" for k in sorted(data))
data["hash"] = hmac.new(hashlib.sha256(bot_token.encode()).digest(), check.encode(), hashlib.sha256).hexdigest()

request = urllib.request.Request(
    f"{base}/api/admin/auth/telegram-widget",
    data=json.dumps(data).encode(),
    headers={"Content-Type": "application/json"},
)
token = json.load(urllib.request.urlopen(request))["token"]
print(f"""
Відкрийте {base}/admin/ , в консолі браузера (F12) виконайте і оновіть сторінку:

  localStorage.setItem('urban_admin_token', '{token}')

Токен діє 14 днів.""")
PY
}

# Димова перевірка запущеного стенда: сторінки віддаються, API живий, сид наповнив базу.
# Її ганяє і CI (джоб «Демо-стенд»), щоб демо не зламалось непомітно після зміни схеми чи сиду.
check() {
  python3 - "$BASE" "$DEMO_BOT_TOKEN" "$DEMO_ADMIN_TELEGRAM_ID" <<'PY'
import hashlib, hmac, json, sys, time, urllib.error, urllib.request

base, bot_token, telegram_id = sys.argv[1], sys.argv[2], int(sys.argv[3])
failures = []


def get(path, headers=None):
    request = urllib.request.Request(base + path, headers=headers or {})
    with urllib.request.urlopen(request, timeout=20) as response:
        return response.read()


def expect(name, ok, detail=""):
    print(("  ✅ " if ok else "  ❌ ") + name + (f" — {detail}" if detail and not ok else ""))
    if not ok:
        failures.append(name)


for path in ("/", "/restaurants/", "/cafe/", "/app/", "/pos/", "/admin/"):
    try:
        expect(f"сторінка {path}", b'id="root"' in get(path))
    except urllib.error.URLError as error:
        expect(f"сторінка {path}", False, str(error))

try:
    expect("API готовий (БД і Redis)", json.loads(get("/api/health/ready")).get("status") == "ready")
    expect("два заклади", len(json.loads(get("/api/locations"))) == 2)
    expect("у POS є штат для входу", len(json.loads(get("/api/pos/staff"))) >= 4)

    data = {"id": telegram_id, "first_name": "Демо", "auth_date": int(time.time())}
    check_string = "\n".join(f"{k}={data[k]}" for k in sorted(data))
    data["hash"] = hmac.new(hashlib.sha256(bot_token.encode()).digest(), check_string.encode(), hashlib.sha256).hexdigest()
    login = urllib.request.Request(
        base + "/api/admin/auth/telegram-widget", data=json.dumps(data).encode(), headers={"Content-Type": "application/json"}
    )
    token = json.load(urllib.request.urlopen(login, timeout=20))["token"]
    summary = json.loads(get("/api/admin/analytics/summary?period=all", {"X-Admin-Token": token}))
    expect("адмін входить, аналітика бачить замовлення", summary["kpi"]["orders_count"] > 0)
    by_location = sum(row["orders_count"] for row in summary["by_location"])
    expect("розбивка по закладах дорівнює підсумку", by_location == summary["kpi"]["orders_count"])
except (urllib.error.URLError, KeyError, ValueError) as error:
    expect("API відповідає очікувано", False, repr(error))

print()
sys.exit(1 if failures else 0)
PY
}

case "${1:-up}" in
  up)
    "${COMPOSE[@]}" up -d --build --wait
    info
    ;;
  admin) admin_login ;;
  status) "${COMPOSE[@]}" ps ;;
  check) check ;;
  logs) shift; "${COMPOSE[@]}" logs -f --tail=100 "$@" ;;
  down) "${COMPOSE[@]}" down ;;
  reset) "${COMPOSE[@]}" down -v ;;
  *)
    sed -n '2,13p' "$0" | sed 's/^# \{0,1\}//'
    exit 2
    ;;
esac
