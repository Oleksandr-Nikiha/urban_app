"""
Окремий ключ підпису та відкликання сесій (аудит 2026-12-10, пункт №10):
- токени v2/u2/s2/ot2 підписуються SECRET_KEY, тип токена входить у підпис;
- token_version у БД відкликає всі видані раніше токени («вийти на всіх пристроях»);
- токен відстеження замовлення має строк дії;
- токен входу в адмінку видає API, а не бот;
- initData приймається обмежений час (INIT_DATA_MAX_AGE_SECONDS).
"""

import ast
import time
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from fastapi import HTTPException
from pydantic import ValidationError

from src.auth.admin_token import (
    create_admin_token,
    create_order_tracking_token,
    create_staff_token,
    create_user_token,
    parse_admin_token,
    parse_staff_token,
    parse_user_token,
    token_kind,
    verify_order_tracking_token,
)
from src.auth.deps import (
    get_current_admin,
    get_current_panel_staff,
    get_current_user,
    get_init_data,
)
from src.config import Settings, get_settings
from src.main import app
from tests.conftest import build_test_init_data

API_SRC = Path(__file__).resolve().parents[1] / "src"
BOT_SRC = Path(__file__).resolve().parents[2] / "bot" / "src"
SECRET = "s" * 40


def _settings(**overrides) -> Settings:
    base = {"database_url": "postgresql://u:p@localhost/db", "bot_token": "123:bot"}
    return Settings(**{**base, **overrides})


class TestTokenFormat:
    def test_roundtrip_carries_version(self):
        claims = parse_admin_token(create_admin_token(55, SECRET, version=4), SECRET)
        assert (claims.subject_id, claims.version) == (55, 4)
        assert parse_user_token(create_user_token(7, SECRET, version=2), SECRET).version == 2
        assert parse_staff_token(create_staff_token(9, SECRET, version=1), SECRET).version == 1

    def test_version_is_signed(self):
        token = create_staff_token(9, SECRET, version=1)
        prefix, sid, _ver, exp, sig = token.split(".")
        assert parse_staff_token(".".join([prefix, sid, "2", exp, sig]), SECRET) is None

    def test_kind_is_signed(self):
        """Токен клієнта не можна видати за токен адмінки, змінивши лише префікс."""
        user_token = create_user_token(55, SECRET)
        forged = "v2" + user_token[2:]
        assert token_kind(forged) == "admin"
        assert parse_admin_token(forged, SECRET) is None

    def test_expired_and_legacy_tokens_rejected(self):
        assert parse_admin_token(create_admin_token(1, SECRET, days=-1), SECRET) is None
        legacy = f"v1.1.{int(time.time()) + 3600}.{'0' * 64}"
        assert parse_admin_token(legacy, SECRET) is None
        assert token_kind(legacy) is None

    def test_admin_token_ttl_shortened(self):
        claims = parse_admin_token(create_admin_token(1, SECRET), SECRET)
        assert claims.expires_at - time.time() <= 14 * 86400 + 5


class TestOrderTrackingToken:
    def test_valid_only_for_own_order(self):
        token = create_order_tracking_token(10, SECRET)
        assert token.startswith("ot2.10.")
        assert verify_order_tracking_token(10, token, SECRET)
        assert not verify_order_tracking_token(11, token, SECRET)
        assert not verify_order_tracking_token(10, token, "x" * 40)

    def test_expires(self):
        assert not verify_order_tracking_token(
            10, create_order_tracking_token(10, SECRET, days=-1), SECRET
        )

    def test_legacy_token_without_expiry_rejected(self):
        assert not verify_order_tracking_token(10, "ot1.10." + "0" * 32, SECRET)


class TestSecretKeySetting:
    def test_secret_key_used_and_bot_tokens_ignored(self):
        s = _settings(secret_key=SECRET, fallback_bot_tokens="456:old")
        assert s.token_signing_key() == SECRET
        assert s.token_fallback_keys() == []

    def test_legacy_mode_without_secret_key(self):
        s = _settings(fallback_bot_tokens="456:old")
        assert s.token_signing_key() == "123:bot"
        assert s.token_fallback_keys() == ["456:old"]

    def test_short_secret_key_rejected(self):
        with pytest.raises(ValidationError):
            _settings(secret_key="short")

    async def test_token_signed_with_bot_token_rejected(self, mock_db_pool, mock_db_conn):
        """Із заданим SECRET_KEY витік BOT_TOKEN більше не дає підробити сесію."""
        s = _settings(secret_key=SECRET)
        forged = create_staff_token(7, s.bot_token)
        with pytest.raises(HTTPException) as exc:
            await get_current_user(
                init_data_raw=None,
                admin_token_raw=None,
                user_token_raw=None,
                bearer_raw=f"Bearer {forged}",
                settings=s,
                pool=mock_db_pool,
            )
        assert exc.value.status_code == 401
        mock_db_conn.fetchrow.assert_not_called()


class TestVersionRevocation:
    async def _auth(self, pool, *, bearer=None, admin=None):
        return await get_current_user(
            init_data_raw=None,
            admin_token_raw=admin,
            user_token_raw=None,
            bearer_raw=bearer,
            settings=get_settings(),
            pool=pool,
        )

    @staticmethod
    def _key():
        return get_settings().token_signing_key()

    async def test_staff_token_revoked_after_version_bump(self, mock_db_pool, mock_db_conn):
        token = create_staff_token(7, self._key(), version=0)
        mock_db_conn.fetchrow.return_value = {"manager_id": 7, "id": 7, "token_version": 1}
        with pytest.raises(HTTPException) as exc:
            await self._auth(mock_db_pool, bearer=f"Bearer {token}")
        assert exc.value.status_code == 401
        assert "Сесію завершено" in exc.value.detail

    async def test_staff_token_with_current_version_accepted(self, mock_db_pool, mock_db_conn):
        token = create_staff_token(7, self._key(), version=1)
        row = {"manager_id": 7, "id": 7, "token_version": 1}
        mock_db_conn.fetchrow.return_value = row
        assert await self._auth(mock_db_pool, admin=token) == row

    async def test_admin_token_checked_against_manager_version(self, mock_db_pool, mock_db_conn):
        token = create_admin_token(555, self._key(), version=0)
        mock_db_conn.fetchval.return_value = 2
        with pytest.raises(HTTPException) as exc:
            await self._auth(mock_db_pool, admin=token)
        assert exc.value.status_code == 401

        mock_db_conn.fetchval.return_value = None  # співробітника деактивовано
        with pytest.raises(HTTPException):
            await self._auth(mock_db_pool, admin=token)

        mock_db_conn.fetchval.return_value = 0
        mock_db_conn.fetchrow.return_value = {"id": 1, "telegram_id": 555}
        assert (await self._auth(mock_db_pool, admin=token))["telegram_id"] == 555

    async def test_user_token_revoked_after_version_bump(self, mock_db_pool, mock_db_conn):
        token = create_user_token(42, self._key(), version=0)
        mock_db_conn.fetchrow.return_value = {"id": 42, "telegram_id": None, "token_version": 1}
        with pytest.raises(HTTPException) as exc:
            await self._auth(mock_db_pool, bearer=f"Bearer {token}")
        assert exc.value.status_code == 401

    def test_issued_user_token_uses_db_version(self):
        from src.services.user_helpers import _user_to_out

        out = _user_to_out(
            {"id": 42, "full_name": "Тест", "token_version": 5}, generate_token=True
        )
        assert parse_user_token(out.auth_token, self._key()).version == 5


class TestLogoutEverywhere:
    async def test_client_logout_all_bumps_user_version(self, async_client, mock_db_conn):
        res = await async_client.post("/api/auth/logout-all")
        assert res.status_code == 200
        sql, user_id = mock_db_conn.execute.call_args[0]
        assert "UPDATE users SET token_version = token_version + 1" in sql and user_id == 1

    async def test_pos_logout_all_bumps_manager_version(self, async_client, mock_db_conn):
        app.dependency_overrides[get_current_user] = lambda: {"manager_id": 7, "id": 7}
        res = await async_client.post("/api/auth/logout-all")
        assert res.status_code == 200
        sql, staff_id = mock_db_conn.execute.call_args[0]
        assert "UPDATE managers SET token_version" in sql and staff_id == 7

    async def test_admin_panel_logout_all(self, async_client, mock_db_conn):
        app.dependency_overrides[get_current_panel_staff] = lambda: {"id": 3, "role": "manager"}
        try:
            res = await async_client.post("/api/admin/me/logout-all")
        finally:
            app.dependency_overrides.pop(get_current_panel_staff, None)
        assert res.status_code == 200
        sql, staff_id = mock_db_conn.execute.call_args[0]
        assert "UPDATE managers SET token_version" in sql and staff_id == 3

    async def test_admin_revokes_staff_sessions(self, async_client, mock_db_conn):
        app.dependency_overrides[get_current_admin] = lambda: {"id": 1, "role": "admin"}
        try:
            mock_db_conn.execute.return_value = "UPDATE 1"
            ok = await async_client.post("/api/admin/managers/8/revoke-sessions")
            mock_db_conn.execute.return_value = "UPDATE 0"
            missing = await async_client.post("/api/admin/managers/99/revoke-sessions")
        finally:
            app.dependency_overrides.pop(get_current_admin, None)
        assert ok.status_code == 200
        assert missing.status_code == 404

    async def test_deactivation_bumps_version(self, async_client, mock_db_conn):
        app.dependency_overrides[get_current_admin] = lambda: {"id": 1, "telegram_id": 1}
        mock_db_conn.fetchrow.side_effect = [
            {"id": 8, "telegram_id": 800, "role": "manager", "location_id": 1},
            {
                "id": 8,
                "telegram_id": 800,
                "full_name": "М",
                "phone": "+380501112233",
                "role": "manager",
                "location_id": 1,
                "location_name": "L",
                "is_active": False,
            },
        ]
        try:
            res = await async_client.patch("/api/admin/managers/8", json={"is_active": False})
        finally:
            app.dependency_overrides.pop(get_current_admin, None)
        assert res.status_code == 200
        assert "token_version = token_version + 1" in mock_db_conn.execute.call_args[0][0]


class TestAdminLoginSessionIssuedByApi:
    async def test_deactivated_manager_gets_no_token(self, async_client, mock_db_conn):
        mock_db_conn.fetchrow.side_effect = [
            {"status": "approved", "expires_at": datetime.now(UTC) + timedelta(minutes=5)},
            None,
        ]
        res = await async_client.get(f"/api/admin/auth/session/{uuid.uuid4()}")
        assert res.json()["status"] == "rejected"
        assert res.json()["token"] is None

    async def test_consumed_session_returns_no_token(self, async_client, mock_db_conn):
        mock_db_conn.fetchrow.return_value = {
            "status": "consumed",
            "expires_at": datetime.now(UTC) + timedelta(minutes=5),
        }
        res = await async_client.get(f"/api/admin/auth/session/{uuid.uuid4()}")
        assert res.json() == {"status": "consumed", "token": None, "error": None}

    def test_bot_no_longer_signs_tokens(self):
        """Ключ підпису знає лише API: бот тільки схвалює сесію."""
        assert not (BOT_SRC / "auth" / "admin_token.py").exists()
        tree = ast.parse((BOT_SRC / "db" / "connection.py").read_text(encoding="utf-8"))
        approve = next(
            n
            for n in ast.walk(tree)
            if isinstance(n, ast.AsyncFunctionDef) and n.name == "approve_admin_session"
        )
        assert [a.arg for a in approve.args.args] == ["session_id", "telegram_id"]
        assert "create_admin_token" not in (BOT_SRC / "handlers" / "start.py").read_text("utf-8")


class TestSigningKeyUsage:
    def test_tokens_never_signed_with_bot_token(self):
        """Жоден create_*_token у API не отримує settings.bot_token як ключ."""
        creators = {
            "create_admin_token",
            "create_user_token",
            "create_staff_token",
            "create_order_tracking_token",
        }
        found = 0
        for path in API_SRC.rglob("*.py"):
            for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
                if not isinstance(node, ast.Call):
                    continue
                name = getattr(node.func, "id", None) or getattr(node.func, "attr", None)
                if name not in creators:
                    continue
                found += 1
                args = [*node.args, *(kw.value for kw in node.keywords)]
                for arg in args:
                    assert not (isinstance(arg, ast.Attribute) and arg.attr == "bot_token"), (
                        f"{path.name}:{node.lineno} підписує токен BOT_TOKEN"
                    )
        assert found >= 6


class TestInitDataWindow:
    async def test_stale_init_data_rejected(self, test_bot_token):
        stale = build_test_init_data(
            bot_token=test_bot_token, auth_date=int(time.time()) - 7 * 3600
        )
        with pytest.raises(HTTPException) as exc:
            await get_init_data(init_data_raw=stale, settings=get_settings())
        assert exc.value.status_code == 401

    async def test_fresh_init_data_accepted(self, test_bot_token):
        fresh = build_test_init_data(bot_token=test_bot_token)
        data = await get_init_data(init_data_raw=fresh, settings=get_settings())
        assert data["user"]["id"] == 123456789


class TestPinOnlyStaffUpdate:
    async def test_update_staff_without_telegram_account(self, async_client, mock_db_conn):
        """Працівник каси без Telegram: оновлення не падає з 500 після UPDATE."""
        app.dependency_overrides[get_current_admin] = lambda: {"id": 1, "telegram_id": 1}
        mock_db_conn.fetchrow.side_effect = [
            {"id": 3, "telegram_id": None, "role": "waiter", "location_id": 1},
            {
                "id": 3,
                "telegram_id": None,
                "full_name": "Офіціант",
                "phone": "",
                "role": "waiter",
                "location_id": 1,
                "location_name": "L",
                "is_active": False,
            },
        ]
        try:
            res = await async_client.patch("/api/admin/managers/3", json={"is_active": False})
        finally:
            app.dependency_overrides.pop(get_current_admin, None)
        assert res.status_code == 200
        assert res.json()["telegram_id"] is None
        assert "LEFT JOIN users" in mock_db_conn.fetchrow.call_args_list[1][0][0]
