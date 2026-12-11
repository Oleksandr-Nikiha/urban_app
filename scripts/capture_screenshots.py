#!/usr/bin/env python3
"""
Знімає скриншоти для README з працюючого демо-стенда (./scripts/demo.sh).

    python scripts/capture_screenshots.py                       # у docs/screenshots
    python scripts/capture_screenshots.py --out /tmp/shots      # куди завгодно
    python scripts/capture_screenshots.py --only pos admin      # лише частину

Потрібні playwright і chromium (`pip install playwright && playwright install chromium`, див. e2e/requirements.txt);
Pillow за наявності стискає знімки у WebP (без нього лишаються PNG).
Скрипт говорить із демо-стендом тими ж вигаданими ключами, що в docker-compose.demo.yml, тож
нічого справжнього не зачіпає.
"""

import argparse
import hashlib
import hmac
import io
import json
import re
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

from playwright.sync_api import BrowserContext, Page, sync_playwright

try:
    from PIL import Image
except ImportError:  # без Pillow лишаємо PNG
    Image = None

# Вигадані значення демо-стенда (docker-compose.demo.yml, scripts/seed_demo.py)
DEMO_BOT_TOKEN = "123456:demo-bot-token-not-a-real-bot"
DEMO_ADMIN_TELEGRAM_ID = 900000001
DEMO_CUSTOMER = {"id": 910000001, "first_name": "Андрій", "last_name": "Коваленко", "language_code": "uk"}
WAITER_NAME, WAITER_PIN = "Оксана", "4821"

DESKTOP = {"width": 1280, "height": 800}
WIDE = {"width": 1440, "height": 900}
TABLET = {"width": 1180, "height": 820}
PHONE = {"width": 390, "height": 844}


def _http_json(url: str, payload: dict) -> dict:
    request = urllib.request.Request(
        url, data=json.dumps(payload).encode(), headers={"Content-Type": "application/json"}
    )
    with urllib.request.urlopen(request) as response:
        return json.load(response)


def admin_token(base: str) -> str:
    """Токен адміна через вхід Telegram Login Widget, підписаний демо-токеном бота."""
    data: dict = {"id": DEMO_ADMIN_TELEGRAM_ID, "first_name": "Демо", "auth_date": int(time.time())}
    check = "\n".join(f"{key}={data[key]}" for key in sorted(data))
    data["hash"] = hmac.new(hashlib.sha256(DEMO_BOT_TOKEN.encode()).digest(), check.encode(), hashlib.sha256).hexdigest()
    return _http_json(f"{base}/api/admin/auth/telegram-widget", data)["token"]


def mini_app_init_data() -> str:
    """Підписаний initData так, як його формує Telegram при відкритті Mini App."""
    fields = {
        "auth_date": str(int(time.time())),
        "query_id": "AAHdemo",
        "user": json.dumps(DEMO_CUSTOMER, separators=(",", ":"), ensure_ascii=False),
    }
    check = "\n".join(f"{key}={fields[key]}" for key in sorted(fields))
    secret = hmac.new(b"WebAppData", DEMO_BOT_TOKEN.encode(), hashlib.sha256).digest()
    fields["hash"] = hmac.new(secret, check.encode(), hashlib.sha256).hexdigest()
    return urllib.parse.urlencode(fields)


# Запасне фото страви без власного зображення (у демо-каталозі фото немає): у кадрі замінюємо його
# нейтральною плиткою, щоб десятки однакових світлин не відволікали від інтерфейсу.
NO_PHOTO = (
    '<svg xmlns="http://www.w3.org/2000/svg" width="600" height="400"><rect width="600" height="400" fill="#1c2430"/>'
    '<text x="300" y="235" font-size="120" text-anchor="middle">🍽️</text></svg>'
)


def neutral_placeholders(context: BrowserContext) -> None:
    """Підміняє лише запасне фото страв (w=600); головне фото сайту (w=1000) лишається."""
    context.route(
        re.compile(r"images\.unsplash\.com/photo-1513104890138-7c749659a591.*w=600"),
        lambda route: route.fulfill(status=200, content_type="image/svg+xml", body=NO_PHOTO),
    )


def settle(page: Page, extra_ms: int = 700) -> None:
    """Дочекатися мережі й картинок."""
    page.wait_for_load_state("networkidle")
    page.wait_for_timeout(extra_ms)


def shot(page: Page, out: Path, name: str) -> None:
    png = page.screenshot()
    if Image is not None:
        path = out / f"{name}.webp"
        Image.open(io.BytesIO(png)).save(path, "WEBP", quality=88, method=6)
    else:
        path = out / f"{name}.png"
        path.write_bytes(png)
    print(f"  {path} ({path.stat().st_size // 1024} КБ)")


def new_context(browser, viewport: dict, scale: float, **options) -> BrowserContext:
    context = browser.new_context(viewport=viewport, device_scale_factor=scale, locale="uk-UA", **options)
    neutral_placeholders(context)
    return context


def capture_shop(browser, base: str, out: Path) -> None:
    context = new_context(browser, DESKTOP, 1.5)
    page = context.new_page()
    page.goto(f"{base}/restaurants/")
    settle(page, 1500)
    shot(page, out, "shop")
    context.close()


def capture_mini_app(browser, base: str, out: Path) -> None:
    context = new_context(browser, PHONE, 2, is_mobile=True, has_touch=True)
    page = context.new_page()
    launch = urllib.parse.urlencode(
        {"tgWebAppData": mini_app_init_data(), "tgWebAppVersion": "8.0", "tgWebAppPlatform": "android", "tgWebAppThemeParams": "{}"}
    )
    page.goto(f"{base}/app/#{launch}")
    settle(page, 1500)
    shot(page, out, "miniapp-menu")
    page.get_by_text("Фірмові").first.click()
    settle(page)
    page.locator("a, button").filter(has_text=re.compile("₴")).first.click()
    settle(page, 1000)
    shot(page, out, "miniapp-product")
    context.close()


def pos_login(page: Page, base: str) -> None:
    page.goto(f"{base}/pos/")
    settle(page)
    page.get_by_role("button", name=WAITER_NAME).click()
    keypad = page.locator("div.grid-cols-3")
    for digit in WAITER_PIN:
        keypad.get_by_role("button", name=digit, exact=True).click()
    page.get_by_role("button", name="Термінал").wait_for()
    settle(page, 1000)


def add_dish(page: Page, category: str, dish: str) -> None:
    """Кладе страву в чек: проста додається одразу, зі змінними розмірами чи додатками — через модалку."""
    page.get_by_role("button", name=re.compile(category)).first.click()
    settle(page, 300)
    page.locator("button").filter(has_text=dish).first.click()
    page.wait_for_timeout(350)
    confirm = page.get_by_role("button", name=re.compile("Додати в чек"))
    if confirm.count():
        confirm.click()
        page.wait_for_timeout(300)


def capture_pos(browser, base: str, out: Path) -> None:
    context = new_context(browser, TABLET, 1.5)
    page = context.new_page()
    pos_login(page, base)
    for category, dish in (
        ("Піца", "Маргарита"),
        ("Закуски", "Хенд-рол з лососем"),
        ("Закуски", "Хенд-рол з лососем"),
        ("Напої", "Швепс"),
        ("Напої", "Вода мінеральна"),
    ):
        add_dish(page, category, dish)
    page.get_by_role("button", name=re.compile("Піца")).first.click()
    page.get_by_role("button", name="4", exact=True).first.click()
    settle(page, 600)
    shot(page, out, "pos-terminal")
    context.close()


def capture_admin(browser, base: str, out: Path) -> None:
    token = admin_token(base)
    context = new_context(browser, WIDE, 1.5)
    context.add_init_script(f"localStorage.setItem('urban_admin_token', {json.dumps(token)});")
    page = context.new_page()
    page.goto(f"{base}/admin/")
    settle(page, 1200)
    shot(page, out, "admin-orders")
    for button, name in (("Аналітика", "admin-analytics"), ("Штат і ролі", "admin-staff")):
        page.get_by_role("button", name=re.compile(button)).click()
        settle(page, 1500)
        shot(page, out, name)
    context.close()


SECTIONS = {
    "shop": capture_shop,
    "miniapp": capture_mini_app,
    "pos": capture_pos,
    "admin": capture_admin,
}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--base", default="http://localhost:8080/urban-bites", help="корінь демо-стенда")
    parser.add_argument("--out", default="docs/screenshots", help="куди зберегти PNG")
    parser.add_argument("--only", nargs="+", choices=SECTIONS, help="зняти лише ці розділи")
    args = parser.parse_args()

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    base = args.base.rstrip("/")
    try:
        urllib.request.urlopen(f"{base}/api/health", timeout=5).close()
    except OSError:
        print(f"Демо не відповідає на {base}. Запустіть ./scripts/demo.sh", file=sys.stderr)
        return 1

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        for name in args.only or SECTIONS:
            print(f"▶ {name}")
            SECTIONS[name](browser, base, out)
        browser.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
