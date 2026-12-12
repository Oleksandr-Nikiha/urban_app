"""
Сайт закладу (web-shop, бренд pizza) у справжньому браузері проти реального API:
меню з БД, кошик і оформлення замовлення гостем (режим «Без входу»),
запам'ятовування клієнта на пристрої й автозаповнення наступного чекауту.
"""

import json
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


def test_guest_details_are_remembered_and_autofill_next_checkout(page: Page, simple_product: dict) -> None:
    """Після замовлення сайт запам'ятовує гостя на пристрої, а наступний чекаут уже заповнений; «Очистити» все стирає."""
    page.goto(SHOP_URL)
    _add_to_cart(page, simple_product["name"])
    _open_checkout(page)
    page.get_by_role("button", name=re.compile("Самовивіз")).click()
    page.get_by_placeholder("Як до вас звертатися?").fill("Олена Тест")
    page.get_by_placeholder("+380 (XX) XXX-XX-XX").fill("+380671112233")
    with page.expect_response(
        lambda r: r.url.endswith("/orders/web") and r.request.method == "POST"
    ) as response_info:
        page.get_by_role("button", name=re.compile("Підтвердити замовлення")).click()
    order = response_info.value.json()
    expect(page.get_by_text("Замовлення успішно передано до закладу")).to_be_visible()

    # Що сайт записав на пристрій: останнє замовлення, історія й контакти гостя
    storage = page.evaluate(
        """() => ({
            last: localStorage.getItem('urban_last_order_id'),
            history: localStorage.getItem('urban_orders_history'),
            customer: localStorage.getItem('urban_customer_details_v1'),
        })"""
    )
    assert storage["last"] == str(order["id"])
    assert order["id"] in json.loads(storage["history"])
    customer = json.loads(storage["customer"])
    assert customer["name"] == "Олена Тест" and customer["phone"] == "+380671112233"

    # Новий візит: кошик порожній, але чекаут пам'ятає гостя
    page.goto(SHOP_URL)
    _add_to_cart(page, simple_product["name"])
    _open_checkout(page)
    expect(page.get_by_text("Ваші дані автозаповнено")).to_be_visible()
    expect(page.get_by_placeholder("Як до вас звертатися?")).to_have_value("Олена Тест")
    expect(page.get_by_placeholder("+380 (XX) XXX-XX-XX")).to_have_value(re.compile(r"67.*111.*22.*33"))

    # «Очистити» стирає і поля, і збережені на пристрої дані
    page.get_by_role("button", name="Очистити").click()
    expect(page.get_by_text("Ваші дані автозаповнено")).to_have_count(0)
    expect(page.get_by_placeholder("Як до вас звертатися?")).to_have_value("")
    assert page.evaluate("localStorage.getItem('urban_customer_details_v1')") is None


def test_submit_button_locks_while_order_is_in_flight(page: Page, simple_product: dict) -> None:
    """Поки запит летить, кнопка заблокована: подвійний клік не створює два замовлення."""
    held: list = []
    page.route(
        "**/orders/web",
        lambda route: held.append(route) if route.request.method == "POST" else route.fallback(),
    )
    page.goto(SHOP_URL)
    _add_to_cart(page, simple_product["name"])
    _open_checkout(page)
    page.get_by_role("button", name=re.compile("Самовивіз")).click()
    page.get_by_placeholder("Як до вас звертатися?").fill("Олена Тест")
    page.get_by_placeholder("+380 (XX) XXX-XX-XX").fill("+380632223344")

    page.get_by_role("button", name=re.compile("Підтвердити замовлення")).click()
    in_flight = page.get_by_role("button", name=re.compile(r"Оформлення\.\.\."))
    expect(in_flight).to_be_disabled()

    in_flight.click(force=True)  # другий клік по заблокованій кнопці
    page.wait_for_timeout(300)
    assert len(held) == 1, f"Відправлено {len(held)} запитів замість одного"

    # fallback, а не continue_: запит має пройти далі через перенаправлення на API з conftest
    held[0].fallback()
    expect(page.get_by_text("Замовлення успішно передано до закладу")).to_be_visible()
