"""Редагування замовлення в адмінці: поля, склад із опціями, статус і повідомлення клієнту."""

import html
from typing import Any

import asyncpg
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException

from src.auth.deps import get_current_panel_staff
from src.config import get_settings
from src.db.connection import get_pool
from src.schemas.admin import AdminOrderDetailOut, AdminOrderUpdateIn
from src.services.bonus_service import BonusService
from src.services.order_notifier import OrderNotifier
from src.services.telegram_client import send_telegram_message

from .client_text import build_client_update_text
from .queries import get_admin_order
from .status_map import GROUP_STATUS_MAP

router = APIRouter()


@router.put("/orders/{order_id}", response_model=AdminOrderDetailOut)
async def update_admin_order(
    order_id: int,
    data: AdminOrderUpdateIn,
    background_tasks: BackgroundTasks,
    pool: asyncpg.Pool = Depends(get_pool),
    staff: asyncpg.Record = Depends(get_current_panel_staff),
):
    """Редагування замовлення: час доставки, позиції, додатки, контакти, статус."""
    status_changed = False
    new_status = None
    existing_tg_id = None
    existing_fulfillment = None
    existing_scheduled = None
    existing_addr = None
    existing_total = 0.0
    order_content_changed = False  # склад, час або адреса — про це сповіщаємо клієнта

    async with pool.acquire() as conn, conn.transaction():
        existing = await conn.fetchrow(
            """
            SELECT id, status, telegram_id, fulfillment_type, scheduled_time,
                   delivery_address, total_price
            FROM orders
            WHERE id = $1
            FOR UPDATE
            """,
            order_id,
        )
        if not existing:
            raise HTTPException(status_code=404, detail="Замовлення не знайдено")

        existing_tg_id = existing["telegram_id"]
        existing_fulfillment = existing["fulfillment_type"]
        existing_scheduled = existing["scheduled_time"]
        existing_addr = existing["delivery_address"]
        existing_total = float(existing["total_price"])
        old_scheduled = existing["scheduled_time"]
        old_addr = existing["delivery_address"]

        group_rows = await conn.fetch(
            "SELECT id, location_id FROM order_groups WHERE order_id = $1", order_id
        )
        if not group_rows:
            raise HTTPException(status_code=400, detail="У замовлення немає групи закладів")

        if (
            staff["role"] == "manager"
            and staff["location_id"] is not None
            and staff["location_id"] not in [g["location_id"] for g in group_rows]
        ):
            raise HTTPException(status_code=403, detail="Це замовлення належить іншому закладу")

        # 1. Оновлення полів замовлення
        order_updates = []
        order_params: list[Any] = [order_id]

        if data.scheduled_time is not None:
            clean_time = data.scheduled_time.strip() or None
            order_params.append(clean_time)
            order_updates.append(f"scheduled_time = ${len(order_params)}")
            existing_scheduled = clean_time
            if (clean_time or None) != (old_scheduled or None):
                order_content_changed = True

        if data.status is not None:
            clean_status = data.status.strip()
            if clean_status not in GROUP_STATUS_MAP:
                raise HTTPException(
                    status_code=400,
                    detail=f"Неприпустимий статус замовлення: {clean_status}",
                )
            order_params.append(clean_status)
            order_updates.append(f"status = ${len(order_params)}")
            if clean_status != existing["status"]:
                status_changed = True
                new_status = clean_status

        if data.delivery_address is not None:
            clean_addr = data.delivery_address.strip()
            order_params.append(clean_addr)
            order_updates.append(f"delivery_address = ${len(order_params)}")
            existing_addr = clean_addr
            if (clean_addr or None) != (old_addr or None):
                order_content_changed = True

        if data.contact_name is not None:
            order_params.append(data.contact_name.strip())
            order_updates.append(f"contact_name = ${len(order_params)}")

        if data.contact_phone is not None:
            order_params.append(data.contact_phone.strip())
            order_updates.append(f"contact_phone = ${len(order_params)}")

        if data.comment is not None:
            order_params.append(data.comment.strip())
            order_updates.append(f"comment = ${len(order_params)}")

        if order_updates:
            order_updates.append("updated_at = now()")
            await conn.execute(
                f"UPDATE orders SET {', '.join(order_updates)} WHERE id = $1", *order_params
            )

        # 2. Якщо передано новий склад страв (items) — перераховуємо та замінюємо
        if data.items is not None:
            if len(data.items) == 0:
                raise HTTPException(status_code=400, detail="Замовлення не може бути порожнім")

            primary_group_id = group_rows[0]["id"]

            old_item_rows = await conn.fetch(
                """
                SELECT oi.id, oi.product_name, oi.variant_label, oi.qty, oi.subtotal
                FROM order_items oi
                WHERE oi.order_group_id = ANY($1::int[])
                """,
                [g["id"] for g in group_rows],
            )
            old_opt_rows = await conn.fetch(
                """
                SELECT order_item_id, option_name, qty FROM order_item_options
                WHERE order_item_id = ANY($1::int[])
                """,
                [r["id"] for r in old_item_rows],
            )
            old_opts: dict[int, list[tuple[str, int]]] = {}
            for o in old_opt_rows:
                old_opts.setdefault(o["order_item_id"], []).append((o["option_name"], o["qty"]))
            old_signature = sorted(
                (
                    r["product_name"],
                    r["variant_label"],
                    r["qty"],
                    sorted(old_opts.get(r["id"], [])),
                )
                for r in old_item_rows
            )
            new_signature = sorted(
                (
                    it.product_name,
                    it.variant_label,
                    it.qty,
                    sorted((op.option_name, op.qty) for op in it.options),
                )
                for it in data.items
            )
            if old_signature != new_signature:
                order_content_changed = True

            await conn.execute(
                "DELETE FROM order_items WHERE order_group_id = ANY($1::int[])",
                [g["id"] for g in group_rows],
            )

            total_calculated_price = 0.0
            for item in data.items:
                options_price = sum(opt.price_delta * opt.qty for opt in item.options)
                item_subtotal = round(item.unit_price * item.qty + options_price, 2)
                total_calculated_price += item_subtotal

                item_db = await conn.fetchrow(
                    """
                    INSERT INTO order_items (
                        order_group_id, variant_id, product_name, variant_label,
                        unit_price, qty, subtotal
                    )
                    VALUES ($1, $2, $3, $4, $5, $6, $7)
                    RETURNING id
                    """,
                    primary_group_id,
                    item.variant_id,
                    item.product_name,
                    item.variant_label,
                    item.unit_price,
                    item.qty,
                    item_subtotal,
                )
                saved_item_id = item_db["id"]

                for opt in item.options:
                    await conn.execute(
                        """
                        INSERT INTO order_item_options (
                            order_item_id, option_group_name, option_name, price_delta, qty
                        )
                        VALUES ($1, $2, $3, $4, $5)
                        """,
                        saved_item_id,
                        opt.option_group_name,
                        opt.option_name,
                        opt.price_delta,
                        opt.qty,
                    )

            await conn.execute(
                "UPDATE order_groups SET subtotal = $1 WHERE id = $2",
                total_calculated_price,
                primary_group_id,
            )
            await conn.execute(
                "UPDATE orders SET total_price = $1, updated_at = now() WHERE id = $2",
                total_calculated_price,
                order_id,
            )

        # Обробка бонусів при зміні статусу замовлення
        if status_changed and new_status:
            if new_status in ("completed", "delivered"):
                await BonusService.process_order_completion_bonuses(conn, order_id)
            elif new_status in ("rejected", "cancelled"):
                await BonusService.refund_order_bonuses_if_cancelled(conn, order_id)

    # Повідомлення в групі менеджерів (текст, сума, статус, кнопки) має відповідати змінам
    background_tasks.add_task(
        OrderNotifier.sync_manager_message,
        order_id,
        new_status if status_changed else None,
        get_settings(),
    )

    if status_changed and new_status and existing_tg_id:
        settings = get_settings()
        if settings.bot_token:
            final_total = total_calculated_price if data.items is not None else existing_total
            time_part = f" на {existing_scheduled}" if existing_scheduled else ""
            esc_addr = html.escape(existing_addr or "")
            if new_status == "confirmed":
                client_fulfillment = (
                    f"🛵 Очікуйте кур'єра{time_part} за адресою: <code>{esc_addr}</code>"
                    if existing_fulfillment == "delivery"
                    else f"🛍️ Замовлення буде чекати на вас у закладі{time_part}!"
                )
                client_text = (
                    f"🎉 <b>Ваше замовлення #{order_id} підтверджено!</b>\n\n"
                    f"Ми почнемо готувати його своєчасно до обраного часу{time_part}. 🍕✨\n"
                    f"{client_fulfillment}\n"
                    f"💵 Сума: {final_total:.2f} ₴"
                )
            elif new_status in ("in_progress", "cooking"):
                client_text = (
                    f"👨‍🍳 <b>Замовлення #{order_id} готується!</b>\n\n"
                    f"Наші кухарі вже готують ваші улюблені страви на кухні. 🔥"
                )
            elif new_status in ("ready", "ready_for_pickup"):
                client_text = (
                    f"🛍️ <b>Замовлення #{order_id} готове до видачі!</b>\n\n"
                    f"Ваше замовлення чекає на вас у закладі. Завітайте забрати! ✨"
                )
            elif new_status in ("on_the_way", "delivering"):
                client_text = (
                    f"🛵 <b>Замовлення #{order_id} передано кур'єру та прямує до вас!</b>\n\n"
                    f"Кур'єр уже прямує за адресою: <code>{esc_addr}</code> 💨"
                )
            elif new_status == "completed":
                client_text = (
                    f"🏁 <b>Замовлення #{order_id} виконано!</b>\n\n"
                    f"Смачного! Дякуємо, що обираєте {html.escape(get_settings().brand_name)}. Будемо раді бачити вас знову! ❤️"
                )

            elif new_status == "rejected":
                client_text = (
                    f"😔 <b>Замовлення #{order_id} відхилено</b>\n\n"
                    f"На жаль, наразі ми не можемо виконати це замовлення. "
                    f"Менеджер закладу зателефонує вам для уточнення деталей."
                )
            elif new_status == "cancelled":
                client_text = (
                    f"🚫 <b>Замовлення #{order_id} скасовано</b>\n\n"
                    f"Ваше замовлення було скасовано менеджером закладу."
                )
            else:
                client_text = None

            if client_text:
                background_tasks.add_task(
                    send_telegram_message,
                    bot_token=settings.bot_token,
                    chat_id=existing_tg_id,
                    text=client_text,
                    parse_mode="HTML",
                )

    result = await get_admin_order(order_id, pool, staff)

    # Клієнт одразу дізнається, що менеджер змінив склад, час або адресу замовлення
    if order_content_changed and existing_tg_id:
        settings = get_settings()
        if settings.bot_token:
            background_tasks.add_task(
                send_telegram_message,
                bot_token=settings.bot_token,
                chat_id=existing_tg_id,
                text=build_client_update_text(result),
                parse_mode="HTML",
            )

    return result
