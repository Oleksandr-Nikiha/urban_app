"""
Вкладка «Клієнти» у веб-адмінці: пошук, блокування, верифікація телефону, примітка, бонуси з історією,
видалення, перехід «У персонал». Кожен тест створює власних клієнтів напряму в БД; результат дії
перевіряється через адмінський API, тобто ланцюг «кнопка → API → БД» проходиться до кінця.
"""

import re

import httpx
from conftest import ADMIN_URL
from playwright.sync_api import Page, expect


def _open_clients_tab(page: Page, decisions: list[bool] | None = None) -> list[str]:
    """Відкриває вкладку «Клієнти» і повертає список текстів діалогів підтвердження, що з'явилися.

    Діалоги (showConfirm / window.confirm) приймаються автоматично; `decisions` задає відповіді
    по черзі (False — відхилити), коли відповіді закінчуються, діалоги приймаються.
    """
    messages: list[str] = []
    answers = list(decisions or [])

    def on_dialog(dialog) -> None:
        messages.append(dialog.message)
        if answers.pop(0) if answers else True:
            dialog.accept()
        else:
            dialog.dismiss()

    page.on("dialog", on_dialog)
    page.goto(ADMIN_URL)
    page.get_by_role("button", name="Клієнти").first.click()
    return messages


def _search(page: Page, text: str) -> None:
    page.get_by_placeholder(re.compile("Номер телефону")).fill(text)
    page.get_by_role("button", name=re.compile("Пошук")).click()


def _card(page: Page, name: str):
    return page.locator("div.app-card").filter(has=page.get_by_text(name, exact=True))


def _user(api: httpx.Client, headers: dict[str, str], user: dict) -> dict:
    rows = api.get("/admin/users", params={"query": user["phone"]}, headers=headers).json()
    return next(r for r in rows if r["id"] == user["id"])


def test_search_finds_clients_by_phone_and_name(admin_page: Page, create_user) -> None:
    first, second = create_user(), create_user()
    _open_clients_tab(admin_page)

    _search(admin_page, first["phone"])
    expect(_card(admin_page, first["name"])).to_be_visible()
    expect(_card(admin_page, second["name"])).to_have_count(0)

    _search(admin_page, second["name"])
    expect(_card(admin_page, second["name"])).to_be_visible()
    expect(_card(admin_page, first["name"])).to_have_count(0)

    # Хрестик у полі очищає пошук, і список повертається
    admin_page.get_by_role("button", name="✕").click()
    expect(admin_page.get_by_placeholder(re.compile("Номер телефону"))).to_have_value("")
    expect(_card(admin_page, first["name"])).to_be_visible()
    expect(_card(admin_page, second["name"])).to_be_visible()


def test_search_without_results_shows_empty_state(admin_page: Page) -> None:
    _open_clients_tab(admin_page)
    _search(admin_page, "немає-такого-клієнта-0000")
    expect(admin_page.get_by_text("Користувачів не знайдено")).to_be_visible()


def test_admin_blocks_and_unblocks_client(
    admin_page: Page, api: httpx.Client, admin_headers: dict[str, str], create_user
) -> None:
    user = create_user()
    _open_clients_tab(admin_page)
    _search(admin_page, user["phone"])
    card = _card(admin_page, user["name"])

    expect(card.get_by_text("Активний", exact=True)).to_be_visible()
    card.get_by_role("button", name="Заблокувати").click()
    expect(card.get_by_text("Заблоковано", exact=True)).to_be_visible()
    assert _user(api, admin_headers, user)["is_blocked"] is True

    card.get_by_role("button", name="Розблокувати").click()
    expect(card.get_by_text("Активний", exact=True)).to_be_visible()
    assert _user(api, admin_headers, user)["is_blocked"] is False


def test_admin_verifies_client_phone(
    admin_page: Page, api: httpx.Client, admin_headers: dict[str, str], create_user
) -> None:
    user = create_user()
    _open_clients_tab(admin_page)
    _search(admin_page, user["phone"])
    card = _card(admin_page, user["name"])

    expect(card.get_by_text("Не верифіковано")).to_be_visible()
    card.get_by_role("button", name="Верифікувати").click()
    expect(card.get_by_text("✓ Верифіковано")).to_be_visible()
    assert _user(api, admin_headers, user)["is_phone_verified"] is True


def test_phone_verification_asks_for_confirmation_once_each_way(
    admin_page: Page, api: httpx.Client, admin_headers: dict[str, str], create_user
) -> None:
    user = create_user()
    dialogs = _open_clients_tab(admin_page)
    _search(admin_page, user["phone"])
    card = _card(admin_page, user["name"])

    card.get_by_role("button", name="Верифікувати").click()
    expect(card.get_by_text("✓ Верифіковано")).to_be_visible()
    assert len(dialogs) == 1, dialogs
    assert "встановити верифікацію телефону" in dialogs[0] and user["name"] in dialogs[0]
    assert _user(api, admin_headers, user)["is_phone_verified"] is True

    # Зняття верифікації теж одне підтвердження, і воно попереджає, що клієнт зможе змінити номер
    card.get_by_role("button", name="Зняти вериф.").click()
    expect(card.get_by_text("Не верифіковано")).to_be_visible()
    assert len(dialogs) == 2, dialogs
    assert "зняти верифікацію телефону" in dialogs[1]
    assert "Клієнт зможе самостійно змінити свій номер" in dialogs[1]
    assert _user(api, admin_headers, user)["is_phone_verified"] is False


def test_dismissed_verification_confirmation_changes_nothing(
    admin_page: Page, api: httpx.Client, admin_headers: dict[str, str], create_user
) -> None:
    user = create_user()
    patches: list[str] = []
    admin_page.on(
        "request",
        lambda request: patches.append(request.url) if request.method == "PATCH" and "/admin/users/" in request.url else None,
    )
    # Перше підтвердження відхиляємо, друге приймаємо
    dialogs = _open_clients_tab(admin_page, decisions=[False, True])
    _search(admin_page, user["phone"])
    card = _card(admin_page, user["name"])

    card.get_by_role("button", name="Верифікувати").click()
    expect(card.get_by_text("Не верифіковано")).to_be_visible()
    assert len(dialogs) == 1, dialogs
    assert patches == []
    assert _user(api, admin_headers, user)["is_phone_verified"] is False

    # Після відмови кнопка працює як зазвичай: один діалог — один запит
    card.get_by_role("button", name="Верифікувати").click()
    expect(card.get_by_text("✓ Верифіковано")).to_be_visible()
    assert len(dialogs) == 2, dialogs
    assert len(patches) == 1
    assert _user(api, admin_headers, user)["is_phone_verified"] is True


def test_admin_saves_client_note(
    admin_page: Page, api: httpx.Client, admin_headers: dict[str, str], create_user
) -> None:
    user = create_user()
    _open_clients_tab(admin_page)
    _search(admin_page, user["phone"])
    card = _card(admin_page, user["name"])

    # Кнопка «Зберегти» з'являється лише коли примітку змінено
    expect(card.get_by_role("button", name="Зберегти")).to_have_count(0)
    card.get_by_placeholder(re.compile("Постійний клієнт")).fill("Просить не дзвонити у двері")
    # Кнопка зникає одразу, а запит ще летить: перед читанням з API чекаємо на відповідь
    with admin_page.expect_response(
        lambda r: r.request.method == "PATCH" and "/admin/users/" in r.url
    ) as saved:
        card.get_by_role("button", name="Зберегти").click()
    assert saved.value.ok
    expect(card.get_by_role("button", name="Зберегти")).to_have_count(0)
    assert _user(api, admin_headers, user)["admin_note"] == "Просить не дзвонити у двері"


def test_admin_manages_bonuses_and_sees_history(
    admin_page: Page, api: httpx.Client, admin_headers: dict[str, str], create_user
) -> None:
    user = create_user()
    _open_clients_tab(admin_page)
    # Аналітика фонду Urban Club видна лише головному адміну
    expect(admin_page.get_by_text("Аналітика URBAN CLUB")).to_be_visible()
    _search(admin_page, user["phone"])
    card = _card(admin_page, user["name"])

    card.get_by_role("button", name=re.compile("Бонуси")).click()
    amount = card.get_by_placeholder("Наприклад: 50")
    reason = card.get_by_placeholder(re.compile("Подарунок"))

    amount.fill("50")
    reason.fill("Подарунок на старт")
    card.get_by_role("button", name=re.compile(r"➕")).click()
    expect(card.get_by_text("✨ 50 б.")).to_be_visible()
    assert _user(api, admin_headers, user)["bonus_balance"] == 50
    expect(amount).to_have_value("")  # поля очищаються після дії

    amount.fill("20")
    card.get_by_role("button", name=re.compile(r"➖")).click()
    expect(card.get_by_text("✨ 30 б.")).to_be_visible()

    amount.fill("100")
    card.get_by_role("button", name=re.compile("Встановити")).click()
    expect(card.get_by_text("✨ 100 б.")).to_be_visible()
    assert _user(api, admin_headers, user)["bonus_balance"] == 100

    # Історія операцій: усі три дії з підписами
    card.get_by_role("button", name=re.compile("Переглянути історію")).click()
    expect(card.get_by_text("Подарунок на старт")).to_be_visible()
    expect(card.get_by_text("Списання адміністратором")).to_be_visible()
    expect(card.get_by_text("Встановлення балансу")).to_be_visible()
    expect(card.get_by_text("+50 б.")).to_be_visible()
    expect(card.get_by_text("-20 б.")).to_be_visible()
    card.get_by_role("button", name=re.compile("Приховати")).click()
    expect(card.get_by_text("Подарунок на старт")).to_have_count(0)


def test_bonus_panel_keeps_typed_values_when_toggled(admin_page: Page, create_user) -> None:
    """Закрита панель бонусів не губить введене: після повторного відкриття поля заповнені."""
    user = create_user()
    _open_clients_tab(admin_page)
    _search(admin_page, user["phone"])
    card = _card(admin_page, user["name"])

    card.get_by_role("button", name=re.compile("Бонуси")).click()
    card.get_by_placeholder("Наприклад: 50").fill("77")
    card.get_by_placeholder(re.compile("Подарунок")).fill("Тимчасова причина")
    card.get_by_role("button", name="✕ Закрити").click()
    expect(card.get_by_placeholder("Наприклад: 50")).to_have_count(0)

    card.get_by_role("button", name=re.compile("Бонуси")).click()
    expect(card.get_by_placeholder("Наприклад: 50")).to_have_value("77")
    expect(card.get_by_placeholder(re.compile("Подарунок"))).to_have_value("Тимчасова причина")


def test_telegram_id_is_copied_to_clipboard(admin_page: Page, create_user) -> None:
    user = create_user()
    admin_page.context.grant_permissions(["clipboard-read", "clipboard-write"])
    _open_clients_tab(admin_page)
    _search(admin_page, user["phone"])
    card = _card(admin_page, user["name"])

    card.get_by_title("Натисніть, щоб скопіювати Telegram ID").click()
    expect(card.get_by_text("✓ Скопійовано")).to_be_visible()
    assert admin_page.evaluate("navigator.clipboard.readText()") == str(user["telegram_id"])


def test_web_client_has_no_telegram_id_badge(admin_page: Page, create_user) -> None:
    user = create_user(with_telegram=False)
    _open_clients_tab(admin_page)
    _search(admin_page, user["phone"])
    card = _card(admin_page, user["name"])
    expect(card.get_by_text("🌐 Веб")).to_be_visible()
    expect(card.get_by_title("Натисніть, щоб скопіювати Telegram ID")).to_have_count(0)


def test_promote_client_to_staff_opens_assignment_modal(admin_page: Page, create_user) -> None:
    user = create_user()
    _open_clients_tab(admin_page)
    _search(admin_page, user["phone"])
    _card(admin_page, user["name"]).get_by_role("button", name=re.compile("У персонал")).click()
    expect(admin_page.get_by_text("Призначити співробітника")).to_be_visible()


def test_admin_deletes_client(
    admin_page: Page, api: httpx.Client, admin_headers: dict[str, str], create_user
) -> None:
    user = create_user()
    _open_clients_tab(admin_page)
    _search(admin_page, user["phone"])
    card = _card(admin_page, user["name"])

    card.get_by_title("Видалити користувача").click()
    expect(_card(admin_page, user["name"])).to_have_count(0)
    rows = api.get("/admin/users", params={"query": user["phone"]}, headers=admin_headers).json()
    assert user["id"] not in [r["id"] for r in rows]
