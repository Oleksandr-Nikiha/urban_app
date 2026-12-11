"""
Перевірка доступу персоналу POS до закладу.

Співробітник із прив'язаним закладом (managers.location_id) працює лише з ним.
Адміністратор і персонал без прив'язки (location_id IS NULL) бачать усі заклади.
"""

import asyncpg
from fastapi import HTTPException, status

FOREIGN_LOCATION_DETAIL = "Немає доступу до іншого закладу"


def can_access_location(staff, location_id: int | None) -> bool:
    if staff["role"] == "admin" or staff["location_id"] is None:
        return True
    return location_id == staff["location_id"]


def ensure_location_access(staff, location_id: int | None) -> None:
    if not can_access_location(staff, location_id):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=FOREIGN_LOCATION_DETAIL)


async def _ensure_by_query(pool: asyncpg.Pool, staff, sql: str, obj_id: int, not_found: str) -> None:
    if staff["role"] == "admin" or staff["location_id"] is None:
        return
    async with pool.acquire() as conn:
        location_ids = [r["location_id"] for r in await conn.fetch(sql, obj_id)]
    if not location_ids:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=not_found)
    if any(loc != staff["location_id"] for loc in location_ids):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=FOREIGN_LOCATION_DETAIL)


async def ensure_order_access(pool: asyncpg.Pool, staff, order_id: int) -> None:
    await _ensure_by_query(
        pool,
        staff,
        "SELECT location_id FROM order_groups WHERE order_id = $1",
        order_id,
        "Замовлення не знайдено",
    )


async def ensure_order_item_access(pool: asyncpg.Pool, staff, item_id: int) -> None:
    await _ensure_by_query(
        pool,
        staff,
        """
        SELECT og.location_id
        FROM order_items oi
        JOIN order_groups og ON og.id = oi.order_group_id
        WHERE oi.id = $1
        """,
        item_id,
        "Позицію не знайдено",
    )


async def ensure_product_access(pool: asyncpg.Pool, staff, product_id: int) -> None:
    await _ensure_by_query(
        pool,
        staff,
        """
        SELECT c.location_id
        FROM products p
        JOIN categories c ON c.id = p.category_id
        WHERE p.id = $1
        """,
        product_id,
        "Страву не знайдено",
    )
