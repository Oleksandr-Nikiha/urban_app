import asyncio
import contextlib
import hmac
import logging

import asyncpg
from fastapi import APIRouter, Depends, HTTPException, Request, status

from src.auth.admin_token import create_staff_token
from src.auth.deps import POS_ROLES
from src.auth.password import hash_password, verify_password
from src.config import get_settings
from src.db.connection import get_pool
from src.schemas.pos import (
    PosAuthOut,
    PosPinAuthIn,
    PosStaffMemberOut,
    PosStaffPublicOut,
)

logger = logging.getLogger(__name__)


router = APIRouter()


# Захист від підбору PIN: окремі лічильники невдач на IP та на співробітника.
# Лічильник на співробітника не обходиться зміною IP (ботнет, IPv6-діапазон).
PIN_FAIL_LIMIT_IP = 5
PIN_FAIL_WINDOW_IP = 300
PIN_FAIL_LIMIT_STAFF = 10
PIN_FAIL_WINDOW_STAFF = 900


def _client_ip(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        # Останній IP у списку додає caddy — йому й довіряємо
        return forwarded.split(",")[-1].strip()
    if request.client and request.client.host:
        return request.client.host
    return "unknown"


async def _check_lock(redis_client, key: str, limit: int, detail: str) -> None:
    if not redis_client:
        return
    try:
        fails = await redis_client.get(key)
        if fails and int(fails) >= limit:
            ttl = await redis_client.ttl(key)
            logger.warning("Блокування підбору PIN: %s (TTL: %ss)", key, ttl)
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail=f"{detail} Спробуйте через {max(ttl, 1)} с.",
            )
    except HTTPException:
        raise
    except Exception as e:
        logger.warning("Помилка Redis при перевірці ліміту PIN: %s", e)


async def _register_fail(redis_client, key: str, window: int) -> None:
    if not redis_client:
        return
    try:
        cur = await redis_client.incr(key)
        if cur == 1:
            await redis_client.expire(key, window)
    except Exception as err:
        logger.warning("Помилка Redis incr: %s", err)


@router.get("/staff", response_model=list[PosStaffPublicOut])
async def list_pos_staff(pool: asyncpg.Pool = Depends(get_pool)):
    """
    Список активних працівників для екрану вибору на POS.
    Публічний (потрібен до входу), тому віддає лише id та ім'я — без ролей і закладів.
    """
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            """
            SELECT m.id,
                   COALESCE(m.staff_name, u.first_name, 'Співробітник') AS staff_name
            FROM managers m
            LEFT JOIN users u ON u.telegram_id = m.telegram_id
            WHERE m.is_active = true AND m.pin_code IS NOT NULL AND m.role = ANY($1::text[])
            ORDER BY m.id ASC
            """,
            list(POS_ROLES),
        )
        return [PosStaffPublicOut(**dict(r)) for r in rows]


async def verify_staff_pin(
    conn: asyncpg.Connection, request: Request, staff_id: int, pin: str
) -> asyncpg.Record:
    """
    Перевіряє PIN конкретного співробітника з лімітами невдалих спроб (на IP і на співробітника).
    Повертає запис активного співробітника або кидає 429/401.
    Використовується для входу в POS і для погодження скасування чека керуючим.
    """
    clean_pin = pin.strip()

    from src.db.redis import get_redis

    redis_client = get_redis()
    ip_key = f"rl:pos_pin_fail:{_client_ip(request)}"
    staff_key = f"rl:pos_pin_fail_staff:{staff_id}"

    await _check_lock(
        redis_client, ip_key, PIN_FAIL_LIMIT_IP, "Забагато невірних спроб вводу PIN-коду."
    )
    await _check_lock(
        redis_client,
        staff_key,
        PIN_FAIL_LIMIT_STAFF,
        "Вхід для цього працівника тимчасово заблоковано через невірні PIN-коди.",
    )

    row = await conn.fetchrow(
        """
        SELECT m.id,
               COALESCE(m.staff_name, u.first_name, 'Співробітник') AS staff_name,
               m.role,
               m.location_id,
               m.pin_code,
               m.telegram_id,
               m.token_version,
               l.name AS location_name
        FROM managers m
        LEFT JOIN users u ON u.telegram_id = m.telegram_id
        LEFT JOIN locations l ON l.id = m.location_id
        WHERE m.id = $1 AND m.is_active = true AND m.role = ANY($2::text[])
        """,
        staff_id,
        list(POS_ROLES),
    )

    is_pin_valid = False
    if row and row["pin_code"]:
        stored_pin = row["pin_code"]
        if verify_password(clean_pin, stored_pin):
            is_pin_valid = True
        elif ":" not in stored_pin and hmac.compare_digest(
            stored_pin.encode("utf-8"), clean_pin.encode("utf-8")
        ):
            # Плейнтекст PIN, заданий вручну в БД: пускаємо один раз і одразу хешуємо
            is_pin_valid = True
            try:
                await conn.execute(
                    "UPDATE managers SET pin_code = $1 WHERE id = $2",
                    hash_password(clean_pin),
                    row["id"],
                )
                logger.info("PIN-код співробітника id=%s оновлено до PBKDF2 хешу", row["id"])
            except Exception as exc:
                logger.warning("Помилка автооновлення хешу PIN: %s", exc)

    if not is_pin_valid:
        await _register_fail(redis_client, ip_key, PIN_FAIL_WINDOW_IP)
        await _register_fail(redis_client, staff_key, PIN_FAIL_WINDOW_STAFF)
        await asyncio.sleep(0.5)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Працівника не знайдено або невірний PIN-код",
        )

    if redis_client:
        with contextlib.suppress(Exception):
            await redis_client.delete(ip_key, staff_key)

    return row


@router.post("/auth/pin", response_model=PosAuthOut)
async def auth_pos_by_pin(
    payload: PosPinAuthIn,
    request: Request,
    pool: asyncpg.Pool = Depends(get_pool),
):
    """
    Авторизація співробітника за PIN-кодом.
    - Обов'язковий staff_id: PIN перевіряється лише для обраного працівника
    - Ліміти невдалих спроб на IP та на співробітника (Redis)
    - Видача підписаного staff-токена (s2...), дійсного лише для /api/pos/*
    """
    settings = get_settings()
    async with pool.acquire() as conn:
        row = await verify_staff_pin(conn, request, payload.staff_id, payload.pin)

    token = create_staff_token(
        staff_id=row["id"],
        secret_key=settings.token_signing_key(),
        version=row["token_version"],
    )
    staff_data = PosStaffMemberOut(
        id=row["id"],
        staff_name=row["staff_name"],
        role=row["role"],
        location_id=row["location_id"],
        location_name=row["location_name"],
    )
    return PosAuthOut(token=token, staff=staff_data)
