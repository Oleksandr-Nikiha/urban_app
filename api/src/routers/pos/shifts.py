import html
import logging

import asyncpg
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException

from src.auth.deps import get_current_staff
from src.config import get_settings
from src.db.connection import get_pool
from src.routers.pos.access import ensure_location_access
from src.schemas.pos import (
    PosShiftCashOpIn,
    PosShiftCloseIn,
    PosShiftOpenIn,
)
from src.services.telegram_client import send_telegram_message

logger = logging.getLogger(__name__)


router = APIRouter()


@router.get("/shifts/current")
async def get_current_shift(
    location_id: int,
    staff: asyncpg.Record = Depends(get_current_staff),
    pool: asyncpg.Pool = Depends(get_pool),
):
    """Отримує поточну відкриту зміну для закладу з розрахованими показниками."""
    ensure_location_access(staff, location_id)
    async with pool.acquire() as conn:
        shift = await conn.fetchrow(
            """
            SELECT id, location_id, opened_by_name, closed_by_name,
                   to_char(opened_at, 'DD.MM.YYYY HH24:MI') AS opened_at_str,
                   opened_at, closed_at, status, opening_cash::float AS opening_cash,
                   closing_cash_actual::float AS closing_cash_actual,
                   cash_inflow::float AS cash_inflow, cash_outflow::float AS cash_outflow,
                   notes
            FROM pos_shifts
            WHERE location_id = $1 AND status = 'open'
            ORDER BY id DESC LIMIT 1
            """,
            location_id,
        )
        if not shift:
            return {"is_open": False, "shift": None}

        shift_id = shift["id"]
        stats = await conn.fetchrow(
            """
            SELECT
                COUNT(id) AS orders_count,
                COALESCE(SUM(CASE WHEN is_paid = true AND status != 'cancelled' THEN total_price ELSE 0 END), 0)::float AS total_revenue,
                COALESCE(SUM(CASE WHEN is_paid = true AND status != 'cancelled' AND payment_method = 'cash' THEN total_price ELSE 0 END), 0)::float AS cash_revenue,
                COALESCE(SUM(CASE WHEN is_paid = true AND status != 'cancelled' AND payment_method = 'card' THEN total_price ELSE 0 END), 0)::float AS card_revenue,
                COALESCE(SUM(CASE WHEN is_paid = true AND status != 'cancelled' THEN bonus_spent ELSE 0 END), 0)::float AS bonus_spent_total
            FROM orders
            WHERE shift_id = $1
            """,
            shift_id,
        )

        opening_cash = shift["opening_cash"]
        cash_in = shift["cash_inflow"]
        cash_out = shift["cash_outflow"]
        cash_rev = stats["cash_revenue"] if stats else 0.0
        expected_cash = round(opening_cash + cash_rev + cash_in - cash_out, 2)

        data = dict(shift)
        data.update(dict(stats) if stats else {})
        data["closing_cash_expected"] = expected_cash

        # Також повертаємо список останніх службових операцій зміни
        cash_ops = await conn.fetch(
            """
            SELECT id, staff_name, operation_type, amount::float AS amount, reason,
                   to_char(created_at, 'HH24:MI') AS time_str
            FROM pos_cash_operations
            WHERE shift_id = $1
            ORDER BY id DESC LIMIT 20
            """,
            shift_id,
        )
        data["cash_operations"] = [dict(op) for op in cash_ops]

        return {"is_open": True, "shift": data}


@router.post("/shifts/open")
async def open_shift(
    payload: PosShiftOpenIn,
    staff: asyncpg.Record = Depends(get_current_staff),
    pool: asyncpg.Pool = Depends(get_pool),
):
    """Відкриває нову касову зміну для закладу."""
    ensure_location_access(staff, payload.location_id)
    async with pool.acquire() as conn:
        existing = await conn.fetchval(
            "SELECT id FROM pos_shifts WHERE location_id = $1 AND status = 'open'",
            payload.location_id,
        )
        if existing:
            raise HTTPException(status_code=400, detail="Зміна для цього закладу вже відкрита")

        shift_id = await conn.fetchval(
            """
            INSERT INTO pos_shifts (location_id, opened_by_id, opened_by_name, opening_cash, notes, status)
            VALUES ($1, $2, $3, $4, $5, 'open')
            RETURNING id
            """,
            payload.location_id,
            payload.opened_by_id,
            payload.opened_by_name or staff.get("staff_name") or "Співробітник",
            payload.opening_cash,
            payload.notes,
        )
        return {"success": True, "shift_id": shift_id, "status": "open"}


@router.post("/shifts/cash-op")
async def add_cash_operation(
    payload: PosShiftCashOpIn,
    staff: asyncpg.Record = Depends(get_current_staff),
    pool: asyncpg.Pool = Depends(get_pool),
):
    """Службове внесення або службове вилучення готівки в касі."""
    ensure_location_access(staff, payload.location_id)
    async with pool.acquire() as conn:
        async with conn.transaction():
            shift = await conn.fetchrow(
                "SELECT id FROM pos_shifts WHERE location_id = $1 AND status = 'open' FOR UPDATE",
                payload.location_id,
            )
            if not shift:
                raise HTTPException(status_code=400, detail="Немає відкритої зміни")

            shift_id = shift["id"]
            await conn.execute(
                """
                INSERT INTO pos_cash_operations (shift_id, location_id, staff_name, operation_type, amount, reason)
                VALUES ($1, $2, $3, $4, $5, $6)
                """,
                shift_id,
                payload.location_id,
                payload.staff_name or staff.get("staff_name") or "Співробітник",
                payload.operation_type,
                payload.amount,
                payload.reason,
            )

            if payload.operation_type == "cash_in":
                await conn.execute(
                    "UPDATE pos_shifts SET cash_inflow = cash_inflow + $1 WHERE id = $2",
                    payload.amount,
                    shift_id,
                )
            else:
                await conn.execute(
                    "UPDATE pos_shifts SET cash_outflow = cash_outflow + $1 WHERE id = $2",
                    payload.amount,
                    shift_id,
                )

            return {
                "success": True,
                "shift_id": shift_id,
                "operation_type": payload.operation_type,
                "amount": payload.amount,
            }


@router.post("/shifts/close")
async def close_shift(
    payload: PosShiftCloseIn,
    background_tasks: BackgroundTasks,
    staff: asyncpg.Record = Depends(get_current_staff),
    pool: asyncpg.Pool = Depends(get_pool),
):
    """Закриває касову зміну (Z-звіт), фіксує фактичну готівку та сповіщає менеджерів."""
    ensure_location_access(staff, payload.location_id)
    settings = get_settings()

    async with pool.acquire() as conn:
        async with conn.transaction():
            shift = await conn.fetchrow(
                """
                SELECT s.*, l.name AS location_name
                FROM pos_shifts s
                JOIN locations l ON l.id = s.location_id
                WHERE s.location_id = $1 AND s.status = 'open' FOR UPDATE
                """,
                payload.location_id,
            )
            if not shift:
                raise HTTPException(status_code=400, detail="Немає відкритої зміни для закриття")

            # Перевіряємо, чи немає незакритих столів
            unclosed_tables = await conn.fetchval(
                """
                SELECT COUNT(*) FROM orders o
                JOIN order_groups og ON og.order_id = o.id
                WHERE og.location_id = $1 AND o.fulfillment_type = 'dine_in'
                  AND o.is_paid = false AND o.status != 'cancelled'
                """,
                payload.location_id,
            )
            if unclosed_tables > 0:
                raise HTTPException(
                    status_code=400,
                    detail=f"Неможливо закрити зміну: є {unclosed_tables} незакритих столів! Спочатку закрийте або скасуйте їх.",
                )

            shift_id = shift["id"]
            stats = await conn.fetchrow(
                """
                SELECT
                    COUNT(id) AS orders_count,
                    COALESCE(SUM(CASE WHEN is_paid = true AND status != 'cancelled' THEN total_price ELSE 0 END), 0)::float AS total_revenue,
                    COALESCE(SUM(CASE WHEN is_paid = true AND status != 'cancelled' AND payment_method = 'cash' THEN total_price ELSE 0 END), 0)::float AS cash_revenue,
                    COALESCE(SUM(CASE WHEN is_paid = true AND status != 'cancelled' AND payment_method = 'card' THEN total_price ELSE 0 END), 0)::float AS card_revenue,
                    COALESCE(SUM(CASE WHEN is_paid = true AND status != 'cancelled' THEN bonus_spent ELSE 0 END), 0)::float AS bonus_spent_total
                FROM orders
                WHERE shift_id = $1
                """,
                shift_id,
            )

            opening_cash = float(shift["opening_cash"])
            cash_in = float(shift["cash_inflow"])
            cash_out = float(shift["cash_outflow"])
            cash_rev = float(stats["cash_revenue"])
            card_rev = float(stats["card_revenue"])
            total_rev = float(stats["total_revenue"])
            orders_cnt = int(stats["orders_count"])
            bonus_total = float(stats["bonus_spent_total"])
            expected_cash = round(opening_cash + cash_rev + cash_in - cash_out, 2)
            actual_cash = payload.closing_cash_actual
            cash_diff = round(actual_cash - expected_cash, 2)

            await conn.execute(
                """
                UPDATE pos_shifts
                SET status = 'closed', closed_at = now(), closed_by_id = $1, closed_by_name = $2,
                    closing_cash_actual = $3, closing_cash_expected = $4,
                    total_orders_count = $5, total_revenue = $6, cash_revenue = $7,
                    card_revenue = $8, bonus_spent_total = $9, notes = $10, updated_at = now()
                WHERE id = $11
                """,
                payload.closed_by_id,
                payload.closed_by_name,
                actual_cash,
                expected_cash,
                orders_cnt,
                total_rev,
                cash_rev,
                card_rev,
                bonus_total,
                payload.notes,
                shift_id,
            )

    # Формування сповіщення Z-звіту в Telegram
    diff_str = f"+{cash_diff:.2f}" if cash_diff > 0 else f"{cash_diff:.2f}"
    diff_line = (
        f"⚖️ <b>Різниця каси:</b> {diff_str} грн\n"
        if cash_diff != 0
        else "⚖️ <b>Каса зійшлася ідеально (0 грн)</b>\n"
    )
    tg_text = (
        f"🏁 <b>Касова зміна #{shift_id} ЗАКРИТА (Z-звіт)</b>\n\n"
        f"🏢 <b>Заклад:</b> {shift['location_name']}\n"
        f"👤 <b>Закрив:</b> {payload.closed_by_name}\n"
        f"🧾 <b>Чеків за зміну:</b> {orders_cnt}\n"
        f"💰 <b>Загальний виторг:</b> {total_rev:.2f} грн\n"
        f"  ▫️ Готівка: {cash_rev:.2f} грн\n"
        f"  ▫️ Термінал (картка): {card_rev:.2f} грн\n"
        f"  ▫️ Бонуси: {bonus_total:.2f} ₴\n"
        f"📥 <b>Службові внесення:</b> +{cash_in:.2f} грн\n"
        f"📤 <b>Службові вилучення:</b> -{cash_out:.2f} грн\n"
        f"💵 <b>Очікувана готівка:</b> {expected_cash:.2f} грн\n"
        f"💵 <b>Фактична готівка:</b> {actual_cash:.2f} грн\n"
        f"{diff_line}"
    )
    if payload.notes:
        tg_text += f"💬 <i>{html.escape(payload.notes)}</i>\n"

    if settings.bot_token and settings.manager_chat_id:
        background_tasks.add_task(
            send_telegram_message,
            bot_token=settings.bot_token,
            chat_id=settings.manager_chat_id,
            text=tg_text,
        )

    return {
        "success": True,
        "shift_id": shift_id,
        "orders_count": orders_cnt,
        "total_revenue": total_rev,
        "cash_revenue": cash_rev,
        "card_revenue": card_rev,
        "expected_cash": expected_cash,
        "actual_cash": actual_cash,
        "difference": cash_diff,
    }
