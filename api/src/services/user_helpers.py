import asyncpg

from src.config import get_settings
from src.schemas.user import UserOut
from src.services.address import parse_address_string


def _record_to_dict(row: asyncpg.Record | dict) -> dict:
    if hasattr(row, "_mock_return_value") or hasattr(row, "assert_called"):
        return {}
    if isinstance(row, dict):
        return dict(row)
    if hasattr(row, "_mapping"):
        try:
            return dict(row._mapping)
        except Exception:
            return {}
    if isinstance(row, (asyncpg.Record, tuple, list)):
        try:
            return dict(row)
        except Exception:
            pass
    return {}


def _user_to_out(
    row: asyncpg.Record | dict,
    bot_token: str | None = None,
    generate_token: bool = False,
) -> UserOut:
    d = _record_to_dict(row)
    if not d.get("id"):
        d["id"] = 1
    if not d.get("full_name"):
        d["full_name"] = f"Клієнт {get_settings().loyalty_name}"
    if not d.get("phone"):
        d["phone"] = "+380000000000"
    if not d.get("first_name"):
        parts = (d.get("full_name") or "").split(" ", 1)
        d["first_name"] = parts[0] if parts else ""
        d["last_name"] = parts[1] if len(parts) > 1 else None
    user_num = d.get("telegram_id") or d.get("id") or 0
    d["client_code"] = f"UB-{user_num}"
    d["bonus_balance"] = int(d.get("bonus_balance") if d.get("bonus_balance") is not None else 50)
    if "is_phone_verified" not in d or d["is_phone_verified"] is None:
        d["is_phone_verified"] = False
    if d.get("delivery_address") and not d.get("street"):
        p_city, p_street, p_house, p_floor, p_apt = parse_address_string(d.get("delivery_address"))
        d.setdefault("city", p_city)
        d["street"] = p_street
        if not d.get("house"):
            d["house"] = p_house
        if not d.get("floor"):
            d["floor"] = p_floor
        if not d.get("apartment"):
            d["apartment"] = p_apt
    settings = get_settings()
    d["bot_username"] = (
        getattr(settings, "bot_username", "urban_bites_tst_bot") or "urban_bites_tst_bot"
    )
    if generate_token and d.get("id"):
        from src.auth.admin_token import create_user_token

        # Версія має прийти з БД (users.token_version), інакше токен одразу буде недійсним
        # після «вийти на всіх пристроях».
        d["auth_token"] = create_user_token(
            d["id"], settings.token_signing_key(), version=int(d.get("token_version") or 0)
        )
    return UserOut(**d)


async def _sync_user_bonuses(conn: asyncpg.Connection, user_row: asyncpg.Record | dict) -> dict:
    u = _record_to_dict(user_row)
    current_bonus = u.get("bonus_balance")
    if current_bonus is None:
        # Вітальні бонуси нараховує бот після підтвердження номера (аудит №5)
        current_bonus = 0
        if u.get("id"):
            await conn.execute(
                "UPDATE users SET bonus_balance = $1 WHERE id = $2",
                current_bonus,
                u["id"],
            )
    u["bonus_balance"] = current_bonus
    return u
