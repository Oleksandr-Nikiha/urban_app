import asyncpg
from fastapi import Depends, HTTPException, status
from fastapi.security import APIKeyHeader

from src.auth.admin_token import (
    parse_admin_token,
    parse_staff_token,
    parse_user_token,
    token_kind,
    verify_admin_token,
)
from src.auth.telegram_init_data import validate_init_data
from src.config import get_settings
from src.db.connection import get_pool

init_data_header = APIKeyHeader(
    name="X-Telegram-Init-Data",
    scheme_name="TelegramInitData",
    description=(
        "Рядок Telegram.WebApp.initData. Для локального тестування "
        "згенеруйте його: python3 scripts/generate_test_init_data.py $BOT_TOKEN"
    ),
    auto_error=False,
)

admin_token_header = APIKeyHeader(
    name="X-Admin-Token",
    scheme_name="AdminToken",
    description="Токен адміністратора для доступу з комп'ютера",
    auto_error=False,
)


user_token_header = APIKeyHeader(
    name="X-Auth-Token",
    scheme_name="UserAuthToken",
    description="Токен авторизації веб-клієнта (X-Auth-Token)",
    auto_error=False,
)

auth_header = APIKeyHeader(
    name="Authorization",
    scheme_name="BearerAuth",
    description="Bearer токен авторизації",
    auto_error=False,
)


SESSION_REVOKED_DETAIL = "Сесію завершено. Увійдіть знову."


def _get_fallback_tokens(settings) -> list[str]:
    """Резервні токени бота — лише для перевірки Telegram initData."""
    return settings.fallback_bot_token_list()


def _signing_keys(settings) -> tuple[str, list[str]]:
    """Ключ і резервні ключі для підписаних токенів сесій (v2/u2/s2)."""
    return settings.token_signing_key(), settings.token_fallback_keys()


def _validate_init_data(init_data_raw: str, settings) -> dict:
    return validate_init_data(
        init_data=init_data_raw,
        bot_token=settings.bot_token,
        fallback_tokens=_get_fallback_tokens(settings),
        max_age_seconds=settings.init_data_max_age_seconds,
    )


async def get_init_data(
    init_data_raw: str | None = Depends(init_data_header), settings=Depends(get_settings)
) -> dict:
    """
    Дістає заголовок X-Telegram-Init-Data, валідує його
    та повертає розпарсений словник із даними.
    """
    if not init_data_raw:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Відсутній заголовок X-Telegram-Init-Data",
        )

    try:
        return _validate_init_data(init_data_raw, settings)
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail=f"Помилка авторизації: {e}"
        ) from e


async def require_telegram_or_staff(
    init_data_raw: str | None = Depends(init_data_header),
    admin_token_raw: str | None = Depends(admin_token_header),
    settings=Depends(get_settings),
) -> bool:
    """
    Дозволяє доступ до каталогу та меню виключно через Telegram (додаток чи вебфрейм)
    або для персоналу закладу з валідним токеном адміністратора.
    Усі запити в обхід Telegram без токена персоналу блокуються.
    """
    if admin_token_raw:
        telegram_id = verify_admin_token(admin_token_raw, *_signing_keys(settings))
        if telegram_id:
            return True

    if init_data_raw:
        try:
            _validate_init_data(init_data_raw, settings)
            return True
        except ValueError:
            pass

    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail="Доступ до меню дозволено лише через Telegram або для адміністратора.",
    )


async def get_current_user(
    init_data_raw: str | None = Depends(init_data_header),
    admin_token_raw: str | None = Depends(admin_token_header),
    user_token_raw: str | None = Depends(user_token_header),
    bearer_raw: str | None = Depends(auth_header),
    settings=Depends(get_settings),
    pool: asyncpg.Pool = Depends(get_pool),
):
    """
    Авторизує користувача через X-Admin-Token, X-Telegram-Init-Data,
    X-Auth-Token або Bearer токен. Повертає запис користувача з бази даних.
    """
    signing_keys = _signing_keys(settings)

    # Підтримка Authorization: Bearer <token>
    staff_token_raw = None
    if isinstance(bearer_raw, str) and bearer_raw.startswith("Bearer "):
        bearer_token = bearer_raw[7:].strip()
        kind = token_kind(bearer_token)
        if kind == "user":
            user_token_raw = bearer_token
        elif kind == "admin":
            admin_token_raw = bearer_token
        elif kind == "staff":
            staff_token_raw = bearer_token
    elif token_kind(admin_token_raw) == "staff":
        staff_token_raw = admin_token_raw
        admin_token_raw = None

    # 0. Токен співробітника POS (s2.staff_id...)
    if isinstance(staff_token_raw, str):
        claims = parse_staff_token(staff_token_raw, *signing_keys)
        if claims:
            async with pool.acquire() as conn:
                staff_row = await conn.fetchrow(
                    """
                    SELECT m.id AS manager_id, m.id, m.telegram_id, m.role, m.location_id, m.is_active,
                           m.token_version,
                           COALESCE(m.staff_name, u.first_name, 'Співробітник') AS staff_name,
                           l.name AS location_name,
                           COALESCE(u.full_name, m.staff_name, 'Співробітник') AS full_name,
                           u.phone
                    FROM managers m
                    LEFT JOIN users u ON u.telegram_id = m.telegram_id
                    LEFT JOIN locations l ON l.id = m.location_id
                    WHERE m.id = $1 AND m.is_active = true
                    """,
                    claims.subject_id,
                )
            if staff_row and staff_row["token_version"] != claims.version:
                raise HTTPException(
                    status_code=status.HTTP_401_UNAUTHORIZED, detail=SESSION_REVOKED_DETAIL
                )
            if staff_row:
                return staff_row
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Обліковий запис співробітника деактивовано або не знайдено",
            )
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Недійсний або прострочений токен персоналу",
        )

    # 1. Токен користувача веб-додатку (u2.user_id...)
    if isinstance(user_token_raw, str):
        claims = parse_user_token(user_token_raw, *signing_keys)
        if claims:
            async with pool.acquire() as conn:
                user_row = await conn.fetchrow(
                    "SELECT * FROM users WHERE id = $1", claims.subject_id
                )
            if user_row and user_row["token_version"] == claims.version:
                return user_row

    # 2. Токен адміністратора (v2.telegram_id...)
    telegram_id: int | None = None
    if isinstance(admin_token_raw, str):
        admin_claims = parse_admin_token(admin_token_raw, *signing_keys)
        if admin_claims:
            async with pool.acquire() as conn:
                staff_version = await conn.fetchval(
                    "SELECT token_version FROM managers WHERE telegram_id = $1 AND is_active = true",
                    admin_claims.subject_id,
                )
            if staff_version != admin_claims.version:
                raise HTTPException(
                    status_code=status.HTTP_401_UNAUTHORIZED, detail=SESSION_REVOKED_DETAIL
                )
            telegram_id = admin_claims.subject_id
        if not telegram_id and not init_data_raw:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Недійсний або прострочений токен адміністратора (X-Admin-Token)",
            )
    elif isinstance(init_data_raw, str):
        try:
            init_data = _validate_init_data(init_data_raw, settings)
            user_data = init_data.get("user", {})
            telegram_id = user_data.get("id")
        except ValueError as e:
            if not user_token_raw:
                raise HTTPException(
                    status_code=status.HTTP_401_UNAUTHORIZED, detail=f"Помилка авторизації: {e}"
                ) from e
    else:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=(
                "Відсутній заголовок авторизації "
                "(X-Telegram-Init-Data, X-Auth-Token або X-Admin-Token)"
            ),
        )



    if not telegram_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Не вдалося отримати telegram_id з даних авторизації",
        )

    async with pool.acquire() as conn:
        user_row = await conn.fetchrow("SELECT * FROM users WHERE telegram_id = $1", telegram_id)

    if not user_row:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Користувача не зареєстровано"
        )

    return user_row


async def get_optional_current_user(
    init_data_raw: str | None = Depends(init_data_header),
    admin_token_raw: str | None = Depends(admin_token_header),
    user_token_raw: str | None = Depends(user_token_header),
    bearer_raw: str | None = Depends(auth_header),
    settings=Depends(get_settings),
    pool: asyncpg.Pool = Depends(get_pool),
) -> asyncpg.Record | None:
    """
    Повертає поточного користувача, якщо надано валідний заголовок авторизації,
    або None для анонімних запитів.
    """
    if not (init_data_raw or admin_token_raw or user_token_raw or bearer_raw):
        return None
    try:
        return await get_current_user(
            init_data_raw=init_data_raw,
            admin_token_raw=admin_token_raw,
            user_token_raw=user_token_raw,
            bearer_raw=bearer_raw,
            settings=settings,
            pool=pool,
        )
    except HTTPException:
        return None


# Ролі, яким відкрите робоче місце персоналу (POS). Кур'єр у штаті є лише позначкою:
# ні каси, ні адмін-панелі, ні PIN для нього немає.
POS_ROLES = ("admin", "manager", "waiter", "cashier")


def _ensure_pos_role(staff):
    if staff.get("role") not in POS_ROLES:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Ця роль не має доступу до робочого місця персоналу.",
        )
    return staff


async def get_current_staff(
    user: asyncpg.Record = Depends(get_current_user),
    pool: asyncpg.Pool = Depends(get_pool),
) -> asyncpg.Record:
    """
    Перевіряє, чи є користувач активним менеджером або адміністратором.
    Повертає запис зі штату з полями role, location_id, is_active тощо.
    """
    # Якщо user вже містить запис менеджера (з s1 staff token):
    if "manager_id" in user or ("role" in user and "is_active" in user and user.get("is_active")):
        return _ensure_pos_role(user)

    async with pool.acquire() as conn:
        staff_row = await conn.fetchrow(
            """
            SELECT m.id, m.telegram_id, m.role, m.location_id, m.is_active,
                   COALESCE(m.staff_name, u.first_name, 'Співробітник') AS staff_name,
                   l.name AS location_name,
                   COALESCE(u.full_name, m.staff_name, 'Співробітник') AS full_name,
                   u.phone
            FROM managers m
            JOIN users u ON u.telegram_id = m.telegram_id
            LEFT JOIN locations l ON l.id = m.location_id
            WHERE m.telegram_id = $1 AND m.is_active = true
            """,
            user["telegram_id"],
        )

    if not staff_row:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Доступ заборонено. Тільки для персоналу закладу.",
        )

    return _ensure_pos_role(staff_row)


# Ролі, яким відкрита адмін-панель (/api/admin/*). Офіціанти й касири працюють лише в POS.
PANEL_ROLES = ("admin", "manager")


async def get_current_panel_staff(
    staff: asyncpg.Record = Depends(get_current_staff),
) -> asyncpg.Record:
    """
    Доступ до адмін-панелі: лише admin або manager, і лише з токеном адмінки
    (X-Admin-Token v1.* або initData). Токен POS-терміналу (s1.*) сюди не пускає:
    він видається за коротким PIN і призначений тільки для /api/pos/*.
    """
    if "manager_id" in staff:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Токен POS-терміналу не дає доступу до адмін-панелі.",
        )
    if staff["role"] not in PANEL_ROLES:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Доступ до адмін-панелі мають лише адміністратори та менеджери.",
        )
    return staff


async def get_current_admin(
    staff: asyncpg.Record = Depends(get_current_panel_staff),
) -> asyncpg.Record:
    """
    Перевіряє, чи має користувач найвищу роль 'admin'.
    """
    if staff["role"] != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Доступ заборонено. Потрібні права головного адміністратора.",
        )

    return staff
