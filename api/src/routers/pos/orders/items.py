"""Позиції POS-замовлення: дозамовлення, зміна кількості, видалення, позначка «подано»."""

import html
import logging
from typing import Any

import asyncpg
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException

from src.auth.deps import get_current_staff
from src.config import get_settings
from src.db.connection import get_pool
from src.routers.pos.access import (
    ensure_order_access,
    ensure_order_item_access,
)
from src.schemas.pos import (
    PosAddItemsIn,
    PosOrderItemUpdateQtyIn,
)
from src.services.telegram_client import send_telegram_message

logger = logging.getLogger(__name__)


router = APIRouter()


@router.patch("/order-items/{item_id}/toggle-served")
async def toggle_item_served(
    item_id: int,
    staff: asyncpg.Record = Depends(get_current_staff),
    pool: asyncpg.Pool = Depends(get_pool),
):
    """Перемикає статус 'Подано/Винесено' для окремої страви в замовленні."""
    await ensure_order_item_access(pool, staff, item_id)
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            "UPDATE order_items SET is_served = NOT is_served WHERE id = $1 RETURNING id, is_served",
            item_id,
        )
        if not row:
            raise HTTPException(status_code=404, detail="Позицію не знайдено")
        return {"success": True, "item_id": item_id, "is_served": row["is_served"]}


@router.post("/orders/{order_id}/items")
async def add_items_to_pos_order(
    order_id: int,
    payload: PosAddItemsIn,
    background_tasks: BackgroundTasks,
    staff: asyncpg.Record = Depends(get_current_staff),
    pool: asyncpg.Pool = Depends(get_pool),
):
    """Динамічно додає нові позиції або збільшує кількість у відкритому замовленні столу."""
    await ensure_order_access(pool, staff, order_id)
    settings = get_settings()

    async with pool.acquire() as conn:
        async with conn.transaction():
            order_row = await conn.fetchrow(
                """
                SELECT o.id, o.status, o.total_price, o.table_number, o.staff_name,
                       og.id AS order_group_id, og.subtotal AS group_subtotal,
                       l.name AS location_name
                FROM orders o
                JOIN order_groups og ON og.order_id = o.id
                JOIN locations l ON l.id = og.location_id
                WHERE o.id = $1 FOR UPDATE
                """,
                order_id,
            )
            if not order_row:
                raise HTTPException(status_code=404, detail="Замовлення не знайдено")
            if order_row["status"] in ("completed", "cancelled"):
                raise HTTPException(status_code=400, detail="Неможливо додати позиції до закритого замовлення")

            order_group_id = order_row["order_group_id"]
            variant_ids = [it.variant_id for it in payload.items]
            var_rows = await conn.fetch(
                """
                SELECT pv.id AS variant_id, pv.price, pv.label AS variant_label,
                       p.id AS product_id, p.name AS product_name
                FROM product_variants pv
                JOIN products p ON p.id = pv.product_id
                WHERE pv.id = ANY($1::int[])
                """,
                variant_ids,
            )
            var_map = {r["variant_id"]: r for r in var_rows}
            if len(var_map) != len(set(variant_ids)):
                raise HTTPException(status_code=400, detail="Один із товарів не знайдено")

            all_opt_ids = [oid for it in payload.items for oid in it.option_variant_ids]
            opt_map = {}
            if all_opt_ids:
                opt_rows = await conn.fetch(
                    """
                    SELECT pog.product_id, pog.group_id, g.name AS group_name,
                           pog.free_count,
                           ogi.variant_id, ogi.price_delta, op.name AS option_name
                    FROM product_option_groups pog
                    JOIN option_groups g ON g.id = pog.group_id
                    JOIN option_group_items ogi ON ogi.group_id = g.id
                    JOIN product_variants opv ON opv.id = ogi.variant_id
                    JOIN products op ON op.id = opv.product_id
                    WHERE ogi.variant_id = ANY($1::int[])
                    """,
                    all_opt_ids,
                )
                for r in opt_rows:
                    opt_map[(r["product_id"], r["variant_id"])] = dict(r)

            added_total = 0.0
            added_summary = []
            for it in payload.items:
                v = var_map[it.variant_id]
                prod_id = v["product_id"]
                v_price = float(v["price"])

                opt_by_group: dict[int, list[dict[str, Any]]] = {}
                for oid in it.option_variant_ids:
                    o = opt_map.get((prod_id, oid))
                    if o:
                        opt_by_group.setdefault(o["group_id"], []).append(o)

                opts_cost = 0.0
                item_opts = []
                for _gid, g_opts in opt_by_group.items():
                    deltas = [float(o["price_delta"]) for o in g_opts]
                    free_cnt = g_opts[0].get("free_count", 0)
                    chargeable = sorted(deltas, reverse=True)[free_cnt:]
                    opts_cost += sum(chargeable)

                    counts: dict[int, dict[str, Any]] = {}
                    for o in g_opts:
                        vid = o["variant_id"]
                        if vid not in counts:
                            counts[vid] = {"info": o, "qty": 0}
                        counts[vid]["qty"] += 1

                    for c in counts.values():
                        item_opts.append(
                            {
                                "option_group_name": c["info"]["group_name"],
                                "option_name": c["info"]["option_name"],
                                "price_delta": float(c["info"]["price_delta"]),
                                "qty": c["qty"] * it.qty,
                            }
                        )

                unit_price = v_price + opts_cost
                item_subtotal = unit_price * it.qty
                added_total += item_subtotal
                added_summary.append(f"{v['product_name']} ×{it.qty}")

                new_item_id = await conn.fetchval(
                    """
                    INSERT INTO order_items (order_group_id, variant_id, product_name, variant_label, unit_price, qty, subtotal, is_served)
                    VALUES ($1, $2, $3, $4, $5, $6, $7, false)
                    RETURNING id
                    """,
                    order_group_id,
                    it.variant_id,
                    v["product_name"],
                    v["variant_label"],
                    unit_price,
                    it.qty,
                    item_subtotal,
                )

                for opt in item_opts:
                    await conn.execute(
                        """
                        INSERT INTO order_item_options (order_item_id, option_group_name, option_name, price_delta, qty)
                        VALUES ($1, $2, $3, $4, $5)
                        """,
                        new_item_id,
                        opt["option_group_name"],
                        opt["option_name"],
                        opt["price_delta"],
                        opt["qty"],
                    )

            new_group_subtotal = float(order_row["group_subtotal"]) + added_total
            new_order_total = float(order_row["total_price"]) + added_total

            await conn.execute(
                "UPDATE order_groups SET subtotal = $1 WHERE id = $2",
                new_group_subtotal,
                order_group_id,
            )
            await conn.execute(
                "UPDATE orders SET total_price = $1, updated_at = now() WHERE id = $2",
                new_order_total,
                order_id,
            )

    # Сповіщення на кухню про дозамовлення
    table_str = f"Стіл #{order_row['table_number']}" if order_row["table_number"] else f"Замовлення #{order_id}"
    tg_text = (
        f"➕ <b>Дозамовлення до {table_str}</b>\n\n"
        f"🏢 <b>Заклад:</b> {html.escape(order_row['location_name'])}\n"
        f"👤 <b>Персонал:</b> {html.escape(order_row['staff_name'] or 'Офіціант')}\n"
        f"📋 <b>Додано:</b> {html.escape(', '.join(added_summary))}\n"
        f"💰 <b>Загальна сума чека:</b> {new_order_total:.2f} грн"
    )
    if settings.bot_token and settings.manager_chat_id:
        background_tasks.add_task(
            send_telegram_message,
            bot_token=settings.bot_token,
            chat_id=settings.manager_chat_id,
            text=tg_text,
        )

    return {
        "success": True,
        "order_id": order_id,
        "new_total": new_order_total,
        "added_count": len(payload.items),
    }


@router.delete("/orders/{order_id}/items/{item_id}")
async def remove_item_from_pos_order(
    order_id: int,
    item_id: int,
    staff: asyncpg.Record = Depends(get_current_staff),
    pool: asyncpg.Pool = Depends(get_pool),
):
    """Видаляє окрему страву з відкритого замовлення столу та перераховує чек."""
    await ensure_order_access(pool, staff, order_id)
    async with pool.acquire() as conn:
        async with conn.transaction():
            order = await conn.fetchrow(
                "SELECT id, status, is_paid FROM orders WHERE id = $1 FOR UPDATE",
                order_id,
            )
            if not order:
                raise HTTPException(status_code=404, detail="Замовлення не знайдено")
            if order["status"] in ("completed", "cancelled") or order["is_paid"]:
                raise HTTPException(
                    status_code=400,
                    detail="Неможливо видалити страву з закритого або оплаченого чека",
                )

            item = await conn.fetchrow(
                """
                SELECT oi.id, oi.subtotal, oi.product_name, oi.order_group_id
                FROM order_items oi
                JOIN order_groups og ON og.id = oi.order_group_id
                WHERE oi.id = $1 AND og.order_id = $2
                """,
                item_id,
                order_id,
            )
            if not item:
                raise HTTPException(status_code=404, detail="Позицію не знайдено в замовленні")

            # Видаляємо опції страви та саму страву
            await conn.execute("DELETE FROM order_item_options WHERE order_item_id = $1", item_id)
            await conn.execute("DELETE FROM order_items WHERE id = $1", item_id)

            # Перераховуємо підсумок чека
            new_total = await conn.fetchval(
                """
                SELECT COALESCE(SUM(oi.subtotal), 0)::float
                FROM order_items oi
                JOIN order_groups og ON og.id = oi.order_group_id
                WHERE og.order_id = $1
                """,
                order_id,
            )
            await conn.execute(
                "UPDATE orders SET total_price = $1, updated_at = now() WHERE id = $2",
                new_total,
                order_id,
            )
            await conn.execute(
                "UPDATE order_groups SET subtotal = $1 WHERE id = $2",
                new_total,
                item["order_group_id"],
            )

            return {
                "success": True,
                "order_id": order_id,
                "deleted_item_id": item_id,
                "new_total": new_total,
            }


@router.patch("/orders/{order_id}/items/{item_id}/qty")
async def update_item_qty_in_pos_order(
    order_id: int,
    item_id: int,
    payload: PosOrderItemUpdateQtyIn,
    staff: asyncpg.Record = Depends(get_current_staff),
    pool: asyncpg.Pool = Depends(get_pool),
):
    """Змінює кількість порцій страви у відкритому чеку з перерахунком суми."""
    await ensure_order_access(pool, staff, order_id)
    async with pool.acquire() as conn:
        async with conn.transaction():
            order = await conn.fetchrow(
                "SELECT id, status, is_paid FROM orders WHERE id = $1 FOR UPDATE",
                order_id,
            )
            if not order:
                raise HTTPException(status_code=404, detail="Замовлення не знайдено")
            if order["status"] in ("completed", "cancelled") or order["is_paid"]:
                raise HTTPException(status_code=400, detail="Неможливо змінити закритий чек")

            item = await conn.fetchrow(
                """
                SELECT oi.id, oi.unit_price, oi.order_group_id
                FROM order_items oi
                JOIN order_groups og ON og.id = oi.order_group_id
                WHERE oi.id = $1 AND og.order_id = $2
                """,
                item_id,
                order_id,
            )
            if not item:
                raise HTTPException(status_code=404, detail="Позицію не знайдено")

            new_subtotal = round(float(item["unit_price"]) * payload.qty, 2)
            await conn.execute(
                "UPDATE order_items SET qty = $1, subtotal = $2 WHERE id = $3",
                payload.qty,
                new_subtotal,
                item_id,
            )

            new_total = await conn.fetchval(
                """
                SELECT COALESCE(SUM(oi.subtotal), 0)::float
                FROM order_items oi
                JOIN order_groups og ON og.id = oi.order_group_id
                WHERE og.order_id = $1
                """,
                order_id,
            )
            await conn.execute(
                "UPDATE orders SET total_price = $1, updated_at = now() WHERE id = $2",
                new_total,
                order_id,
            )
            await conn.execute(
                "UPDATE order_groups SET subtotal = $1 WHERE id = $2",
                new_total,
                item["order_group_id"],
            )

            return {
                "success": True,
                "order_id": order_id,
                "item_id": item_id,
                "new_qty": payload.qty,
                "new_total": new_total,
            }
