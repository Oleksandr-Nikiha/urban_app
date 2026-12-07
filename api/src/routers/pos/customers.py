import logging

import asyncpg
from fastapi import APIRouter, Depends, HTTPException, Query, status

from src.auth.deps import get_current_staff
from src.db.connection import get_pool
from src.schemas.pos import (
    PosCustomerLookupOut,
    PosCustomerRegisterIn,
    PosCustomerRegisterOut,
)
from src.schemas.user import standardize_phone
from src.services.bonus_service import BonusService

logger = logging.getLogger(__name__)


router = APIRouter()


@router.get("/customer", response_model=PosCustomerLookupOut)
async def lookup_pos_customer(
    query: str = Query(..., min_length=3, description="Номер телефону або ім'я гостя"),
    staff: asyncpg.Record = Depends(get_current_staff),
    pool: asyncpg.Pool = Depends(get_pool),
):
    """Пошук клієнта для швидкого нарахування або списання бонусів URBAN CLUB."""
    clean_q = query.strip()
    digits = "".join(ch for ch in clean_q if ch.isdigit())

    async with pool.acquire() as conn:
        row = None
        if len(digits) >= 9:
            row = await conn.fetchrow(
                """
                SELECT telegram_id, first_name, phone, COALESCE(bonus_balance, 0) AS bonus_balance
                FROM users
                WHERE phone LIKE '%' || $1 || '%'
                LIMIT 1
                """,
                digits[-9:],
            )
        if not row:
            row = await conn.fetchrow(
                """
                SELECT telegram_id, first_name, phone, COALESCE(bonus_balance, 0) AS bonus_balance
                FROM users
                WHERE first_name ILIKE '%' || $1 || '%'
                LIMIT 1
                """,
                clean_q,
            )

        if row:
            orders_cnt = await BonusService.count_orders_by_phone(conn, row["phone"])
            return PosCustomerLookupOut(
                found=True,
                telegram_id=row["telegram_id"],
                first_name=row["first_name"],
                phone=row["phone"],
                bonus_balance=row["bonus_balance"],
                orders_count=orders_cnt,
            )

        orders_cnt = await BonusService.count_orders_by_phone(conn, clean_q)
        return PosCustomerLookupOut(found=False, bonus_balance=0, orders_count=orders_cnt)


@router.post("/customer/register", response_model=PosCustomerRegisterOut)
async def register_pos_customer(
    payload: PosCustomerRegisterIn,
    staff: asyncpg.Record = Depends(get_current_staff),
    pool: asyncpg.Pool = Depends(get_pool),
):
    """Ручна реєстрація гостя за номером телефону та іменем з нарахуванням 50 вітальних бонусів."""
    norm_phone = standardize_phone(payload.phone)
    if not norm_phone:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Некоректний номер телефону. Вкажіть дійсний номер (напр. 0501234567 або +380501234567)",
        )

    clean_name = payload.name.strip() if payload.name and payload.name.strip() else "Client"

    async with pool.acquire() as conn:
        existing = await BonusService.find_user_by_phone_or_tg(conn, phone=norm_phone)
        if existing:
            orders_cnt = await BonusService.count_orders_by_phone(conn, norm_phone)
            return PosCustomerRegisterOut(
                success=True,
                message=f"Клієнт {existing['first_name'] or existing['full_name']} вже зареєстрований",
                customer=PosCustomerLookupOut(
                    found=True,
                    telegram_id=existing["telegram_id"],
                    first_name=existing["first_name"] or existing["full_name"],
                    phone=existing["phone"],
                    bonus_balance=existing["bonus_balance"] or 0,
                    orders_count=orders_cnt,
                ),
            )

        new_user = await BonusService.register_customer(conn, phone=norm_phone, full_name=clean_name)
        orders_cnt = await BonusService.count_orders_by_phone(conn, norm_phone)
        logger.info("POS: зареєстровано нового клієнта %s (%s)", clean_name, norm_phone)
        return PosCustomerRegisterOut(
            success=True,
            message=f"Клієнта {clean_name} успішно зареєстровано! Нараховано 50 бонусів.",
            customer=PosCustomerLookupOut(
                found=True,
                telegram_id=new_user["telegram_id"],
                first_name=new_user["first_name"] or new_user["full_name"],
                phone=new_user["phone"],
                bonus_balance=new_user["bonus_balance"] or 50,
                orders_count=orders_cnt,
            ),
        )


