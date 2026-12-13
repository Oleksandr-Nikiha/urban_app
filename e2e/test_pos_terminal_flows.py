"""
POS-термінал офіціанта (web-pos): робочі сценарії навколо кошика, оплати, бонусів, дозамовлення,
дошки замовлень, касової зміни й блокування. Кожен тест проходить ланцюг «кнопка у терміналі → API → БД»
і звіряє результат в адмінському API, тож ці тести страхують рефакторинг App.tsx: поведінка, яку він тримає
(стан кошика, ціни з опціями, клієнт і бонуси, фонове оновлення замовлень, звуки), має лишатися тією самою.

Кожен тест створює власного співробітника (`waiter`), тому не залежить від чужих сесій і PIN.
"""

import re

import httpx
import pytest
from conftest import (
    LOCATION_ID,
    pos_headers,
    pos_login,
    pos_type_pin,
    unique_phone,
)
from playwright.sync_api import Page, expect

# Підмінений Web Audio: у headless-браузері звуку не чути, зате видно, які сигнали програв термінал
# (3 «triangle» — нове замовлення, 2 «sine» — замовлення стало готовим).
AUDIO_SPY = """
window.__chimes = [];
class FakeAudioContext {
  constructor() { this.currentTime = 0; this.state = 'running'; this.destination = {}; }
  resume() { return Promise.resolve(); }
  createGain() {
    return { gain: { setValueAtTime() {}, exponentialRampToValueAtTime() {} }, connect() {} };
  }
  createOscillator() {
    return {
      type: 'sine',
      frequency: { setValueAtTime() {} },
      connect() {},
      stop() {},
      start() { window.__chimes.push(this.type); },
    };
  }
}
window.AudioContext = FakeAudioContext;
window.webkitAudioContext = FakeAudioContext;
"""


@pytest.fixture
def waiter(api: httpx.Client, create_staff) -> dict:
    """Окремий офіціант закладу №1 і заголовки його справжнього POS-токена (для «іншого пристрою»)."""
    staff = create_staff(role="waiter", pin="7391", location_id=LOCATION_ID)
    return {**staff, "headers": pos_headers(api, staff["id"], staff["pin"])}


def money(value: float) -> str:
    """Сума так, як її друкує JS: 60.0 → «60», 66.6 → «66.6»."""
    return str(int(value)) if float(value).is_integer() else str(round(value, 2))


def dish(page: Page, name: str):
    """Картка страви в меню (кнопка, а не рядок чека)."""
    return page.get_by_role("button").filter(has=page.get_by_text(name, exact=True)).first


def cart(page: Page):
    return page.locator("aside")


def cart_row(page: Page, name: str):
    return cart(page).locator("div.group").filter(has_text=name)


def modal(page: Page):
    return page.locator("div.fixed.inset-0")


def admin_order(api: httpx.Client, admin_headers: dict[str, str], order_id: int) -> dict:
    response = api.get(f"/admin/orders/{order_id}", headers=admin_headers)
    assert response.status_code == 200, response.text
    return response.json()


def api_dine_in_order(api: httpx.Client, waiter: dict, simple_product: dict, table: str = "6", qty: int = 1) -> int:
    """Замовлення «в закладі», створене з «іншого пристрою» — як у ресторані, де чек відкрив колега."""
    response = api.post(
        "/pos/orders",
        headers=waiter["headers"],
        json={
            "location_id": LOCATION_ID,
            "fulfillment_type": "dine_in",
            "table_number": table,
            "staff_id": waiter["id"],
            "staff_name": waiter["name"],
            "payment_method": "pending",
            "bonus_spent": 0,
            "items": [{"variant_id": simple_product["variant_id"], "qty": qty, "option_variant_ids": []}],
        },
    )
    assert response.status_code == 201, response.text
    return response.json()["order_id"]


def pay(page: Page, button: str, confirm: str) -> int:
    """Натискає підтвердження оплати і повертає id створеного замовлення."""
    with page.expect_response(lambda r: r.url.endswith("/pos/orders") and r.request.method == "POST") as sent:
        modal(page).get_by_role("button", name=re.compile(confirm)).click()
    assert sent.value.status == 201, sent.value.text()
    return sent.value.json()["order_id"]


def open_orders_tab(page: Page) -> None:
    page.get_by_role("button", name=re.compile("Чеки")).click()


def order_card(page: Page, order_id: int):
    return page.locator("div.rounded-2xl").filter(has=page.get_by_text(f"#{order_id}", exact=True))


# --- Меню ---------------------------------------------------------------------------------------


def test_menu_search_and_category_filter(page: Page, waiter: dict) -> None:
    pos_login(page, waiter["name"], waiter["pin"])
    expect(dish(page, "Il Tonna")).to_be_visible()
    expect(dish(page, "Леопард чіз")).to_be_visible()

    search = page.get_by_placeholder("Швидкий пошук у меню...")
    search.fill("tonna")
    expect(dish(page, "Il Tonna")).to_be_visible()
    expect(dish(page, "Леопард чіз")).to_have_count(0)

    search.fill("qwertyzzz")
    expect(page.get_by_text("Страви не знайдені")).to_be_visible()

    page.get_by_role("button", name="✕", exact=True).click()
    expect(search).to_have_value("")
    expect(dish(page, "Леопард чіз")).to_be_visible()

    # Коренева категорія показує страви своїх підкатегорій
    page.get_by_role("button", name=re.compile("Суші та роли$")).click()
    expect(dish(page, "Леопард чіз")).to_be_visible()
    expect(dish(page, "Il Tonna")).to_have_count(0)
    page.get_by_role("button", name=re.compile(r"Піца$")).click()
    expect(dish(page, "Il Tonna")).to_be_visible()
    expect(dish(page, "Леопард чіз")).to_have_count(0)
    page.get_by_role("button", name=re.compile("Всі$")).click()
    expect(dish(page, "Леопард чіз")).to_be_visible()


# --- Кошик --------------------------------------------------------------------------------------


def test_sized_dish_merges_same_variant_and_splits_different(page: Page, waiter: dict) -> None:
    pos_login(page, waiter["name"], waiter["pin"])

    dish(page, "Il Tonna").click()
    expect(page.get_by_text("Оберіть розмір / варіант")).to_be_visible()
    modal(page).get_by_role("button", name=re.compile(r"^M\s*429")).click()
    modal(page).get_by_role("button", name="+", exact=True).click()
    add = modal(page).get_by_role("button", name=re.compile("Додати в чек"))
    expect(add).to_contain_text("858 ₴")
    add.click()
    expect(modal(page)).to_have_count(0)
    expect(cart_row(page, "Il Tonna")).to_have_count(1)
    expect(cart_row(page, "Il Tonna")).to_contain_text("858 ₴")
    expect(cart_row(page, "Il Tonna").locator("span.w-5")).to_have_text("2")

    # Той самий розмір додається до наявного рядка, інший — окремим рядком
    dish(page, "Il Tonna").click()
    modal(page).get_by_role("button", name=re.compile(r"^M\s*429")).click()
    modal(page).get_by_role("button", name=re.compile("Додати в чек")).click()
    expect(cart_row(page, "Il Tonna")).to_have_count(1)
    expect(cart_row(page, "Il Tonna").locator("span.w-5")).to_have_text("3")

    dish(page, "Il Tonna").click()
    modal(page).get_by_role("button", name=re.compile(r"^S\s*329")).click()
    modal(page).get_by_role("button", name=re.compile("Додати в чек")).click()
    expect(cart_row(page, "Il Tonna")).to_have_count(2)
    expect(cart(page).get_by_text("Сума замовлення").locator("xpath=following-sibling::span")).to_have_text(
        f"{3 * 429 + 329} ₴"
    )


def test_cart_stepper_remove_and_clear(page: Page, waiter: dict, simple_product: dict) -> None:
    pos_login(page, waiter["name"], waiter["pin"])
    price = simple_product["price"]
    row = cart_row(page, simple_product["name"])
    qty = row.locator("span.w-5")

    expect(cart(page).get_by_text("Чек порожній")).to_be_visible()
    dish(page, simple_product["name"]).click()
    dish(page, simple_product["name"]).click()
    expect(qty).to_have_text("2")
    expect(row).to_contain_text(f"{money(2 * price)} ₴")

    row.get_by_role("button", name="+", exact=True).click()
    expect(qty).to_have_text("3")
    row.get_by_role("button", name="-", exact=True).click()
    expect(qty).to_have_text("2")

    # Зменшення до нуля прибирає рядок
    row.get_by_role("button", name="-", exact=True).click()
    row.get_by_role("button", name="-", exact=True).click()
    expect(row).to_have_count(0)
    expect(cart(page).get_by_text("Чек порожній")).to_be_visible()

    dish(page, simple_product["name"]).click()
    row.get_by_role("button", name="✕", exact=True).click()
    expect(row).to_have_count(0)

    dish(page, simple_product["name"]).click()
    cart(page).get_by_role("button", name="Очистити").click()
    expect(row).to_have_count(0)
    expect(cart(page).get_by_text("Чек порожній")).to_be_visible()


def test_paid_options_respect_free_quota_and_match_server_price(
    page: Page, api: httpx.Client, admin_headers: dict[str, str], waiter: dict
) -> None:
    pos_login(page, waiter["name"], waiter["pin"])
    dish(page, "Леопард чіз").click()

    # «Васабі»: одна порція вже обрана й безкоштовна, кожна наступна +20 ₴ — три порції дають +40 ₴
    wasabi = (
        modal(page)
        .locator("span.font-bold.text-xs")
        .filter(has_text=re.compile("^Васабі$"))
        .locator("xpath=ancestor::div[contains(@class,'justify-between')][1]")
    )
    for _ in range(2):
        wasabi.get_by_role("button", name="+", exact=True).click()
    add = modal(page).get_by_role("button", name=re.compile("Додати в чек"))
    expect(add).to_contain_text("370 ₴")
    add.click()

    row = cart_row(page, "Леопард чіз")
    expect(row).to_contain_text("Васабі ×3")
    expect(row).to_contain_text("370 ₴")

    cart(page).get_by_role("button", name=re.compile("Takeaway")).click()
    cart(page).get_by_role("button", name=re.compile("Готівка")).click()
    order_id = pay(page, "Готівка", "Оплачено")

    # Ціну з опціями рахує і термінал, і сервер: вони мають збігтися
    order = admin_order(api, admin_headers, order_id)
    assert order["total_price"] == 370
    [item] = order["groups"][0]["items"]
    assert item["product_name"] == "Леопард чіз"


def test_required_option_blocks_adding_until_chosen(page: Page, waiter: dict) -> None:
    pos_login(page, waiter["name"], waiter["pin"])
    dish(page, "Чікен рол бокс").click()

    # «Соус до картоплі» обов'язковий і без вибору за замовчуванням: поки соус не обрано, у чек не додати
    modal(page).get_by_role("button", name=re.compile("Додати в чек")).click()
    expect(page.get_by_text("Оберіть обов'язкові додатки у групі")).to_contain_text("Соус до картоплі")
    expect(cart(page).get_by_text("Чек порожній")).to_be_visible()

    sauce = (
        modal(page)
        .locator("span.font-bold.text-xs")
        .filter(has_text=re.compile("^Кетчуп$"))
        .locator("xpath=ancestor::div[contains(@class,'justify-between')][1]")
    )
    sauce.get_by_role("button", name="+", exact=True).click()
    # Напій обов'язковий і вже обраний першим (Cola); інший замінює його
    modal(page).get_by_text("Fanta", exact=True).click()
    modal(page).get_by_role("button", name=re.compile("Додати в чек")).click()
    expect(modal(page)).to_have_count(0)
    row = cart_row(page, "Чікен рол бокс")
    expect(row).to_contain_text("Кетчуп")
    expect(row).to_contain_text("Fanta")
    expect(row).not_to_contain_text("Cola")
    # Один соус входить у ціну
    expect(row).to_contain_text("250 ₴")


# --- Оплата -------------------------------------------------------------------------------------


def test_takeaway_cash_payment_with_discount(
    page: Page, api: httpx.Client, admin_headers: dict[str, str], waiter: dict, simple_product: dict
) -> None:
    pos_login(page, waiter["name"], waiter["pin"])
    price = simple_product["price"]
    cart(page).get_by_role("button", name=re.compile("Takeaway")).click()
    dish(page, simple_product["name"]).click()
    dish(page, simple_product["name"]).click()
    expect(cart(page).get_by_text("До сплати")).to_be_visible()

    cart(page).get_by_role("button", name=re.compile("Готівка")).click()
    expect(page.get_by_text("Оплата готівкою")).to_be_visible()
    expect(page.get_by_text("Takeaway / З собою")).to_be_visible()

    total = 2 * price
    discounted = total - round(total * 0.1 * 100) / 100
    modal(page).get_by_role("button", name="-10%", exact=True).click()
    expect(page.get_by_text("Сума до сплати").locator("xpath=following-sibling::p")).to_have_text(
        f"{money(discounted)} ₴"
    )
    # Після знижки «отримано» вже дорівнює сумі до сплати: платити можна одразу, без решти
    expect(modal(page).get_by_role("button", name="Оплачено (Решта: 0 ₴)")).to_be_enabled()

    order_id = pay(page, "Готівка", "Оплачено")
    expect(page.get_by_text("Чек сплачено!")).to_be_visible()
    # Вікно саме зникає, чек порожній
    expect(modal(page)).to_have_count(0)
    expect(cart(page).get_by_text("Чек порожній")).to_be_visible()

    order = admin_order(api, admin_headers, order_id)
    assert order["source"] == "pos"
    assert order["fulfillment_type"] == "pickup"
    assert order["payment_method"] == "cash"
    assert order["staff_name"] == waiter["name"]
    assert order["total_price"] == pytest.approx(discounted)

    # Чек потрапив у список POS як сплачений готівкою
    open_orders_tab(page)
    expect(order_card(page, order_id)).to_contain_text("Готівка")


def test_cash_payment_button_follows_amount_after_discount(page: Page, waiter: dict, simple_product: dict) -> None:
    pos_login(page, waiter["name"], waiter["pin"])
    price = simple_product["price"]
    total = 2 * price
    discounted = total - round(total * 0.1 * 100) / 100
    cart(page).get_by_role("button", name=re.compile("Takeaway")).click()
    dish(page, simple_product["name"]).click()
    dish(page, simple_product["name"]).click()
    cart(page).get_by_role("button", name=re.compile("Готівка")).click()

    received = modal(page).locator("input[type=number]")
    pay_button = modal(page).get_by_role("button", name=re.compile("Оплачено"))

    # Без знижки: меншу за суму чека сплатою не закрити
    expect(pay_button).to_be_enabled()
    received.fill(str(int(total) - 1))
    expect(pay_button).to_be_disabled()

    # Зі знижкою межа — сума вже зі знижкою, а не повна ціна
    modal(page).get_by_role("button", name="-10%", exact=True).click()
    expect(received).to_have_value(money(discounted))
    expect(pay_button).to_be_enabled()
    received.fill(str(int(discounted) - 1))
    expect(pay_button).to_be_disabled()
    expect(modal(page).get_by_text("Решта гостю:")).to_have_count(0)

    received.fill(str(int(discounted) + 100))
    expect(pay_button).to_be_enabled()
    expect(pay_button).to_contain_text(f"Решта: {money(int(discounted) + 100 - discounted)} ₴")
    modal(page).get_by_role("button", name="Без решти").click()
    expect(received).to_have_value(money(discounted))
    expect(pay_button).to_contain_text("Решта: 0 ₴")


def test_takeaway_card_payment(
    page: Page, api: httpx.Client, admin_headers: dict[str, str], waiter: dict, simple_product: dict
) -> None:
    pos_login(page, waiter["name"], waiter["pin"])
    cart(page).get_by_role("button", name=re.compile("Takeaway")).click()
    dish(page, simple_product["name"]).click()

    cart(page).get_by_role("button", name="Картка / POS").click()
    expect(page.get_by_text("Оплата карткою (термінал)")).to_be_visible()
    order_id = pay(page, "Картка", "Оплата успішна, закрити")

    order = admin_order(api, admin_headers, order_id)
    assert order["payment_method"] == "card"
    assert order["fulfillment_type"] == "pickup"
    assert order["total_price"] == simple_product["price"]
    expect(cart(page).get_by_text("Чек порожній")).to_be_visible()


# --- Клієнт і бонуси ----------------------------------------------------------------------------


@pytest.mark.parametrize("balance", [100, 1000], ids=["balance-below-sum", "balance-above-sum"])
def test_loyalty_customer_spends_bonuses_on_takeaway(
    page: Page,
    api: httpx.Client,
    admin_headers: dict[str, str],
    waiter: dict,
    simple_product: dict,
    create_user,
    balance: int,
) -> None:
    # Списується менше з двох: баланс гостя або сума чека — перевіряємо обидві межі
    customer = create_user(bonus_balance=balance)
    pos_login(page, waiter["name"], waiter["pin"])
    price = simple_product["price"]

    phone = page.get_by_placeholder(re.compile("Телефон"))
    phone.fill(customer["phone"])
    # Поле лишає лише цифри, пошук працює і за Enter
    expect(phone).to_have_value(re.compile(r"^\d+$"))
    phone.press("Enter")
    expect(cart(page).get_by_text("Бонуси:")).to_contain_text(f"{balance} ₴")
    expect(cart(page).get_by_text("Списати бонуси")).to_have_count(0)  # у залі бонуси не списуються

    cart(page).get_by_role("button", name=re.compile("Takeaway")).click()
    dish(page, simple_product["name"]).click()
    spend = min(price, balance)
    toggle = cart(page).get_by_role("button", name=re.compile("Списати бонуси|Списано"))
    toggle.click()
    expect(toggle).to_have_text(f"Списано -{money(spend)} ₴")
    expect(cart(page).get_by_text("Списано бонусів")).to_be_visible()
    toggle.click()
    expect(toggle).to_have_text("Списати бонуси")

    toggle.click()
    cart(page).get_by_role("button", name=re.compile("Готівка")).click()
    # Вікно оплати показує суму вже без списаних бонусів
    expect(page.get_by_text("Сума до сплати").locator("xpath=following-sibling::p")).to_have_text(
        f"{money(price - spend)} ₴"
    )
    order_id = pay(page, "Готівка", "Оплачено")

    order = admin_order(api, admin_headers, order_id)
    assert order["total_price"] == pytest.approx(price - spend)
    user = next(
        row
        for row in api.get("/admin/users", params={"query": customer["phone"]}, headers=admin_headers).json()
        if row["id"] == customer["id"]
    )
    assert user["bonus_balance"] == balance - spend
    # Після замовлення клієнт зі списку чека скинутий
    expect(phone).to_have_value("")
    expect(cart(page).get_by_text("Бонуси:")).to_have_count(0)


def test_unknown_guest_can_be_registered_from_cart(page: Page, waiter: dict) -> None:
    pos_login(page, waiter["name"], waiter["pin"])
    digits = unique_phone().lstrip("+")

    cart(page).get_by_placeholder(re.compile("Телефон")).fill(digits)
    cart(page).get_by_role("button", name="Знайти").click()
    expect(cart(page).get_by_text("Гість не в URBAN CLUB")).to_be_visible()

    cart(page).get_by_role("button", name=re.compile("Зареєструвати гостя")).click()
    expect(page.get_by_text("Реєстрація гостя")).to_be_visible()
    # Номер із пошуку підставлено у форму; «Скасувати» закриває її без наслідків
    expect(modal(page).get_by_placeholder(re.compile("0631234567"))).to_have_value(digits)
    modal(page).get_by_role("button", name="Скасувати").click()
    expect(modal(page)).to_have_count(0)
    expect(cart(page).get_by_text("Гість не в URBAN CLUB")).to_be_visible()

    cart(page).get_by_role("button", name=re.compile("Гість")).first.click()
    modal(page).get_by_placeholder("Client").fill("E2E Гість")
    with page.expect_response(lambda r: r.url.endswith("/pos/customer/register")) as registered:
        modal(page).get_by_role("button", name=re.compile("Зареєструвати")).click()
    assert registered.value.status == 200, registered.value.text()
    expect(modal(page)).to_have_count(0)

    expect(cart(page).get_by_text("E2E Гість")).to_be_visible()
    expect(cart(page).get_by_text("Бонуси:")).to_contain_text("50 ₴")
    # У полі тепер номер гостя в нормалізованому вигляді (+380…), а не те, що друкували
    expect(cart(page).get_by_placeholder(re.compile("Телефон"))).to_have_value(f"+{digits}")

    cart(page).get_by_title("Скинути клієнта").click()
    expect(cart(page).get_by_text("E2E Гість")).to_have_count(0)
    expect(cart(page).get_by_placeholder(re.compile("Телефон"))).to_have_value("")


# --- Чеки та дозамовлення -----------------------------------------------------------------------


def test_append_items_to_open_table_order(
    page: Page, api: httpx.Client, admin_headers: dict[str, str], waiter: dict, simple_product: dict
) -> None:
    order_id = api_dine_in_order(api, waiter, simple_product, table="5")
    pos_login(page, waiter["name"], waiter["pin"])
    # Недоформлений чек у терміналі не потрапляє в дозамовлення: вхід у режим очищає кошик
    dish(page, simple_product["name"]).click()
    expect(cart_row(page, simple_product["name"])).to_have_count(1)

    open_orders_tab(page)
    expect(order_card(page, order_id)).to_contain_text("Стіл #5")
    order_card(page, order_id).get_by_role("button", name=re.compile("Дозамовити")).click()
    expect(cart_row(page, simple_product["name"])).to_have_count(0)

    # Термінал у режимі дозамовлення: заголовок чека, стіл від замовлення, перемикача «В закладі/Takeaway» немає
    expect(cart(page).get_by_role("heading", name=f"Дозамовлення #{order_id}")).to_be_visible()
    expect(cart(page)).to_contain_text(f"Стіл #5 • Замовлення #{order_id}")
    expect(cart(page).get_by_role("button", name=re.compile("Takeaway"))).to_have_count(0)

    # «Скасувати» виходить із дозамовлення і повертає звичайний чек
    cart(page).get_by_role("button", name="Скасувати").click()
    expect(cart(page).get_by_role("heading", name="Поточний чек")).to_be_visible()
    expect(cart(page).get_by_role("button", name=re.compile("Takeaway"))).to_be_visible()

    open_orders_tab(page)
    order_card(page, order_id).get_by_role("button", name=re.compile("Дозамовити")).click()
    dish(page, simple_product["name"]).click()
    with page.expect_response(lambda r: r.url.endswith(f"/pos/orders/{order_id}/items")) as appended:
        cart(page).get_by_role("button", name=re.compile("Відправити дозамовлення на кухню")).click()
    assert appended.value.status in (200, 201), appended.value.text()

    # Після відправки термінал показує список чеків, а в замовленні вже дві позиції
    expect(page.get_by_text("Замовлення закладу")).to_be_visible()
    order = admin_order(api, admin_headers, order_id)
    assert sum(item["qty"] for group in order["groups"] for item in group["items"]) == 2
    assert order["total_price"] == 2 * simple_product["price"]


def test_order_board_moves_paid_order_to_ready_then_closed(
    page: Page, api: httpx.Client, admin_headers: dict[str, str], waiter: dict, simple_product: dict
) -> None:
    pos_login(page, waiter["name"], waiter["pin"])
    cart(page).get_by_role("button", name=re.compile("Takeaway")).click()
    dish(page, simple_product["name"]).click()
    cart(page).get_by_role("button", name=re.compile("Готівка")).click()
    order_id = pay(page, "Готівка", "Оплачено")

    open_orders_tab(page)
    card = order_card(page, order_id)
    with page.expect_response(lambda r: f"/pos/orders/{order_id}/status" in r.url) as moved:
        card.get_by_role("button", name=re.compile("Готово")).click()
    assert moved.value.status == 200, moved.value.text()
    assert admin_order(api, admin_headers, order_id)["status"] == "ready"

    # Дошка перечитала замовлення: замість «Готово» тепер «Закрити»
    expect(card.get_by_role("button", name=re.compile("Готово"))).to_have_count(0)
    with page.expect_response(lambda r: f"/pos/orders/{order_id}/status" in r.url) as closed:
        card.get_by_role("button", name="Закрити").click()
    assert closed.value.status == 200, closed.value.text()
    assert admin_order(api, admin_headers, order_id)["status"] == "completed"

    # Виданий чек зникає з «В роботі» і лежить у «Видані / Скасовані»
    expect(order_card(page, order_id)).to_have_count(0)
    page.get_by_role("button", name="✅ Видані / Скасовані").click()
    expect(order_card(page, order_id)).to_contain_text("Закрито")


# --- Фонове оновлення і звуки -------------------------------------------------------------------


def test_orders_refresh_in_background_and_play_chimes(
    page: Page, api: httpx.Client, waiter: dict, simple_product: dict
) -> None:
    page.add_init_script(AUDIO_SPY)
    page.clock.install()
    pos_login(page, waiter["name"], waiter["pin"])
    open_orders_tab(page)
    expect(page.get_by_text("Замовлення закладу")).to_be_visible()
    # Перше завантаження звуку не видає
    assert page.evaluate("window.__chimes") == []

    def seen(order_id: int, text: str) -> None:
        page.clock.run_for(10_000)
        expect(order_card(page, order_id)).to_contain_text(text)

    # Колега відкрив чек на іншому пристрої → за 10 с він з'являється, терміналу лунає «нове замовлення»
    order_id = api_dine_in_order(api, waiter, simple_product, table="4")
    seen(order_id, "Стіл #4")
    assert page.evaluate("window.__chimes") == ["triangle"] * 3

    # Кухня виставила «Готово» → «дінь-дінь» (2 тони)
    moved = api.patch(f"/pos/orders/{order_id}/status", params={"status_val": "ready"}, headers=waiter["headers"])
    assert moved.status_code == 200, moved.text
    page.clock.run_for(10_000)
    expect(order_card(page, order_id).get_by_role("button", name=re.compile("Готово"))).to_have_count(0)
    assert page.evaluate("window.__chimes") == ["triangle"] * 3 + ["sine"] * 2

    # Зі вимкненим звуком нове замовлення з'являється мовчки
    page.get_by_title(re.compile("Звукові сповіщення увімкнено")).click()
    assert page.evaluate("localStorage.getItem('pos_sound_enabled')") == "false"
    silent_id = api_dine_in_order(api, waiter, simple_product, table="3")
    seen(silent_id, "Стіл #3")
    assert page.evaluate("window.__chimes") == ["triangle"] * 3 + ["sine"] * 2


def test_sound_choice_survives_reload(page: Page, waiter: dict) -> None:
    pos_login(page, waiter["name"], waiter["pin"])
    page.get_by_title(re.compile("Звукові сповіщення увімкнено")).click()
    expect(page.get_by_title("Звукові сповіщення вимкнено")).to_be_visible()

    pos_login(page, waiter["name"], waiter["pin"])
    expect(page.get_by_title("Звукові сповіщення вимкнено")).to_be_visible()

    page.get_by_title("Звукові сповіщення вимкнено").click()
    expect(page.get_by_title(re.compile("Звукові сповіщення увімкнено"))).to_be_visible()
    assert page.evaluate("localStorage.getItem('pos_sound_enabled')") == "true"


# --- Заклади, блокування, зміна -----------------------------------------------------------------


def test_staff_without_location_switches_between_locations_and_cart_resets(
    page: Page, create_staff, simple_product: dict
) -> None:
    staff = create_staff(role="waiter", pin="7391", location_id=None)
    pos_login(page, staff["name"], staff["pin"])
    expect(dish(page, "Il Tonna")).to_be_visible()

    dish(page, simple_product["name"]).click()
    expect(cart_row(page, simple_product["name"])).to_have_count(1)
    page.get_by_role("button", name=re.compile("Суші та роли$")).click()

    page.get_by_role("button", name=re.compile("Bakery")).click()
    expect(page.get_by_role("button", name=re.compile("Круасани$"))).to_be_visible()
    expect(dish(page, "Il Tonna")).to_have_count(0)
    expect(cart(page).get_by_text("Чек порожній")).to_be_visible()
    # Обрана категорія закладу №1 скинута: у новому закладі показано все меню, а не порожній список
    expect(page.get_by_text("Страви не знайдені")).to_have_count(0)

    page.get_by_role("button", name=re.compile("Pizza & Sushi")).click()
    expect(dish(page, "Il Tonna")).to_be_visible()


def test_staff_bound_to_bakery_starts_in_their_location(page: Page, create_staff) -> None:
    staff = create_staff(role="waiter", pin="7391", location_id=2)
    pos_login(page, staff["name"], staff["pin"])
    expect(page.get_by_role("button", name=re.compile("Круасани$"))).to_be_visible()
    expect(dish(page, "Il Tonna")).to_have_count(0)


def test_lock_keeps_cart_and_pin_unlocks_again(page: Page, waiter: dict, simple_product: dict) -> None:
    pos_login(page, waiter["name"], waiter["pin"])
    dish(page, simple_product["name"]).click()
    expect(cart_row(page, simple_product["name"])).to_have_count(1)
    expect(page.get_by_role("heading", name="Urban POS")).to_have_count(0)

    page.get_by_title("Заблокувати термінал").click()
    expect(page.get_by_role("heading", name="Urban POS")).to_be_visible()

    page.get_by_role("button", name=waiter["name"]).click()
    pos_type_pin(page, waiter["pin"])
    expect(page.get_by_role("heading", name="Urban POS")).to_have_count(0)
    expect(cart_row(page, simple_product["name"])).to_have_count(1)


def test_rejected_session_locks_terminal_and_pin_restores_access(page: Page, waiter: dict) -> None:
    pos_login(page, waiter["name"], waiter["pin"])
    open_orders_tab(page)

    def reject(route) -> None:
        route.fulfill(status=401, json={"detail": "Сесію завершено"})

    page.route(re.compile(r".*/pos/orders\?.*"), reject)
    page.get_by_title("Оновити").click()
    expect(page.get_by_role("heading", name="Urban POS")).to_be_visible()

    page.unroute(re.compile(r".*/pos/orders\?.*"), reject)
    page.get_by_role("button", name=waiter["name"]).click()
    pos_type_pin(page, waiter["pin"])
    expect(page.get_by_role("heading", name="Urban POS")).to_have_count(0)
    page.get_by_title("Оновити").click()
    expect(page.get_by_text("Замовлення закладу")).to_be_visible()


def test_cash_shift_opens_and_closes_from_header(page: Page, api: httpx.Client, create_staff) -> None:
    staff = create_staff(role="waiter", pin="7391", location_id=2)
    headers = pos_headers(api, staff["id"], staff["pin"])
    # Зміна закладу №2 — спільний стан БД: гарантуємо чистий початок, навіть якщо минулий прогін обірвався
    current = api.get("/pos/shifts/current", params={"location_id": 2}, headers=headers).json()
    if current["is_open"]:
        closed = api.post(
            "/pos/shifts/close",
            headers=headers,
            json={
                "location_id": 2,
                "closed_by_id": staff["id"],
                "closed_by_name": staff["name"],
                "closing_cash_actual": current["shift"]["closing_cash_expected"],
            },
        )
        assert closed.status_code == 200, closed.text

    pos_login(page, staff["name"], staff["pin"])
    header_shift = page.get_by_title("Керування касовою зміною")
    expect(header_shift).to_contain_text("Каса закрита")

    header_shift.click()
    expect(page.get_by_text("Відкриття касової зміни")).to_be_visible()
    modal(page).get_by_role("button", name=re.compile("Відкрити касову зміну")).click()
    # Вікно лишається відкритим і показує вже відкриту зміну; шапка за ним теж оновилась
    expect(page.get_by_text(re.compile(r"Касова зміна #\d+"))).to_be_visible()
    expect(header_shift).to_contain_text("Зміна #")
    assert api.get("/pos/shifts/current", params={"location_id": 2}, headers=headers).json()["is_open"] is True

    modal(page).get_by_role("button", name=re.compile("Закрити зміну")).click()
    expect(page.get_by_text("Закриття зміни (Z-звіт)")).to_be_visible()
    modal(page).get_by_role("button", name="Підтвердити Z-звіт").click()
    expect(header_shift).to_contain_text("Каса закрита")
    assert api.get("/pos/shifts/current", params={"location_id": 2}, headers=headers).json()["is_open"] is False


# --- Мобільний екран ----------------------------------------------------------------------------


def test_mobile_layout_switches_between_menu_and_cart(page: Page, waiter: dict, simple_product: dict) -> None:
    page.set_viewport_size({"width": 390, "height": 844})
    pos_login(page, waiter["name"], waiter["pin"])
    search = page.get_by_placeholder("Швидкий пошук у меню...")
    expect(search).to_be_visible()

    # Знизу — смужка чека: порожня, потім із сумою; тап відкриває чек замість меню
    expect(page.get_by_role("button", name=re.compile("Чек порожній"))).to_be_visible()
    dish(page, simple_product["name"]).click()
    bar = page.get_by_role("button", name=re.compile(r"Чек \(1 страва\)"))
    expect(bar).to_contain_text(f"{money(simple_product['price'])} ₴")
    bar.click()
    expect(cart(page).get_by_role("heading", name="Поточний чек")).to_be_visible()
    expect(search).to_be_hidden()

    cart(page).get_by_role("button", name=re.compile("Меню")).click()
    expect(search).to_be_visible()
    page.get_by_role("button", name=re.compile(r"Чек \(1 страва\)")).click()

    # Відправка на кухню повертає на меню: після неї тап по «🛒» знову показує меню, а не чек
    cart(page).get_by_role("button", name=re.compile("Відправити замовлення на кухню")).click()
    expect(page.get_by_text("Замовлення закладу")).to_be_visible()
    page.get_by_role("button", name="🛒").click()
    expect(search).to_be_visible()
    expect(page.get_by_role("button", name=re.compile("Чек порожній"))).to_be_visible()
