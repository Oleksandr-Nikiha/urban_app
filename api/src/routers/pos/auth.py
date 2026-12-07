import asyncio
import contextlib
import logging

import asyncpg
from fastapi import APIRouter, Depends, HTTPException, Request, status

from src.auth.admin_token import create_staff_token
from src.auth.password import hash_password, verify_password
from src.config import get_settings
from src.db.connection import get_pool
from src.schemas.pos import (
    PosAuthOut,
    PosPinAuthIn,
    PosStaffMemberOut,
)

logger = logging.getLogger(__name__)


router = APIRouter()


@router.get("/staff", response_model=list[PosStaffMemberOut])
async def list_pos_staff(pool: asyncpg.Pool = Depends(get_pool)):
    """Отримує список активних працівників для екрану швидкого вибору на POS."""
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            """
            SELECT m.id,
                   COALESCE(m.staff_name, u.first_name, 'Співробітник') AS staff_name,
                   m.role,
                   m.location_id,
                   l.name AS location_name
            FROM managers m
            LEFT JOIN users u ON u.telegram_id = m.telegram_id
            LEFT JOIN locations l ON l.id = m.location_id
            WHERE m.is_active = true
            ORDER BY m.id ASC
            """
        )
        return [PosStaffMemberOut(**dict(r)) for r in rows]


@router.post("/auth/pin", response_model=PosAuthOut)
async def auth_pos_by_pin(
    payload: PosPinAuthIn,
    request: Request,
    pool: asyncpg.Pool = Depends(get_pool),
):
    """
    Швидка та безпечна авторизація співробітника за PIN-кодом.
    - Захист від брутфорсу через Redis (ліміт невдалих спроб)
    - Перевірка хешованого PIN (PBKDF2)
    - Авто-міграція плейнтекст PIN на хеш при першому вході
    - Видача підписаного staff-токена (s1...)
    """
    clean_pin = payload.pin.strip()
    settings = get_settings()

    # Отримуємо IP клієнта для захисту від брутфорсу
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        client_ip = forwarded.split(",")[-1].strip()
    elif request.client and request.client.host:
        client_ip = request.client.host
    else:
        client_ip = "unknown"

    from src.db.redis import get_redis

    redis_client = get_redis()
    fail_key = f"rl:pos_pin_fail:{client_ip}"

    if redis_client:
        try:
            fails = await redis_client.get(fail_key)
            if fails and int(fails) >= 5:
                ttl = await redis_client.ttl(fail_key)
                logger.warning("Блокування брутфорсу PIN для IP %s (TTL: %ds)", client_ip, ttl)
                raise HTTPException(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    detail=f"Забагато невірних спроб вводу PIN-коду. Спробуйте через {max(ttl, 1)} с.",
                )
        except HTTPException:
            raise
        except Exception as e:
            logger.warning("Помилка Redis при перевірці ліміту PIN: %s", e)

    async with pool.acquire() as conn:
        if payload.staff_id:
            row = await conn.fetchrow(
                """
                SELECT m.id,
                       COALESCE(m.staff_name, u.first_name, 'Співробітник') AS staff_name,
                       m.role,
                       m.location_id,
                       m.pin_code,
                       m.telegram_id,
                       l.name AS location_name
                FROM managers m
                LEFT JOIN users u ON u.telegram_id = m.telegram_id
                LEFT JOIN locations l ON l.id = m.location_id
                WHERE m.id = $1 AND m.is_active = true
                """,
                payload.staff_id,
            )
        else:
            candidates = await conn.fetch(
                """
                SELECT m.id,
                       COALESCE(m.staff_name, u.first_name, 'Співробітник') AS staff_name,
                       m.role,
                       m.location_id,
                       m.pin_code,
                       m.telegram_id,
                       l.name AS location_name
                FROM managers m
                LEFT JOIN users u ON u.telegram_id = m.telegram_id
                LEFT JOIN locations l ON l.id = m.location_id
                WHERE m.is_active = true AND m.pin_code IS NOT NULL
                """
            )
            row = None
            for cand in candidates:
                stored = cand["pin_code"]
                if stored and (verify_password(clean_pin, stored) or stored == clean_pin):
                    row = cand
                    break

        is_pin_valid = False
        if row and row["pin_code"]:
            stored_pin = row["pin_code"]
            if verify_password(clean_pin, stored_pin):
                is_pin_valid = True
            elif stored_pin == clean_pin:
                is_pin_valid = True
                try:
                    new_hash = hash_password(clean_pin)
                    await conn.execute(
                        "UPDATE managers SET pin_code = $1 WHERE id = $2", new_hash, row["id"]
                    )
                    logger.info(
                        "PIN-код співробітника id=%s успішно оновлено до PBKDF2 хешу", row["id"]
                    )
                except Exception as exc:
                    logger.warning("Помилка автооновлення хешу PIN: %s", exc)

        if not row or not is_pin_valid:
            if redis_client:
                try:
                    cur = await redis_client.incr(fail_key)
                    if cur == 1:
                        await redis_client.expire(fail_key, 300)
                except Exception as err:
                    logger.warning("Помилка Redis incr: %s", err)
            await asyncio.sleep(0.5)
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Працівника не знайдено або невірний PIN-код",
            )

        if redis_client:
            with contextlib.suppress(Exception):
                await redis_client.delete(fail_key)

        token = create_staff_token(staff_id=row["id"], secret_key=settings.bot_token, days=7)

        staff_data = PosStaffMemberOut(
            id=row["id"],
            staff_name=row["staff_name"],
            role=row["role"],
            location_id=row["location_id"],
            location_name=row["location_name"],
        )

        return PosAuthOut(token=token, staff=staff_data)


