# Urban Mini App

**Telegram Mini App для замовлення їжі** з двох закладів у Вишгороді — Urban Pizza & Sushi та Urban Bakery & Coffee.
Каталог, кошик і профіль живуть у веб-застосунку всередині Telegram; бот лишається точкою входу
та каналом нотифікацій.

[![CI](https://github.com/Oleksandr-Nikiha/urban_app/actions/workflows/ci.yml/badge.svg)](https://github.com/Oleksandr-Nikiha/urban_app/actions/workflows/ci.yml)
[![License: PolyForm Noncommercial 1.0.0](https://img.shields.io/badge/License-PolyForm%20Noncommercial%201.0.0-blue.svg)](LICENSE)
[![Python 3.12](https://img.shields.io/badge/python-3.12-3776AB.svg?logo=python&logoColor=white)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.167-009688.svg?logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![aiogram](https://img.shields.io/badge/aiogram-3.34-2CA5E0.svg?logo=telegram&logoColor=white)](https://aiogram.dev/)

> **Статус: Фази 1–3, 5–7 реалізовані: проведено рефакторинг API та сервісного шару (Clean/Layered Architecture), зведення БД-міграцій у 4 файли (`db/migrations/`), синхронізацію спільних TypeScript-типів та контрактів усіх 6 фронтендів із бекендом, додано POS-портал офіціанта (`web-pos`), систему знижок, керування столиками, касові зміни (X/Z-звіти), єдину систему бонусів лояльності Urban Club, преміальну темну тему (Dark Mode UI) та безшовний ScrollSpy-каталог.** Бекенд, бот, інфраструктура, каталог закладів,
> мультилокаційний кошик, чекаут (доставка/самовивіз зі збереженими адресами та GPS-автовизначенням),
> історія замовлень із повтором у клік, інтерактивне керування замовленнями у боті, верифікація номера телефону,
> автономні веб-сайти (сайти закладів з одного шаблону `web-shop` + портал `web-group`) з єдиним графітовим дизайном, верифікованим кабінетом та спільним балансом бонусів,
> POS-портал для офіціантів (`web-pos`) зі столиками, знижками (3%, 5%, 10%, 15%, 30%, 50%), поштучною подачею, дозамовленнями, змішаною оплатою (готівка + картка), захистом скасувань PIN-кодом менеджера, миттєвим стоп-листом та касовими змінами,
> модульна адмін-панель із бізнес-аналітикою, безпечним видаленням клієнтів і маркетинговими розсилками, захищені Docker-контейнери (non-root user + healthcheck),
> code-splitting обох фронтендів (TMA оптимізовано на 57% до 207 kB), автоалертинг 500 збоїв у Telegram,
> а також Redis-кешування, автоінвалідація через PostgreSQL NOTIFY, HSTS заголовок у Caddy, Content-Security-Policy, Rate Limiting та 437 автотестів (100% green) та наскрізні e2e-тести в браузері.
> Далі — онлайн-оплата (Фаза 4 / 7), див. [Roadmap](#roadmap).

---

## Демо

Увесь стенд піднімається **однією командою** — без Telegram-бота, зовнішньої БД і `.env`. Потрібен лише Docker:

```bash
./scripts/demo.sh        # перша збірка триває кілька хвилин, далі — секунди
```

Усередині: PostgreSQL і Redis, міграції, API, усі фронтенди (сайт закладу з піцою й кафе, Mini App, POS, адмінка, портал) за одним Caddy на `http://localhost:8080/urban-bites/`. База наповнюється вигаданими даними: повний каталог обох закладів, 5 співробітників, 12 клієнтів, два тижні історії замовлень (112 штук, з вихідними й піками обідніх годин) і кілька «живих» замовлень на сьогодні в різних статусах — тож аналітика, POS і модерація одразу мають що показати.

| Що | Де | Вхід |
| --- | --- | --- |
| Сайт закладу (піца) | `/urban-bites/restaurants/` | гостем, без входу |
| Сайт закладу (кафе) | `/urban-bites/cafe/` | гостем, без входу |
| POS-термінал | `/urban-bites/pos/` | PIN: офіціант Оксана `4821`, касир Денис `1357`, менеджер Ірина `2468`, адмін `7391` |
| Веб-адмінка | `/urban-bites/admin/` | `./scripts/demo.sh admin` друкує токен і рядок для консолі браузера (вхід через Telegram у демо немає) |
| Mini App | `/urban-bites/app/` | відкривається в Telegram; у браузері потрібен підписаний `initData` (як це робить `scripts/capture_screenshots.py`) |

Інші команди: `./scripts/demo.sh check` (димова перевірка: усі сторінки, API й дані на місці), `status`, `logs`, `down` (зупинити, дані лишаються), `reset` (стерти дані; наступний запуск наповнить базу з нуля). Порт змінюється `DEMO_PORT=9090 ./scripts/demo.sh`.

> Стенд слухає лише `127.0.0.1`, а його токен бота, ключ підпису й PIN-коди — **публічні вигадані значення** з репозиторію. Не виставляйте його в інтернет і не використовуйте ці значення деінде.

<p>
  <img src="docs/screenshots/admin-analytics.webp" alt="Аналітика адмінки" width="49%">
  <img src="docs/screenshots/admin-orders.webp" alt="Замовлення в адмінці" width="49%">
</p>
<p>
  <img src="docs/screenshots/pos-terminal.webp" alt="POS-термінал офіціанта" width="49%">
  <img src="docs/screenshots/admin-staff.webp" alt="Штат і ролі" width="49%">
</p>
<p>
  <img src="docs/screenshots/shop.webp" alt="Сайт закладу" width="60%">
  <img src="docs/screenshots/miniapp-menu.webp" alt="Mini App: меню" width="17%">
  <img src="docs/screenshots/miniapp-product.webp" alt="Mini App: страва" width="17%">
</p>

Скриншоти знімає `scripts/capture_screenshots.py` із працюючого демо (потрібен `playwright` з `e2e/requirements.txt`; з `pillow` знімки стискаються у WebP, без нього лишаються PNG): `python scripts/capture_screenshots.py`. Фото страв у каталозі недоступні, тому у кадрі їх замінює нейтральна плитка. Усі дані на знімках вигадані.

---

## Можливості

**Готово:**

- **Реєстрація та профіль клієнта:**
  - Вхід без окремого логіна — особа встановлюється з підписаного Telegram `initData`
  - Перегляд картки клієнта (код `DM-{telegram_id}`, баланс бонусів)
  - Редагування імені, прізвища, основної та додаткової адреси доставки (`/profile`) з безпечною синхронізацією стану (`useEffect`)
  - Верифікація номера телефону лише через бота: кнопка «Поділитися контактом» (`/verify`, посилання `/start verify_phone`, нативний `requestContact` у Mini App); бот приймає тільки власний контакт користувача
  - Лише підтверджений номер дає доступ до веб-замовлень, оформлених на нього; той самий номер, підтверджений іншим акаунтом, у попереднього власника знімається
  - Захист від захоплення акаунта: входу на сайті за номером телефону немає (тільки Telegram Login Widget), `telegram_id` з тіла запиту не приймається, заданий номер телефону змінити не можна
  - Структурована адреса доставки (місто, вулиця, будинок, поверх, квартира) для Mini App, сайтів і бота
- **Каталог:**
  - Дворівневі категорії обох закладів (Urban Pizza та Urban Bakery)
  - Товари, розкладені по секціях із липкими заголовками
  - Картка товару з вибором розміру, варіантів цін і ваги
  - Опції «на вибір» з безкоштовною квотою (`free_count`): соуси, напої тощо
  - Єдиний модуль розрахунку лімітів і вартості опцій (`@/utils/productOptions.ts`) на фронтенді
  - Стоп-лист (`is_available`): товар або окремий розмір ховається без порушення цілісності БД
- **Кошик:**
  - Додавання з перевіркою мінімальних/максимальних лімітів опцій на сервері
  - Зміна кількості з атомарною ревалідацією опцій (`FOR UPDATE`), видалення, повне очищення
  - Оптимізована пакетна вставка/оновлення опцій (`executemany`) та утилізація з'єднань БД без overhead
  - Мультилокаційний кошик: групування позицій за закладом із підказкою про роздільне оформлення
- **Оформлення замовлення (Checkout):**
  - Вибір типу отримання: 🛵 доставка кур'єром за адресою або 🛍️ самовивіз із закладу
  - Довідник адрес доставки Вишгорода з підтримкою стоп-листа та автокомплітом
  - Автоматичне геолокаційне визначення адреси («📍 Визначити GPS») через HTML5 Geolocation API та Nominatim
  - Вибір запланованого часу (scheduled time) з оптимізованим розрахунком слотів (`useMemo`) та урахуванням робочих годин закладу (мінімум +30 хв)
  - Вибір способу оплати: 💵 готівка або 💳 картка
  - Коментар до замовлення, автозаповнення контактних даних з профілю
  - Окреме оформлення страв для кожного закладу в один клік
  - Екран успішного замовлення з деталями
- **Історія замовлень (Фаза 3):**
  - Перегляд списку минулих замовлень користувача (`/orders`) з оптимізованим композитним індексом `(telegram_id, id DESC)`
  - Деталі замовлення: склад, статус приготування/доставки, фінальна ціна
  - Повтор будь-якого минулого замовлення в кошик в один клік
- **Керування замовленнями через Telegram-бота:**
  - Миттєве надсилання картки нового замовлення персоналу в чат
  - Інтерактивні інлайн-кнопки перемикання статусів (в процесі, готується, готово, на доставці, виконано, скасовано)
  - Кнопки швидкого коригування часу доставки (+15, +30, +45, +1 год, якнайшвидше)
  - Автоматичне сповіщення клієнта у боті про зміну статусу та оновлення часу
  - Повідомлення в групі менеджерів лишається актуальним: після зміни статусу чи редагування замовлення з адмін-панелі або POS API оновлює його текст (склад, сума, час, статус) і кнопки (`orders.manager_chat_id` / `manager_message_id`)
  - Клієнт автоматично отримує повідомлення, коли менеджер змінив склад, час чи адресу замовлення (кнопка «надіслати клієнту» в адмінці лишається для повторної відправки)
  - RBAC-контроль доступу менеджера безпосередньо через таблицю `managers` у БД. Ролі: адміністратор, менеджер, офіціант, касир, кур'єр; змінює їх головний адмін у вкладці «Штат і ролі» (зміна ролі завершує сесії працівника, власну роль змінити не можна, офіціанту й касиру обов'язковий заклад)
  - PIN для POS видає адмінка кнопкою «🔑»: сервер генерує випадковий PIN, показує його один раз і зберігає лише хеш. Кур'єр у штаті є позначкою без доступу до адмінки та каси
- **Автономна веб-панель адміністратора (`web-admin`, порт `5178`):**
  - Окремий сервіс React 19 + Tailwind v4 + Vite (`web-admin/`), оптимізований для персоналу та відокремлений від клієнтського Mini App
  - Авторизація персоналу через Telegram Login Widget та одноразові коди доступу
  - Модульна архітектура бекенду (`api/src/routers/admin/`) та інтерфейсу (`web-admin/src/components/admin/`)
  - Керування меню, категоріями та підкатегоріями (з роздільним редагуванням, автозсувом порядкових номерів та групуванням страв)
  - Керування товарами, варіантами та групами модифікаторів (включно з масовим редагуванням)
  - Керування ролями та персоналом закладів
  - Моніторинг та редагування замовлень зі зміною статусів та позицій, чітка ідентифікація джерела замовлення (`🏛️ Заклад` зі столом/офіціантом, `🥐 Веб-сайт`, `🍕 Веб-сайт`, `🤖 Telegram`)
  - Керування базою користувачів (блокування, нотатки, статус верифікації телефону, безпечне видалення із захистом історії замовлень `ON DELETE SET NULL`)
  - Керування адресним довідником та стоп-листом вулиць
  - Очищення кешу каталогу в один клік
- **Бізнес-аналітика та маркетингові розсилки (Фаза 5):**
  - Дашборд показників: виторг, середній чек, динаміка замовлень за періодами
  - Фільтрація аналітики за закладами, способами доставки та типами оплати
  - Топ найпопулярніших страв за кількістю замовлень та сумою
  - Таргетовані розсилки через Telegram-бота з веб-адмінки
  - Гнучка сегментація аудиторії (всі, активні за 30 днів, сплячі >30 днів, топ-замовники від 5 замовлень)
  - Telegram Live Preview тексту повідомлення з підтримкою форматування та безпечна відправка з дотриманням рейт-лімітів
- **POS-портал для персоналу та офіціантів (`web-pos`):**
  - Авторизація за 4-значним PIN-кодом або вибором офіціанта зі списку із захистом від підбору (Redis rate limiting)
  - Окремі воркфлоу: «В закладі» (вибір столу, відкладена оплата, відправка чека на кухню) та «Takeaway» (миттєва оплата)
  - Гнучка система знижок (3%, 5%, 10%, 15%, 30%, 50%) для столів та замовлень на виніс із чесними правилами взаємодії з кешбеком і балами
  - Поштучне відмічання подачі страв офіціантом (`is_served`)
  - Динамічне дозамовлення нових позицій до відкритого столу з перерахунком суми
  - Розрахунок столу при закритті: готівка, картка або **змішана оплата** (частина готівкою, залишок карткою)
  - Захист операцій повного скасування чеків обов'язковим PIN-кодом менеджера або адміністратора
  - Швидке керування «🛑 Стоп-листом» страв прямо з картки товару з автоматичною інвалідацією кешу
  - Повне керування модифікаторами: степери кількості `[ − ] [ + ]`, безкоштовні квоти (`free_count`) та автопідтягування
  - Касові зміни та звітність (X/Z-звіти, внесення/винесення готівки, підрахунок виручки та розбіжностей з Telegram-сповіщеннями)
  - Редагування відкритих чеків (степери зміни кількості, поштучне видалення страв) та повне скасування з обов'язковою причиною та поверненням бонусів
  - Звукові сповіщення кухаря/офіціанта на Web Audio API та періодичний автоапдейт замовлень (10с)
  - Мобільна оптимізація під планшети та смартфони (iOS Safe Area, числова клавіатура)
- **Єдина бонусна система Urban Club:**
  - Централізований `BonusService` для розрахунку, списання та нарахування кешбеку
  - Журнал транзакцій `bonus_transactions` та безпечні баланси
  - +50 вітальних бонусів — одноразово, коли клієнт підтверджує номер у боті (унікальний індекс `uq_bonus_tx_welcome_per_user`); вхід на сайті та гостьове замовлення бонусів не дають
  - Спільний доступ до бонусів між веб-сайтами (`web-shop` для кожного закладу, `web-group`), ботом, Mini App та POS-порталом
- **Продуктивність, безпека та оптимізація:**
  - Code-Splitting фронтенду (Vite + `React.lazy` + `Suspense`): зменшення стартового бандла клієнтського TMA на 57% (з 483 kB до 207 kB / 64 kB gzip) та оптимізація веб-адмінки до 368 kB
  - Автоматичний Telegram-алертинг критичних збоїв (500 Error Notifier) із захистом від спаму (cooldown 60с) та моментальною відправкою стеку виклику менеджерам
  - Кешування публічних даних (категорії, товари, варіанти, локації) із настроюваним TTL
  - Миттєва автоматична інвалідація кешу при модифікації меню (`/categories`, `/products`, `/variants`, `/option-groups`, `/locations`) та стоп-листа через PostgreSQL NOTIFY
  - Безпековий Hardening: Swagger UI та OpenAPI закриті у продакшені (доступні тільки при `API_DEBUG=true`), HSTS заголовок у Caddyfile (`max-age=31536000; includeSubDomains; preload`), Content-Security-Policy для фронтендів (поки «лише звіт», порушення приходять у `POST /api/csp-report`)
  - Автоматичні щоденні бекапи бази даних у cron щоночі о 03:00
  - Rate Limiting на базі Redis для захисту публічних ендпоінтів та захист від підбору PIN-кодів
  - Складені індекси для каталогу, замовлень та груп (`idx_orders_telegram_id_id_desc`, `idx_order_groups_loc_order_desc`)
  - Автономний наскрізний E2E візуальний аудит на базі Playwright Headless Chromium (`scripts/e2e_clickthrough_audit.py`) із фіксацією 16 скріншотів взаємодії
- **Безпека контейнерів та оркестрація (Docker):**
  - Запуск сервісів `api` та `bot` від непривілейованого системного користувача `appuser` (non-root)
  - Вбудований Docker Healthcheck для FastAPI (`/api/health`)
  - Коректна залежність запуску в `docker-compose.yml`: `bot` та `caddy` очікують стану `service_healthy` від `api`
- **Нативне медіа-сховище та двоконтурне автостискання фотографій:**
  - Клієнтська автокомпресія у веб-адмінці через HTML5 Canvas WebP (стискання фотографій з 15 МБ до ~150 КБ за <100мс перед завантаженням)
  - Серверна оптимізація через Pillow до 1200x1200px Retina WebP (LANCZOS, якість 84, підтримка HEIC/HEIF/PNG/JPG, ліміт 25 МБ)
  - Локальне збереження у томі `uploads_data` (`/app/uploads`) та універсальна роздача з довготривалим кешуванням через Caddy
  - Інтерактивний UI завантаження з прев'ю, зміною чи видаленням фото та швидкою кнопкою 📷 у каталозі
- **Бот:**
  - `/start` із кнопкою запуску Mini App та постійна Menu Button зліва від поля вводу
  - Верифікація контактного номера через відправку контакту
  - Захищений запуск від `appuser`

**Екрани Mini App:** онбординг, категорії, список товарів із секціями, картка товару,
кошик із розділенням закладу, чекаут, екран успішного замовлення, історія замовлень, профіль клієнта,
адмін-панель (замовлення, клієнти, персонал, адреси, аналітика, розсилки), контакти.
Нативна кнопка «Назад», тактильний відгук (Haptic), підтримка світлої й темної тем Telegram з адаптацією під фірмову палітру Urban (Bakery & Pizza) та шрифтами Playfair Display і Plus Jakarta Sans.

**Контроль доступу та безпека:**

- **Клієнтське меню та замовлення:** доступні **виключно** з додатку Telegram (iOS, Android, Desktop) або Telegram Web фрейму.
- **Адмін-панель (`/admin`):** доступна з десктопних браузерів за прямим посиланням (`https://nikiga-ax.duckdns.org/admin`). Будь-які неавторизовані запити до інших сторінок поза Telegram автоматично редиректяться в адмінку, а кнопки «До меню» в адмінці приховуються.
- **Захист API:** каталог (`/api/categories`, `/api/products`), заклади та довідник доставки публічні — їх читають сайти закладів без Telegram; персональні дані (профіль, кошик, замовлення) вимагають `initData`, токен клієнта або персоналу. Обхід кешу каталогу (`bypass_cache`) — лише з підписаним токеном персоналу.
- **Ролі персоналу:** адмін-панель (`/api/admin/*`) — лише `admin` і `manager` з токеном адмінки (`get_current_panel_staff`); токен POS (`s2.*`, вхід за PIN) працює тільки в `/api/pos/*`. Офіціант і касир бачать і змінюють лише свій заклад (`routers/pos/access.py`).
- **Вхід в адмінку через бота:** бот не схвалює вхід автоматично — показує пристрій та IP, що запросили вхід, і чекає кнопки «Так, це я» / «Це не я».
- **POS:** PIN перевіряється лише для обраного працівника, з блокуванням підбору на IP і на співробітника; публічний список персоналу без ролей; скасування чека погоджує керуючий своїм PIN на сервері.
- **Завантаження фото:** зберігаються лише файли, які Pillow розпізнав як зображення (конвертація у WebP), інакше 400.
- **Анонімні веб-замовлення:** не змінюють чужий акаунт і не надсилають людині повідомлень від бота — це лише для авторизованого власника номера.
- **Токени сесій:** адмінка (`v2.*`, 14 днів), сайт (`u2.*`, 30 днів), POS (`s2.*`, 7 днів) і відстеження замовлення (`ot2.*`, 30 днів) підписуються окремим `SECRET_KEY`, а не токеном бота. Номер версії в підписі (`managers.token_version` / `users.token_version`) дає «вийти на всіх пристроях» (`POST /api/admin/me/logout-all`, `POST /api/auth/logout-all`), а адміну — завершити сесії співробітника (`POST /api/admin/managers/{id}/revoke-sessions`, також при деактивації). Токен входу через бота видає API, бот ключа не знає. `initData` приймається 6 год (`INIT_DATA_MAX_AGE_SECONDS`).

**Заплановано:** Telegram Payments (Фаза 4) — див. [Development.md](Development.md).

---

## Архітектура

```text
Telegram client
      │
      ├── Bot (aiogram)  ──── polling ────► Telegram Bot API
      │      └── /start, Menu Button, надалі нотифікації
      │
      └── Mini App (WebView)
             │  HTTPS, заголовок X-Telegram-Init-Data
             ▼
          caddy ──── /        ─► статика React (SPA)
            │   └─── /api/    ─► FastAPI
            │                      │
            ▼                      ▼
          Redis                PostgreSQL
```

Окремої авторизації немає: кожен запит несе `initData`, бекенд перевіряє HMAC-підпис
на `BOT_TOKEN` і дістає з нього `telegram_id`.

### Стек

 Шар | Технології
--- | ---
 API | FastAPI, Pydantic v2, asyncpg
 Бот | aiogram 3
 Фронтенд | React 19 + TypeScript + Vite 8, TailwindCSS 4, TanStack Query, `@telegram-apps/sdk-react`
 Сховище | PostgreSQL, Redis
 Інфраструктура | Docker Compose, Caddy

---

## Структура

```text
api/          FastAPI — REST для Mini App, сайтів, POS і адмін-панелі (валідація initData, каталог, кошик, замовлення, кешування)
│   ├── src/routers/admin/   модульні підроутери адмін-панелі (каталог, замовлення, клієнти тощо)
│   ├── src/routers/pos/     POS: авторизація за PIN, меню, замовлення столів (пакет orders/: create, items, lifecycle), касові зміни
│   └── src/services/        бізнес-логіка (каталог, кошик, замовлення, бонуси, сповіщення)
bot/          aiogram — точка входу /start, нотифікації, модерація замовлень, розсилки
frontend/     React + TS + Vite — клієнтський Telegram Mini App (порт 5173)
web-admin/    автономна веб-панель адміністратора (порт 5178)
web-pos/      POS-портал для офіціантів і касирів (порт 5177); стан термінала — у src/hooks/ (кошик, гість і бонуси, меню, чеки)
web-shop/     універсальний шаблон сайту закладу; бренди у web-shop/brands/<назва> (pizza -> 5175, croissants -> 5174)
web-group/    портал мережі Urban Club (порт 5176)
web-shared/   спільний код сайтів (типи, утиліти, хуки); синхронізується `scripts/sync_web_shared.py`
demo/         образ демо-стенда (збірка всіх фронтендів за Caddy) і сид; запуск — `./scripts/demo.sh` (див. «Демо»)
contracts/    типи з OpenAPI-схеми API і перевірка, що ручні типи фронтендів з нею не розійшлися (див. contracts/README.md)
db/           SQL-міграції (4 зведені файли, див. db/migrations/README.md) та початковий сид каталогу
caddy/        Прод-образ: multi-stage збірка фронтенду + віддача статики + проксі /api
scripts/      Розгортання, бекапи, міграції, синхронізація web-shared, генерація типів з OpenAPI, E2E-аудит
```

---

## Швидкий старт

> Щоб лише подивитися, як усе працює, бота й БД налаштовувати не треба — див. [Демо](#демо).

### Передумови

- Docker і Docker Compose
- PostgreSQL (зовнішній — у compose не піднімається)
- Бот, створений у [@BotFather](https://t.me/BotFather), і його токен
- HTTPS-URL для Mini App — локально зручно через [ngrok](https://ngrok.com/)
  або Cloudflare Tunnel (BotFather не приймає `http://`)

### Налаштування

```bash
git clone https://github.com/Oleksandr-Nikiha/urban_app.git
cd urban_app

cp .env.example .env
$EDITOR .env          # DATABASE_URL, BOT_TOKEN, MINI_APP_URL
```

Застосувати схему й тестові дані:

```bash
# Застосувати міграції (db/migrations/, ідемпотентні; нові файли мають номер >= 0030):
python3 scripts/migrate.py
# або вручну:
# for f in $(ls db/migrations/*.sql | sort); do psql "$DATABASE_URL" -f "$f"; done

# Наповнити початковий каталог (Urban Pizza та Urban Bakery):
psql "$DATABASE_URL" -f db/seed/seed_catalog.sql
```

### Запуск

```bash
docker compose -f docker-compose.dev.yml up --build
```

Підіймаються `redis`, `api`, `bot`, `frontend`, `web-pos` та `web-admin`; сайти закладів і портал запускаються за профілями Compose (`COMPOSE_PROFILES=pizza,croissants,group` у `.env`).
API — на `http://localhost:8010` (Swagger на `/docs`), Mini App — на `http://localhost:5173`.

> Порт на хості — **8010**, а не 8000: 8000 часто зайнятий (у автора — portainer).
> Змінюється в `docker-compose.dev.yml` і `VITE_API_BASE_URL`.

`frontend/node_modules` лежить на хості (а не в анонімному томі) — інакше
IDE не бачить типів. Після зміни `package.json` достатньо перезапустити сервіс:

```bash
docker compose -f docker-compose.dev.yml restart frontend
```

### Змінні оточення

Змінна | Обов'язкова | Опис
--- | --- | ---
`APP_DOMAIN` | для проду | Публічний домен для Caddy (автоматичний SSL)
`POSTGRES_DB` | для проду | Назва бази даних PostgreSQL (типово `urban_app_db`)
`POSTGRES_USER` | для проду | Користувач PostgreSQL (типово `urban_user`)
`POSTGRES_PASSWORD` | для проду | Пароль до бази даних PostgreSQL
`DATABASE_URL` | так | DSN PostgreSQL, напр. `postgresql://user:pass@host:5432/urban_app_db`
`BOT_TOKEN` | так | Токен від BotFather; ним же валідується `initData`
`SECRET_KEY` | так для проду | Ключ підпису токенів сесій (≥ 32 символи, `openssl rand -hex 32`). Без нього API підписує токени `BOT_TOKEN` і попереджає в лозі; зміна ключа завершує всі сесії
`INIT_DATA_MAX_AGE_SECONDS` | ні | Скільки секунд після відкриття Mini App приймається `initData` (типово `21600` = 6 год)
`MINI_APP_URL` | так | HTTPS-URL Mini App для кнопки в боті
`BOT_USERNAME` | ні | Username бота без `@` (для посилань `startapp=order_<id>` у повідомленнях)
`UPLOADS_DIR` | ні | Каталог завантажених фото страв (типово `/app/uploads`)
`BRAND_NAME` | ні | Назва бізнесу/мережі в боті та повідомленнях (типово `Urban Bites`)
`LOYALTY_NAME` | ні | Назва бонусної програми (типово `URBAN CLUB`)
`DEFAULT_CITY` | ні | Місто за замовчуванням для адрес доставки (типово `Вишгород`)
`BRAND_VENUES` | ні | Заклади через кому для привітання в боті
`COMPOSE_PROFILES` | ні | Які сайти піднімати: `pizza`, `croissants`, `group` (без змінної жоден сайт закладу не стартує)
`MANAGER_CHAT_ID` | ні | ID чату/групи менеджерів у Telegram: туди надходять картки нових замовлень (із кнопками модерації), текст і кнопки оновлюються при зміні статусу. Бот має бути доданий у групу з правом писати
`REDIS_PASSWORD` | так | Пароль користувача `urban` у Redis (ACL у `docker-compose*.yml`); без нього compose не стартує. Згенеруйте `openssl rand -hex 24`
`REDIS_URL` | ні | URL підключення до Redis поза Docker; у compose api отримує `redis://urban:<REDIS_PASSWORD>@redis:6379/0`
`CATALOG_CACHE_ENABLED` | ні | Увімкнення кешування каталогу в Redis (типово `true`)
`CATALOG_CACHE_TTL` | ні | Час життя кешу публічного каталогу в секундах (типово `1800` = 30 хв)
`RATE_LIMIT_ENABLED` | ні | Захист публічних ендпоінтів від спаму через Redis (типово `true`)
`RATE_LIMIT_REQUESTS` | ні | Ліміт кількості запитів у вікні (типово `120`)
`RATE_LIMIT_WINDOW_SECONDS` | ні | Вікно підрахунку запитів у секундах (типово `60`)
`ORDER_LIMIT_WINDOW_SECONDS` | ні | Вікно лімітів на створення замовлень у секундах (типово `600`)
`ORDER_LIMIT_PER_IP` / `ORDER_LIMIT_PER_PHONE` | ні | Успішних замовлень без входу за вікно з одного IP / на один номер (типово `5` / `3`)
`ORDER_LIMIT_PER_USER` | ні | Успішних замовлень одного акаунта за вікно, сайт і Mini App разом (типово `10`)
`TURNSTILE_SITE_KEY` / `TURNSTILE_SECRET_KEY` | ні | Cloudflare Turnstile («Я не робот») на чекауті сайтів для замовлень без входу; порожній секрет — капча вимкнена. Увімкнувши, додайте `https://challenges.cloudflare.com` у `script-src` і `frame-src` CSP
`CORS_ORIGINS` | ні | Origins через кому; типово Vite на `:5173` або прод-домен
`API_DEBUG` | ні | Режим налагодження (типово `false`)
`VITE_API_BASE_URL` | ні | Базовий URL API для фронтенду (типово `/api`)
`VITE_PUBLIC_HOST` | ні | Публічний хост/домен тунелю для `allowedHosts` у Vite dev-сервері
`VITE_DEV_INIT_DATA` | ні | Підписаний тестовий `initData` для розробки у браузері поза Telegram

---

### 🚀 Розгортання та міграція у Production (Standalone)

Для розгортання застосунку в окремому прод-середовищі (VPS / виділений сервер) реалізовано автономний стек `docker-compose.yml`, який піднімає:

- **`postgres`** (PostgreSQL 16 з persistent томом `postgres_data`)
- **`redis`** (кешування каталогу та rate limiting)
- **`migrator`** (транзакційний автораннер міграцій `schema_migrations`)
- **`api`** (FastAPI від не-root `appuser` з healthcheck)
- **`bot`** (aiogram-бот)
- **`caddy`** (зворотний проксі, роздача React SPA та автоматичний HTTPS/TLS на портах 80 і 443)

#### Швидкий сценарій міграції з dev на новий прод-сервер

1. **Експорт даних з dev-середовища:**

   ```bash
   ./scripts/export_dev_data.sh
   # Створює архів exports/urban_prod_migration_YYYYMMDD_HHMMSS.tar.gz (дамп БД + фотографії)
   ```

2. **Передача на прод-сервер:**

   ```bash
   scp exports/urban_prod_migration_*.tar.gz user@your-prod-server:/home/user/urban_app/
   ```

3. **Ініціалізація та запуск на прод-сервері:**

   ```bash
   cp .env.prod.example .env
   # Заповніть реальні значення APP_DOMAIN, POSTGRES_PASSWORD, BOT_TOKEN, MANAGER_CHAT_ID

   # Імпорт дампу БД та синхронізація медіа-файлів:
   ./scripts/import_prod_data.sh urban_prod_migration_*.tar.gz

   # Призначення вашого акаунта адміністратором (для входу в /admin):
   python3 scripts/create_admin.py <TELEGRAM_ID> "Ім'я"

   # Збірка та запуск прод-стеку:
   ./scripts/deploy_prod.sh
   ```

4. **Автоматичні щоденні бекапи БД (cron):**

   ```bash
   # Додати в crontab (crontab -e):
   0 3 * * * /home/user/urban_app/scripts/backup_prod_db.sh >> /var/log/urban_backup.log 2>&1
   ```

   Дамп лежить у `backups/` на тому ж диску, що й сервер. Щоб мати копію на іншому
   диску, додайте в `.env` `BACKUP_MIRROR_DIR=/шлях/до/каталогу` — скрипт скопіює туди
   кожен дамп і сам видалятиме копії старші за 14 днів.

5. **Моніторинг із сповіщеннями в Telegram (cron):**

   ```bash
   # Додати в crontab (crontab -e):
   */5 * * * * /home/user/urban_app/scripts/healthcheck_alert.sh >> /var/log/urban_health.log 2>&1
   ```

   Скрипт перевіряє `/api/health/ready` (API, БД, Redis) і Mini App за адресою з `MINI_APP_URL`.
   Якщо перевірка не проходить два запуски поспіль, бот надсилає в чат `ALERT_CHAT_ID`
   (або `MANAGER_CHAT_ID`) одне повідомлення про збій, а після відновлення — одне про відновлення.
   Працює на тому ж сервері, тож не бачить вимкнення електрики чи інтернету.
   Перевірити, що сповіщення доходять: `scripts/healthcheck_alert.sh --test`.

---

## API

Метод | Шлях | Auth | Опис
--- | --- | :---: | ---
GET | `/api/health` | — | healthcheck (без звернення до БД)
POST | `/api/register` | ✓ | створити/оновити профіль
GET | `/api/me` | ✓ | профіль поточного користувача
PATCH | `/api/me` | ✓ | оновити ім'я, прізвище, адресу (у т.ч. структуровану); заданий телефон не змінюється
GET | `/api/me/bonuses/history` | ✓ | історія бонусних операцій
GET | `/api/categories` | — | дерево категорій обох закладів (кешується, обхід: `?bypass_cache=true`)
GET | `/api/categories/{id}/products` | — | товари категорії **та її підкатегорій** (кешується)
GET | `/api/products/{id}` | — | картка товару: варіанти + групи опцій (кешується)
GET | `/api/locations` | — | контакти закладів (кешується)
GET | `/api/delivery/cities`, `/api/delivery/addresses` | — | міста та активні адреси доставки для автокомпліту
GET | `/api/cart` | ✓ | вміст кошика
POST | `/api/cart/items` | ✓ | додати позицію
PATCH | `/api/cart/items/{id}` | ✓ | змінити кількість (з ревалідацією опцій)
DELETE | `/api/cart/items/{id}` | ✓ | видалити позицію
DELETE | `/api/cart` | ✓ | очистити кошик
POST | `/api/orders` | ✓ | створити замовлення з кошика (окремо за закладом)
GET | `/api/orders` | ✓ | список минулих замовлень поточного користувача
GET | `/api/orders/{id}` | ✓ | деталі замовлення
POST | `/api/orders/{id}/cancel` | ✓ | скасувати замовлення, поки воно очікує підтвердження
POST | `/api/orders/{id}/repeat` | ✓ | повторити замовлення в кошик
POST | `/api/orders/web` | — | замовлення з сайту закладу (гість або авторизований клієнт); ліміти успішних замовлень на IP, номер чи акаунт, капча Turnstile для гостя, якщо увімкнена
GET | `/api/orders/web/captcha` | — | ключ сайту Turnstile для чекауту (`site_key: null` — капча вимкнена)
GET | `/api/orders/web/history`, `/api/orders/web/{id}` | веб | історія та деталі веб-замовлень
POST | `/api/auth/telegram-widget` | — | вхід на сайті через Telegram Login Widget (номер не підтверджує — це робить бот)
GET/POST | `/api/auth/web-profile` | веб | профіль веб-клієнта
GET | `/api/auth/bonuses/history` | веб | історія бонусів веб-клієнта
POST | `/api/admin/auth/session`, `/telegram-widget`, `/telegram-webapp` | — | вхід персоналу в адмін-панель (QR-сесія, Login Widget, WebApp)
GET | `/api/admin/auth/session/{id}` | — | статус сесії входу
POST | `/api/csp-report` | — | приймач звітів CSP від браузера: пише порушення в лог, завжди `204`, власний ліміт запитів на IP
GET | `/api/admin/me` | ✓ | профіль та роль співробітника
GET/POST/PATCH/DELETE | `/api/admin/managers` | ✓ | керування персоналом: ролі (admin, manager, waiter, cashier, courier), прив'язка до закладів
POST | `/api/admin/managers/{id}/pin` | ✓ | новий випадковий PIN для POS (показується один раз, завершує сесії працівника; лише admin)
GET/POST/PATCH/DELETE | `/api/admin/categories` | ✓ | категорії та підкатегорії
GET/POST/PATCH/DELETE | `/api/admin/products` (+ `bulk/availability`, `bulk/option-groups`, `toggle-availability`) | ✓ | страви, масові дії, стоп-лист
POST/PATCH/DELETE | `/api/admin/products/{id}/variants`, `/api/admin/variants/{id}` | ✓ | розміри та варіанти цін
GET/POST/PATCH/DELETE | `/api/admin/option-groups` (+ `/items`, прив'язка до страв) | ✓ | групи опцій
GET/PATCH | `/api/admin/locations/delivery`, `/api/admin/locations/{id}/delivery` | ✓ | налаштування і години доставки закладу
GET | `/api/admin/orders`, `/api/admin/orders/{id}` | ✓ | список та деталі замовлень
PATCH | `/api/admin/orders/{id}/status` | ✓ | швидка зміна статусу (бонуси, оновлення повідомлення в групі менеджерів)
PUT | `/api/admin/orders/{id}` | ✓ | редагування замовлення: склад, опції, час, адреса, контакти, статус; оновлює групу менеджерів і сповіщає клієнта про зміни
POST | `/api/admin/orders/{id}/notify` | ✓ | повторно надіслати клієнту оновлений чек
GET/PATCH/DELETE | `/api/admin/users` (+ `bonus-history`) | ✓ | клієнти: пошук, блокування, нотатки, видалення
GET | `/api/admin/bonuses/analytics` | ✓ | аналітика бонусної програми
GET/POST/PATCH/DELETE | `/api/admin/delivery/addresses` | ✓ | довідник адрес доставки
POST | `/api/admin/catalog/cache/clear` | ✓ | примусове очищення кешу каталогу
POST | `/api/admin/upload` | ✓ | завантаження та оптимізація фото страв
GET | `/api/admin/analytics/summary`, `/analytics/top-products` | ✓ | виторг, замовлення, середній чек, топ страв
GET/POST | `/api/admin/broadcasts` (+ `/recipients-count`) | ✓ | маркетингові розсилки
GET/POST/PATCH/DELETE | `/api/pos/*` | персонал | POS: `/staff`, `/auth/pin`, `/menu`, `/customer`, `/orders` (+ `close-table`, `cancel`, позиції), `/shifts` (open, cash-op, close)

Позначені ✓ потребують `X-Telegram-Init-Data` (клієнтські ендпоінти) або токена персоналу `X-Admin-Token` (адмін/POS); «веб» — токен веб-клієнта; без нього або
з невалідним підписом — `401`. Публічні GET-запити каталогу підтримують заголовок
`X-Bypass-Cache: true` або query-параметр `?bypass_cache=true` для отримання даних напряму з БД.

### Тестування API без Telegram

Згенерувати валідний підписаний `initData`:

```bash
python3 scripts/generate_test_init_data.py "$BOT_TOKEN"
```

API приймає рядок `INIT_DATA_MAX_AGE_SECONDS` після `auth_date`: типово **6 годин**
(для локальної розробки можна задати в `.env` `INIT_DATA_MAX_AGE_SECONDS=86400`).
Коли протухне, фронтенд почне отримувати `401` —
оновити разом із перезапуском контейнера можна одною командою:

```bash
./scripts/refresh_dev_init_data.sh
```

Далі є два шляхи.

**Swagger.** Відкрити `http://localhost:8010/docs` → **Authorize** → вставити рядок.
Він застосується до всіх захищених ендпоінтів одразу.

**curl.** Зручно покласти рядок у змінну — він дійсний `INIT_DATA_MAX_AGE_SECONDS`:

```bash
export INIT_DATA=$(python3 scripts/generate_test_init_data.py "$BOT_TOKEN" | tail -2 | head -1)

curl -s -H "X-Telegram-Init-Data: $INIT_DATA" localhost:8010/api/me | jq

curl -s -X POST localhost:8010/api/cart/items \
  -H "X-Telegram-Init-Data: $INIT_DATA" -H 'Content-Type: application/json' \
  -d '{"variant_id":1,"qty":2,"options":[]}' | jq
```

Товар із обовʼязковими опціями без них не додасться — бекенд віддасть `400`
і напише, якої групи бракує:

```bash
curl -s -X POST localhost:8010/api/cart/items \
  -H "X-Telegram-Init-Data: $INIT_DATA" -H 'Content-Type: application/json' \
  -d '{"variant_id":162,"qty":1,"options":[{"group_id":2,"variant_id":194},
                                           {"group_id":3,"variant_id":180}]}' | jq
```

Тестовий користувач — `telegram_id=111111111`, зашитий у самому скрипті.
Підставте туди свій справжній id, якщо хочете бачити себе в БД після `/register`.

Без заголовка або з невалідним підписом захищені ендпоінти віддають `401`.

### Перевірки

Те саме, що ганяє CI:

```bash
ruff check api bot e2e                                # лінт (конфіг — ruff.toml)
python -m compileall -q api/src bot/src
mypy                                                  # типи Python в api/src (конфіг — mypy.ini)
python scripts/sync_web_shared.py --check             # сайти синхронізовані з web-shared
./scripts/generate_api_types.sh                       # контракт API ↔ фронтенди: OpenAPI → TypeScript → tsc (contracts/README.md)
pytest                                                # запуск 437 автотестів (pytest.ini)
pytest e2e                                            # наскрізні тести (потрібен стенд, див. e2e/README.md)
docker compose -f docker-compose.dev.yml config -q    # валідність compose
./scripts/demo.sh && ./scripts/demo.sh check          # демо-стенд піднімається й наповнений (у CI — джоб «Демо-стенд»)
docker run --rm -v "$PWD/caddy/Caddyfile:/etc/caddy/Caddyfile:ro" \
  caddy:2-alpine caddy validate --adapter caddyfile --config /etc/caddy/Caddyfile # синтаксис caddy
```

Фронтенд (кожен додаток окремо: `frontend`, `web-admin`, `web-pos`, `web-group`, `web-shop`):

```bash
cd frontend && npm ci && npx tsc --noEmit && npx vite build
```

CI додатково збирає образи `api`, `bot` і `caddy` (останній разом із фронтендом)
та перевіряє, що в репозиторій не потрапив `.env`, схожий на справжній `BOT_TOKEN`
чи підписаний `initData`.

---

## Деплой

```bash
docker compose up -d --build
```

Стек: `caddy` (порт 80), `api`, `bot`, `redis`. Фронтенд збирається всередині
образу caddy на етапі build.

За замовчуванням Caddy слухає порт 80 (HTTP) або автоматично керує TLS при
вказанні домену через змінну `APP_DOMAIN` (див. [caddy/Caddyfile](caddy/Caddyfile)).

### Публікація для Telegram

Telegram відкриває Mini App лише за HTTPS-URL. Потрібні домен і сертифікат;
далі reverse-proxy на хості віддає застосунок і API з одного origin:

```caddy
handle /api/* {
    reverse_proxy 127.0.0.1:8010
}
handle {
    root * /var/www/urban-app
    try_files {path} /index.html
    file_server
}
```

Усі фронтенди збираються й розкладаються одним скриптом (збірка йде в запущених
dev-контейнерах, бо Node на хості немає):

```bash
./scripts/deploy_frontend.sh              # усі: app cafe restaurants group pos admin
./scripts/deploy_frontend.sh pos admin    # лише вибрані
```

| Застосунок | Джерело | Каталог | URL |
|---|---|---|---|
| `app` | `frontend` | `/var/www/urban-bites/app` | `/urban-bites/app/` |
| `cafe` | `web-shop`, `BRAND=croissants` | `/var/www/urban-bites/cafe` | `/urban-bites/cafe/` |
| `restaurants` | `web-shop`, `BRAND=pizza` | `/var/www/urban-bites/restaurants` | `/urban-bites/restaurants/` |
| `group` | `web-group` | `/var/www/urban-bites/group` | `/urban-bites/` |
| `pos` | `web-pos` | `/var/www/urban-bites/pos` | `/urban-bites/pos/` |
| `admin` | `web-admin` | `/var/www/urban-bites/admin` | `/urban-bites/admin/` |

Скрипт перевіряє бандл на `BOT_TOKEN` та `initData`, ставить SELinux-контекст
`httpd_sys_content_t`. Caddy віддає каталоги через `file_server` (сніпет `urban_spa`:
`/assets/*` кешуються назавжди, `index.html` — `no-cache`). **Зміни у фронтенді
з'являються на публічному домені лише після запуску скрипта** — dev-сервери
(`127.0.0.1:5173–5178`) лишаються тільки для розробки.

**Dev-сервер Vite назовні виставляти не можна.** Він віддає вихідні тексти
з уже підставленими значеннями `VITE_*`-змінних, а серед них `VITE_DEV_INIT_DATA` —
підписаний `initData`, тобто валідні облікові дані до захищеного API.
Тому в dev-compose порт прив'язаний до `127.0.0.1`.

`X-Frame-Options` не виставляти: Telegram Desktop відкриває Mini App в iframe.

**Content-Security-Policy.** Сніпет `urban_spa` віддає `Content-Security-Policy-Report-Only`
з `report-uri` на `/urban-bites/api/csp-report`: браузер нічого не блокує, а кожне
порушення потрапляє в лог API рядком `CSP report: …` (`docker compose logs api | grep CSP`).
Коли звітів не лишиться, заголовок перейменовують на `Content-Security-Policy`.
Щоб політика лишалася строгою (`script-src 'self' https://telegram.org`, без `'unsafe-inline'`
і `'unsafe-eval'`), у фронтендах немає inline-скриптів і `eval`: тема Mini App —
у `frontend/public/theme-boot.js`, Telegram Login Widget працює в режимі `data-auth-url`
(дані входу приходять у фрагменті адреси `#tgauth…`, а не через `data-onauth`, який
віджет виконує через `eval`), QR-код входу в адмінку малюється в браузері (`qrcode.react`).
Нові зовнішні джерела (скрипти, API, шрифти) треба додавати в політику.

У `.env` вказати `MINI_APP_URL`, `VITE_PUBLIC_HOST` (домен потрібен Vite
для `allowedHosts`) і додати домен у `CORS_ORIGINS`. Після зміни `MINI_APP_URL`
перестворити контейнер бота — він виставляє Menu Button на старті:

```bash
docker compose -f docker-compose.dev.yml up -d --force-recreate bot
```

---

## Roadmap

Фаза | Обсяг | Стан
--- | --- | ---
1 | MVP: реєстрація, каталог, кошик, контакти | ✅ готово
2 | Оформлення замовлення, фізична оплата, модерація в боті, профіль | ✅ готово
3 | Історія замовлень, повтор у клік | ✅ готово
4 | Telegram Payments (онлайн-оплата) | ⏸️ відкладено
5 | Адмін-панель, аналітика, маркетингові розсилки, Redis-кешування | ✅ готово
6 | Сайти закладів (`web-shop`), портал `web-group`, POS-портал (`web-pos`), кабінет клієнта та бонуси | ✅ готово
7 | Рефакторинг фронтенд-екосистеми, `web-shared`, зведення міграцій | ✅ готово

Деталі — у [Development.md](Development.md).

---

## Внесок

PR вітаються — див. [CONTRIBUTING.md](CONTRIBUTING.md).

## Безпека

Ніколи не комітьте `.env`: він містить `BOT_TOKEN`, яким підписується `initData`,
`SECRET_KEY`, яким підписуються сесії, і креденшели БД. Файл занесений у `.gitignore` та `.dockerignore`.
Якщо токен бота витік — відкличте його через `/revoke` у BotFather. Якщо витік `SECRET_KEY` —
згенеруйте новий: усі сесії завершаться, і всім доведеться увійти заново.

**Redis.** Порт на хост не публікується, а сам Redis стоїть у внутрішній мережі `redis_net`, яку
бачить лише `api` (бот і Vite-контейнери доступу не мають). Користувач `default` вимкнено;
застосунок ходить під `urban` з паролем `REDIS_PASSWORD` і тільки з тими командами, які
використовує (`get`, `set`, `del`, `scan`, `incr`/`incrby`, `decr`/`decrby`, `expire`, `ttl`,
`ping`, `info`): `FLUSHALL`, `CONFIG`, `KEYS`, `SHUTDOWN` заборонені. Для налагодження:
`docker exec -it urban_app-redis-1 redis-cli --user urban` (пароль уже в оточенні контейнера).
Нова команда в коді вимагає рядка в ACL обох compose-файлів — це перевіряє `test_redis_compose_acl.py`.
Якщо Redis недоступний або пароль хибний, застосунок не падає, але кеш і ліміти запитів та
замовлень тихо вимикаються: після змін перевіряйте, що в Redis з'являються ключі `rl:*`.

## Ліцензія

[PolyForm Noncommercial 1.0.0](LICENSE) © 2026 Oleksandr Nikiha

Код можна копіювати, вивчати, змінювати й поширювати з некомерційною метою, зберігаючи ліцензію та
позначку про авторство. Продавати його чи використовувати для заробітку можна лише за окремою письмовою
згодою автора. Сторонні бібліотеки й шрифти мають власні ліцензії.
