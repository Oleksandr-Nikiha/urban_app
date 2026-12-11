"""
Аналітика адмінки на реальній БД: розбивка по закладах і підписи способів отримання та оплати.
Замовлення з довільним віком і статусом сідаються напряму в БД (фікстура insert_order).
"""

import asyncio
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import asyncpg
import httpx
import pytest
from conftest import ADMIN_URL, DATABASE_URL, LOCATION_ID
from playwright.sync_api import Page, expect

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "api"))


def _location_row(api: httpx.Client, headers: dict[str, str], period: str) -> dict:
    response = api.get("/admin/analytics/summary", params={"period": period}, headers=headers)
    assert response.status_code == 200, response.text
    return next(row for row in response.json()["by_location"] if row["location_id"] == LOCATION_ID)


def test_location_breakdown_respects_period_and_skips_cancelled(
    api: httpx.Client, admin_headers: dict[str, str], insert_order
) -> None:
    week_before = _location_row(api, admin_headers, "7d")
    all_before = _location_row(api, admin_headers, "all")

    insert_order(status="completed", total=500, days_ago=60)  # давнє: не для тижня
    insert_order(status="cancelled", total=300, days_ago=0)  # скасоване: ніколи не рахується

    # Колись розбивка ігнорувала і період, і статус: тиждень показував усі замовлення закладу за весь час
    assert _location_row(api, admin_headers, "7d") == week_before

    all_after = _location_row(api, admin_headers, "all")
    assert all_after["orders_count"] == all_before["orders_count"] + 1
    assert all_after["revenue"] == all_before["revenue"] + 500


def test_analytics_tab_names_dine_in_and_unpaid_orders(admin_page: Page, insert_order) -> None:
    # Раніше «в закладі» підписувалось «Самовивіз», а неоплачене — «Готівка»
    insert_order(status="in_progress", fulfillment_type="dine_in", payment_method="pending", total=250)

    admin_page.goto(ADMIN_URL)
    admin_page.get_by_role("button", name=re.compile("Аналітика")).click()
    admin_page.get_by_role("button", name="Сьогодні", exact=True).click()

    expect(admin_page.get_by_text("В закладі", exact=True)).to_be_visible()
    expect(admin_page.get_by_text("Очікує оплати", exact=True)).to_be_visible()



async def _today_boundary(time_zone: str) -> tuple[bool, str]:
    from src.routers.admin.analytics import _get_period_clause

    boundary = _get_period_clause("today").split(">=", 1)[1]
    conn = await asyncpg.connect(DATABASE_URL)
    try:
        await conn.execute(f"SET TIME ZONE '{time_zone}'")
        row = await conn.fetchrow(
            f"""
            SELECT ({boundary}) <= now() AS not_in_future,
                   to_char(({boundary}) AT TIME ZONE 'Europe/Kyiv', 'HH24:MI:SS') AS kyiv_wall_clock
            """
        )
        return row["not_in_future"], row["kyiv_wall_clock"]
    finally:
        await conn.close()


@pytest.mark.parametrize("time_zone", ["UTC", "Europe/Kyiv", "America/New_York"])
def test_today_starts_at_kyiv_midnight_whatever_the_session_time_zone(time_zone: str) -> None:
    """Межа «сьогодні» не залежить від часового поясу сесії БД (у Docker-Postgres це UTC)."""
    with ThreadPoolExecutor(max_workers=1) as pool:
        not_in_future, kyiv_wall_clock = pool.submit(asyncio.run, _today_boundary(time_zone)).result()

    assert kyiv_wall_clock == "00:00:00"
    assert not_in_future
