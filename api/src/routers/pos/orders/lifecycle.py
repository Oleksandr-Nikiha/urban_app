"""Життєвий цикл POS-замовлення: список, зміна статусу, закриття столу та скасування з PIN керуючого."""

import html
import logging
from typing import Any

import asyncpg
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, Request, status

from src.auth.deps import get_current_staff
from src.config import get_settings
from src.db.connection import get_pool
from src.routers.pos.access import (
    ensure_location_access,
    ensure_order_access,
)
from src.routers.pos.auth import verify_staff_pin
from src.schemas.pos import (
    PosCloseTableIn,
    PosOrderCancelIn,
)
from src.schemas.user import standardize_phone
from src.services.bonus_service import BonusService
from src.services.order_notifier import OrderNotifier
from src.services.telegram_client import send_telegram_message

logger = logging.getLogger(__name__)


router = APIRouter()


@router.get("/orders")
async def list_pos_orders(
    location_id: int = Query(..., description="ID закладу"),
    limit: int = Query(30, ge=1, le=100),
    staff: asyncpg.Record = Depends(get_current_staff),
    pool: asyncpg.Pool = Depends(get_pool),
):
    """Список останніх замовлень на POS для перегляду чеків та статусів."""
    ensure_location_access(staff, location_id)
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            """
            SELECT o.id, o.status, o.fulfillment_type, o.table_number, o.staff_name,
                   o.payment_method, o.is_paid, o.total_price::float AS total_price,
                   o.bonus_spent, COALESCE(o.discount_percent, 0) AS discount_percent,
                   o.comment, o.contact_phone, o.contact_name,
                   o.cancel_reason,
                   to_char(o.created_at, 'HH24:MI') AS time_str
            FROM orders o
            JOIN order_groups og ON og.order_id = o.id
            WHERE og.location_id = $1
            ORDER BY o.id DESC
            LIMIT $2
            """,
            location_id,
            limit,
        )

        order_ids = [r["id"] for r in rows]
        items_by_order: dict[int, list[dict[str, Any]]] = {}
        if order_ids:
            item_rows = await conn.fetch(
                """
                SELECT oi.id, og.order_id, oi.variant_id, oi.product_name, oi.variant_label,
                       oi.unit_price::float AS unit_price, oi.qty, oi.subtotal::float AS subtotal,
                       oi.is_served
                FROM order_items oi
                JOIN order_groups og ON og.id = oi.order_group_id
                WHERE og.order_id = ANY($1::int[])
                ORDER BY oi.id ASC
                """,
                order_ids,
            )
            for it in item_rows:
                items_by_order.setdefault(it["order_id"], []).append(dict(it))

        result = []
        for r in rows:
            d = dict(r)
            items = items_by_order.get(r["id"], [])
            d["items"] = items
            d["items_summary"] = ", ".join(f"{it['product_name']} ×{it['qty']}" for it in items)
            result.append(d)

        return result


@router.patch("/orders/{order_id}/status")
async def update_pos_order_status(
    order_id: int,
    background_tasks: BackgroundTasks,
    # Скасування — лише через /cancel з PIN керуючого
    status_val: str = Query(..., pattern="^(ready|completed)$"),
    staff: asyncpg.Record = Depends(get_current_staff),
    pool: asyncpg.Pool = Depends(get_pool),
):
    """Оновлення статусу замовлення з POS-терміналу (готове / видане / скасоване)."""
    await ensure_order_access(pool, staff, order_id)
    async with pool.acquire() as conn:
        await conn.execute(
            "UPDATE orders SET status = $1, updated_at = now() WHERE id = $2",
            status_val,
            order_id,
        )
        await conn.execute(
            "UPDATE order_groups SET status = $1 WHERE order_id = $2",
            "ready" if status_val == "ready" else ("cancelled" if status_val == "cancelled" else "accepted"),
            order_id,
        )
        if status_val == "completed":
            try:
                await BonusService.process_order_completion_bonuses(conn, order_id)
            except Exception as exc:
                logger.warning("Помилка нарахування бонусів для замовлення #%s: %s", order_id, exc)

    background_tasks.add_task(
        OrderNotifier.sync_manager_message, order_id, status_val, get_settings()
    )
    return {"success": True, "order_id": order_id, "status": status_val}


# -------------------------------------------------------------------------
# ПУНКТ 4: Скасування та коригування відкритого чека
# -------------------------------------------------------------------------


@router.post("/orders/{order_id}/close-table")
async def close_pos_table_order(
    order_id: int,
    payload: PosCloseTableIn,
    background_tasks: BackgroundTasks,
    staff: asyncpg.Record = Depends(get_current_staff),
    pool: asyncpg.Pool = Depends(get_pool),
):
    """Розрахунок та закриття столу (оплата після обслуговування)."""
    await ensure_order_access(pool, staff, order_id)
    settings = get_settings()

    async with pool.acquire() as conn, conn.transaction():
        order = await conn.fetchrow(
            "SELECT * FROM orders WHERE id = $1 FOR UPDATE",
            order_id,
        )
        if not order:
            raise HTTPException(status_code=404, detail="Замовлення не знайдено")
        if order["status"] == "completed" and order["is_paid"]:
            raise HTTPException(status_code=400, detail="Цей стіл вже розраховано")

        current_total = float(order["total_price"])
        raw_phone = payload.customer_phone or order["contact_phone"]
        norm_phone = standardize_phone(raw_phone)
        saved_phone = norm_phone or (
            raw_phone.strip() if raw_phone and raw_phone.strip() != "POS" else None
        )
        customer_name = payload.customer_name or order["contact_name"] or "Client"

        # Знижка на замовлення
        discount_pct = payload.discount_percent if payload.discount_percent in (3, 5, 10, 15, 30, 50) else 0
        discount_amount = round(current_total * (discount_pct / 100.0), 2)
        price_after_discount = max(0.0, current_total - discount_amount)

        customer_user = None
        bonus_spent = 0
        if norm_phone:
            customer_user = await BonusService.find_user_by_phone_or_tg(conn, phone=norm_phone)
            if customer_user and payload.bonus_spent > 0:
                max_spend = min(
                    int(price_after_discount),
                    int(customer_user.get("bonus_balance") or 0),
                    payload.bonus_spent,
                )
                bonus_spent = max_spend

        final_total = max(0.0, price_after_discount - bonus_spent)

        # Списання бонусів
        if customer_user and bonus_spent > 0:
            await BonusService.spend_bonuses(
                conn,
                user_id=customer_user["id"],
                order_id=order_id,
                bonus_to_spend=bonus_spent,
            )

        # Оновлюємо замовлення як оплачене та завершене
        await conn.execute(
            """
                UPDATE orders
                SET payment_method = $1, is_paid = true, status = 'completed',
                    total_price = $2, bonus_spent = $3, discount_percent = $4,
                    contact_phone = COALESCE($5, contact_phone),
                    contact_name = COALESCE($6, contact_name),
                    updated_at = now()
                WHERE id = $7
                """,
            payload.payment_method,
            final_total,
            bonus_spent,
            discount_pct,
            saved_phone,
            customer_name,
            order_id,
        )
        await conn.execute(
            "UPDATE order_groups SET status = 'accepted' WHERE order_id = $1",
            order_id,
        )

        # Нарахування кешбеку гостю при закритті
        try:
            await BonusService.process_order_completion_bonuses(conn, order_id)
        except Exception as exc:
            logger.warning("Помилка нарахування бонусів при закритті столу #%s: %s", order_id, exc)

    # Сповіщення про закриття столу
    if payload.payment_method == "cash":
        pay_str = "Готівка"
    elif payload.payment_method == "card":
        pay_str = "Картка (термінал)"
    else:
        pay_str = f"Змішана (Готівка: {payload.cash_amount or 0:.2f} ₴, Картка: {payload.card_amount or 0:.2f} ₴)"
    table_str = f"Стіл #{order['table_number']}" if order["table_number"] else f"Замовлення #{order_id}"
    tg_text = (
        f"🏁 <b>{table_str} розраховано та закрито</b>\n\n"
        f"💳 <b>Оплата:</b> {pay_str}\n"
        f"💰 <b>Сплачено:</b> {final_total:.2f} грн"
    )
    if bonus_spent > 0:
        tg_text += f" (списано {bonus_spent} бонусів)"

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
        "total_paid": final_total,
        "bonus_spent": bonus_spent,
        "payment_method": payload.payment_method,
        "status": "completed",
    }


@router.post("/orders/{order_id}/cancel")
async def cancel_pos_order(
    order_id: int,
    payload: PosOrderCancelIn,
    request: Request,
    background_tasks: BackgroundTasks,
    staff: asyncpg.Record = Depends(get_current_staff),
    pool: asyncpg.Pool = Depends(get_pool),
):
    """Повне скасування замовлення/столу з обов'язковим зазначенням причини."""
    await ensure_order_access(pool, staff, order_id)

    # Погодження керуючого перевіряється на сервері, а не лише в інтерфейсі POS
    async with pool.acquire() as conn:
        approver = await verify_staff_pin(
            conn, request, payload.approver_staff_id, payload.approver_pin
        )
    if approver["role"] not in ("admin", "manager"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Скасування чека погоджує лише адміністратор або керуючий",
        )
    await ensure_order_access(pool, approver, order_id)

    staff_name = staff.get("staff_name") or staff.get("full_name") or "Співробітник"
    approver_name = approver["staff_name"]
    cancel_reason = f"{payload.reason.strip()} (погодив: {approver_name})"
    settings = get_settings()

    async with pool.acquire() as conn:
        async with conn.transaction():
            order = await conn.fetchrow(
                """
                SELECT o.id, o.status, o.total_price, o.table_number, o.bonus_spent,
                       o.contact_phone, o.staff_name, o.is_paid,
                       l.name AS location_name
                FROM orders o
                JOIN order_groups og ON og.order_id = o.id
                JOIN locations l ON l.id = og.location_id
                WHERE o.id = $1 FOR UPDATE
                """,
                order_id,
            )
            if not order:
                raise HTTPException(status_code=404, detail="Замовлення не знайдено")
            if order["status"] == "cancelled":
                raise HTTPException(status_code=400, detail="Замовлення вже скасовано")

            # Повертаємо бонуси якщо були списані
            if order["bonus_spent"] and order["bonus_spent"] > 0:
                try:
                    await BonusService.refund_order_bonuses_if_cancelled(conn, order_id)
                except Exception as exc:
                    logger.warning(
                        "Помилка повернення бонусів при скасуванні замовлення #%s: %s",
                        order_id,
                        exc,
                    )

            await conn.execute(
                """
                UPDATE orders
                SET status = 'cancelled', cancel_reason = $1, updated_at = now()
                WHERE id = $2
                """,
                cancel_reason,
                order_id,
            )
            await conn.execute(
                "UPDATE order_groups SET status = 'cancelled' WHERE order_id = $1",
                order_id,
            )

    background_tasks.add_task(
        OrderNotifier.sync_manager_message, order_id, "cancelled", get_settings()
    )

    # Сповіщення в Telegram
    table_str = (
        f"Стіл #{order['table_number']}"
        if order["table_number"]
        else f"Замовлення #{order_id}"
    )
    tg_text = (
        f"❌ <b>{table_str} СКАСОВАНО</b>\n\n"
        f"🏢 <b>Заклад:</b> {order['location_name']}\n"
        f"👤 <b>Офіціант:</b> {html.escape(staff_name)}\n"
        f"✅ <b>Погодив:</b> {html.escape(approver_name)}\n"
        f"⚠️ <b>Причина:</b> {html.escape(payload.reason)}\n"
        f"💰 <b>Сума:</b> {order['total_price']:.2f} грн"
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
        "status": "cancelled",
        "reason": cancel_reason,
    }


# -------------------------------------------------------------------------
# ПУНКТ 3: Касові зміни та X/Z звіти
# -------------------------------------------------------------------------
