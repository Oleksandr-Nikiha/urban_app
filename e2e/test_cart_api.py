"""
Кошик Mini App через API (без браузера): додавання з опціями, злиття однакових позицій, зміна кількості,
варіанта й опцій, видалення, очищення, ізоляція між клієнтами.

Це страховка для `services/cart_service.py`: логіка кошика (перевірка груп опцій, ключ опцій, масштабування
опцій разом із кількістю, злиття позицій) майже не покрита моками, а помилка тут тихо псує ціну замовлення.
Кожен тест працює зі своїм клієнтом (`create_user`), спільних даних не чіпає.
"""

import asyncio
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager

import asyncpg
import httpx
import pytest
from conftest import DATABASE_URL, LOCATION_ID, telegram_init_data

# Групи опцій із сиду
SAUCE_GROUP = 2  # «Соус до картоплі»: 1–5 на порцію, перший безкоштовний, далі по 20 ₴
DRINK_GROUP = 3  # «Напій 0.5 л»: рівно один на порцію, безкоштовно
KETCHUP, CHEESE_SAUCE = 192, 193
COLA, FANTA = 174, 178


async def _execute(sql: str, *args) -> None:
    conn = await asyncpg.connect(DATABASE_URL)
    try:
        await conn.execute(sql, *args)
    finally:
        await conn.close()


def run_sql(sql: str, *args) -> None:
    with ThreadPoolExecutor(max_workers=1) as pool:
        pool.submit(asyncio.run, _execute(sql, *args)).result()


@contextmanager
def tampered(apply_sql: str, restore_sql: str, *args) -> Iterator[None]:
    """Тимчасово міняє сід (наприклад, робить товар недоступним) і гарантовано повертає назад."""
    run_sql(apply_sql, *args)
    try:
        yield
    finally:
        run_sql(restore_sql, *args)


def _find_product(api: httpx.Client, name: str) -> dict:
    for category in api.get("/categories", params={"location_id": LOCATION_ID}).json():
        if category.get("parent_id") is None:
            continue
        for item in api.get(f"/categories/{category['id']}/products").json():
            if item["name"] == name:
                return api.get(f"/products/{item['id']}").json()
    pytest.fail(f"У сиді немає товару «{name}»")


@pytest.fixture(scope="module")
def box(api: httpx.Client) -> dict:
    """«Чікен рол бокс»: обов'язкові соуси й напій."""
    return _find_product(api, "Чікен рол бокс")


@pytest.fixture(scope="module")
def pizza(api: httpx.Client) -> dict:
    """«Піца з Верони»: чотири розміри, без груп опцій."""
    return _find_product(api, "Піца з Верони")


@pytest.fixture(scope="module")
def set_with_extras(api: httpx.Client) -> dict:
    """«Супер філадельфія сет»: необов'язкові васабі, імбир і прибори."""
    return _find_product(api, "Супер філадельфія сет")


@pytest.fixture
def cart(api: httpx.Client, create_user):
    """Кошик свіжого клієнта: методи повертають відповідь API, заголовок підписується автоматично."""
    headers = {"X-Telegram-Init-Data": telegram_init_data(create_user()["telegram_id"])}

    class Cart:
        def __init__(self) -> None:
            self.headers = headers

        def get(self) -> httpx.Response:
            return api.get("/cart", headers=headers)

        def add(self, variant_id: int, qty: int = 1, options: list[dict] | None = None) -> httpx.Response:
            return api.post(
                "/cart/items",
                json={"variant_id": variant_id, "qty": qty, "options": options or []},
                headers=headers,
            )

        def patch(self, item_id: int, **body) -> httpx.Response:
            return api.patch(f"/cart/items/{item_id}", json=body, headers=headers)

        def delete(self, item_id: int) -> httpx.Response:
            return api.delete(f"/cart/items/{item_id}", headers=headers)

        def clear(self) -> httpx.Response:
            return api.delete("/cart", headers=headers)

    return Cart()


def opt(group_id: int, variant_id: int, qty: int = 1) -> dict:
    return {"group_id": group_id, "variant_id": variant_id, "qty": qty}


def box_options(sauce: int = KETCHUP, drink: int = COLA, sauce_qty: int = 1, drink_qty: int = 1) -> list[dict]:
    return [opt(SAUCE_GROUP, sauce, sauce_qty), opt(DRINK_GROUP, drink, drink_qty)]


def _items(response: httpx.Response) -> list[dict]:
    assert response.status_code == 200, response.text
    return response.json()["items"]


def _option_qtys(item: dict) -> dict[tuple[int, int], int]:
    return {(o["group_id"], o["variant_id"]): o["qty"] for o in item["options"]}


def test_cart_requires_telegram_auth(api: httpx.Client) -> None:
    assert api.get("/cart").status_code == 401
    assert api.post("/cart/items", json={"variant_id": 1, "qty": 1}).status_code == 401
    assert api.get("/cart", headers={"X-Telegram-Init-Data": "hash=bad"}).status_code == 401


def test_empty_cart_and_simple_item_total(cart, pizza: dict) -> None:
    empty = cart.get()
    assert empty.status_code == 200 and empty.json() == {"items": [], "total": 0.0}

    variant = pizza["variants"][1]
    added = cart.add(variant["id"], qty=2)
    assert added.status_code == 200, added.text
    body = added.json()
    assert len(body["items"]) == 1
    item = body["items"][0]
    assert item["product_id"] == pizza["id"] and item["variant_id"] == variant["id"]
    assert item["product_name"] == pizza["name"] and item["variant_label"] == variant["label"]
    assert item["qty"] == 2 and item["price"] == variant["price"]
    assert item["subtotal"] == body["total"] == round(variant["price"] * 2, 2)
    assert item["options"] == [] and item["location_id"] == LOCATION_ID
    # Те саме віддає і GET
    assert cart.get().json() == body


def test_same_item_merges_and_different_variant_is_separate(cart, pizza: dict) -> None:
    small, medium = pizza["variants"][0], pizza["variants"][1]
    cart.add(small["id"], qty=1)
    again = cart.add(small["id"], qty=2)
    items = _items(again)
    assert len(items) == 1 and items[0]["qty"] == 3

    other = cart.add(medium["id"], qty=1)
    items = _items(other)
    assert [(i["variant_id"], i["qty"]) for i in items] == [(small["id"], 3), (medium["id"], 1)]
    assert other.json()["total"] == round(small["price"] * 3 + medium["price"], 2)


def test_item_limit_is_fifty(cart, pizza: dict) -> None:
    variant_id = pizza["variants"][0]["id"]
    assert cart.add(variant_id, qty=49).status_code == 200
    # Рівно 50 ще можна, 51-шу — вже ні
    assert _items(cart.add(variant_id, qty=1))[0]["qty"] == 50
    over = cart.add(variant_id, qty=1)
    assert over.status_code == 400 and "50" in over.json()["detail"]
    assert _items(cart.get())[0]["qty"] == 50
    assert cart.add(variant_id, qty=51).status_code == 422


def test_options_are_priced_with_free_quota_and_merge_by_selection(cart, box: dict) -> None:
    variant = box["variants"][0]
    base = variant["price"]

    # Один соус безкоштовний
    first = cart.add(variant["id"], options=box_options(sauce_qty=1))
    item = _items(first)[0]
    assert item["subtotal"] == base
    assert _option_qtys(item) == {(SAUCE_GROUP, KETCHUP): 1, (DRINK_GROUP, COLA): 1}
    assert {o["name"] for o in item["options"]} >= {"Кетчуп"}

    # Другий кетчуп у тій самій позиції платний: 20 ₴; інший вибір — окрема позиція
    other = cart.add(variant["id"], options=box_options(sauce_qty=2))
    items = _items(other)
    assert len(items) == 2
    assert items[1]["subtotal"] == base + 20
    assert other.json()["total"] == base + (base + 20)

    # Той самий вибір, що й у першої позиції, зливається в неї: кількості страви й опцій складаються
    merged = cart.add(variant["id"], options=box_options(sauce_qty=1))
    items = _items(merged)
    assert len(items) == 2
    assert items[0]["qty"] == 2
    assert _option_qtys(items[0]) == {(SAUCE_GROUP, KETCHUP): 2, (DRINK_GROUP, COLA): 2}
    # Квота безкоштовних росте разом із кількістю страв: 2 соуси на 2 страви — безкоштовно
    assert items[0]["subtotal"] == base * 2


def test_add_validates_option_groups(cart, box: dict, set_with_extras: dict) -> None:
    variant_id = box["variants"][0]["id"]

    def detail(response: httpx.Response) -> str:
        assert response.status_code == 400, response.text
        return response.json()["detail"]

    # Обов'язкові групи не вибрані
    assert "Група" in detail(cart.add(variant_id))
    assert "вибрано 0" in detail(cart.add(variant_id, options=[opt(SAUCE_GROUP, KETCHUP)]))
    # Забагато (максимум 5 соусів на порцію)
    assert "вибрано 6" in detail(cart.add(variant_id, options=box_options(sauce_qty=6)))
    # Дубль однієї пари група/варіант
    assert "Дублювання" in detail(
        cart.add(variant_id, options=[opt(SAUCE_GROUP, KETCHUP), opt(SAUCE_GROUP, KETCHUP), opt(DRINK_GROUP, COLA)])
    )
    # Група чужого товару
    assert "не належить" in detail(cart.add(variant_id, options=[*box_options(), opt(4, 196)]))
    # Варіант не з цієї групи
    assert "недоступна" in detail(cart.add(variant_id, options=box_options(sauce=COLA)))
    # Кількість страв масштабує вимоги: для двох страв потрібно два напої
    assert "вибрано 1" in detail(cart.add(variant_id, qty=2, options=box_options(sauce_qty=2, drink_qty=1)))
    # Нічого не потрапило в кошик
    assert _items(cart.get()) == []

    unknown = cart.add(999_999)
    assert unknown.status_code == 404
    # Необов'язкові групи можна пропустити
    assert cart.add(set_with_extras["variants"][0]["id"]).status_code == 200


def test_patch_quantity_scales_options_and_total(cart, pizza: dict, box: dict) -> None:
    pizza_item = _items(cart.add(pizza["variants"][0]["id"], qty=1))[0]
    after = cart.patch(pizza_item["id"], qty=4)
    assert after.status_code == 200, after.text
    assert after.json()["items"][0]["qty"] == 4
    assert after.json()["items"][0]["subtotal"] == round(pizza["variants"][0]["price"] * 4, 2)

    # Опції пропорційно ростуть із кількістю страв
    box_item = _items(cart.add(box["variants"][0]["id"], options=box_options(sauce_qty=2)))[1]
    scaled = cart.patch(box_item["id"], qty=3)
    assert scaled.status_code == 200, scaled.text
    item = next(i for i in scaled.json()["items"] if i["id"] == box_item["id"])
    assert item["qty"] == 3
    assert _option_qtys(item) == {(SAUCE_GROUP, KETCHUP): 6, (DRINK_GROUP, COLA): 3}
    # 6 соусів на 3 страви, безкоштовно 3 → платних 3 × 20
    assert item["subtotal"] == box["variants"][0]["price"] * 3 + 60

    # Той самий ключ опцій після масштабування: наступне додавання зливається, а не дублюється
    again = cart.add(box["variants"][0]["id"], options=box_options(sauce_qty=2))
    assert [i["qty"] for i in _items(again) if i["id"] == box_item["id"]] == [4]


def test_patch_quantity_rejects_asymmetric_options(cart, box: dict) -> None:
    variant_id = box["variants"][0]["id"]
    # 2 страви, 3 соуси: 3 не ділиться на 2, тож масштабувати нема за яким правилом
    item = _items(cart.add(variant_id, qty=2, options=box_options(sauce_qty=3, drink_qty=2)))[0]
    refused = cart.patch(item["id"], qty=3)
    assert refused.status_code == 409 and "несиметрично" in refused.json()["detail"]
    unchanged = _items(cart.get())[0]
    assert unchanged["qty"] == 2 and _option_qtys(unchanged) == {(SAUCE_GROUP, KETCHUP): 3, (DRINK_GROUP, COLA): 2}


def test_patch_options_replaces_selection_and_merges_into_equal_item(cart, box: dict) -> None:
    variant_id = box["variants"][0]["id"]
    price = box["variants"][0]["price"]
    first = _items(cart.add(variant_id, options=box_options(sauce=KETCHUP, drink=FANTA)))[0]
    second = _items(cart.add(variant_id, options=box_options(sauce=CHEESE_SAUCE, drink=FANTA)))[1]

    # Зміна вибору без збігів: опції першої позиції замінено
    changed = cart.patch(first["id"], options=box_options(sauce=KETCHUP, sauce_qty=3, drink=COLA))
    assert changed.status_code == 200, changed.text
    items = changed.json()["items"]
    assert len(items) == 2
    assert _option_qtys(items[0]) == {(SAUCE_GROUP, KETCHUP): 3, (DRINK_GROUP, COLA): 1}
    assert items[0]["subtotal"] == price + 40

    # Вибір став таким самим, як у другої позиції → позиції зливаються в одну (друга), перша зникає
    merged = cart.patch(first["id"], options=box_options(sauce=CHEESE_SAUCE, drink=FANTA))
    items = _items(merged)
    assert [i["id"] for i in items] == [second["id"]]
    assert items[0]["qty"] == 2
    assert _option_qtys(items[0]) == {(SAUCE_GROUP, CHEESE_SAUCE): 2, (DRINK_GROUP, FANTA): 2}
    assert items[0]["subtotal"] == price * 2

    # Хибний вибір відхиляється і нічого не змінює
    bad = cart.patch(items[0]["id"], options=[opt(SAUCE_GROUP, KETCHUP)])
    assert bad.status_code == 400
    assert _option_qtys(_items(cart.get())[0]) == {(SAUCE_GROUP, CHEESE_SAUCE): 2, (DRINK_GROUP, FANTA): 2}


def test_patch_variant_and_merge_of_sizes(cart, pizza: dict) -> None:
    small, medium = pizza["variants"][0], pizza["variants"][1]
    first = _items(cart.add(small["id"], qty=2))[0]

    resized = cart.patch(first["id"], variant_id=medium["id"], options=[])
    assert resized.status_code == 200, resized.text
    item = resized.json()["items"][0]
    assert item["variant_id"] == medium["id"] and item["qty"] == 2 and item["subtotal"] == medium["price"] * 2

    # Інший розмір уже є в кошику: позиції зливаються
    second = _items(cart.add(small["id"], qty=1))[1]
    joined = _items(cart.patch(second["id"], variant_id=medium["id"], options=[]))
    assert len(joined) == 1 and joined[0]["variant_id"] == medium["id"] and joined[0]["qty"] == 3

    # Зміна кількості разом з опціями: qty і variant беруться з тіла запиту
    both = cart.patch(joined[0]["id"], variant_id=small["id"], qty=5, options=[])
    item = both.json()["items"][0]
    assert (item["variant_id"], item["qty"]) == (small["id"], 5)

    missing_variant = cart.patch(item["id"], variant_id=999_999, options=[])
    assert missing_variant.status_code == 404


def test_delete_and_clear(cart, pizza: dict, box: dict) -> None:
    first = _items(cart.add(pizza["variants"][0]["id"]))[0]
    cart.add(box["variants"][0]["id"], options=box_options())
    cart.add(pizza["variants"][1]["id"], qty=2)

    removed = cart.delete(first["id"])
    assert removed.status_code == 200, removed.text
    items = removed.json()["items"]
    assert [i["product_name"] for i in items] == [box["name"], pizza["name"]]
    assert removed.json()["total"] == round(sum(i["subtotal"] for i in items), 2)

    assert cart.delete(first["id"]).status_code == 404

    cleared = cart.clear()
    assert cleared.status_code == 200 and cleared.json() == {"items": [], "total": 0.0}
    assert cart.clear().status_code == 200
    assert cart.get().json()["items"] == []


def test_carts_are_isolated_between_clients(api: httpx.Client, create_user, pizza: dict) -> None:
    alice = {"X-Telegram-Init-Data": telegram_init_data(create_user()["telegram_id"])}
    bob = {"X-Telegram-Init-Data": telegram_init_data(create_user()["telegram_id"])}
    variant_id = pizza["variants"][0]["id"]
    added = api.post("/cart/items", json={"variant_id": variant_id, "qty": 1}, headers=alice)
    item_id = added.json()["items"][0]["id"]

    assert api.get("/cart", headers=bob).json()["items"] == []
    assert api.patch(f"/cart/items/{item_id}", json={"qty": 9}, headers=bob).status_code == 404
    assert api.delete(f"/cart/items/{item_id}", headers=bob).status_code == 404
    api.delete("/cart", headers=bob)
    survived = api.get("/cart", headers=alice).json()["items"]
    assert [(i["id"], i["qty"]) for i in survived] == [(item_id, 1)]


def test_group_free_quota_is_counted_per_group_and_scales_with_quantity(cart, set_with_extras: dict) -> None:
    variant = set_with_extras["variants"][0]
    base = variant["price"]  # 1250
    wasabi, ginger, sticks = (opt(4, 196, 3), opt(5, 197, 1), opt(6, 198, 2))
    # Безкоштовні 2 васабі й 2 імбиру на страву, 10 приборів: платна лише одна порція васабі
    one = _items(cart.add(variant["id"], options=[wasabi, ginger, sticks]))[0]
    assert one["subtotal"] == base + 20
    assert [(o["group_id"], o["variant_id"], o["qty"]) for o in one["options"]] == [(4, 196, 3), (5, 197, 1), (6, 198, 2)]

    cart.clear()
    # Дві страви: квота подвоюється (4 безкоштовні), 5 порцій васабі → одна платна
    two = _items(cart.add(variant["id"], qty=2, options=[opt(4, 196, 5)]))[0]
    assert two["qty"] == 2 and two["subtotal"] == base * 2 + 20
    # Забагато на одну страву: максимум 5 васабі на страву, для двох страв 10
    too_many = cart.add(variant["id"], qty=2, options=[opt(4, 196, 11)])
    assert too_many.status_code == 400 and "вибрано 11" in too_many.json()["detail"]


def test_unavailable_product_variant_and_option_are_refused(cart, api: httpx.Client, box: dict, pizza: dict) -> None:
    variant_id = box["variants"][0]["id"]
    pizza_variant = pizza["variants"][2]["id"]

    with tampered("UPDATE product_variants SET is_available = false WHERE id = $1", "UPDATE product_variants SET is_available = true WHERE id = $1", pizza_variant):
        gone = cart.add(pizza_variant)
        assert gone.status_code == 409 and "недоступний" in gone.json()["detail"]
    with tampered("UPDATE products SET is_available = false WHERE id = $1", "UPDATE products SET is_available = true WHERE id = $1", pizza["id"]):
        assert cart.add(pizza["variants"][0]["id"]).status_code == 409
    with tampered(
        "UPDATE option_group_items SET is_available = false WHERE group_id = $1 AND variant_id = $2",
        "UPDATE option_group_items SET is_available = true WHERE group_id = $1 AND variant_id = $2",
        SAUCE_GROUP,
        CHEESE_SAUCE,
    ):
        refused = cart.add(variant_id, options=box_options(sauce=CHEESE_SAUCE))
        assert refused.status_code == 400 and "недоступна" in refused.json()["detail"]
        assert cart.add(variant_id, options=box_options(sauce=KETCHUP)).status_code == 200

    # Позицію, що вже в кошику, не можна переключити на недоступний варіант або опцію
    item = next(i for i in _items(cart.add(pizza["variants"][0]["id"])) if i["product_id"] == pizza["id"])
    with tampered("UPDATE product_variants SET is_available = false WHERE id = $1", "UPDATE product_variants SET is_available = true WHERE id = $1", pizza_variant):
        switched = cart.patch(item["id"], variant_id=pizza_variant, options=[])
        assert switched.status_code == 409
    with tampered("UPDATE products SET is_available = false WHERE id = $1", "UPDATE products SET is_available = true WHERE id = $1", pizza["id"]):
        switched = cart.patch(item["id"], variant_id=pizza["variants"][1]["id"], options=[])
        assert switched.status_code == 409 and "недоступний" in switched.json()["detail"]
    still = next(i for i in _items(cart.get()) if i["id"] == item["id"])
    assert still["variant_id"] == pizza["variants"][0]["id"]
    box_item = next(i for i in _items(cart.get()) if i["product_id"] == box["id"])
    with tampered(
        "UPDATE option_group_items SET is_available = false WHERE group_id = $1 AND variant_id = $2",
        "UPDATE option_group_items SET is_available = true WHERE group_id = $1 AND variant_id = $2",
        SAUCE_GROUP,
        CHEESE_SAUCE,
    ):
        refused = cart.patch(box_item["id"], options=box_options(sauce=CHEESE_SAUCE))
        assert refused.status_code == 400 and "недоступна" in refused.json()["detail"]


def test_patch_options_validation_errors_leave_cart_unchanged(cart, box: dict) -> None:
    variant_id = box["variants"][0]["id"]
    item = _items(cart.add(variant_id, options=box_options(sauce_qty=2)))[0]
    before = cart.get().json()

    def refused(**body) -> str:
        response = cart.patch(item["id"], **body)
        assert response.status_code == 400, response.text
        return response.json()["detail"]

    assert "Дублювання" in refused(options=[opt(SAUCE_GROUP, KETCHUP), opt(SAUCE_GROUP, KETCHUP), opt(DRINK_GROUP, COLA)])
    assert "не належить" in refused(options=[*box_options(), opt(4, 196)])
    assert "вибрано 6" in refused(options=box_options(sauce_qty=6))
    assert "недоступна" in refused(options=box_options(sauce=COLA))
    # Нова кількість змінює вимоги: для двох страв потрібно два напої
    assert "вибрано 1" in refused(qty=2, options=box_options(sauce_qty=2, drink_qty=1))
    assert cart.get().json() == before

    unknown = cart.patch(999_999_999, qty=2)
    assert unknown.status_code == 404 and "не знайдено" in unknown.json()["detail"]


def test_patch_options_with_new_quantity_merges_scaled_selection(cart, box: dict) -> None:
    variant_id = box["variants"][0]["id"]
    price = box["variants"][0]["price"]
    # Позиція B: 1 страва, кетчуп + кола; позиція A: 2 страви, сирний соус + фанта
    b = _items(cart.add(variant_id, options=box_options(sauce=KETCHUP, drink=COLA)))[0]
    a = _items(cart.add(variant_id, qty=2, options=box_options(sauce=CHEESE_SAUCE, drink=FANTA, sauce_qty=2, drink_qty=2)))[1]

    # A стає такою ж, як B (кетчуп + кола, але на 2 страви): позиції зливаються в B, страв стає 3
    merged = cart.patch(a["id"], options=box_options(sauce=KETCHUP, drink=COLA, sauce_qty=2, drink_qty=2))
    assert merged.status_code == 200, merged.text
    items = merged.json()["items"]
    assert [i["id"] for i in items] == [b["id"]]
    assert items[0]["qty"] == 3
    assert _option_qtys(items[0]) == {(SAUCE_GROUP, KETCHUP): 3, (DRINK_GROUP, COLA): 3}
    assert items[0]["subtotal"] == price * 3


def test_patch_options_merge_of_asymmetric_selection_keeps_current_arithmetic(cart, box: dict) -> None:
    """Поточна поведінка злиття несиметричного вибору (3 соуси на 2 страви): зафіксована як є, щоб рефакторинг її не змінив."""
    variant_id = box["variants"][0]["id"]
    b = _items(cart.add(variant_id, options=box_options(sauce=CHEESE_SAUCE, sauce_qty=3, drink=COLA)))[0]
    a = _items(cart.add(variant_id, qty=2, options=box_options(sauce=KETCHUP, drink=FANTA, sauce_qty=2, drink_qty=2)))[1]

    merged = cart.patch(a["id"], options=box_options(sauce=CHEESE_SAUCE, sauce_qty=3, drink=COLA, drink_qty=2))
    assert merged.status_code == 200, merged.text
    items = merged.json()["items"]
    assert [i["id"] for i in items] == [b["id"]]
    assert items[0]["qty"] == 3
    assert _option_qtys(items[0]) == {(SAUCE_GROUP, CHEESE_SAUCE): 4, (DRINK_GROUP, COLA): 3}


def test_patch_quantity_needs_options_when_item_has_none(api: httpx.Client, cart, box: dict, create_user) -> None:
    """Позиція без опцій для страви з обов'язковими групами (потрапила в кошик до появи правил): кількість змінити не можна."""
    telegram_id = create_user()["telegram_id"]
    headers = {"X-Telegram-Init-Data": telegram_init_data(telegram_id)}
    run_sql("INSERT INTO carts (telegram_id) VALUES ($1)", telegram_id)
    run_sql(
        "INSERT INTO cart_items (cart_id, variant_id, qty, options_key) SELECT id, $2, 1, '' FROM carts WHERE telegram_id = $1",
        telegram_id,
        box["variants"][0]["id"],
    )
    item = api.get("/cart", headers=headers).json()["items"][0]

    refused = api.patch(f"/cart/items/{item['id']}", json={"qty": 2}, headers=headers)
    assert refused.status_code == 409 and "обов'язкових опцій" in refused.json()["detail"]
    assert api.get("/cart", headers=headers).json()["items"][0]["qty"] == 1
    # Та сама кількість — нічого не змінюється і помилки нема
    assert api.patch(f"/cart/items/{item['id']}", json={"qty": 1}, headers=headers).status_code == 200


def test_patch_quantity_refuses_when_rules_no_longer_fit(cart, box: dict) -> None:
    item = _items(cart.add(box["variants"][0]["id"], options=box_options(sauce_qty=2)))[0]
    # Адмін зменшив максимум соусів до одного на страву: масштабування 2→4 соусів на 2 страви вже не вкладається
    with tampered(
        "UPDATE product_option_groups SET max_select = 1 WHERE product_id = $1 AND group_id = $2",
        "UPDATE product_option_groups SET max_select = 5 WHERE product_id = $1 AND group_id = $2",
        box["id"],
        SAUCE_GROUP,
    ):
        refused = cart.patch(item["id"], qty=2)
        assert refused.status_code == 409 and "масштабувати" in refused.json()["detail"]
    after = _items(cart.get())[0]
    assert after["qty"] == 1 and _option_qtys(after)[(SAUCE_GROUP, KETCHUP)] == 2


def test_patch_with_same_selection_is_a_no_op(cart, pizza: dict, box: dict) -> None:
    small = pizza["variants"][0]
    pizza_item = _items(cart.add(small["id"], qty=2))[0]
    box_item = _items(cart.add(box["variants"][0]["id"], qty=2, options=box_options(sauce_qty=3, drink_qty=2)))[1]
    before = cart.get().json()

    # Той самий варіант і той самий вибір: позиція не зливається сама із собою й нічого не змінюється
    assert cart.patch(pizza_item["id"], variant_id=small["id"], options=[]).json() == before
    assert cart.patch(box_item["id"], options=box_options(sauce_qty=3, drink_qty=2)).json() == before
    assert cart.patch(pizza_item["id"], qty=2).json() == before
