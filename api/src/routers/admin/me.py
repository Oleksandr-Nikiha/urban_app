import asyncpg
from fastapi import APIRouter, Depends

from src.auth.deps import PANEL_ROLES, get_current_panel_staff, get_current_user
from src.db.connection import get_pool
from src.schemas.admin import AdminMeOut

router = APIRouter()


@router.get("/me", response_model=AdminMeOut)
async def get_admin_me(
    user: asyncpg.Record = Depends(get_current_user),
    pool: asyncpg.Pool = Depends(get_pool),
):
    """
    Перевіряє, чи є користувач співробітником адмін-панелі (адмін або менеджер).
    Офіціанти, касири й кур'єри панелі не мають, тож для них відповідь «не персонал».
    Не кидає 403, щоб профіль клієнта міг тихо дізнатися, чи показувати кнопку адмінки.
    """
    async with pool.acquire() as conn:
        staff_row = await conn.fetchrow(
            """
            SELECT m.role, m.location_id, l.name AS location_name
            FROM managers m
            LEFT JOIN locations l ON l.id = m.location_id
            WHERE m.telegram_id = $1 AND m.is_active = true AND m.role = ANY($2::text[])
            """,
            user["telegram_id"],
            list(PANEL_ROLES),
        )

    if not staff_row:
        return AdminMeOut(is_staff=False)

    return AdminMeOut(
        is_staff=True,
        role=staff_row["role"],
        location_id=staff_row["location_id"],
        location_name=staff_row["location_name"],
    )


@router.post("/me/logout-all")
async def logout_all_staff_sessions(
    staff: asyncpg.Record = Depends(get_current_panel_staff),
    pool: asyncpg.Pool = Depends(get_pool),
):
    """
    «Вийти на всіх пристроях» для співробітника: недійсними стають усі його токени
    адмін-панелі (v2.*) і POS-терміналу (s2.*), включно з поточним.
    """
    async with pool.acquire() as conn:
        await conn.execute(
            "UPDATE managers SET token_version = token_version + 1 WHERE id = $1",
            staff["id"],
        )
    return {"status": "ok"}
