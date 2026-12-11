import asyncio
import logging

import asyncpg

from src.config import get_settings

logger = logging.getLogger(__name__)

_pool: asyncpg.Pool | None = None


# Після перезавантаження сервера контейнери можуть стартувати раніше за мережу
# (Wi-Fi), а БД стоїть на хості: чекаємо на неї замість того, щоб падати.
DB_CONNECT_MAX_ATTEMPTS = 30
DB_CONNECT_MAX_DELAY = 10.0

# Помилки мережі та «БД ще стартує» — повторюємо; хибний пароль чи відсутня
# база (помилки конфігурації) — одразу падаємо.
_RETRYABLE_ERRORS = (
    OSError,
    asyncio.TimeoutError,
    asyncpg.CannotConnectNowError,
    asyncpg.ConnectionDoesNotExistError,
)


async def _create_pool_with_retry(**kwargs) -> asyncpg.Pool:
    for attempt in range(1, DB_CONNECT_MAX_ATTEMPTS + 1):
        try:
            return await asyncpg.create_pool(**kwargs)
        except _RETRYABLE_ERRORS as exc:
            if attempt == DB_CONNECT_MAX_ATTEMPTS:
                raise
            delay = min(2 ** (attempt - 1), DB_CONNECT_MAX_DELAY)
            logger.warning(
                "БД недоступна (%s: %s), спроба %d/%d, повтор через %.0f с",
                type(exc).__name__,
                exc,
                attempt,
                DB_CONNECT_MAX_ATTEMPTS,
                delay,
            )
            await asyncio.sleep(delay)
    raise RuntimeError("недосяжний код")  # pragma: no cover


async def connect_db() -> None:
    """Створює пул з'єднань при старті бота."""
    global _pool
    settings = get_settings()
    _pool = await _create_pool_with_retry(
        dsn=settings.database_url,
        min_size=1,
        max_size=5,
    )


async def disconnect_db() -> None:
    """Закриває пул при зупинці бота."""
    global _pool
    if _pool is not None:
        await _pool.close()
        _pool = None


def get_pool() -> asyncpg.Pool:
    if _pool is None:
        raise RuntimeError(
            "DB pool ще не ініціалізовано — connect_db() має викликатись до старту polling."
        )
    return _pool


async def get_user_by_telegram_id(telegram_id: int) -> asyncpg.Record | None:
    """
    Профіль користувача або None, якщо він ще не проходив реєстрацію в Mini App.
    Бот сам нікого не реєструє — це робить `POST /api/register`.
    """
    async with get_pool().acquire() as conn:
        return await conn.fetchrow(
            "SELECT id, telegram_id, full_name, phone, delivery_address, is_phone_verified "
            "FROM users WHERE telegram_id = $1",
            telegram_id,
        )


WELCOME_BONUS = 50


async def set_user_phone_verified(
    telegram_id: int, phone: str, full_name: str | None = None
) -> int:
    """
    Підтверджує номер, яким клієнт поділився через «Поділитися номером телефону»
    (контакт належить саме відправнику — це перевіряє обробник). Єдиний спосіб
    отримати is_phone_verified = true (аудит №5).

    - Якщо Telegram-акаунта ще немає в users, але є запис із цим номером без
      Telegram (гість сайту чи POS), прив'язуємо акаунт до нього, щоб не плодити
      дублікатів і не губити бонуси.
    - Інші записи з цим номером втрачають позначку підтвердження: номер міг
      перейти до іншої людини, а замовлення за номером бачить лише його власник.
    - Вітальні бонуси нараховуються один раз на клієнта (унікальний індекс
      uq_bonus_tx_welcome_per_user).

    Повертає кількість щойно нарахованих вітальних бонусів (0, якщо вже були).
    """
    first_name = full_name.split(" ", 1)[0] if full_name else ""
    last_name = full_name.split(" ", 1)[1] if full_name and " " in full_name else None
    loyalty_name = get_settings().loyalty_name

    async with get_pool().acquire() as conn, conn.transaction():
        user_id = await conn.fetchval(
            "SELECT id FROM users WHERE telegram_id = $1 FOR UPDATE", telegram_id
        )
        if user_id:
            await conn.execute(
                """
                UPDATE users
                SET phone = $1, is_phone_verified = true, updated_at = now()
                WHERE id = $2
                """,
                phone,
                user_id,
            )
        else:
            user_id = await conn.fetchval(
                """
                UPDATE users
                SET telegram_id = $1, is_phone_verified = true, updated_at = now()
                WHERE id = (
                    SELECT id FROM users
                    WHERE phone = $2 AND telegram_id IS NULL
                    ORDER BY id
                    LIMIT 1
                    FOR UPDATE
                )
                RETURNING id
                """,
                telegram_id,
                phone,
            )
        if not user_id:
            user_id = await conn.fetchval(
                """
                INSERT INTO users (
                    telegram_id, full_name, first_name, last_name, phone,
                    is_phone_verified, bonus_balance
                )
                VALUES ($1, $2, $3, $4, $5, true, 0)
                ON CONFLICT (telegram_id) DO UPDATE
                SET phone = EXCLUDED.phone, is_phone_verified = true, updated_at = now()
                RETURNING id
                """,
                telegram_id,
                full_name or "Користувач",
                first_name,
                last_name,
                phone,
            )

        await conn.execute(
            """
            UPDATE users
            SET is_phone_verified = false, updated_at = now()
            WHERE phone = $1 AND id <> $2 AND is_phone_verified
            """,
            phone,
            user_id,
        )

        granted = await conn.fetchval(
            """
            INSERT INTO bonus_transactions (user_id, amount, balance_after, transaction_type, description)
            SELECT id, $2, bonus_balance + $2, 'welcome', $3
            FROM users
            WHERE id = $1
            ON CONFLICT DO NOTHING
            RETURNING amount
            """,
            user_id,
            WELCOME_BONUS,
            f"Вітальні {WELCOME_BONUS} бонусів {loyalty_name} за підтвердження номера",
        )
        if granted:
            await conn.execute(
                "UPDATE users SET bonus_balance = bonus_balance + $1, updated_at = now() WHERE id = $2",
                granted,
                user_id,
            )
        return int(granted or 0)


async def get_manager_by_telegram_id(telegram_id: int) -> asyncpg.Record | None:
    """Повертає профіль менеджера/адміністратора, якщо він активний."""
    async with get_pool().acquire() as conn:
        return await conn.fetchrow(
            """
            SELECT m.id, m.telegram_id, m.role, m.location_id, m.is_active,
                   COALESCE(u.full_name, 'Співробітник') AS full_name, u.phone
            FROM managers m
            LEFT JOIN users u ON u.telegram_id = m.telegram_id
            WHERE m.telegram_id = $1 AND m.is_active = true
            """,
            telegram_id,
        )


async def get_admin_session_by_id(session_id) -> asyncpg.Record | None:
    """Повертає сесію авторизації за UUID."""
    async with get_pool().acquire() as conn:
        return await conn.fetchrow(
            """
            SELECT id, code, telegram_id, status, expires_at, requester_ip, requester_ua
            FROM admin_auth_sessions
            WHERE id = $1
            """,
            session_id,
        )


async def get_admin_session_by_code(code: str) -> asyncpg.Record | None:
    """Повертає активну сесію авторизації за 6-значним кодом."""
    async with get_pool().acquire() as conn:
        return await conn.fetchrow(
            """
            SELECT id, code, telegram_id, status, expires_at, requester_ip, requester_ua
            FROM admin_auth_sessions
            WHERE code = $1 AND expires_at > NOW() AND status = 'pending'
            ORDER BY created_at DESC 
            LIMIT 1
            """,
            code,
        )


async def approve_admin_session(session_id, telegram_id: int) -> bool:
    """
    Підтверджує сесію авторизації адміна. Токен бот не створює: його видає API,
    коли браузер забирає схвалену сесію (ключ підпису знає лише API).
    """
    async with get_pool().acquire() as conn:
        result = await conn.execute(
            """
            UPDATE admin_auth_sessions
            SET status = 'approved',
                telegram_id = $1,
                token = NULL
            WHERE id = $2 AND status = 'pending' AND expires_at > NOW()
            """,
            telegram_id,
            session_id,
        )
        return result == "UPDATE 1"


async def reject_admin_session(session_id) -> bool:
    """Відхиляє сесію авторизації (менеджер натиснув «Це не я»)."""
    async with get_pool().acquire() as conn:
        result = await conn.execute(
            """
            UPDATE admin_auth_sessions
            SET status = 'rejected'
            WHERE id = $1 AND status = 'pending'
            """,
            session_id,
        )
        return result == "UPDATE 1"
