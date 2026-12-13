"""
Наскрізні (e2e) тести: реальні міграції + сид у PostgreSQL, реальний API (uvicorn),
зібраний сайт закладу (web-shop, бренд pizza) і справжній браузер Chromium.

Запуск описано в e2e/README.md; у CI це job «E2E». Адреси задаються змінними:
    E2E_API_URL   — корінь API разом із /api       (типово http://127.0.0.1:8000/api)
    E2E_SHOP_URL  — адреса зібраного web-shop      (типово http://127.0.0.1:4175/urban-bites/restaurants/)
    E2E_ADMIN_URL — адреса зібраної web-admin      (типово http://127.0.0.1:4178/urban-bites/admin/)
    E2E_POS_URL   — адреса зібраної web-pos        (типово http://127.0.0.1:4177/urban-bites/pos/)
    E2E_DATABASE_URL (або DATABASE_URL) — база, куди тести сідають персонал для адмінки та POS;
                    ім'я бази МАЄ містити «e2e», інакше тести відмовляться запускатися
    BOT_TOKEN     — той самий токен бота, з яким запущено API (для підпису вікна Telegram Login)
"""

import asyncio
import hashlib
import hmac
import json
import os
import re
import sys
import time
import uuid
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import urlencode, urlparse

import asyncpg
import httpx
import pytest
from playwright.sync_api import Browser, BrowserContext, Page, Route, expect, sync_playwright

API_URL = os.environ.get("E2E_API_URL", "http://127.0.0.1:8000/api").rstrip("/")
SHOP_URL = os.environ.get("E2E_SHOP_URL", "http://127.0.0.1:4175/urban-bites/restaurants/")
ADMIN_URL = os.environ.get("E2E_ADMIN_URL", "http://127.0.0.1:4178/urban-bites/admin/")
POS_URL = os.environ.get("E2E_POS_URL", "http://127.0.0.1:4177/urban-bites/pos/")
DATABASE_URL = os.environ.get("E2E_DATABASE_URL") or os.environ.get("DATABASE_URL", "")
BOT_TOKEN = os.environ.get("BOT_TOKEN", "123456:e2e-test-token")
LOCATION_ID = 1  # Urban Pizza & Sushi — заклад бренду pizza

# Тестовий персонал, якого сідають у БД (telegram_id з великим запасом від справжніх)
ADMIN_TELEGRAM_ID = 900_000_001
WAITER_TELEGRAM_ID = 900_000_002
WAITER_NAME = "E2E Офіціант"
WAITER_PIN = "4321"

# Фронтенд у продакшні звертається до /urban-bites/api/..., який Caddy проксує на /api/...
FRONT_API_PREFIX = re.compile(r"^.*?/urban-bites/api")

ARTIFACTS_DIR = Path(__file__).resolve().parent / "artifacts"


def unique_phone() -> str:
    """Унікальний номер на кожен виклик, щоб ліміти замовлень не заважали тестам."""
    return "+38050" + f"{uuid.uuid4().int % 10_000_000:07d}"


def order_payload(simple_product: dict, phone: str | None = None, qty: int = 1) -> dict:
    """Тіло гостьового замовлення на самовивіз для POST /orders/web."""
    return {
        "location_id": LOCATION_ID,
        "fulfillment_type": "pickup",
        "contact_name": "E2E Тест",
        "contact_phone": phone or unique_phone(),
        "payment_method": "cash",
        "source": "web_pizza",
        "items": [{"variant_id": simple_product["variant_id"], "qty": qty}],
    }


@pytest.hookimpl(wrapper=True)
def pytest_runtest_makereport(item, call):
    """Зберігає результат фази в item, щоб фікстура page знала, чи тест упав."""
    report = yield
    setattr(item, f"rep_{report.when}", report)
    return report


@pytest.fixture(scope="session")
def api() -> Iterator[httpx.Client]:
    with httpx.Client(base_url=API_URL, timeout=15) as client:
        yield client


@pytest.fixture(scope="session")
def simple_product(api: httpx.Client) -> dict:
    """Товар закладу з одним варіантом і без обов'язкових груп опцій — для простого замовлення."""
    categories = api.get("/categories", params={"location_id": LOCATION_ID}).json()
    for category in categories:
        if category.get("parent_id") is None:
            continue
        for item in api.get(f"/categories/{category['id']}/products").json():
            detail = api.get(f"/products/{item['id']}").json()
            if not detail["option_groups"] and len(detail["variants"]) == 1:
                variant = detail["variants"][0]
                return {
                    "name": detail["name"],
                    "variant_id": variant["id"],
                    "price": variant["price"],
                }
    pytest.fail("У сиді немає простого товару без опцій")


@pytest.fixture(scope="session")
def browser() -> Iterator[Browser]:
    with sync_playwright() as p:
        # Усе, крім локального стенду (шрифти, картинки з чужих сайтів, віджети), «не існує»:
        # результат не залежить від інтернету, а помилки мережі виникають миттєво в самому браузері.
        instance = p.chromium.launch(args=["--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1"])
        yield instance
        instance.close()


@pytest.fixture
def context(browser: Browser) -> Iterator[BrowserContext]:
    ctx = browser.new_context(viewport={"width": 1280, "height": 900}, locale="uk-UA")

    def proxy_api(route: Route) -> None:
        target = FRONT_API_PREFIX.sub(API_URL, route.request.url)
        route.fulfill(response=route.fetch(url=target))

    ctx.route(re.compile(r".*/urban-bites/api/.*"), proxy_api)
    yield ctx
    # Сторінка могла ще мати запит у польоті (наприклад, QR-сесія на екрані входу): без цього
    # обробник маршруту падає з «Request context disposed» і псує наступний тест
    ctx.unroute_all(behavior="ignoreErrors")
    ctx.close()


@pytest.fixture
def page(context: BrowserContext, request: pytest.FixtureRequest) -> Iterator[Page]:
    page = context.new_page()
    page_errors: list[str] = []
    page.on("pageerror", lambda exc: page_errors.append(str(exc)))
    yield page
    failed = getattr(request.node, "rep_call", None) is not None and request.node.rep_call.failed
    if failed:
        ARTIFACTS_DIR.mkdir(exist_ok=True)
        page.screenshot(path=str(ARTIFACTS_DIR / f"{request.node.name}.png"), full_page=True)
    assert not page_errors, f"Необроблені помилки JS на сторінці: {page_errors}"


# --- Персонал: адмінка та POS -------------------------------------------------------------------


def _assert_database_is_e2e() -> None:
    """Сід персоналу пише в БД, тож ніколи не підпускаємо його до справжньої бази."""
    name = urlparse(DATABASE_URL).path.lstrip("/")
    if "e2e" not in name:
        pytest.exit(
            "Тести адмінки та POS сідають персонал у БД. Задайте E2E_DATABASE_URL (або DATABASE_URL) "
            f"на базу з «e2e» в імені, зараз: «{name or 'не задано'}».",
            returncode=2,
        )


async def _seed_staff() -> None:
    # Хеш PIN рахує той самий код, що перевіряє його в API
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "api"))
    from src.auth.password import hash_password

    conn = await asyncpg.connect(DATABASE_URL)
    try:
        for telegram_id, name, phone in (
            (ADMIN_TELEGRAM_ID, "E2E Адмін", "+380500000001"),
            (WAITER_TELEGRAM_ID, WAITER_NAME, "+380500000002"),
        ):
            await conn.execute(
                """
                INSERT INTO users (telegram_id, full_name, phone, delivery_address)
                VALUES ($1, $2, $3, '-')
                ON CONFLICT (telegram_id) DO UPDATE SET full_name = EXCLUDED.full_name
                """,
                telegram_id,
                name,
                phone,
            )
        await conn.execute(
            """
            INSERT INTO managers (telegram_id, role, location_id, is_active)
            VALUES ($1, 'admin', NULL, true)
            ON CONFLICT (telegram_id) DO UPDATE SET role = 'admin', is_active = true
            """,
            ADMIN_TELEGRAM_ID,
        )
        await conn.execute(
            """
            INSERT INTO managers (telegram_id, role, location_id, is_active, pin_code, staff_name)
            VALUES ($1, 'waiter', $2, true, $3, $4)
            ON CONFLICT (telegram_id) DO UPDATE
                SET role = 'waiter', location_id = EXCLUDED.location_id, is_active = true,
                    pin_code = EXCLUDED.pin_code, staff_name = EXCLUDED.staff_name
            """,
            WAITER_TELEGRAM_ID,
            LOCATION_ID,
            hash_password(WAITER_PIN),
            WAITER_NAME,
        )
    finally:
        await conn.close()


@pytest.fixture(scope="session")
def seeded_staff() -> None:
    """Адмін і офіціант з PIN у БД (бота, який створює персонал у проді, тут немає)."""
    _assert_database_is_e2e()
    # sync_playwright тримає в основному потоці свій цикл подій, тож asyncpg працює в окремому потоці
    with ThreadPoolExecutor(max_workers=1) as pool:
        pool.submit(asyncio.run, _seed_staff()).result()


def _telegram_widget_payload(telegram_id: int) -> dict:
    """Підписане вікно Telegram Login Widget — так, як його підписує сам Telegram."""
    data: dict = {"id": telegram_id, "first_name": "E2E", "auth_date": int(time.time())}
    check_string = "\n".join(f"{key}={data[key]}" for key in sorted(data))
    secret = hashlib.sha256(BOT_TOKEN.encode()).digest()
    data["hash"] = hmac.new(secret, check_string.encode(), hashlib.sha256).hexdigest()
    return data


@pytest.fixture(scope="session")
def admin_token(api: httpx.Client, seeded_staff: None) -> str:
    """Справжній токен адміна, виданий API через вхід Telegram Login Widget."""
    response = api.post("/admin/auth/telegram-widget", json=_telegram_widget_payload(ADMIN_TELEGRAM_ID))
    assert response.status_code == 200, response.text
    return response.json()["token"]


@pytest.fixture(scope="session")
def admin_headers(admin_token: str) -> dict[str, str]:
    return {"X-Admin-Token": admin_token}


@pytest.fixture
def admin_page(context: BrowserContext, page: Page, admin_token: str) -> Page:
    """Сторінка, у якої адмінка вже «залогінена»: токен лежить у localStorage до завантаження застосунку."""
    context.add_init_script(f"localStorage.setItem('urban_admin_token', {json.dumps(admin_token)});")
    return page


async def _insert_staff(role: str, name: str, pin: str | None, location_id: int | None) -> int:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "api"))
    from src.auth.password import hash_password

    conn = await asyncpg.connect(DATABASE_URL)
    try:
        return await conn.fetchval(
            """
            INSERT INTO managers (role, location_id, is_active, pin_code, staff_name)
            VALUES ($1, $2, true, $3, $4)
            RETURNING id
            """,
            role,
            location_id,
            hash_password(pin) if pin else None,
            name,
        )
    finally:
        await conn.close()


@pytest.fixture
def create_staff(seeded_staff: None):
    """Фабрика окремих співробітників (без Telegram, вхід за PIN): кожен тест змінює лише своїх людей."""

    def make(role: str = "waiter", pin: str | None = "7391", location_id: int | None = LOCATION_ID) -> dict:
        name = f"E2E Стажер {uuid.uuid4().hex[:6]}"
        with ThreadPoolExecutor(max_workers=1) as pool:
            staff_id = pool.submit(asyncio.run, _insert_staff(role, name, pin, location_id)).result()
        return {"id": staff_id, "name": name, "pin": pin}

    return make


def pos_open_pin_screen(page: Page, name: str = WAITER_NAME) -> None:
    """Відкриває POS і вибирає працівника на екрані входу (PIN ще не введено)."""
    page.goto(POS_URL)
    page.get_by_role("button", name=name).click()


def pos_type_pin(page: Page, pin: str = WAITER_PIN) -> None:
    # Цифри є і в самому терміналі (номери столів), тож шукаємо лише на клавіатурі екрана входу
    keypad = page.locator("div.grid-cols-3")
    for digit in pin:
        keypad.get_by_role("button", name=digit, exact=True).click()


def pos_login(page: Page, name: str = WAITER_NAME, pin: str = WAITER_PIN) -> None:
    """Повний вхід у POS за PIN; готовність видно по кнопці блокування (є на будь-якій ширині екрана)."""
    pos_open_pin_screen(page, name)
    pos_type_pin(page, pin)
    expect(page.get_by_title("Заблокувати термінал")).to_be_visible()


def pos_headers(api: httpx.Client, staff_id: int, pin: str) -> dict[str, str]:
    """Заголовки справжнього POS-токена: так «інший пристрій» працює з тим самим API, що й термінал."""
    response = api.post("/pos/auth/pin", json={"pin": pin, "staff_id": staff_id})
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['token']}"}


async def _insert_manager(telegram_id: int, role: str, location_id: int | None, phone: str) -> None:
    conn = await asyncpg.connect(DATABASE_URL)
    try:
        await conn.execute(
            """
            INSERT INTO users (telegram_id, full_name, phone, delivery_address)
            VALUES ($1, $2, $3, '-')
            ON CONFLICT (telegram_id) DO NOTHING
            """,
            telegram_id,
            f"E2E Менеджер {telegram_id}",
            phone,
        )
        await conn.execute(
            "INSERT INTO managers (telegram_id, role, location_id, is_active) VALUES ($1, $2, $3, true)",
            telegram_id,
            role,
            location_id,
        )
    finally:
        await conn.close()


@pytest.fixture
def create_manager(api: httpx.Client, seeded_staff: None):
    """Фабрика менеджерів закладу із справжнім токеном адмінки (вхід через Telegram Login Widget)."""

    def make(location_id: int | None, role: str = "manager") -> dict:
        telegram_id = 800_000_000 + uuid.uuid4().int % 90_000_000
        with ThreadPoolExecutor(max_workers=1) as pool:
            pool.submit(asyncio.run, _insert_manager(telegram_id, role, location_id, unique_phone())).result()
        response = api.post("/admin/auth/telegram-widget", json=_telegram_widget_payload(telegram_id))
        assert response.status_code == 200, response.text
        return {"telegram_id": telegram_id, "headers": {"X-Admin-Token": response.json()["token"]}}

    return make


async def _insert_order(
    status: str, fulfillment_type: str, payment_method: str, total: float, days_ago: int, location_id: int
) -> int:
    """Замовлення напряму в БД: через API не можна задати дату в минулому чи статус «скасовано»."""
    conn = await asyncpg.connect(DATABASE_URL)
    try:
        async with conn.transaction():
            order_id = await conn.fetchval(
                """
                INSERT INTO orders (source, status, fulfillment_type, contact_name, contact_phone,
                                    payment_method, total_price, created_at, updated_at)
                VALUES ('pos', $1, $2, 'E2E аналітика', 'POS', $3, $4,
                        now() - make_interval(days => $5), now() - make_interval(days => $5))
                RETURNING id
                """,
                status,
                fulfillment_type,
                payment_method,
                total,
                days_ago,
            )
            await conn.execute(
                """
                INSERT INTO order_groups (order_id, location_id, status, subtotal, created_at)
                VALUES ($1, $2, $3, $4, now() - make_interval(days => $5))
                """,
                order_id,
                location_id,
                "cancelled" if status in ("cancelled", "rejected") else "ready",
                total,
                days_ago,
            )
            return order_id
    finally:
        await conn.close()


@pytest.fixture
def insert_order(seeded_staff: None):
    """Фабрика замовлень із довільним статусом і віком (для аналітики); база тестова, чистити не потрібно."""

    def make(
        status: str = "completed",
        fulfillment_type: str = "pickup",
        payment_method: str = "cash",
        total: float = 100,
        days_ago: int = 0,
        location_id: int = LOCATION_ID,
    ) -> int:
        with ThreadPoolExecutor(max_workers=1) as pool:
            return pool.submit(
                asyncio.run,
                _insert_order(status, fulfillment_type, payment_method, total, days_ago, location_id),
            ).result()

    return make


async def _insert_user(name: str, phone: str, telegram_id: int | None, bonus_balance: int) -> int:
    conn = await asyncpg.connect(DATABASE_URL)
    try:
        return await conn.fetchval(
            """
            INSERT INTO users (telegram_id, full_name, phone, delivery_address, bonus_balance)
            VALUES ($1, $2, $3, '-', $4)
            RETURNING id
            """,
            telegram_id,
            name,
            phone,
            bonus_balance,
        )
    finally:
        await conn.close()


@pytest.fixture
def create_user(seeded_staff: None):
    """Фабрика клієнтів напряму в БД: кожен тест керує лише своїми людьми, спільних не чіпає."""

    def make(with_telegram: bool = True, bonus_balance: int = 0) -> dict:
        suffix = uuid.uuid4().hex[:6]
        name = f"E2E Клієнт {suffix}"
        phone = unique_phone()
        telegram_id = 700_000_000 + uuid.uuid4().int % 90_000_000 if with_telegram else None
        with ThreadPoolExecutor(max_workers=1) as pool:
            user_id = pool.submit(asyncio.run, _insert_user(name, phone, telegram_id, bonus_balance)).result()
        return {"id": user_id, "name": name, "phone": phone, "telegram_id": telegram_id}

    return make


def telegram_init_data(telegram_id: int) -> str:
    """Підписане вікно Telegram Mini App (initData) — так, як його підписує сам Telegram."""
    user = json.dumps({"id": telegram_id, "first_name": "E2E"}, separators=(",", ":"))
    pairs = sorted([("auth_date", str(int(time.time()))), ("user", user)])
    check_string = "\n".join(f"{key}={value}" for key, value in pairs)
    secret = hmac.new(b"WebAppData", BOT_TOKEN.encode(), hashlib.sha256).digest()
    digest = hmac.new(secret, check_string.encode(), hashlib.sha256).hexdigest()
    return urlencode([*pairs, ("hash", digest)])
