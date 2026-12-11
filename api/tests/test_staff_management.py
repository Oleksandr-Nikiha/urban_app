"""
Керування штатом з адмінки: зміна ролей існуючим працівникам і видача PIN для POS.

- ролі admin / manager / waiter / cashier / courier; змінює їх лише головний адмін;
- не можна змінити роль власного акаунта; офіціанту й касиру обов'язковий заклад;
- зміна ролі завершує сесії працівника, кур'єр втрачає PIN;
- новий PIN генерує сервер, повертає один раз і зберігає лише хеш;
- кур'єр не має доступу до POS і не змінює замовлення в боті.
"""

import logging
import sys
from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi import HTTPException

from src.auth.deps import POS_ROLES, get_current_admin, get_current_staff
from src.auth.password import PIN_LENGTH, _is_weak_pin, generate_pin, verify_password
from src.main import app
from tests.test_security_hardening import FakeRedis, _staff_row

BOT_ROOT = Path(__file__).resolve().parents[2] / "bot"
if str(BOT_ROOT) not in sys.path:
    sys.path.insert(0, str(BOT_ROOT))

ADMIN = {"id": 1, "telegram_id": 1, "role": "admin"}


def _manager_out(**overrides) -> dict:
    row = {
        "id": 8,
        "telegram_id": 800,
        "full_name": "Марія",
        "phone": "+380501112233",
        "role": "waiter",
        "location_id": 1,
        "location_name": "Urban Pizza",
        "is_active": True,
        "has_pin": False,
    }
    row.update(overrides)
    return row


@pytest.fixture
def as_admin():
    app.dependency_overrides[get_current_admin] = lambda: ADMIN
    yield
    app.dependency_overrides.pop(get_current_admin, None)


class TestPinGenerator:
    def test_pin_has_four_digits_and_is_never_weak(self):
        for _ in range(3000):
            pin = generate_pin()
            assert len(pin) == PIN_LENGTH and pin.isdigit()
            assert not _is_weak_pin(pin)

    @pytest.mark.parametrize("pin", ["0000", "1111", "1234", "4321", "9876", "1212", "1122", "2580"])
    def test_obvious_pins_are_weak(self, pin):
        assert _is_weak_pin(pin)

    def test_pins_are_random(self):
        assert len({generate_pin() for _ in range(50)}) > 20


class TestIssuePin:
    async def test_admin_gets_new_pin_once_and_only_hash_is_stored(
        self, async_client, mock_db_conn, as_admin, caplog
    ):
        mock_db_conn.fetchrow.return_value = {"id": 8, "role": "waiter"}
        with caplog.at_level(logging.INFO):
            res = await async_client.post("/api/admin/managers/8/pin")
        assert res.status_code == 200
        pin = res.json()["pin"]
        assert len(pin) == PIN_LENGTH and pin.isdigit()
        assert res.headers["cache-control"] == "no-store"

        sql, manager_id, stored = mock_db_conn.execute.call_args[0]
        assert manager_id == 8
        assert stored != pin and verify_password(pin, stored)
        assert "token_version = token_version + 1" in sql
        # У лог іде факт видачі, але не сам PIN
        assert "id=8" in caplog.text and pin not in caplog.text

    async def test_each_call_gives_a_different_pin_hash(self, async_client, mock_db_conn, as_admin):
        mock_db_conn.fetchrow.return_value = {"id": 8, "role": "cashier"}
        hashes = set()
        for _ in range(2):
            await async_client.post("/api/admin/managers/8/pin")
            hashes.add(mock_db_conn.execute.call_args[0][2])
        assert len(hashes) == 2

    async def test_courier_has_no_pin(self, async_client, mock_db_conn, as_admin):
        mock_db_conn.fetchrow.return_value = {"id": 9, "role": "courier"}
        res = await async_client.post("/api/admin/managers/9/pin")
        assert res.status_code == 400
        mock_db_conn.execute.assert_not_called()

    async def test_unknown_manager_is_404(self, async_client, mock_db_conn, as_admin):
        mock_db_conn.fetchrow.return_value = None
        assert (await async_client.post("/api/admin/managers/99/pin")).status_code == 404

    @pytest.mark.parametrize("role", ["manager", "waiter", "cashier"])
    async def test_only_admin_can_issue_pin(self, async_client, mock_db_conn, role):
        mock_db_conn.fetchrow.return_value = _staff_row(role)
        res = await async_client.post("/api/admin/managers/8/pin")
        assert res.status_code == 403
        mock_db_conn.execute.assert_not_called()


class TestRoleChange:
    async def test_assign_waiter_role_ends_sessions(self, async_client, mock_db_conn, as_admin):
        mock_db_conn.fetchrow.side_effect = [
            {"id": 8, "telegram_id": 800, "role": "manager", "location_id": None},
            _manager_out(role="waiter"),
        ]
        mock_db_conn.fetchval.return_value = 1  # заклад існує
        res = await async_client.patch("/api/admin/managers/8", json={"role": "waiter", "location_id": 1})
        assert res.status_code == 200
        assert res.json()["role"] == "waiter"
        sql, *params = mock_db_conn.execute.call_args[0]
        assert "role = $2" in sql and "location_id = $3" in sql
        assert "token_version = token_version + 1" in sql
        assert params == [8, "waiter", 1]

    async def test_courier_loses_pin(self, async_client, mock_db_conn, as_admin):
        mock_db_conn.fetchrow.side_effect = [
            {"id": 8, "telegram_id": 800, "role": "waiter", "location_id": 1},
            _manager_out(role="courier"),
        ]
        res = await async_client.patch("/api/admin/managers/8", json={"role": "courier"})
        assert res.status_code == 200
        assert "pin_code = NULL" in mock_db_conn.execute.call_args[0][0]

    @pytest.mark.parametrize("role", ["admin", "manager", "waiter", "cashier", "courier"])
    async def test_every_role_is_accepted(self, async_client, mock_db_conn, as_admin, role):
        mock_db_conn.fetchrow.side_effect = [
            {"id": 8, "telegram_id": 800, "role": "manager", "location_id": 1},
            _manager_out(role=role),
        ]
        res = await async_client.patch("/api/admin/managers/8", json={"role": role})
        assert res.status_code == 200

    async def test_unknown_role_is_rejected(self, async_client, mock_db_conn, as_admin):
        res = await async_client.patch("/api/admin/managers/8", json={"role": "owner"})
        assert res.status_code == 422
        mock_db_conn.execute.assert_not_called()

    async def test_same_role_does_not_end_sessions(self, async_client, mock_db_conn, as_admin):
        """Модалка завжди шле роль: якщо вона не змінилась, сесії не чіпаємо."""
        mock_db_conn.fetchrow.side_effect = [
            {"id": 8, "telegram_id": 800, "role": "manager", "location_id": 1},
            _manager_out(role="manager"),
        ]
        mock_db_conn.fetchval.return_value = 1
        await async_client.patch("/api/admin/managers/8", json={"role": "manager", "location_id": 1})
        sql = mock_db_conn.execute.call_args[0][0]
        assert "token_version" not in sql and "role =" not in sql

    async def test_cannot_change_own_role(self, async_client, mock_db_conn, as_admin):
        mock_db_conn.fetchrow.return_value = {"id": 1, "telegram_id": 1, "role": "admin", "location_id": None}
        res = await async_client.patch("/api/admin/managers/1", json={"role": "waiter", "location_id": 1})
        assert res.status_code == 400
        assert "власного" in res.json()["detail"]
        mock_db_conn.execute.assert_not_called()

    async def test_sending_own_current_role_is_fine(self, async_client, mock_db_conn, as_admin):
        mock_db_conn.fetchrow.side_effect = [
            {"id": 1, "telegram_id": 1, "role": "admin", "location_id": None},
            _manager_out(id=1, role="admin", location_id=None),
        ]
        res = await async_client.patch("/api/admin/managers/1", json={"role": "admin"})
        assert res.status_code == 200

    @pytest.mark.parametrize("role", ["waiter", "cashier"])
    async def test_waiter_and_cashier_need_a_location(self, async_client, mock_db_conn, as_admin, role):
        mock_db_conn.fetchrow.return_value = {"id": 8, "telegram_id": 800, "role": "manager", "location_id": None}
        res = await async_client.patch("/api/admin/managers/8", json={"role": role})
        assert res.status_code == 400
        assert "заклад" in res.json()["detail"]
        mock_db_conn.execute.assert_not_called()

    async def test_deactivating_legacy_waiter_without_location_still_works(
        self, async_client, mock_db_conn, as_admin
    ):
        mock_db_conn.fetchrow.side_effect = [
            {"id": 8, "telegram_id": 800, "role": "waiter", "location_id": None},
            _manager_out(location_id=None, is_active=False),
        ]
        res = await async_client.patch("/api/admin/managers/8", json={"is_active": False})
        assert res.status_code == 200

    async def test_explicit_null_clears_location_and_omitted_keeps_it(
        self, async_client, mock_db_conn, as_admin
    ):
        mock_db_conn.fetchrow.side_effect = [
            {"id": 8, "telegram_id": 800, "role": "manager", "location_id": 1},
            _manager_out(role="manager", location_id=None),
        ]
        await async_client.patch("/api/admin/managers/8", json={"location_id": None})
        sql, *params = mock_db_conn.execute.call_args[0]
        assert "location_id = $2" in sql and params == [8, None]

        mock_db_conn.execute.reset_mock()
        mock_db_conn.fetchrow.side_effect = [
            {"id": 8, "telegram_id": 800, "role": "manager", "location_id": 1},
            _manager_out(role="manager"),
        ]
        await async_client.patch("/api/admin/managers/8", json={"is_active": True})
        assert "location_id" not in mock_db_conn.execute.call_args[0][0]

    async def test_unknown_location_is_rejected(self, async_client, mock_db_conn, as_admin):
        mock_db_conn.fetchrow.return_value = {"id": 8, "telegram_id": 800, "role": "manager", "location_id": None}
        mock_db_conn.fetchval.return_value = None
        res = await async_client.patch("/api/admin/managers/8", json={"location_id": 999})
        assert res.status_code == 400
        mock_db_conn.execute.assert_not_called()

    async def test_manager_cannot_change_roles(self, async_client, mock_db_conn):
        mock_db_conn.fetchrow.return_value = _staff_row("manager")
        res = await async_client.patch("/api/admin/managers/8", json={"role": "admin"})
        assert res.status_code == 403


class TestCreateWithAnyRole:
    async def test_assign_courier_by_telegram_id(self, async_client, mock_db_conn, as_admin):
        mock_db_conn.fetchrow.side_effect = [
            {"full_name": "Іван", "phone": "+380501112233"},  # користувач
            _manager_out(id=12, telegram_id=1200, role="courier", location_id=None, location_name=None),
        ]
        mock_db_conn.fetchval.return_value = 12  # id нового рядка штату
        res = await async_client.post("/api/admin/managers", json={"telegram_id": 1200, "role": "courier"})
        assert res.status_code == 200
        assert res.json()["role"] == "courier"
        sql = mock_db_conn.fetchval.call_args[0][0]
        # Повторне призначення існуючій людині = зміна ролі: сесії завершуються, кур'єр без PIN
        assert "token_version + 1" in sql and "EXCLUDED.role = 'courier'" in sql

    async def test_cannot_demote_self_through_create(self, async_client, mock_db_conn, as_admin):
        res = await async_client.post("/api/admin/managers", json={"telegram_id": 1, "role": "manager"})
        assert res.status_code == 400
        mock_db_conn.fetchval.assert_not_called()

    async def test_waiter_needs_location_on_create(self, async_client, mock_db_conn, as_admin):
        res = await async_client.post("/api/admin/managers", json={"telegram_id": 1200, "role": "waiter"})
        assert res.status_code == 400


class TestStaffList:
    async def test_list_includes_pin_only_staff_and_pin_flag(self, async_client, mock_db_conn):
        mock_db_conn.fetchrow.return_value = _staff_row("manager")
        mock_db_conn.fetch.return_value = [
            _manager_out(id=3, telegram_id=None, full_name="Касир Денис", phone="", role="cashier", has_pin=True)
        ]
        res = await async_client.get("/api/admin/managers")
        assert res.status_code == 200
        assert res.json()[0]["has_pin"] is True and res.json()[0]["telegram_id"] is None
        sql = mock_db_conn.fetch.call_args[0][0]
        assert "LEFT JOIN users" in sql
        # PIN-хеш назовні не віддається: лише ознака наявності
        assert "pin_code IS NOT NULL" in sql and "pin_code," not in sql


class TestCourierHasNoAccess:
    @pytest.mark.parametrize("role", ["admin", "manager", "waiter", "cashier"])
    async def test_pos_roles_pass(self, mock_db_pool, role):
        staff = await get_current_staff({"manager_id": 7, "role": role, "is_active": True}, mock_db_pool)
        assert staff["role"] == role

    async def test_courier_is_denied_with_staff_token(self, mock_db_pool):
        with pytest.raises(HTTPException) as exc:
            await get_current_staff({"manager_id": 7, "role": "courier", "is_active": True}, mock_db_pool)
        assert exc.value.status_code == 403

    async def test_courier_is_denied_with_telegram_identity(self, mock_db_pool, mock_db_conn):
        mock_db_conn.fetchrow.return_value = _staff_row("courier")
        with pytest.raises(HTTPException) as exc:
            await get_current_staff({"telegram_id": 555}, mock_db_pool)
        assert exc.value.status_code == 403

    def test_pos_roles_exclude_courier(self):
        assert "courier" not in POS_ROLES and {"admin", "waiter", "cashier"} <= set(POS_ROLES)

    async def test_pin_login_query_excludes_courier(self, async_client, mock_db_conn):
        mock_db_conn.fetchrow.return_value = None
        with patch("src.db.redis.get_redis", return_value=FakeRedis()):
            res = await async_client.post("/api/pos/auth/pin", json={"staff_id": 7, "pin": "2468"})
        assert res.status_code == 401
        sql, staff_id, roles = mock_db_conn.fetchrow.call_args[0]
        assert "m.role = ANY($2" in sql and staff_id == 7 and "courier" not in roles


class TestBotModerationRoles:
    """Керувати замовленнями в приватному чаті з ботом можуть лише адміни й менеджери."""

    @staticmethod
    async def _check(mock_db_pool, mock_db_conn, row, location_match=True):
        from src.utils.order_helpers import check_manager_permission

        mock_db_conn.fetchrow.return_value = row
        mock_db_conn.fetchval.return_value = 1 if location_match else None
        return await check_manager_permission(mock_db_pool, 555, 10, chat_id=555)

    async def test_admin_and_manager_allowed(self, mock_db_pool, mock_db_conn):
        admin = {"role": "admin", "location_id": None, "is_active": True}
        assert (await self._check(mock_db_pool, mock_db_conn, admin))[0] is True
        manager = {"role": "manager", "location_id": 1, "is_active": True}
        assert (await self._check(mock_db_pool, mock_db_conn, manager))[0] is True

    async def test_manager_of_another_location_denied(self, mock_db_pool, mock_db_conn):
        manager = {"role": "manager", "location_id": 2, "is_active": True}
        assert (await self._check(mock_db_pool, mock_db_conn, manager, location_match=False))[0] is False

    @pytest.mark.parametrize("role", ["waiter", "cashier", "courier"])
    async def test_other_roles_denied(self, mock_db_pool, mock_db_conn, role):
        row = {"role": role, "location_id": 1, "is_active": True}
        allowed, message = await self._check(mock_db_pool, mock_db_conn, row)
        assert allowed is False and "менеджери" in message


class TestAdminMeForNonPanelRoles:
    """Профіль клієнта питає /admin/me, щоб показати кнопку адмінки. Не-панельні ролі не повинні ламати відповідь."""

    @pytest.mark.parametrize("role", ["waiter", "cashier", "courier"])
    async def test_non_panel_roles_are_not_panel_staff(self, async_client, mock_db_conn, role):
        # БД уже відфільтрувала рядок за ролями панелі, тож для таких ролей рядка немає
        mock_db_conn.fetchrow.return_value = None
        res = await async_client.get("/api/admin/me")
        assert res.status_code == 200 and res.json()["is_staff"] is False
        sql, roles = mock_db_conn.fetchrow.call_args[0][0], mock_db_conn.fetchrow.call_args[0][2]
        assert "m.role = ANY" in sql and set(roles) == {"admin", "manager"}

    @pytest.mark.parametrize("role", ["admin", "manager"])
    async def test_panel_roles_still_get_their_role(self, async_client, mock_db_conn, role):
        mock_db_conn.fetchrow.return_value = {"role": role, "location_id": None, "location_name": None}
        res = await async_client.get("/api/admin/me")
        assert res.json() == {"is_staff": True, "role": role, "location_id": None, "location_name": None}
