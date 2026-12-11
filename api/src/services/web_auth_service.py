import logging

import asyncpg
from fastapi import HTTPException

from src.auth.telegram_widget import validate_telegram_widget_data
from src.schemas.auth import (
    TelegramWidgetAuthIn,
    WebProfileUpdateIn,
)
from src.schemas.bonus import BonusTransactionOut
from src.schemas.user import (
    PHONE_LOCKED_DETAIL,
    VERIFIED_PHONE_LOCKED_DETAIL,
    UserOut,
    is_phone_change,
    normalize_phone,
)
from src.services.address import resolve_address
from src.services.user_helpers import _sync_user_bonuses, _user_to_out

logger = logging.getLogger(__name__)


class WebAuthService:
    """Сервіс аутентифікації та роботи з профілями клієнтів на веб-сайтах."""

    @classmethod
    async def auth_telegram_widget(
        cls,
        conn: asyncpg.Connection,
        payload: TelegramWidgetAuthIn,
        bot_token: str,
    ) -> UserOut:
        """
        Авторизація через офіційний Telegram Login Widget.
        Вхід підтверджує Telegram-акаунт, але не номер телефону: is_phone_verified
        ставить лише бот, коли клієнт ділиться своїм контактом (аудит №5).
        Вітальні бонуси нараховує теж бот — після підтвердження номера.
        """
        try:
            validate_telegram_widget_data(payload.model_dump(), bot_token)
        except ValueError as e:
            raise HTTPException(
                status_code=400,
                detail=f"Помилка авторизації Telegram: {e}",
            ) from e

        telegram_id = payload.id
        first_name = payload.first_name or ""
        last_name = payload.last_name or ""
        full_name = " ".join(filter(None, [first_name, last_name])) or f"Гість #{telegram_id}"

        existing = await conn.fetchrow(
            """
            SELECT id, telegram_id, full_name, first_name, last_name, phone,
                   delivery_address, additional_address, is_phone_verified, bonus_balance, token_version
            FROM users
            WHERE telegram_id = $1
            """,
            telegram_id,
        )

        if existing:
            await conn.execute(
                """
                UPDATE users
                SET first_name = CASE
                        WHEN first_name = '' OR first_name IS NULL THEN $1
                        ELSE first_name
                    END,
                    last_name = CASE
                        WHEN last_name = '' OR last_name IS NULL THEN $2
                        ELSE last_name
                    END,
                    full_name = CASE
                        WHEN full_name = '' OR full_name LIKE 'Гість%' THEN $3
                        ELSE full_name
                    END,
                    updated_at = now()
                WHERE telegram_id = $4
                """,
                first_name,
                last_name,
                full_name,
                telegram_id,
            )
            existing = await conn.fetchrow(
                """
                SELECT id, telegram_id, full_name, first_name, last_name, phone,
                       delivery_address, additional_address, is_phone_verified, bonus_balance, token_version
                FROM users
                WHERE telegram_id = $1
                """,
                telegram_id,
            )
            synced = await _sync_user_bonuses(conn, existing)
            return _user_to_out(synced, bot_token, generate_token=True)

        new_row = await conn.fetchrow(
            """
            INSERT INTO users (
                telegram_id, full_name, first_name, last_name, phone,
                is_phone_verified, bonus_balance
            )
            VALUES ($1, $2, $3, $4, '', false, 0)
            RETURNING id, telegram_id, full_name, first_name, last_name, phone,
                      delivery_address, additional_address, is_phone_verified, bonus_balance, token_version
            """,
            telegram_id,
            full_name,
            first_name,
            last_name,
        )
        synced = await _sync_user_bonuses(conn, new_row)
        return _user_to_out(synced, bot_token, generate_token=True)

    @classmethod
    async def get_web_profile(
        cls,
        conn: asyncpg.Connection,
        current_user: asyncpg.Record,
        telegram_id: int | None,
        phone: str | None,
        bot_token: str,
    ) -> UserOut:
        """Отримання актуальних даних профілю для авторизованого клієнта."""
        is_staff_or_admin = (
            current_user.get("role") in ("admin", "manager", "cashier", "waiter")
            or "manager_id" in current_user
        )

        norm_phone = None
        if phone:
            try:
                norm_phone = normalize_phone(phone)
            except Exception:
                norm_phone = phone.strip()

        if telegram_id and current_user.get("telegram_id") != telegram_id and not is_staff_or_admin:
            raise HTTPException(
                status_code=403,
                detail="Доступ до профілю іншого користувача заборонено",
            )
        if (
            norm_phone
            and current_user.get("phone") != norm_phone
            and current_user.get("phone") != (phone.strip() if phone else None)
            and not is_staff_or_admin
        ):
            raise HTTPException(
                status_code=403,
                detail="Доступ до профілю іншого користувача заборонено",
            )

        target_user = current_user
        if is_staff_or_admin and (telegram_id or norm_phone):
            if telegram_id:
                row = await conn.fetchrow("SELECT * FROM users WHERE telegram_id = $1", telegram_id)
            else:
                row = await conn.fetchrow(
                    "SELECT * FROM users WHERE phone = $1 OR phone = $2 LIMIT 1",
                    norm_phone,
                    phone.strip() if phone else "",
                )
            if row:
                target_user = row

        synced = await _sync_user_bonuses(conn, target_user)
        return _user_to_out(synced, bot_token)

    @classmethod
    async def update_web_profile(
        cls,
        conn: asyncpg.Connection,
        current_user: asyncpg.Record,
        payload: WebProfileUpdateIn,
        bot_token: str,
    ) -> UserOut:
        """Оновлення контактних даних поточного авторизованого клієнта."""
        clean_phone = payload.phone.strip() if payload.phone else None
        clean_name = payload.full_name.strip() if payload.full_name else None
        clean_addr, addr_city, addr_street, addr_house, addr_floor, addr_apt = resolve_address(
            payload.delivery_address,
            payload.city,
            payload.street,
            payload.house,
            payload.floor,
            payload.apartment,
        )
        clean_add_addr = payload.additional_address.strip() if payload.additional_address else None

        if "manager_id" in current_user:
            raise HTTPException(status_code=403, detail="Профіль клієнта недоступний персоналу")
        user_id = current_user["id"]

        norm_phone = None
        if clean_phone:
            try:
                norm_phone = normalize_phone(clean_phone)
            except ValueError:
                norm_phone = clean_phone

        current_phone = current_user.get("phone")
        if is_phone_change(current_phone, norm_phone):
            raise HTTPException(
                status_code=400,
                detail=(
                    VERIFIED_PHONE_LOCKED_DETAIL
                    if current_user.get("is_phone_verified")
                    else PHONE_LOCKED_DETAIL
                ),
            )
        if current_phone:
            norm_phone = None  # заданий номер не переписуємо
        elif norm_phone and await conn.fetchval(
            "SELECT 1 FROM users WHERE phone = $1 AND id != $2", norm_phone, user_id
        ):
            raise HTTPException(
                status_code=409,
                detail="Цей номер телефону вже прив'язаний до іншого облікового запису.",
            )

        first_name = clean_name.split(" ", 1)[0] if clean_name else current_user.get("first_name")
        last_name = (
            clean_name.split(" ", 1)[1]
            if clean_name and " " in clean_name
            else current_user.get("last_name")
        )

        updated_row = await conn.fetchrow(
            """
            UPDATE users
            SET phone = COALESCE($1, phone),
                full_name = COALESCE($2, full_name),
                first_name = COALESCE($3, first_name),
                last_name = COALESCE($4, last_name),
                delivery_address = COALESCE($5, delivery_address),
                additional_address = COALESCE($6, additional_address),
                city = COALESCE($7, city),
                street = COALESCE($8, street),
                house = COALESCE($9, house),
                floor = COALESCE($10, floor),
                apartment = COALESCE($11, apartment),
                updated_at = now()
            WHERE id = $12
            RETURNING id, telegram_id, full_name, first_name, last_name, phone,
                      delivery_address, additional_address, is_phone_verified, bonus_balance, token_version,
                      city, street, house, floor, apartment
            """,
            norm_phone,
            clean_name,
            first_name,
            last_name,
            clean_addr,
            clean_add_addr,
            addr_city,
            addr_street,
            addr_house,
            addr_floor,
            addr_apt,
            user_id,
        )
        synced = await _sync_user_bonuses(conn, updated_row or current_user)
        return _user_to_out(synced, bot_token)

    @classmethod
    async def get_bonus_history(
        cls,
        conn: asyncpg.Connection,
        current_user: asyncpg.Record,
        phone: str | None,
        telegram_id: int | None,
        limit: int = 50,
    ) -> list[BonusTransactionOut]:
        """Історія бонусних операцій авторизованого користувача."""
        is_staff_or_admin = (
            current_user.get("role") in ("admin", "manager", "cashier", "waiter")
            or "manager_id" in current_user
        )

        target_user_id = current_user["id"]
        if is_staff_or_admin and (phone or telegram_id):
            clean_phone = phone.strip() if phone else None
            user_id = await conn.fetchval(
                """
                SELECT id FROM users
                WHERE ($1::text IS NOT NULL AND (phone = $1 OR phone = $2))
                   OR ($3::bigint IS NOT NULL AND telegram_id = $3)
                ORDER BY id DESC
                LIMIT 1
                """,
                clean_phone,
                clean_phone,
                telegram_id,
            )
            if user_id:
                target_user_id = user_id
        elif phone or telegram_id:
            if telegram_id and current_user.get("telegram_id") != telegram_id:
                raise HTTPException(status_code=403, detail="Доступ до чужих бонусів заборонено")

        rows = await conn.fetch(
            """
            SELECT id, user_id, order_id, amount, balance_after, transaction_type,
                   description, created_at
            FROM bonus_transactions
            WHERE user_id = $1
            ORDER BY id DESC
            LIMIT $2
            """,
            target_user_id,
            limit,
        )
        return [BonusTransactionOut(**dict(r)) for r in rows]
