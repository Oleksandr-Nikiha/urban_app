"""Швидка зміна статусу замовлення в адмінці."""

import asyncpg
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException

from src.auth.deps import get_current_panel_staff
from src.config import get_settings
from src.db.connection import get_pool
from src.schemas.admin import AdminOrderStatusPatchIn, AdminOrderStatusPatchOut
from src.services.bonus_service import BonusService
from src.services.order_notifier import OrderNotifier

from .status_map import GROUP_STATUS_MAP

router = APIRouter()


@router.patch("/orders/{order_id}/status", response_model=AdminOrderStatusPatchOut)
async def patch_admin_order_status(
    order_id: int,
    payload: AdminOrderStatusPatchIn,
    background_tasks: BackgroundTasks,
    pool: asyncpg.Pool = Depends(get_pool),
    staff: asyncpg.Record = Depends(get_current_panel_staff),
):
    """Швидка зміна статусу замовлення з автоматичним тригером нарахування кешбеку або повернення бонусів."""
    async with pool.acquire() as conn, conn.transaction():
        order = await conn.fetchrow(
            """
            SELECT id, telegram_id, status, fulfillment_type, delivery_address, total_price
            FROM orders
            WHERE id = $1 FOR UPDATE
            """,
            order_id,
        )
        if not order:
            raise HTTPException(status_code=404, detail="Замовлення не знайдено")

        old_status = order["status"]
        new_status = payload.status.strip()
        if new_status not in GROUP_STATUS_MAP:
            raise HTTPException(status_code=400, detail=f"Неприпустимий статус замовлення: {new_status}")

        if staff["role"] == "manager" and staff["location_id"] is not None:
            loc_exists = await conn.fetchval(
                "SELECT 1 FROM order_groups WHERE order_id = $1 AND location_id = $2",
                order_id,
                staff["location_id"],
            )
            if not loc_exists:
                raise HTTPException(status_code=403, detail="Це замовлення належить іншому закладу")

        if new_status != old_status:
            await conn.execute(
                "UPDATE orders SET status = $1, updated_at = now() WHERE id = $2",
                new_status,
                order_id,
            )
            await conn.execute(
                "UPDATE order_groups SET status = $1 WHERE order_id = $2",
                GROUP_STATUS_MAP[new_status],
                order_id,
            )
            if new_status in ("completed", "delivered"):
                await BonusService.process_order_completion_bonuses(conn, order_id)
            elif new_status in ("rejected", "cancelled"):
                await BonusService.refund_order_bonuses_if_cancelled(conn, order_id)

        updated = await conn.fetchrow(
            "SELECT id, status, bonus_earned, bonus_processed FROM orders WHERE id = $1",
            order_id,
        )

    if new_status != old_status:
        # Кнопки в групі менеджерів мають відповідати новому статусу
        background_tasks.add_task(
            OrderNotifier.sync_manager_message,
            order_id,
            new_status,
            get_settings(),
        )

    return AdminOrderStatusPatchOut(
        id=updated["id"],
        status=updated["status"],
        bonus_earned=updated["bonus_earned"],
        bonus_processed=updated["bonus_processed"],
    )
