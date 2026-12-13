"""Читання замовлень в адмінці: список і картка замовлення."""

import asyncpg
from fastapi import APIRouter, Depends, HTTPException, Query

from src.auth.deps import get_current_panel_staff
from src.db.connection import get_pool
from src.schemas.admin import (
    AdminOrderDetailOut,
    AdminOrderGroupOut,
    AdminOrderItemOptionOut,
    AdminOrderItemOut,
    AdminOrderListItemOut,
)

router = APIRouter()


@router.get("/orders", response_model=list[AdminOrderListItemOut])
async def list_admin_orders(
    status: str | None = Query(None),
    location_id: int | None = Query(None),
    limit: int = Query(50, ge=1, le=100),
    pool: asyncpg.Pool = Depends(get_pool),
    staff: asyncpg.Record = Depends(get_current_panel_staff),
):
    """Список замовлень для менеджера/адміністратора."""
    target_loc = staff["location_id"] if staff["role"] == "manager" else location_id

    sql = """
        SELECT o.id, o.telegram_id, o.status, o.fulfillment_type, o.delivery_address,
               o.contact_name, o.contact_phone, o.payment_method, o.scheduled_time,
               o.comment, o.total_price::float AS total_price,
               to_char(o.created_at, 'YYYY-MM-DD HH24:MI') AS created_at,
               COALESCE(u.is_blocked, false) AS user_is_blocked, u.admin_note AS user_admin_note,
               og.location_id, loc.name AS location_name,
               COALESCE(o.source, 'telegram') AS source,
               o.table_number, o.staff_name,
               COALESCE(
                   (SELECT string_agg(oi.product_name || ' ×' || oi.qty, ', ')
                    FROM order_items oi
                    JOIN order_groups g ON g.id = oi.order_group_id
                    WHERE g.order_id = o.id), ''
               ) AS items_summary
        FROM orders o
        LEFT JOIN users u ON u.telegram_id = o.telegram_id
        LEFT JOIN order_groups og ON og.order_id = o.id
        LEFT JOIN locations loc ON loc.id = og.location_id
        WHERE ($1::text IS NULL OR o.status = $1)
          AND ($2::int IS NULL OR og.location_id = $2)
        GROUP BY o.id, u.is_blocked, u.admin_note, og.location_id, loc.name, o.table_number, o.staff_name
        ORDER BY o.id DESC
        LIMIT $3
    """
    async with pool.acquire() as conn:
        rows = await conn.fetch(sql, status, target_loc, limit)
    return [AdminOrderListItemOut(**dict(r)) for r in rows]


@router.get("/orders/{order_id}", response_model=AdminOrderDetailOut)
async def get_admin_order(
    order_id: int,
    pool: asyncpg.Pool = Depends(get_pool),
    staff: asyncpg.Record = Depends(get_current_panel_staff),
):
    """Детальна інформація про замовлення."""
    async with pool.acquire() as conn:
        order_row = await conn.fetchrow(
            """
            SELECT o.id, o.telegram_id, o.status, o.fulfillment_type, o.delivery_address,
                   o.contact_name, o.contact_phone, o.payment_method, o.scheduled_time,
                   o.comment, o.total_price::float AS total_price,
                   to_char(o.created_at, 'YYYY-MM-DD HH24:MI') AS created_at,
                   COALESCE(u.is_blocked, false) AS user_is_blocked,
                   u.admin_note AS user_admin_note,
                   COALESCE(o.source, 'telegram') AS source,
                   o.table_number, o.staff_name
            FROM orders o
            LEFT JOIN users u ON u.telegram_id = o.telegram_id
            WHERE o.id = $1
            """,
            order_id,
        )
        if not order_row:
            raise HTTPException(status_code=404, detail="Замовлення не знайдено")

        group_rows = await conn.fetch(
            """
            SELECT og.id, og.order_id, og.location_id, l.name AS location_name,
                   og.status, og.subtotal::float AS subtotal
            FROM order_groups og
            JOIN locations l ON l.id = og.location_id
            WHERE og.order_id = $1
            ORDER BY og.id
            """,
            order_id,
        )

        if staff["role"] == "manager" and staff["location_id"] is not None:
            loc_ids = [g["location_id"] for g in group_rows]
            if staff["location_id"] not in loc_ids:
                raise HTTPException(status_code=403, detail="Це замовлення належить іншому закладу")

        item_rows = await conn.fetch(
            """
            SELECT oi.id, oi.order_group_id, oi.variant_id, oi.product_name,
                   oi.variant_label, oi.unit_price::float AS unit_price,
                   oi.qty, oi.subtotal::float AS subtotal
            FROM order_items oi
            JOIN order_groups og ON og.id = oi.order_group_id
            WHERE og.order_id = $1
            ORDER BY oi.id
            """,
            order_id,
        )

        item_ids = [r["id"] for r in item_rows]
        option_rows = []
        if item_ids:
            option_rows = await conn.fetch(
                """
                SELECT id, order_item_id, option_group_name, option_name,
                       price_delta::float AS price_delta, qty
                FROM order_item_options
                WHERE order_item_id = ANY($1::int[])
                ORDER BY id
                """,
                item_ids,
            )

    options_by_item: dict[int, list[AdminOrderItemOptionOut]] = {}
    for opt in option_rows:
        item_id = opt["order_item_id"]
        if item_id not in options_by_item:
            options_by_item[item_id] = []
        options_by_item[item_id].append(AdminOrderItemOptionOut(**dict(opt)))

    items_by_group: dict[int, list[AdminOrderItemOut]] = {}
    for it in item_rows:
        gid = it["order_group_id"]
        if gid not in items_by_group:
            items_by_group[gid] = []
        it_dict = dict(it)
        it_dict["options"] = options_by_item.get(it["id"], [])
        items_by_group[gid].append(AdminOrderItemOut(**it_dict))

    groups_out = []
    for g in group_rows:
        g_dict = dict(g)
        g_dict["items"] = items_by_group.get(g["id"], [])
        groups_out.append(AdminOrderGroupOut(**g_dict))

    res_dict = dict(order_row)
    res_dict["groups"] = groups_out
    return AdminOrderDetailOut(**res_dict)
