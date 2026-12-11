"""
Наскрізні (e2e) тести: реальні міграції + сид у PostgreSQL, реальний API (uvicorn),
зібраний сайт закладу (web-shop, бренд pizza) і справжній браузер Chromium.

Запуск описано в e2e/README.md; у CI це job «E2E». Адреси задаються змінними:
    E2E_API_URL   — корінь API разом із /api       (типово http://127.0.0.1:8000/api)
    E2E_SHOP_URL  — адреса зібраного web-shop      (типово http://127.0.0.1:4175/urban-bites/restaurants/)
"""

import os
import re
from collections.abc import Iterator
from pathlib import Path

import httpx
import pytest
from playwright.sync_api import Browser, BrowserContext, Page, Route, sync_playwright

API_URL = os.environ.get("E2E_API_URL", "http://127.0.0.1:8000/api").rstrip("/")
SHOP_URL = os.environ.get("E2E_SHOP_URL", "http://127.0.0.1:4175/urban-bites/restaurants/")
LOCATION_ID = 1  # Urban Pizza & Sushi — заклад бренду pizza

# Фронтенд у продакшні звертається до /urban-bites/api/..., який Caddy проксує на /api/...
FRONT_API_PREFIX = re.compile(r"^.*?/urban-bites/api")

ARTIFACTS_DIR = Path(__file__).resolve().parent / "artifacts"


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
