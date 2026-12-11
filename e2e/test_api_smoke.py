"""
Інтеграційні перевірки живого API на чистій базі (міграції + db/seed/seed_catalog.sql).
Ловлять те, що юніт-тести з моками не бачать: міграції, схему БД, реальні SQL-запити.
"""

import os
import uuid

import httpx
import pytest
from conftest import LOCATION_ID


def _phone() -> str:
    """Унікальний номер на кожен виклик, щоб ліміти замовлень не заважали тестам."""
    return "+38050" + f"{uuid.uuid4().int % 10_000_000:07d}"


def _order_payload(simple_product: dict, phone: str | None = None, qty: int = 1) -> dict:
    return {
        "location_id": LOCATION_ID,
        "fulfillment_type": "pickup",
        "contact_name": "E2E Тест",
        "contact_phone": phone or _phone(),
        "payment_method": "cash",
        "source": "web_pizza",
        "items": [{"variant_id": simple_product["variant_id"], "qty": qty}],
    }


def test_health(api: httpx.Client) -> None:
    resp = api.get("/health")
    assert resp.status_code == 200
    assert resp.json()["status"] == "ok"


def test_catalog_comes_from_seed(api: httpx.Client) -> None:
    categories = api.get("/categories", params={"location_id": LOCATION_ID}).json()
    assert len(categories) >= 10
    assert any(c["name"] == "Піца" for c in categories)

    leaf = next(c for c in categories if c["parent_id"] is not None)
    products = api.get(f"/categories/{leaf['id']}/products").json()
    assert products, f"Категорія «{leaf['name']}» порожня"

    detail = api.get(f"/products/{products[0]['id']}").json()
    assert detail["variants"], "У товару немає варіантів"
    assert all(v["price"] > 0 for v in detail["variants"])


def test_unknown_product_is_404(api: httpx.Client) -> None:
    assert api.get("/products/999999").status_code == 404


def test_guest_pickup_order_roundtrip(api: httpx.Client, simple_product: dict) -> None:
    payload = _order_payload(simple_product, qty=2)
    created = api.post("/orders/web", json=payload)
    assert created.status_code == 201, created.text
    order = created.json()
    assert order["status"] == "pending_moderation"
    assert order["total_price"] == simple_product["price"] * 2
    assert order["contact_phone"] == payload["contact_phone"]

    # Анонімний клієнт бачить замовлення лише з токеном відстеження
    anonymous = api.get(f"/orders/web/{order['id']}")
    assert anonymous.status_code in (401, 403)
    tracked = api.get(f"/orders/web/{order['id']}", params={"token": order["tracking_token"]})
    assert tracked.status_code == 200
    assert tracked.json()["id"] == order["id"]


def test_order_with_unknown_variant_is_rejected(api: httpx.Client, simple_product: dict) -> None:
    payload = _order_payload(simple_product)
    payload["items"] = [{"variant_id": 999999, "qty": 1}]
    resp = api.post("/orders/web", json=payload)
    assert 400 <= resp.status_code < 500


def test_delivery_requires_address(api: httpx.Client, simple_product: dict) -> None:
    payload = _order_payload(simple_product)
    payload["fulfillment_type"] = "delivery"
    resp = api.post("/orders/web", json=payload)
    assert resp.status_code == 422


def test_order_history_requires_auth(api: httpx.Client) -> None:
    assert api.get("/orders/web/history", params={"phone": "+380501234567"}).status_code == 401


@pytest.mark.skipif(
    os.environ.get("E2E_EXPECT_REDIS") != "1",
    reason="Ліміти замовлень потребують Redis (E2E_EXPECT_REDIS=1)",
)
def test_phone_order_limit_returns_429(api: httpx.Client, simple_product: dict) -> None:
    """Аудит №9: не більше 3 успішних замовлень з одного номера за вікно."""
    phone = _phone()
    for _ in range(3):
        assert api.post("/orders/web", json=_order_payload(simple_product, phone)).status_code == 201
    blocked = api.post("/orders/web", json=_order_payload(simple_product, phone))
    assert blocked.status_code == 429
    assert int(blocked.headers["Retry-After"]) > 0
