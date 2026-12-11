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
    ensure_order_item_access,
)
from src.routers.pos.auth import verify_staff_pin
from src.schemas.pos import (
    PosAddItemsIn,
    PosCloseTableIn,
    PosOrderCancelIn,
    PosOrderCreateIn,
    PosOrderItemUpdateQtyIn,
)
from src.schemas.user import standardize_phone
from src.services.bonus_service import BonusService
from src.services.order_notifier import OrderNotifier
from src.services.telegram_client import send_telegram_message

logger = logging.getLogger(__name__)


router = APIRouter()


@router.post("/orders", status_code=status.HTTP_201_CREATED)
async def create_pos_order(
    payload: PosOrderCreateIn,
    background_tasks: BackgroundTasks,
    staff: asyncpg.Record = Depends(get_current_staff),
    pool: asyncpg.Pool = Depends(get_pool),
):
    """
    Створює замовлення безпосередньо з POS-терміналу офіціанта.
    - Розраховує ціну
    - Проводить бонуси (списання/нарахування)
    - Зберігає статус 'in_progress'
    - Сповіщає менеджерів у Telegram
    """
    ensure_location_access(staff, payload.location_id)
    settings = get_settings()
    # Ім'я персоналу беремо з токена, а не з тіла запиту: його не можна підмінити
    payload.staff_name = staff.get("staff_name") or staff.get("full_name") or "Співробітник"

    async with pool.acquire() as conn:
        async with conn.transaction():
            # 1. Перевіряємо заклад
            loc_row = await conn.fetchrow(
                "SELECT id, name FROM locations WHERE id = $1",
                payload.location_id,
            )
            if not loc_row:
                raise HTTPException(status_code=404, detail="Заклад не знайдено")
            location_name = loc_row["name"]

            # 2. Валідація позицій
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

            # Збираємо опції
            all_opt_ids = [oid for it in payload.items for oid in it.option_variant_ids]
            opt_map = {}
            if all_opt_ids:
                options_sql = """
                    SELECT pog.product_id, pog.group_id, g.name AS group_name,
                           pog.free_count,
                           ogi.variant_id, ogi.price_delta, op.name AS option_name
                    FROM product_option_groups pog
                    JOIN option_groups g ON g.id = pog.group_id
                    JOIN option_group_items ogi ON ogi.group_id = g.id
                    JOIN product_variants opv ON opv.id = ogi.variant_id
                    JOIN products op ON op.id = opv.product_id
                    WHERE ogi.variant_id = ANY($1::int[])
                """
                opt_rows = await conn.fetch(options_sql, all_opt_ids)
                for r in opt_rows:
                    opt_map[(r["product_id"], r["variant_id"])] = dict(r)

            # Розрахунок підсумку
            total_price = 0.0
            order_items_data = []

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
                total_price += item_subtotal

                order_items_data.append(
                    {
                        "variant_id": it.variant_id,
                        "product_name": v["product_name"],
                        "variant_label": v["variant_label"],
                        "unit_price": unit_price,
                        "qty": it.qty,
                        "subtotal": item_subtotal,
                        "options": item_opts,
                    }
                )

            # Робота з бонусами та користувачем
            customer_user = None
            customer_tg_id = None
            is_paid = payload.payment_method in ("cash", "card")
            bonus_spent = 0

            # Знижка на замовлення
            discount_pct = payload.discount_percent if payload.discount_percent in (3, 5, 10, 15, 30, 50) else 0
            discount_amount = round(total_price * (discount_pct / 100.0), 2)
            price_after_discount = max(0.0, total_price - discount_amount)

            # Стандартизація контактного номера телефону (+380...)
            norm_phone = standardize_phone(payload.customer_phone)
            saved_phone = norm_phone or (
                payload.customer_phone.strip()
                if payload.customer_phone and payload.customer_phone.strip() != "POS"
                else "POS"
            )
            customer_name = payload.customer_name or (
                f"Стіл {payload.table_number}" if payload.table_number else "Client"
            )

            # Перевіряємо зареєстрованого користувача (для списання бонусів)
            if norm_phone:
                customer_user = await BonusService.find_user_by_phone_or_tg(conn, phone=norm_phone)
                if customer_user:
                    customer_tg_id = customer_user.get("telegram_id")
                    if is_paid and payload.bonus_spent > 0:
                        max_can_spend = min(
                            int(price_after_discount),
                            int(customer_user.get("bonus_balance") or 0),
                            payload.bonus_spent,
                        )
                        bonus_spent = max_can_spend

            final_total = max(0.0, price_after_discount - bonus_spent)

            # Шукаємо активну відкриту зміну
            active_shift_id = await conn.fetchval(
                "SELECT id FROM pos_shifts WHERE location_id = $1 AND status = 'open' ORDER BY id DESC LIMIT 1",
                payload.location_id,
            )

            # Створення головного замовлення в таблиці orders
            order_id = await conn.fetchval(
                """
                INSERT INTO orders (
                    telegram_id, status, fulfillment_type, delivery_address,
                    contact_name, contact_phone, payment_method, scheduled_time,
                    comment, total_price, bonus_spent, discount_percent, source, table_number, staff_name, is_paid, shift_id
                )
                VALUES ($1, 'in_progress', $2, NULL, $3, $4, $5, NULL, $6, $7, $8, $9, 'pos', $10, $11, $12, $13)
                RETURNING id
                """,
                customer_tg_id,
                payload.fulfillment_type,
                customer_name,
                saved_phone,
                payload.payment_method,
                payload.comment,
                final_total,
                bonus_spent,
                discount_pct,
                payload.table_number,
                payload.staff_name,
                is_paid,
                active_shift_id,
            )

            # Списання бонусів
            if is_paid and customer_user and bonus_spent > 0:
                await BonusService.spend_bonuses(
                    conn,
                    user_id=customer_user["id"],
                    order_id=order_id,
                    bonus_to_spend=bonus_spent,
                )

            # Створюємо order_group
            order_group_id = await conn.fetchval(
                """
                INSERT INTO order_groups (order_id, location_id, status, subtotal)
                VALUES ($1, $2, 'cooking', $3)
                RETURNING id
                """,
                order_id,
                payload.location_id,
                final_total,
            )

            # Зберігаємо позиції та опції
            for item in order_items_data:
                order_item_id = await conn.fetchval(
                    """
                    INSERT INTO order_items (order_group_id, variant_id, product_name, variant_label, unit_price, qty, subtotal)
                    VALUES ($1, $2, $3, $4, $5, $6, $7)
                    RETURNING id
                    """,
                    order_group_id,
                    item["variant_id"],
                    item["product_name"],
                    item["variant_label"],
                    item["unit_price"],
                    item["qty"],
                    item["subtotal"],
                )

                for opt in item["options"]:
                    await conn.execute(
                        """
                        INSERT INTO order_item_options (order_item_id, option_group_name, option_name, price_delta, qty)
                        VALUES ($1, $2, $3, $4, $5)
                        """,
                        order_item_id,
                        opt["option_group_name"],
                        opt["option_name"],
                        opt["price_delta"],
                        opt["qty"],
                    )

    # Сповіщення в Telegram менеджерам
    summary_items = ", ".join(f"{it['product_name']} ×{it['qty']}" for it in order_items_data)
    type_str = f"В закладі (Стіл #{payload.table_number})" if payload.fulfillment_type == "dine_in" else "Takeaway (З собою)"
    if payload.payment_method == "cash":
        pay_str = "Готівка"
    elif payload.payment_method == "card":
        pay_str = "Картка (термінал)"
    else:
        pay_str = f"Змішана (Готівка: {payload.cash_amount or 0:.2f} ₴, Картка: {payload.card_amount or 0:.2f} ₴)"

    tg_text = (
        f"⚡ <b>Нове POS-замовлення #{order_id}</b>\n\n"
        f"🏢 <b>Заклад:</b> {html.escape(location_name)}\n"
        f"👤 <b>Офіціант/Персонал:</b> {html.escape(payload.staff_name)}\n"
        f"🍽️ <b>Тип:</b> {type_str}\n"
        f"💳 <b>Оплата:</b> {pay_str}\n"
        f"💰 <b>Сума:</b> {final_total:.2f} грн"
    )
    if bonus_spent > 0:
        tg_text += f" (списано {bonus_spent} бонусів)"
    tg_text += f"\n📋 <b>Позиції:</b> {html.escape(summary_items)}"
    if payload.comment:
        tg_text += f"\n💬 <b>Коментар:</b> {html.escape(payload.comment)}"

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
        "location_id": payload.location_id,
        "location_name": location_name,
        "total_price": final_total,
        "bonus_spent": bonus_spent,
        "table_number": payload.table_number,
        "staff_name": payload.staff_name,
        "fulfillment_type": payload.fulfillment_type,
        "payment_method": payload.payment_method,
    }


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
                    await BonusService.refund_order_bonuses(
                        conn, order_id, int(order["bonus_spent"])
                    )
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


