import logging
from typing import Any

import asyncpg
from fastapi import APIRouter, Depends, HTTPException, Response, status

from src.auth.deps import POS_ROLES, get_current_admin, get_current_panel_staff
from src.auth.password import generate_pin, hash_password
from src.db.connection import get_pool
from src.schemas.admin import (
    ManagerCreateIn,
    ManagerOut,
    ManagerPinOut,
    ManagerUpdateIn,
)

logger = logging.getLogger(__name__)

router = APIRouter()

# Офіціант і касир без прив'язки до закладу бачили б у POS усі заклади
LOCATION_BOUND_ROLES = ("waiter", "cashier")

# LEFT JOIN: працівник каси, що входить лише за PIN, може не мати Telegram-акаунта
_MANAGER_SELECT = """
    SELECT m.id, m.telegram_id,
           COALESCE(u.full_name, m.staff_name, 'Співробітник') AS full_name,
           COALESCE(u.phone, '') AS phone, m.role,
           m.location_id, l.name AS location_name, m.is_active,
           (m.pin_code IS NOT NULL) AS has_pin
    FROM managers m
    LEFT JOIN users u ON u.telegram_id = m.telegram_id
    LEFT JOIN locations l ON l.id = m.location_id
"""


async def _fetch_manager_out(conn: asyncpg.Connection, manager_id: int) -> ManagerOut:
    row = await conn.fetchrow(_MANAGER_SELECT + " WHERE m.id = $1", manager_id)
    return ManagerOut(**dict(row))


def _require_location_for_role(role: str, location_id: int | None) -> None:
    if role in LOCATION_BOUND_ROLES and location_id is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Для офіціанта й касира потрібно вибрати заклад.",
        )


@router.get("/managers", response_model=list[ManagerOut])
async def list_managers(
    pool: asyncpg.Pool = Depends(get_pool),
    staff: asyncpg.Record = Depends(get_current_panel_staff),
):
    """Список усього штату: адміністратори, менеджери, офіціанти, касири, кур'єри."""
    async with pool.acquire() as conn:
        rows = await conn.fetch(_MANAGER_SELECT + " ORDER BY m.role ASC, m.id ASC")
    return [ManagerOut(**dict(r)) for r in rows]


@router.post("/managers", response_model=ManagerOut)
async def create_manager(
    data: ManagerCreateIn,
    pool: asyncpg.Pool = Depends(get_pool),
    admin: asyncpg.Record = Depends(get_current_admin),
):
    """Призначення користувача співробітником із будь-якою роллю (тільки для головного адміністратора)."""
    if data.telegram_id == admin["telegram_id"] and data.role != "admin":
        raise HTTPException(status_code=400, detail="Не можна змінити роль власного акаунта")
    _require_location_for_role(data.role, data.location_id)

    async with pool.acquire() as conn:
        user = await conn.fetchrow(
            "SELECT full_name, phone FROM users WHERE telegram_id = $1",
            data.telegram_id,
        )
        if not user:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Користувача з telegram_id {data.telegram_id} не знайдено в базі.",
            )

        if data.location_id is not None:
            loc = await conn.fetchval("SELECT id FROM locations WHERE id = $1", data.location_id)
            if not loc:
                raise HTTPException(status_code=400, detail="Вказаний заклад не існує")

        # Якщо людина вже в штаті, це зміна ролі: сесії завершуємо, а кур'єр втрачає PIN
        manager_id = await conn.fetchval(
            """
            INSERT INTO managers (telegram_id, role, location_id, is_active)
            VALUES ($1, $2, $3, true)
            ON CONFLICT (telegram_id) DO UPDATE
                SET token_version = CASE WHEN managers.role <> EXCLUDED.role
                                         THEN managers.token_version + 1
                                         ELSE managers.token_version END,
                    pin_code = CASE WHEN EXCLUDED.role = 'courier' THEN NULL ELSE managers.pin_code END,
                    role = EXCLUDED.role,
                    location_id = EXCLUDED.location_id,
                    is_active = true,
                    updated_at = now()
            RETURNING id
            """,
            data.telegram_id,
            data.role,
            data.location_id,
        )
        return await _fetch_manager_out(conn, manager_id)


@router.patch("/managers/{manager_id}", response_model=ManagerOut)
async def update_manager(
    manager_id: int,
    data: ManagerUpdateIn,
    pool: asyncpg.Pool = Depends(get_pool),
    admin: asyncpg.Record = Depends(get_current_admin),
):
    """Зміна ролі, закладу чи активності співробітника (тільки для головного адміністратора)."""
    async with pool.acquire() as conn:
        existing = await conn.fetchrow(
            "SELECT id, telegram_id, role, location_id FROM managers WHERE id = $1", manager_id
        )
        if not existing:
            raise HTTPException(status_code=404, detail="Менеджера не знайдено")

        is_self = existing["telegram_id"] is not None and existing["telegram_id"] == admin["telegram_id"]
        if is_self and data.is_active is False:
            raise HTTPException(status_code=400, detail="Не можна деактивувати власний акаунт")
        if is_self and data.role not in (None, existing["role"]):
            raise HTTPException(status_code=400, detail="Не можна змінити роль власного акаунта")

        role_changed = data.role is not None and data.role != existing["role"]
        location_given = "location_id" in data.model_fields_set
        new_role = data.role or existing["role"]
        new_location = data.location_id if location_given else existing["location_id"]

        if location_given and data.location_id is not None:
            loc = await conn.fetchval("SELECT id FROM locations WHERE id = $1", data.location_id)
            if not loc:
                raise HTTPException(status_code=400, detail="Вказаний заклад не існує")
        # Лише коли змінюємо роль чи заклад: старі записи без закладу можна вимкнути, не чіпаючи решти
        if role_changed or location_given:
            _require_location_for_role(new_role, new_location)

        updates = []
        params: list[Any] = [manager_id]

        if role_changed:
            params.append(data.role)
            updates.append(f"role = ${len(params)}")
            if data.role == "courier":
                # Кур'єру PIN не потрібен: без нього він зникає зі списку працівників POS
                updates.append("pin_code = NULL")
        if location_given:
            params.append(data.location_id)
            updates.append(f"location_id = ${len(params)}")
        if data.is_active is not None:
            params.append(data.is_active)
            updates.append(f"is_active = ${len(params)}")
        # Зміна ролі й деактивація завершують усі сесії: інакше після повторної активації
        # чи повернення ролі старі токени знову запрацювали б.
        if role_changed or data.is_active is False:
            updates.append("token_version = token_version + 1")

        if updates:
            updates.append("updated_at = now()")
            await conn.execute(
                f"UPDATE managers SET {', '.join(updates)} WHERE id = $1",
                *params,
            )

        return await _fetch_manager_out(conn, manager_id)


@router.post("/managers/{manager_id}/pin", response_model=ManagerPinOut)
async def issue_manager_pin(
    manager_id: int,
    response: Response,
    pool: asyncpg.Pool = Depends(get_pool),
    admin: asyncpg.Record = Depends(get_current_admin),
):
    """
    Видає співробітнику новий випадковий PIN для POS (тільки для головного адміністратора).
    PIN повертається один раз: у БД зберігається лише хеш, тож побачити його потім неможливо,
    лише призначити новий. Усі старі сесії співробітника завершуються.
    """
    response.headers["Cache-Control"] = "no-store"
    async with pool.acquire() as conn:
        existing = await conn.fetchrow("SELECT id, role FROM managers WHERE id = $1", manager_id)
        if not existing:
            raise HTTPException(status_code=404, detail="Менеджера не знайдено")
        if existing["role"] not in POS_ROLES:
            raise HTTPException(
                status_code=400, detail="Для цієї ролі PIN не використовується: у неї немає доступу до каси."
            )

        pin = generate_pin()
        await conn.execute(
            """
            UPDATE managers
            SET pin_code = $2, token_version = token_version + 1, updated_at = now()
            WHERE id = $1
            """,
            manager_id,
            hash_password(pin),
        )
    # У лог іде лише факт видачі, ніколи не сам PIN
    logger.info("Адмін telegram_id=%s видав новий PIN співробітнику id=%s", admin["telegram_id"], manager_id)
    return ManagerPinOut(
        pin=pin,
        message="PIN показано один раз. Старі сесії співробітника завершено.",
    )


@router.post("/managers/{manager_id}/revoke-sessions")
async def revoke_manager_sessions(
    manager_id: int,
    pool: asyncpg.Pool = Depends(get_pool),
    admin: asyncpg.Record = Depends(get_current_admin),
):
    """
    Завершує всі сесії співробітника (адмін-панель і POS) на всіх пристроях.
    Наприклад, якщо втрачено телефон або планшет із відкритою адмінкою чи касою.
    """
    async with pool.acquire() as conn:
        result = await conn.execute(
            "UPDATE managers SET token_version = token_version + 1 WHERE id = $1",
            manager_id,
        )
    if result != "UPDATE 1":
        raise HTTPException(status_code=404, detail="Менеджера не знайдено")
    return {"status": "ok", "message": "Усі сесії співробітника завершено"}


@router.delete("/managers/{manager_id}")
async def delete_manager(
    manager_id: int,
    pool: asyncpg.Pool = Depends(get_pool),
    admin: asyncpg.Record = Depends(get_current_admin),
):
    """Видалення менеджера зі штату (тільки для головного адміністратора)."""
    async with pool.acquire() as conn:
        existing = await conn.fetchrow(
            "SELECT telegram_id, role FROM managers WHERE id = $1", manager_id
        )
        if not existing:
            raise HTTPException(status_code=404, detail="Менеджера не знайдено")

        if existing["telegram_id"] == admin["telegram_id"]:
            raise HTTPException(status_code=400, detail="Не можна видалити власний акаунт")

        await conn.execute("DELETE FROM managers WHERE id = $1", manager_id)
    return {"status": "ok", "message": "Менеджера успішно видалено"}
