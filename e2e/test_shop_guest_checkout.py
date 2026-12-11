"""
Сайт закладу (web-shop, бренд pizza) у справжньому браузері проти реального API:
меню з БД, кошик і оформлення замовлення гостем (режим «Без входу»).
"""

import re

import httpx
from conftest import SHOP_URL
from playwright.sync_api import Page, expect


def _card(page: Page, product_name: str):
    return page.locator("div.group", has=page.locator("h3", has_text=product_name)).first


def _add_to_cart(page: Page, product_name: str) -> None:
    expect(_card(page, product_name)).to_be_visible()
    _card(page, product_name).get_by_role("button").click()
    page.get_by_role("button", name=re.compile("В кошик")).click()


def _open_checkout(page: Page) -> None:
    page.get_by_role("button", name=re.compile("Кошик")).first.click()
    page.get_by_role("button", name=re.compile("Оформити замовлення")).click()


def test_menu_is_rendered_from_api(page: Page, simple_product: dict) -> None:
    page.goto(SHOP_URL)
    expect(page.get_by_role("button", name=re.compile("Піца")).first).to_be_visible()
    expect(_card(page, simple_product["name"])).to_be_visible()


def test_guest_can_place_pickup_order(page: Page, api: httpx.Client, simple_product: dict) -> None:
    page.goto(SHOP_URL)
    _add_to_cart(page, simple_product["name"])
    _open_checkout(page)

    page.get_by_role("button", name=re.compile("Самовивіз")).click()
    page.get_by_placeholder("Як до вас звертатися?").fill("Олена Тест")
    page.get_by_placeholder("+380 (XX) XXX-XX-XX").fill("+380509876543")

    with page.expect_response(
        lambda r: r.url.endswith("/orders/web") and r.request.method == "POST"
    ) as response_info:
        page.get_by_role("button", name=re.compile("Підтвердити замовлення")).click()

    response = response_info.value
    assert response.status == 201, response.text()
    order = response.json()
    # Після оформлення сайт відкриває відстеження замовлення з даними клієнта
    expect(page.get_by_text("Замовлення успішно передано до закладу")).to_be_visible()
    expect(page.get_by_role("link", name="+380509876543")).to_be_visible()

    # Те, що показав сайт, справді збережено в БД
    stored = api.get(f"/orders/web/{order['id']}", params={"token": order["tracking_token"]}).json()
    assert stored["contact_name"] == "Олена Тест"
    assert stored["contact_phone"] == "+380509876543"
    assert stored["fulfillment_type"] == "pickup"
    assert stored["status"] == "pending_moderation"
    assert stored["total_price"] == simple_product["price"]


def test_empty_form_does_not_create_order(page: Page, simple_product: dict) -> None:
    created: list[str] = []
    page.on(
        "request",
        lambda r: created.append(r.url) if r.url.endswith("/orders/web") and r.method == "POST" else None,
    )
    page.goto(SHOP_URL)
    _add_to_cart(page, simple_product["name"])
    _open_checkout(page)

    page.get_by_role("button", name=re.compile("Самовивіз")).click()
    page.get_by_role("button", name=re.compile("Підтвердити замовлення")).click()
    page.wait_for_timeout(500)

    assert not created, "Замовлення створюється без імені й телефону"
    expect(page.get_by_role("button", name=re.compile("Підтвердити замовлення"))).to_be_visible()
