"""
Замовлення в адмін-панелі (/api/admin/orders) проти справжньої БД: список із фільтрами, деталі, зміна статусу,
редагування складу й полів, сповіщення клієнта, доступ менеджера лише до свого закладу.

Тести без браузера: вони страхують розбиття `routers/admin/orders` на модулі й описують відповіді так, як
їх читає веб-адмінка. Гостьові замовлення не мають Telegram-акаунта, тож повідомлень клієнту ці тести не шлють.
"""

import httpx
from conftest import LOCATION_ID, order_payload

ADMIN_LOCATION = 2


def _guest_order(api: httpx.Client, simple_product: dict, qty: int = 1) -> dict:
    created = api.post("/orders/web", json=order_payload(simple_product, qty=qty))
    assert created.status_code == 201, created.text
    return created.json()


def _detail(api: httpx.Client, headers: dict[str, str], order_id: int) -> dict:
    response = api.get(f"/admin/orders/{order_id}", headers=headers)
    assert response.status_code == 200, response.text
    return response.json()


def test_list_filters_by_status_and_location_and_respects_limit(
    api: httpx.Client, admin_headers: dict[str, str], simple_product: dict, insert_order
) -> None:
    guest = _guest_order(api, simple_product, qty=2)
    cancelled_here = insert_order(status="cancelled", location_id=ADMIN_LOCATION)
    cancelled_other = insert_order(status="cancelled", location_id=LOCATION_ID)

    everything = api.get("/admin/orders", params={"limit": 100}, headers=admin_headers).json()
    ids = [row["id"] for row in everything]
    assert ids == sorted(ids, reverse=True), "Список має йти від нових до старих"
    row = next(r for r in everything if r["id"] == guest["id"])
    assert row["status"] == "pending_moderation"
    assert row["source"] == "web_pizza"
    assert row["location_id"] == LOCATION_ID and row["location_name"]
    assert row["items_summary"] == f"{simple_product['name']} ×2"
    assert row["total_price"] == simple_product["price"] * 2

    # Фільтр за статусом і закладом працюють разом
    filtered = api.get(
        "/admin/orders", params={"status": "cancelled", "location_id": ADMIN_LOCATION}, headers=admin_headers
    ).json()
    filtered_ids = {r["id"] for r in filtered}
    assert cancelled_here in filtered_ids
    assert cancelled_other not in filtered_ids and guest["id"] not in filtered_ids
    assert {r["status"] for r in filtered} == {"cancelled"}
    assert {r["location_id"] for r in filtered} == {ADMIN_LOCATION}

    assert len(api.get("/admin/orders", params={"limit": 1}, headers=admin_headers).json()) == 1
    assert api.get("/admin/orders", params={"limit": 0}, headers=admin_headers).status_code == 422
    assert api.get("/admin/orders", params={"limit": 101}, headers=admin_headers).status_code == 422


def test_order_detail_has_groups_items_and_unknown_order_is_404(
    api: httpx.Client, admin_headers: dict[str, str], simple_product: dict
) -> None:
    guest = _guest_order(api, simple_product, qty=2)
    order = _detail(api, admin_headers, guest["id"])

    assert order["id"] == guest["id"]
    assert order["status"] == "pending_moderation"
    assert order["fulfillment_type"] == "pickup"
    assert order["contact_phone"] == guest["contact_phone"]
    assert order["total_price"] == simple_product["price"] * 2
    [group] = order["groups"]
    assert group["location_id"] == LOCATION_ID and group["location_name"]
    assert group["subtotal"] == simple_product["price"] * 2
    [item] = group["items"]
    assert item["product_name"] == simple_product["name"]
    assert item["qty"] == 2 and item["unit_price"] == simple_product["price"]
    assert item["subtotal"] == simple_product["price"] * 2
    assert item["options"] == []

    assert api.get("/admin/orders/99999999", headers=admin_headers).status_code == 404


def test_patch_status_updates_order_and_group_and_is_idempotent(
    api: httpx.Client, admin_headers: dict[str, str], simple_product: dict
) -> None:
    guest = _guest_order(api, simple_product)

    moved = api.patch(f"/admin/orders/{guest['id']}/status", json={"status": "in_progress"}, headers=admin_headers)
    assert moved.status_code == 200, moved.text
    assert moved.json()["id"] == guest["id"] and moved.json()["status"] == "in_progress"
    order = _detail(api, admin_headers, guest["id"])
    assert order["status"] == "in_progress"
    # Група має власний (вужчий) набір статусів: «в роботі» → «готується»
    assert order["groups"][0]["status"] == "cooking"

    again = api.patch(f"/admin/orders/{guest['id']}/status", json={"status": "in_progress"}, headers=admin_headers)
    assert again.status_code == 200 and again.json()["status"] == "in_progress"

    done = api.patch(f"/admin/orders/{guest['id']}/status", json={"status": "completed"}, headers=admin_headers)
    assert done.status_code == 200, done.text
    assert done.json()["status"] == "completed"
    assert _detail(api, admin_headers, guest["id"])["groups"][0]["status"] == "ready"

    # Невідомий статус — 400, а не 500, і замовлення не змінюється
    unknown = api.patch(f"/admin/orders/{guest['id']}/status", json={"status": "teleported"}, headers=admin_headers)
    assert unknown.status_code == 400, unknown.text
    assert "teleported" in unknown.json()["detail"]
    assert _detail(api, admin_headers, guest["id"])["status"] == "completed"

    missing = api.patch("/admin/orders/99999999/status", json={"status": "completed"}, headers=admin_headers)
    assert missing.status_code == 404


def test_patch_maps_every_order_status_to_its_group_status(
    api: httpx.Client, admin_headers: dict[str, str], simple_product: dict
) -> None:
    """Група замовлення має вужчий набір статусів, ніж саме замовлення: кожен статус має свою пару."""
    guest = _guest_order(api, simple_product)
    expected = [
        ("confirmed", "accepted"),
        ("in_progress", "cooking"),
        ("cooking", "cooking"),
        ("ready", "ready"),
        ("ready_for_pickup", "ready"),
        ("on_the_way", "ready"),
        ("delivering", "ready"),
        ("pending_moderation", "pending"),
        ("completed", "ready"),
        ("rejected", "cancelled"),
        ("cancelled", "cancelled"),
    ]
    for order_status, group_status in expected:
        response = api.patch(
            f"/admin/orders/{guest['id']}/status", json={"status": order_status}, headers=admin_headers
        )
        assert response.status_code == 200, f"{order_status}: {response.text}"
        order = _detail(api, admin_headers, guest["id"])
        assert (order["status"], order["groups"][0]["status"]) == (order_status, group_status)


def test_put_edits_fields_and_replaces_items_with_options(
    api: httpx.Client, admin_headers: dict[str, str], simple_product: dict
) -> None:
    guest = _guest_order(api, simple_product)
    url = f"/admin/orders/{guest['id']}"

    edited = api.put(
        url,
        headers=admin_headers,
        json={
            "scheduled_time": "  19:30  ",
            "delivery_address": "  вул. Тестова, 5  ",
            "contact_name": " Нове Імʼя ",
            "contact_phone": "+380991112233",
            "comment": " без цибулі ",
            "items": [
                {
                    "variant_id": simple_product["variant_id"],
                    "product_name": simple_product["name"],
                    "variant_label": "1 порція",
                    "unit_price": 100,
                    "qty": 2,
                    "options": [
                        {"option_group_name": "Соуси", "option_name": "Кетчуп", "price_delta": 20, "qty": 2},
                        {"option_group_name": "Соуси", "option_name": "BBQ", "price_delta": 25, "qty": 1},
                    ],
                },
                {
                    "variant_id": None,
                    "product_name": "Ручна позиція",
                    "variant_label": "—",
                    "unit_price": 33.5,
                    "qty": 1,
                    "options": [],
                },
            ],
        },
    )
    assert edited.status_code == 200, edited.text
    order = edited.json()
    assert order == _detail(api, admin_headers, guest["id"]), "PUT повертає те саме, що читається GET"

    # Поля обрізано від пробілів; склад замінено, суми перераховано: 100*2 + (20*2 + 25) = 265, плюс 33.5
    assert order["scheduled_time"] == "19:30"
    assert order["delivery_address"] == "вул. Тестова, 5"
    assert order["contact_name"] == "Нове Імʼя" and order["contact_phone"] == "+380991112233"
    assert order["comment"] == "без цибулі"
    assert order["total_price"] == 298.5
    [group] = order["groups"]
    assert group["subtotal"] == 298.5
    first, second = group["items"]
    assert first["product_name"] == simple_product["name"] and first["qty"] == 2
    assert first["subtotal"] == 265
    assert sorted((o["option_name"], o["qty"], o["price_delta"]) for o in first["options"]) == [
        ("BBQ", 1, 25),
        ("Кетчуп", 2, 20),
    ]
    assert {o["option_group_name"] for o in first["options"]} == {"Соуси"}
    assert second["product_name"] == "Ручна позиція" and second["variant_id"] is None
    assert second["subtotal"] == 33.5 and second["options"] == []

    # Порожній час скидає бажаний час; решта полів не чіпається, якщо їх не передано
    cleared = api.put(url, json={"scheduled_time": "   "}, headers=admin_headers).json()
    assert cleared["scheduled_time"] is None
    assert cleared["comment"] == "без цибулі" and cleared["total_price"] == 298.5


def test_put_status_validation_and_errors(
    api: httpx.Client, admin_headers: dict[str, str], simple_product: dict
) -> None:
    guest = _guest_order(api, simple_product)
    url = f"/admin/orders/{guest['id']}"

    confirmed = api.put(url, json={"status": " confirmed "}, headers=admin_headers)
    assert confirmed.status_code == 200, confirmed.text
    assert confirmed.json()["status"] == "confirmed"

    bad = api.put(url, json={"status": "teleported"}, headers=admin_headers)
    assert bad.status_code == 400 and "teleported" in bad.json()["detail"]
    assert _detail(api, admin_headers, guest["id"])["status"] == "confirmed"

    empty = api.put(url, json={"items": []}, headers=admin_headers)
    assert empty.status_code == 400 and "порожнім" in empty.json()["detail"]
    assert _detail(api, admin_headers, guest["id"])["total_price"] == simple_product["price"]

    assert api.put("/admin/orders/99999999", json={"comment": "x"}, headers=admin_headers).status_code == 404

    cancelled = api.put(url, json={"status": "cancelled"}, headers=admin_headers)
    assert cancelled.status_code == 200 and cancelled.json()["status"] == "cancelled"


def test_notify_rejects_web_order_without_telegram_client(
    api: httpx.Client, admin_headers: dict[str, str], simple_product: dict
) -> None:
    guest = _guest_order(api, simple_product)
    rejected = api.post(f"/admin/orders/{guest['id']}/notify", headers=admin_headers)
    assert rejected.status_code == 400
    assert "немає прив'язаного Telegram-акаунта" in rejected.json()["detail"]
    assert api.post("/admin/orders/99999999/notify", headers=admin_headers).status_code == 404


def test_manager_works_only_with_own_location_orders(
    api: httpx.Client, admin_headers: dict[str, str], simple_product: dict, insert_order, create_manager
) -> None:
    manager = create_manager(location_id=ADMIN_LOCATION)
    headers = manager["headers"]
    foreign = _guest_order(api, simple_product)  # заклад №1
    own = insert_order(status="in_progress", location_id=ADMIN_LOCATION)
    foreign_before = _detail(api, admin_headers, foreign["id"])

    # Список менеджера обмежений його закладом, навіть якщо просити інший
    listed = api.get("/admin/orders", params={"location_id": LOCATION_ID, "limit": 100}, headers=headers).json()
    listed_ids = {r["id"] for r in listed}
    assert own in listed_ids and foreign["id"] not in listed_ids
    assert {r["location_id"] for r in listed} == {ADMIN_LOCATION}

    # Чуже замовлення: читати, міняти статус і редагувати заборонено
    for response in (
        api.get(f"/admin/orders/{foreign['id']}", headers=headers),
        api.patch(f"/admin/orders/{foreign['id']}/status", json={"status": "completed"}, headers=headers),
        api.put(f"/admin/orders/{foreign['id']}", json={"comment": "хак"}, headers=headers),
    ):
        assert response.status_code == 403, response.text
        assert "іншому закладу" in response.json()["detail"]
    assert api.get(f"/admin/orders/{foreign['id']}", headers={"X-Admin-Token": "x"}).status_code == 401
    # 403 мало б прийти до запису, а не після нього: чуже замовлення лишилось як було
    untouched = _detail(api, admin_headers, foreign["id"])
    assert untouched["status"] == foreign_before["status"] and untouched["comment"] == foreign_before["comment"]
    assert untouched["groups"][0]["status"] == foreign_before["groups"][0]["status"]

    # Своє замовлення: усе дозволено
    assert api.get(f"/admin/orders/{own}", headers=headers).status_code == 200
    moved = api.patch(f"/admin/orders/{own}/status", json={"status": "completed"}, headers=headers)
    assert moved.status_code == 200 and moved.json()["status"] == "completed"
    edited = api.put(f"/admin/orders/{own}", json={"comment": "дозволено"}, headers=headers)
    assert edited.status_code == 200 and edited.json()["comment"] == "дозволено"
