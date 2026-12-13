"""Ручне сповіщення клієнта про оновлене замовлення."""

import asyncpg
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException

from src.auth.deps import get_current_panel_staff
from src.config import get_settings
from src.db.connection import get_pool
from src.services.telegram_client import send_telegram_message

from .client_text import build_client_update_text
from .queries import get_admin_order

router = APIRouter()


@router.post("/orders/{order_id}/notify")
async def notify_order_updated(
    order_id: int,
    background_tasks: BackgroundTasks,
    pool: asyncpg.Pool = Depends(get_pool),
    staff: asyncpg.Record = Depends(get_current_panel_staff),
):
    """Надсилання оновленого чека / статусу замовлення клієнту в Telegram."""
    settings = get_settings()
    if not settings.bot_token:
        raise HTTPException(status_code=500, detail="BOT_TOKEN не налаштовано")

    order = await get_admin_order(order_id, pool, staff)
    if not order.telegram_id:
        raise HTTPException(
            status_code=400,
            detail=(
                "У цього замовлення немає прив'язаного Telegram-акаунта клієнта "
                "(замовлення з веб-сайту)."
            ),
        )

    text = build_client_update_text(order)

    background_tasks.add_task(
        send_telegram_message,
        bot_token=settings.bot_token,
        chat_id=order.telegram_id,
        text=text,
        parse_mode="HTML",
    )
    return {"status": "ok", "message": "Сповіщення надіслано клієнту"}
