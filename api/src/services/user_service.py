import logging

import asyncpg
from fastapi import HTTPException, status

from src.auth.telegram_init_data import validate_init_data
from src.config import get_settings
from src.schemas.bonus import BonusTransactionOut
from src.schemas.user import (
    PHONE_LOCKED_DETAIL,
    VERIFIED_PHONE_LOCKED_DETAIL,
    RegisterIn,
    UserOut,
    UserUpdateIn,
    is_phone_change,
)
from src.services.address import resolve_address
from src.services.user_helpers import _sync_user_bonuses, _user_to_out

logger = logging.getLogger(__name__)


class UserService:
    """Сервіс управління профілями клієнтів, бонусами та верифікацією контактів."""

    @classmethod
    async def register_user(
        cls,
        conn: asyncpg.Connection,
        payload: RegisterIn,
        init_data_raw: str | None,
        bot_token: str,
    ) -> UserOut:
        """Реєструє або синхронізує профіль користувача на основі Telegram initData."""
        if not init_data_raw:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Відсутній заголовок X-Telegram-Init-Data",
            )

        try:
            settings = get_settings()
            init_data = validate_init_data(
                init_data_raw,
                bot_token,
                fallback_tokens=settings.fallback_bot_token_list(),
                max_age_seconds=settings.init_data_max_age_seconds,
            )
        except ValueError as e:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail=f"Помилка авторизації: {e}",
            ) from e

        telegram_id = init_data.get("user", {}).get("id")
        if not telegram_id:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Не вдалося отримати telegram_id з даних авторизації",
            )

        first_name = payload.first_name or (
            payload.full_name.split(" ", 1)[0] if payload.full_name else ""
        )
        last_name = payload.last_name or (
            payload.full_name.split(" ", 1)[1]
            if payload.full_name and " " in payload.full_name
            else None
        )
        full_name = (
            payload.full_name.strip()
            if payload.full_name
            else f"{first_name} {last_name or ''}".strip()
        )

        existing = await conn.fetchrow(
            "SELECT is_phone_verified, phone FROM users WHERE telegram_id = $1",
            telegram_id,
        )
        if existing and is_phone_change(existing["phone"], payload.phone):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=(
                    VERIFIED_PHONE_LOCKED_DETAIL
                    if existing["is_phone_verified"]
                    else PHONE_LOCKED_DETAIL
                ),
            )

        phone_owner = await conn.fetchrow(
            """
            SELECT telegram_id, is_phone_verified FROM users
            WHERE phone = $1 AND telegram_id != $2
            """,
            payload.phone,
            telegram_id,
        )
        if phone_owner and phone_owner["is_phone_verified"]:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Цей номер телефону вже прив'язаний до іншого облікового запису.",
            )

        deliv_addr, addr_city, addr_street, addr_house, addr_floor, addr_apt = resolve_address(
            payload.delivery_address,
            payload.city,
            payload.street,
            payload.house,
            payload.floor,
            payload.apartment,
        )

        query = """
            INSERT INTO users (
                telegram_id, full_name, first_name, last_name, phone,
                delivery_address, city, street, house, floor, apartment
            )
            VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11)
            ON CONFLICT (telegram_id) DO UPDATE
            SET full_name = EXCLUDED.full_name,
                first_name = EXCLUDED.first_name,
                last_name = EXCLUDED.last_name,
                phone = CASE
                    WHEN users.phone <> '' THEN users.phone
                    ELSE EXCLUDED.phone
                END,
                delivery_address = EXCLUDED.delivery_address,
                city = EXCLUDED.city,
                street = EXCLUDED.street,
                house = EXCLUDED.house,
                floor = EXCLUDED.floor,
                apartment = EXCLUDED.apartment,
                updated_at = now()
            RETURNING *
        """
        row = await conn.fetchrow(
            query,
            telegram_id,
            full_name,
            first_name,
            last_name,
            payload.phone,
            deliv_addr,
            addr_city,
            addr_street,
            addr_house,
            addr_floor,
            addr_apt,
        )

        row = await _sync_user_bonuses(conn, row)
        return _user_to_out(row, bot_token)

    @classmethod
    async def update_profile(
        cls,
        conn: asyncpg.Connection,
        user: dict | asyncpg.Record,
        payload: UserUpdateIn,
        bot_token: str,
    ) -> UserOut:
        """Оновлює контактні дані та адреси користувача."""
        first_name = payload.first_name.strip()
        last_name = payload.last_name.strip() if payload.last_name else None
        parts = [first_name]
        if last_name:
            parts.append(last_name)
        full_name = " ".join(parts)
        deliv_addr, addr_city, addr_street, addr_house, addr_floor, addr_apt = resolve_address(
            payload.delivery_address,
            payload.city,
            payload.street,
            payload.house,
            payload.floor,
            payload.apartment,
        )
        add_addr = payload.additional_address.strip() if payload.additional_address else None

        updates = [
            "first_name = $1",
            "last_name = $2",
            "full_name = $3",
            "delivery_address = $4",
            "additional_address = $5",
            "city = $6",
            "street = $7",
            "house = $8",
            "floor = $9",
            "apartment = $10",
        ]
        params = [
            first_name,
            last_name,
            full_name,
            deliv_addr,
            add_addr,
            addr_city,
            addr_street,
            addr_house,
            addr_floor,
            addr_apt,
        ]

        if payload.phone is not None:
            current_phone = user.get("phone")
            if is_phone_change(current_phone, payload.phone):
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=(
                        VERIFIED_PHONE_LOCKED_DETAIL
                        if user.get("is_phone_verified")
                        else PHONE_LOCKED_DETAIL
                    ),
                )
            if not current_phone and payload.phone:
                if await conn.fetchval("SELECT 1 FROM users WHERE phone = $1", payload.phone):
                    raise HTTPException(
                        status_code=status.HTTP_409_CONFLICT,
                        detail="Цей номер телефону вже прив'язаний до іншого облікового запису.",
                    )
                params.append(payload.phone)
                updates.append(f"phone = ${len(params)}")

        params.append(user["telegram_id"])
        query = f"""
            UPDATE users
            SET {', '.join(updates)},
                updated_at = now()
            WHERE telegram_id = ${len(params)}
            RETURNING *
        """
        row = await conn.fetchrow(query, *params)
        row = await _sync_user_bonuses(conn, row)
        return _user_to_out(row, bot_token)

    @classmethod
    async def get_bonus_history(
        cls,
        conn: asyncpg.Connection,
        user_id: int,
        limit: int = 50,
    ) -> list[BonusTransactionOut]:
        """Отримує історію бонусних операцій користувача."""
        rows = await conn.fetch(
            """
            SELECT id, user_id, order_id, amount, balance_after, transaction_type,
                   description, created_at
            FROM bonus_transactions
            WHERE user_id = $1
            ORDER BY id DESC
            LIMIT $2
            """,
            user_id,
            limit,
        )
        return [BonusTransactionOut(**dict(r)) for r in rows]
