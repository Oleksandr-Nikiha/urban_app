"""Створення POS-замовлення: розрахунок вартості, бонуси, запис у БД і сповіщення менеджерів."""

import html
import logging
from typing import Any

import asyncpg
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, status

from src.auth.deps import get_current_staff
from src.config import get_settings
from src.db.connection import get_pool
from src.routers.pos.access import (
    ensure_location_access,
)
from src.schemas.pos import (
    PosOrderCreateIn,
)
from src.schemas.user import standardize_phone
from src.services.bonus_service import BonusService
from src.services.telegram_client import send_telegram_message

logger = logging.getLogger(__name__)


router = APIRouter()

POS_PAYMENT_LABELS = {
    "cash": "Готівка",
    "card": "Картка (термінал)",
    "pending": "Очікує оплати",
}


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
    pay_str = POS_PAYMENT_LABELS[payload.payment_method]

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
