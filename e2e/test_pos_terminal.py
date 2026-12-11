"""
POS-термінал офіціанта (web-pos) у браузері проти реального API і БД.
Персонал сідається в БД фікстурою seeded_staff (conftest.py); PIN перевіряє справжній API.
"""

import re

import httpx
from conftest import POS_URL, WAITER_NAME, WAITER_PIN
from playwright.sync_api import Page, expect

WRONG_PIN_ERROR = "Працівника не знайдено або невірний PIN-код"


def _open_pin_screen(page: Page) -> None:
    page.goto(POS_URL)
    page.get_by_role("button", name=WAITER_NAME).click()


def _type_pin(page: Page, pin: str) -> None:
    # Цифри є і в самому терміналі (номери столів), тож шукаємо лише на клавіатурі екрана входу
    keypad = page.locator("div.grid-cols-3")
    for digit in pin:
        keypad.get_by_role("button", name=digit, exact=True).click()


def test_pos_wrong_pin_is_rejected_then_correct_pin_logs_in(page: Page, seeded_staff: None) -> None:
    _open_pin_screen(page)

    _type_pin(page, "0000")
    expect(page.get_by_text(WRONG_PIN_ERROR)).to_be_visible()
    expect(page.get_by_role("button", name="Термінал")).to_have_count(0)

    # Екран сам скидає введене через ~1,2 с; після цього правильний PIN пускає (і знімає лічильник невдач)
    expect(page.get_by_text(WRONG_PIN_ERROR)).to_be_hidden()
    _type_pin(page, WAITER_PIN)
    expect(page.get_by_role("button", name="Термінал")).to_be_visible()
    expect(page.get_by_text(WAITER_NAME)).to_be_visible()


def test_waiter_creates_dine_in_order_visible_to_admin(
    page: Page, api: httpx.Client, admin_headers: dict[str, str], simple_product: dict
) -> None:
    _open_pin_screen(page)
    _type_pin(page, WAITER_PIN)

    page.get_by_role("button", name="Термінал").wait_for()
    page.get_by_role("button").filter(has=page.get_by_text(simple_product["name"], exact=True)).first.click()
    # Товар без опцій потрапляє в поточний чек одразу, без вікна вибору
    expect(page.get_by_text("1 порція")).to_be_visible()
    page.get_by_role("button", name="3", exact=True).click()

    with page.expect_response(lambda r: r.url.endswith("/pos/orders") and r.request.method == "POST") as sent:
        page.get_by_role("button", name=re.compile("Відправити замовлення на кухню")).click()
    assert sent.value.status == 201, sent.value.text()
    order_id = sent.value.json()["order_id"]

    # Чек з'явився в списку POS...
    expect(page.get_by_text("Стіл #3").first).to_be_visible()

    # ...і той самий запис бачить адмін: стіл, офіціант і «оплата очікується» (ще не розраховано)
    stored = api.get(f"/admin/orders/{order_id}", headers=admin_headers)
    assert stored.status_code == 200, stored.text
    order = stored.json()
    assert order["source"] == "pos"
    assert order["fulfillment_type"] == "dine_in"
    assert order["table_number"] == "3"
    assert order["staff_name"] == WAITER_NAME
    assert order["payment_method"] == "pending"
    assert order["total_price"] == simple_product["price"]
    [item] = order["groups"][0]["items"]
    assert item["product_name"] == simple_product["name"]
    assert item["qty"] == 1
