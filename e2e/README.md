# Наскрізні (e2e) тести

Перевіряють усю ланку: **міграції + сид у PostgreSQL → реальний API → зібрані сайт закладу
(web-shop, бренд `pizza`), веб-адмінка і POS → справжній браузер Chromium**. Юніт-тести бекенду (`api/tests`) працюють
на моках і цього не бачать.

Що покрито:

- `test_api_smoke.py` — health, каталог із сиду, гостьове замовлення «створено → читається за токеном»,
  відхилення хибних замовлень, доступ до історії, ліміт замовлень на номер (потрібен Redis);
- `test_shop_guest_checkout.py` — меню з БД, повний шлях гостя «+ → В кошик → Оформити → Самовивіз →
  Підтвердити» з перевіркою, що замовлення справді збережене, і порожня форма, що замовлення не створює;
  після замовлення сайт запам'ятовує гостя на пристрої, наступний чекаут автозаповнений, а «Очистити» стирає і поля,
  і збережені дані; поки запит летить, кнопка заблокована й подвійний клік не створює друге замовлення
  (запит утримується в `page.route` і відпускається через `route.fallback()`, а не `continue_()`: інакше він
  оминув би перенаправлення на API з `conftest`);
- `test_admin_panel.py` — адмінка: API не пускає без токена і з підробленим, екран входу без токена, підтвердження
  нового замовлення (статус у БД), вкладка меню;
- `test_pos_terminal.py` — POS: хибний PIN відхиляється, правильний пускає; замовлення «в закладі» на стіл
  (оплата `pending`) з перевіркою в адмінському API;
- `test_admin_staff.py` — штат: офіціант стає кур'єром (PIN зникає, у POS його більше немає), роль касира
  вимагає заклад, видача нового PIN з адмінки і справжній вхід у POS за ним (старі PIN і сесія мертві),
  власну роль змінити не можна, кур'єр із залишковим PIN не входить у POS, `/admin/me` для офіціанта не падає;
- `test_admin_analytics.py` — аналітика: розбивка по закладах враховує період і не рахує скасовані (давнє й скасоване
  замовлення сідаються напряму в БД фікстурою `insert_order`), межа «Сьогодні» — київська північ за будь-якого часового
  поясу сесії БД, замовлення «в закладі» й неоплачене підписані в картках «Спосіб отримання» та «Спосіб оплати».

Персонал для адмінки та POS (адмін `telegram_id` 900000001, офіціант 900000002 з PIN 4321) сідається у БД
фікстурою `seeded_staff`, а токен адміна видає справжній `POST /admin/auth/telegram-widget` з підписом за `BOT_TOKEN`.
Сід пише в БД, тому тести відмовляться запускатися, якщо ім'я бази не містить «e2e».

Браузер герметичний: усе, крім `127.0.0.1`, недоступне (`--host-resolver-rules`), тож шрифти й картинки
з інтернету результат не змінюють. Запити сайту до `/urban-bites/api/…` перенаправляються на API так,
як це робить Caddy у продакшні. Якщо тест із браузером падає, знімок сторінки лежить у `e2e/artifacts/`.

## Локальний запуск

Потрібні: Docker (для Postgres і Redis), Python 3.12, Node 22.

```bash
# 1. Postgres і Redis
docker run -d --name e2e-pg -e POSTGRES_USER=e2e -e POSTGRES_PASSWORD=e2e -e POSTGRES_DB=urban_e2e \
  -p 127.0.0.1:55432:5432 postgres:16-alpine
docker run -d --name e2e-redis -p 127.0.0.1:56379:6379 redis:7-alpine

# 2. Міграції та сид
export DATABASE_URL=postgresql://e2e:e2e@127.0.0.1:55432/urban_e2e
python scripts/migrate.py
docker exec -i e2e-pg psql -q -U e2e -d urban_e2e < db/seed/seed_catalog.sql

# 3. API (ліміти піднято, інакше 120 запитів/хв з IP не вистачає на весь прогін)
cd api
BOT_TOKEN=123456:e2e-test-token SECRET_KEY=$(openssl rand -hex 32) REDIS_URL=redis://127.0.0.1:56379/0 \
  ORDER_LIMIT_PER_IP=100 RATE_LIMIT_REQUESTS=1000 \
  python -m uvicorn src.main:app --port 8000 &
cd ..

# 4. Сайт закладу, адмінка і POS
(cd web-shop && npm ci && BRAND=pizza npm run build && npx vite preview --host 127.0.0.1 --port 4175) &
(cd web-admin && npm ci && npm run build && npx vite preview --host 127.0.0.1 --port 4178) &
(cd web-pos && npm ci && npm run build && npx vite preview --host 127.0.0.1 --port 4177) &

# 5. Тести
pip install -r e2e/requirements.txt && playwright install chromium
BOT_TOKEN=123456:e2e-test-token E2E_EXPECT_REDIS=1 pytest e2e   # DATABASE_URL із кроку 2 уже заданий
```

Змінні: `E2E_API_URL` (типово `http://127.0.0.1:8000/api`), `E2E_SHOP_URL`
(типово `http://127.0.0.1:4175/urban-bites/restaurants/`), `E2E_ADMIN_URL`
(`http://127.0.0.1:4178/urban-bites/admin/`), `E2E_POS_URL` (`http://127.0.0.1:4177/urban-bites/pos/`),
`E2E_DATABASE_URL` (або `DATABASE_URL`) і `BOT_TOKEN` — база й токен бота, з якими запущено API
(PIN і токени підписуються ними), `E2E_EXPECT_REDIS=1` вмикає тест ліміту замовлень. Один прогін створює ~9 замовлень з одного IP, тож після кількох прогонів поспіль (ліміт `ORDER_LIMIT_PER_IP`, вікно 10 хв) чистьте Redis: `docker exec e2e-redis redis-cli flushall`.

У CI цей набір запускає job «E2E» (`.github/workflows/ci.yml`).

## Демо-стенд

Окремо від `e2e/` у CI є джоб «Демо-стенд»: він піднімає `docker-compose.demo.yml` (`./scripts/demo.sh up`) і запускає
`./scripts/demo.sh check`. Це димова перевірка, а не набір сценаріїв: сторінки, готовність API, дані сиду, вхід адміна.
