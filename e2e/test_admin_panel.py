"""
Веб-адмінка (web-admin) у браузері проти реального API і БД.
Токен адміна видає справжній вхід Telegram Login Widget (див. фікстуру admin_token у conftest.py).
"""

import httpx
from conftest import ADMIN_URL, LOCATION_ID, order_payload
from playwright.sync_api import Page, expect


def test_admin_api_rejects_missing_and_forged_token(api: httpx.Client) -> None:
    assert api.get("/admin/orders").status_code == 401
    forged = {"X-Admin-Token": "v2.900000001.0.9999999999.deadbeef"}
    assert api.get("/admin/orders", headers=forged).status_code == 401


def test_admin_without_token_sees_login_not_orders(page: Page, api: httpx.Client, simple_product: dict) -> None:
    order = api.post("/orders/web", json=order_payload(simple_product)).json()
    page.goto(ADMIN_URL)
    expect(page.get_by_role("heading", name="Urban Bites Admin")).to_be_visible()
    expect(page.get_by_text(f"#{order['id']}", exact=True)).to_have_count(0)


def test_admin_confirms_new_guest_order(
    admin_page: Page, api: httpx.Client, admin_headers: dict[str, str], simple_product: dict
) -> None:
    order = api.post("/orders/web", json=order_payload(simple_product)).json()
    assert order["status"] == "pending_moderation"

    admin_page.goto(ADMIN_URL)
    card = admin_page.locator("div.app-card").filter(has=admin_page.get_by_text(f"#{order['id']}", exact=True))
    confirm = card.get_by_role("button", name="✅ Підтвердити")
    expect(confirm).to_be_visible()
    confirm.click()
    expect(confirm).to_have_count(0)

    stored = api.get(f"/admin/orders/{order['id']}", headers=admin_headers)
    assert stored.status_code == 200, stored.text
    # «Підтвердити» для замовлення «якнайшвидше» одразу переводить його в роботу
    assert stored.json()["status"] == "in_progress"


def test_admin_menu_tab_lists_catalog(admin_page: Page, api: httpx.Client) -> None:
    categories = api.get("/categories", params={"location_id": LOCATION_ID}).json()
    root = next(c for c in categories if c.get("parent_id") is None and c.get("is_visible", True))

    admin_page.goto(ADMIN_URL)
    admin_page.get_by_role("button", name="Меню та категорії").first.click()
    expect(admin_page.get_by_text(root["name"]).first).to_be_visible()
