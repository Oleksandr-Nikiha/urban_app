"""
Штат у веб-адмінці: зміна ролі існуючому працівнику і видача PIN для POS.
Ланцюг перевіряється до кінця: кнопка в адмінці → API → хеш у БД → справжній вхід у POS.
Кожен тест створює власних співробітників, спільних тестових людей не чіпає.
"""

import httpx
from conftest import ADMIN_TELEGRAM_ID, ADMIN_URL, POS_URL, WAITER_TELEGRAM_ID, telegram_init_data
from playwright.sync_api import Page, expect


def _open_staff_tab(page: Page) -> None:
    page.goto(ADMIN_URL)
    page.get_by_role("button", name="Штат і ролі").first.click()


def _card(page: Page, name: str):
    return page.locator("div.app-card").filter(has=page.get_by_text(name, exact=True))


def _save_and_read_alert(page: Page) -> str:
    """Натискає «Зберегти» і повертає текст вікна alert (форма повідомляє про помилку саме так)."""
    with page.expect_event("dialog") as dialog_info:
        page.get_by_role("button", name="Зберегти").click()
    dialog = dialog_info.value
    message = dialog.message
    dialog.accept()
    return message


def _staff_row(api: httpx.Client, headers: dict[str, str], staff_id: int) -> dict:
    rows = api.get("/admin/managers", headers=headers).json()
    return next(r for r in rows if r["id"] == staff_id)


def test_admin_changes_waiter_to_courier(
    admin_page: Page, api: httpx.Client, admin_headers: dict[str, str], create_staff
) -> None:
    staff = create_staff(role="waiter", pin="7391")
    _open_staff_tab(admin_page)

    card = _card(admin_page, staff["name"])
    expect(card.get_by_text("Офіціант", exact=True)).to_be_visible()
    expect(card.get_by_text("PIN для POS задано")).to_be_visible()
    card.get_by_title("Редагувати").click()

    admin_page.get_by_test_id("staff-role-select").select_option("courier")
    admin_page.get_by_role("button", name="Зберегти").click()

    expect(card.get_by_text("Кур'єр", exact=True)).to_be_visible()
    # Кур'єру PIN не потрібен: індикатора і кнопки видачі PIN немає
    expect(card.get_by_text("PIN для POS")).to_have_count(0)
    expect(card.get_by_title("Видати новий PIN для POS")).to_have_count(0)

    stored = _staff_row(api, admin_headers, staff["id"])
    assert stored["role"] == "courier" and stored["has_pin"] is False
    # Зник зі списку входу POS, а старий PIN більше не пускає
    assert staff["name"] not in [s["staff_name"] for s in api.get("/pos/staff").json()]
    assert api.post("/pos/auth/pin", json={"staff_id": staff["id"], "pin": "7391"}).status_code == 401


def test_admin_assigns_cashier_role_needs_location(
    admin_page: Page, api: httpx.Client, admin_headers: dict[str, str], create_staff
) -> None:
    staff = create_staff(role="courier", pin=None, location_id=None)
    _open_staff_tab(admin_page)

    card = _card(admin_page, staff["name"])
    card.get_by_title("Редагувати").click()
    admin_page.get_by_test_id("staff-role-select").select_option("cashier")

    # Без закладу касир бачив би в POS усі заклади: браузер не відпускає форму, поле позначене обов'язковим
    location = admin_page.get_by_label("Заклад (прив'язка) *")
    admin_page.get_by_role("button", name="Зберегти").click()
    assert location.evaluate("el => el.validity.valueMissing") is True
    assert _staff_row(api, admin_headers, staff["id"])["role"] == "courier"

    location.select_option(index=1)
    admin_page.get_by_role("button", name="Зберегти").click()
    expect(card.get_by_text("Касир", exact=True)).to_be_visible()
    assert _staff_row(api, admin_headers, staff["id"])["role"] == "cashier"


def test_admin_issues_new_pin_and_waiter_logs_in_with_it(
    admin_page: Page, api: httpx.Client, admin_headers: dict[str, str], create_staff
) -> None:
    staff = create_staff(role="waiter", pin="7391")
    old_session = api.post("/pos/auth/pin", json={"staff_id": staff["id"], "pin": "7391"}).json()["token"]
    assert api.get("/pos/orders", params={"location_id": 1}, headers={"Authorization": f"Bearer {old_session}"}).status_code == 200

    _open_staff_tab(admin_page)
    admin_page.once("dialog", lambda d: d.accept())  # «Видати новий PIN?»
    _card(admin_page, staff["name"]).get_by_title("Видати новий PIN для POS").click()

    pin = admin_page.get_by_test_id("issued-pin").inner_text().strip()
    assert len(pin) == 4 and pin.isdigit() and pin != "7391"
    admin_page.get_by_role("button", name="Готово").click()
    expect(admin_page.get_by_test_id("issued-pin")).to_have_count(0)

    # Старий PIN і стара сесія мертві, новий PIN працює
    assert api.get("/pos/orders", params={"location_id": 1}, headers={"Authorization": f"Bearer {old_session}"}).status_code == 401
    assert api.post("/pos/auth/pin", json={"staff_id": staff["id"], "pin": "7391"}).status_code == 401

    # Справжній вхід у POS-терміналі за виданим PIN
    pos = admin_page.context.new_page()
    pos.goto(POS_URL)
    pos.get_by_role("button", name=staff["name"]).click()
    keypad = pos.locator("div.grid-cols-3")
    for digit in pin:
        keypad.get_by_role("button", name=digit, exact=True).click()
    expect(pos.get_by_role("button", name="Термінал")).to_be_visible()
    assert _staff_row(api, admin_headers, staff["id"])["has_pin"] is True


def test_admin_cannot_change_own_role(admin_page: Page, api: httpx.Client, admin_headers: dict[str, str]) -> None:
    me = next(r for r in api.get("/admin/managers", headers=admin_headers).json() if r["telegram_id"] == ADMIN_TELEGRAM_ID)
    _open_staff_tab(admin_page)

    card = admin_page.locator("div.app-card").filter(has=admin_page.get_by_text(f"ID: {ADMIN_TELEGRAM_ID}"))
    card.get_by_title("Редагувати").click()
    admin_page.get_by_test_id("staff-role-select").select_option("courier")

    assert "власного акаунта" in _save_and_read_alert(admin_page)
    assert _staff_row(api, admin_headers, me["id"])["role"] == "admin"


def test_courier_with_leftover_pin_cannot_use_pos(api: httpx.Client, create_staff) -> None:
    """Навіть якщо в кур'єра в БД лишився PIN (старі дані), у POS його немає: ні в списку, ні на вході."""
    courier = create_staff(role="courier", pin="7391")
    assert courier["name"] not in [s["staff_name"] for s in api.get("/pos/staff").json()]
    assert api.post("/pos/auth/pin", json={"staff_id": courier["id"], "pin": "7391"}).status_code == 401


def test_panel_flag_for_waiter_and_admin(api: httpx.Client, seeded_staff: None) -> None:
    """Мініап питає /admin/me, щоб показати кнопку адмінки: офіціант панелі не має, і це не помилка сервера."""
    waiter = api.get("/admin/me", headers={"X-Telegram-Init-Data": telegram_init_data(WAITER_TELEGRAM_ID)})
    assert waiter.status_code == 200, waiter.text
    assert waiter.json()["is_staff"] is False

    admin = api.get("/admin/me", headers={"X-Telegram-Init-Data": telegram_init_data(ADMIN_TELEGRAM_ID)})
    assert admin.status_code == 200 and admin.json()["role"] == "admin"
