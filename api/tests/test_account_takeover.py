"""Регресії: захоплення акаунта через вхід за телефоном та зміна номера."""

from unittest.mock import AsyncMock

import pytest
from fastapi import HTTPException

from src.schemas.auth import PhoneLoginIn, WebProfileUpdateIn
from src.schemas.user import UserUpdateIn, is_phone_change
from src.services.user_service import UserService
from src.services.web_auth_service import WebAuthService

PHONE = "+380501112233"
OTHER = "+380509998877"


def _account(**extra):
    row = {
        "id": 7,
        "telegram_id": 555,
        "phone": PHONE,
        "first_name": "Іван",
        "password_hash": None,
        "phone_code": None,
        "is_phone_verified": False,
    }
    return row | extra


@pytest.mark.parametrize("password", [None, "new-password"])
async def test_account_without_password_cannot_be_opened(password):
    conn = AsyncMock()
    conn.fetchrow.return_value = _account()
    with pytest.raises(HTTPException) as exc:
        await WebAuthService.auth_phone_login(
            conn, PhoneLoginIn(phone=PHONE, password=password), "token"
        )
    assert exc.value.status_code == 401
    conn.execute.assert_not_called()


async def test_phone_login_ignores_client_telegram_id():
    conn = AsyncMock()
    conn.fetchrow.side_effect = [None, _account(telegram_id=None)]
    await WebAuthService.auth_phone_login(
        conn, PhoneLoginIn(phone=PHONE, password="secret-pass", telegram_id=999), "token"
    )
    for call in conn.fetchrow.call_args_list:
        assert 999 not in call.args


@pytest.mark.parametrize("verified", [False, True])
async def test_web_profile_cannot_change_phone(verified):
    conn = AsyncMock()
    with pytest.raises(HTTPException) as exc:
        await WebAuthService.update_web_profile(
            conn, _account(is_phone_verified=verified), WebProfileUpdateIn(phone=OTHER), "token"
        )
    assert exc.value.status_code == 400
    conn.fetchrow.assert_not_called()


async def test_web_profile_ignores_client_telegram_id():
    conn = AsyncMock()
    conn.fetchrow.return_value = _account()
    await WebAuthService.update_web_profile(
        conn, _account(), WebProfileUpdateIn(phone=PHONE, telegram_id=999), "token"
    )
    assert 999 not in conn.fetchrow.call_args.args


async def test_mini_app_cannot_change_unverified_phone():
    conn = AsyncMock()
    with pytest.raises(HTTPException) as exc:
        await UserService.update_profile(
            conn=conn,
            user=_account(),
            payload=UserUpdateIn(first_name="Іван", phone=OTHER),
            bot_token="token",
        )
    assert exc.value.status_code == 400


def test_same_number_in_other_format_is_not_a_change():
    assert not is_phone_change(PHONE, "0501112233")
    assert not is_phone_change("", PHONE)
    assert is_phone_change(PHONE, OTHER)
