"""
Тести посилення безпеки (аудит 2026-12-10):
- доступ до /api/admin лише для admin/manager і не з POS-токеном;
- вхід у POS за PIN: обов'язковий staff_id, блокування на співробітника, публічний список без ролей;
- завантаження файлів: відхилення не-зображень;
- сесія входу в адмінку зберігає дані пристрою, бот показує картку підтвердження;
- анонімне веб-замовлення не чіпає чужий акаунт і не пише людині в Telegram.
"""

import io
from datetime import UTC, datetime, timedelta
from unittest.mock import patch

import pytest
from PIL import Image

from src.auth.admin_token import create_staff_token
from src.auth.deps import get_current_user
from src.auth.password import hash_password
from src.main import app


def _staff_row(role: str, **extra) -> dict:
    row = {
        "id": 7,
        "telegram_id": 555,
        "role": role,
        "location_id": 1,
        "is_active": True,
        "staff_name": "Тест",
        "location_name": "Urban Pizza",
        "full_name": "Тест Співробітник",
        "phone": "+380501112233",
        "token_version": 0,
    }
    row.update(extra)
    return row


class FakeRedis:
    """Мінімальний асинхронний Redis для лічильників невдалих спроб."""

    def __init__(self, initial: dict | None = None):
        self.data: dict[str, int] = dict(initial or {})

    async def get(self, key):
        val = self.data.get(key)
        return None if val is None else str(val)

    async def incr(self, key):
        self.data[key] = self.data.get(key, 0) + 1
        return self.data[key]

    async def expire(self, key, ttl):
        return True

    async def ttl(self, key):
        return 120

    async def delete(self, *keys):
        for k in keys:
            self.data.pop(k, None)


# ---------------------------------------------------------------------------
# 1. Доступ до адмін-панелі
# ---------------------------------------------------------------------------


class TestAdminPanelAccess:
    @pytest.mark.parametrize("role", ["waiter", "cashier"])
    async def test_pos_roles_forbidden_in_admin_panel(self, async_client, mock_db_conn, role):
        """Офіціант/касир навіть з токеном адмінки не має доступу до /api/admin/*."""
        mock_db_conn.fetchrow.return_value = _staff_row(role)
        for method, path in (
            ("get", "/api/admin/orders"),
            ("get", "/api/admin/products"),
            ("get", "/api/admin/managers"),
            ("patch", "/api/admin/orders/1/status"),
            ("delete", "/api/admin/categories/1"),
        ):
            res = await getattr(async_client, method)(path)
            assert res.status_code == 403, (role, path, res.status_code)
            assert "лише адміністратори та менеджери" in res.json()["detail"]

    async def test_pos_token_rejected_in_admin_panel(
        self, async_client, mock_db_conn, test_bot_token
    ):
        """s1-токен POS (навіть адміна) не відкриває адмін-панель."""
        app.dependency_overrides.pop(get_current_user, None)
        token = create_staff_token(staff_id=7, secret_key=test_bot_token)
        mock_db_conn.fetchrow.return_value = _staff_row("admin", manager_id=7)

        res = await async_client.get(
            "/api/admin/orders", headers={"Authorization": f"Bearer {token}"}
        )
        assert res.status_code == 403
        assert "POS-терміналу" in res.json()["detail"]

    async def test_pos_token_still_works_in_pos(self, async_client, mock_db_conn, test_bot_token):
        """Той самий s1-токен і далі працює в /api/pos/*."""
        app.dependency_overrides.pop(get_current_user, None)
        token = create_staff_token(staff_id=7, secret_key=test_bot_token)
        mock_db_conn.fetchrow.return_value = _staff_row("waiter", manager_id=7)
        mock_db_conn.fetch.return_value = []

        res = await async_client.get(
            "/api/pos/orders?location_id=1", headers={"Authorization": f"Bearer {token}"}
        )
        assert res.status_code == 200

    async def test_manager_allowed_in_admin_panel(self, async_client, mock_db_conn):
        """Менеджер проходить перевірку доступу до адмін-панелі."""
        mock_db_conn.fetchrow.return_value = _staff_row("manager")
        mock_db_conn.fetch.return_value = []
        res = await async_client.get("/api/admin/orders")
        assert res.status_code == 200

    async def test_admin_only_endpoint_rejects_manager(self, async_client, mock_db_conn):
        mock_db_conn.fetchrow.return_value = _staff_row("manager")
        res = await async_client.get("/api/admin/users")
        assert res.status_code == 403


# ---------------------------------------------------------------------------
# 2. POS: вхід за PIN
# ---------------------------------------------------------------------------


class TestPosPinHardening:
    async def test_staff_id_is_required(self, async_client):
        res = await async_client.post("/api/pos/auth/pin", json={"pin": "1234"})
        assert res.status_code == 422

    async def test_public_staff_list_has_no_roles(self, async_client, mock_db_conn):
        mock_db_conn.fetch.return_value = [{"id": 1, "staff_name": "Іван"}]
        res = await async_client.get("/api/pos/staff")
        assert res.status_code == 200
        assert res.json() == [{"id": 1, "staff_name": "Іван"}]
        sql, allowed_roles = mock_db_conn.fetch.call_args[0]
        # Ролі й заклади в SELECT не потрапляють (роль лише фільтрує список)
        select_part = sql.split("FROM")[0]
        assert "role" not in select_part and "location" not in sql
        # Кур'єр не має доступу до каси, тож у списку входу його немає
        assert "courier" not in allowed_roles

    async def test_wrong_pin_counts_per_staff_and_ip(self, async_client, mock_db_conn):
        fake = FakeRedis()
        mock_db_conn.fetchrow.return_value = _staff_row("waiter", pin_code=hash_password("2222"))
        with patch("src.db.redis.get_redis", return_value=fake):
            res = await async_client.post("/api/pos/auth/pin", json={"staff_id": 7, "pin": "1111"})
        assert res.status_code == 401
        assert fake.data.get("rl:pos_pin_fail_staff:7") == 1
        assert any(k.startswith("rl:pos_pin_fail:") for k in fake.data)

    async def test_staff_lock_blocks_even_correct_pin(self, async_client, mock_db_conn):
        """Після 10 невдач на співробітника вхід блокується незалежно від IP."""
        fake = FakeRedis({"rl:pos_pin_fail_staff:7": 10})
        mock_db_conn.fetchrow.return_value = _staff_row("waiter", pin_code=hash_password("2222"))
        with patch("src.db.redis.get_redis", return_value=fake):
            res = await async_client.post("/api/pos/auth/pin", json={"staff_id": 7, "pin": "2222"})
        assert res.status_code == 429
        assert "тимчасово заблоковано" in res.json()["detail"]

    async def test_success_resets_counters(self, async_client, mock_db_conn):
        fake = FakeRedis({"rl:pos_pin_fail_staff:7": 3})
        mock_db_conn.fetchrow.return_value = _staff_row("waiter", pin_code=hash_password("2222"))
        with patch("src.db.redis.get_redis", return_value=fake):
            res = await async_client.post("/api/pos/auth/pin", json={"staff_id": 7, "pin": "2222"})
        assert res.status_code == 200
        assert "rl:pos_pin_fail_staff:7" not in fake.data

    async def test_pin_checked_only_for_selected_staff(self, async_client, mock_db_conn):
        """PIN більше не перебирається по всіх співробітниках."""
        mock_db_conn.fetchrow.return_value = None
        with patch("src.db.redis.get_redis", return_value=FakeRedis()):
            res = await async_client.post("/api/pos/auth/pin", json={"staff_id": 99, "pin": "2222"})
        assert res.status_code == 401
        mock_db_conn.fetch.assert_not_called()


# ---------------------------------------------------------------------------
# 3. Завантаження файлів
# ---------------------------------------------------------------------------


class TestUploadValidation:
    @pytest.fixture(autouse=True)
    def _uploads_dir(self, tmp_path, monkeypatch):
        monkeypatch.setenv("UPLOADS_DIR", str(tmp_path))
        self.tmp_path = tmp_path

    async def _upload(self, client, mock_db_conn, name, content, ctype):
        mock_db_conn.fetchrow.return_value = _staff_row("admin")
        return await client.post("/api/admin/upload", files={"file": (name, content, ctype)})

    async def test_html_disguised_as_png_rejected(self, async_client, mock_db_conn):
        res = await self._upload(
            async_client, mock_db_conn, "x.png", b"<html><script>alert(1)</script></html>", "image/png"
        )
        assert res.status_code == 400
        assert list(self.tmp_path.iterdir()) == []

    async def test_fake_gif_rejected(self, async_client, mock_db_conn):
        res = await self._upload(async_client, mock_db_conn, "x.gif", b"GIF89a<svg onload=1>", "image/gif")
        assert res.status_code == 400
        assert list(self.tmp_path.iterdir()) == []

    async def test_heic_not_allowed(self, async_client, mock_db_conn):
        res = await self._upload(async_client, mock_db_conn, "x.heic", b"....", "image/heic")
        assert res.status_code == 400

    async def test_real_jpeg_converted_to_webp(self, async_client, mock_db_conn):
        buf = io.BytesIO()
        Image.new("RGB", (64, 48), (10, 200, 30)).save(buf, format="JPEG")
        res = await self._upload(async_client, mock_db_conn, "p.jpg", buf.getvalue(), "image/jpeg")
        assert res.status_code == 200
        assert res.json()["filename"].endswith(".webp")


# ---------------------------------------------------------------------------
# 4. Вхід в адмінку через бота
# ---------------------------------------------------------------------------


class TestAdminLoginSession:
    async def test_session_stores_requester_device(self, async_client, mock_db_conn):
        res = await async_client.post(
            "/api/admin/auth/session",
            headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0) Chrome/130.0", "X-Forwarded-For": "203.0.113.7"},
        )
        assert res.status_code == 200
        insert = [c for c in mock_db_conn.execute.call_args_list if "INSERT INTO admin_auth_sessions" in c[0][0]]
        assert insert, "сесія не збережена"
        args = insert[0][0]
        assert "203.0.113.7" in args
        assert any(isinstance(a, str) and "Chrome" in a for a in args)

    def test_login_card_shows_device_and_two_buttons(self):
        import sys
        import uuid
        from pathlib import Path

        # Модуль бота: src — namespace-пакет, тож достатньо додати корінь бота в sys.path
        bot_root = str(Path(__file__).resolve().parents[2] / "bot")
        if bot_root not in sys.path:
            sys.path.append(bot_root)

        from src.keyboards.admin_login import (
            describe_user_agent,
            login_confirm_keyboard,
            login_request_text,
        )

        assert describe_user_agent("Mozilla/5.0 (Windows NT 10.0) Chrome/130.0") == "Chrome, Windows"
        assert describe_user_agent(None) == "невідомий пристрій"
        assert "скрипт" in describe_user_agent("python-httpx/0.27")

        session = {
            "requester_ip": "203.0.113.7",
            "requester_ua": "<b>Firefox</b> Linux",
            "expires_at": datetime.now(UTC) + timedelta(minutes=9, seconds=30),
        }
        text = login_request_text(session)
        assert "203.0.113.7" in text
        assert "Firefox, Linux" in text
        assert "<b>Firefox</b>" not in text  # UA не потрапляє в HTML сирим
        assert "Це не я" in text

        sid = uuid.uuid4()
        kb = login_confirm_keyboard(sid)
        data = [b.callback_data for b in kb.inline_keyboard[0]]
        assert data == [f"adminlogin:ok:{sid}", f"adminlogin:no:{sid}"]
        assert all(len(d.encode()) <= 64 for d in data)  # ліміт Telegram на callback_data


# ---------------------------------------------------------------------------
# 5. Анонімні веб-замовлення
# ---------------------------------------------------------------------------


class TestAnonymousWebOrder:
    @staticmethod
    def _setup_db(mock_db_conn, existing_user: dict):
        async def fake_fetchrow(sql, *args):
            if "FROM locations" in sql:
                return {
                    "id": 1,
                    "name": "Urban Pizza",
                    "is_delivery_enabled": True,
                    "delivery_start_time": "00:00",
                    "delivery_end_time": "23:59",
                }
            if "FROM users" in sql:
                return existing_user
            if "INSERT INTO orders" in sql:
                return {"id": 501, "created_at": datetime.now(UTC)}
            return {"id": 1}

        mock_db_conn.fetchrow.side_effect = fake_fetchrow
        mock_db_conn.fetch.return_value = [
            {
                "variant_id": 1,
                "price": 200,
                "variant_label": "30 см",
                "pv_avail": True,
                "product_id": 10,
                "product_name": "Маргарита",
                "p_avail": True,
                "location_id": 1,
            }
        ]
        mock_db_conn.fetchval.return_value = 1

    @staticmethod
    def _payload():
        from src.schemas.order import WebOrderCreateIn

        return WebOrderCreateIn(
            location_id=1,
            fulfillment_type="pickup",
            contact_name="Перейдіть на fake.example",
            contact_phone="+380501112233",
            payment_method="cash",
            items=[{"variant_id": 1, "qty": 1}],
        )

    async def test_anonymous_order_with_foreign_phone_does_not_touch_account(self, mock_db_conn):
        """Анонім із чужим номером: профіль не змінюється, людині не пишемо в Telegram."""
        from src.services.web_order_service import create_web_order

        victim = {
            "id": 42,
            "telegram_id": 777,
            "phone": "+380501112233",
            "full_name": "Гість",
            "is_phone_verified": True,
        }
        self._setup_db(mock_db_conn, victim)

        order, customer_tg_id, notif = await create_web_order(mock_db_conn, self._payload(), None)

        assert customer_tg_id is None
        assert order.telegram_id is None
        sqls = [c[0][0] for c in mock_db_conn.execute.call_args_list]
        assert not any("UPDATE users" in s for s in sqls)
        insert_order = [
            c for c in mock_db_conn.fetchrow.call_args_list if "INSERT INTO orders" in c[0][0]
        ][0]
        assert insert_order[0][1] is None  # telegram_id замовлення не береться з чужого акаунта

    async def test_authenticated_owner_gets_notification(self, mock_db_conn):
        """Авторизований власник номера, як і раніше, отримує повідомлення в Telegram."""
        from src.services.web_order_service import create_web_order

        owner = {
            "id": 42,
            "telegram_id": 777,
            "phone": "+380501112233",
            "full_name": "Олена",
            "is_phone_verified": True,
        }
        self._setup_db(mock_db_conn, owner)

        _, customer_tg_id, _ = await create_web_order(
            mock_db_conn, self._payload(), {"id": 42, "telegram_id": None}
        )
        assert customer_tg_id == 777


# ---------------------------------------------------------------------------
# 6. POS: доступ лише до свого закладу, скасування з погодженням керуючого
# ---------------------------------------------------------------------------


class TestPosLocationScope:
    async def test_foreign_location_orders_list_forbidden(self, async_client, mock_db_conn):
        mock_db_conn.fetchrow.return_value = _staff_row("waiter", location_id=1)
        res = await async_client.get("/api/pos/orders?location_id=2")
        assert res.status_code == 403
        assert "іншого закладу" in res.json()["detail"]

    async def test_foreign_location_order_status_forbidden(self, async_client, mock_db_conn):
        mock_db_conn.fetchrow.return_value = _staff_row("waiter", location_id=1)
        mock_db_conn.fetch.return_value = [{"location_id": 2}]
        res = await async_client.patch("/api/pos/orders/5/status?status_val=completed")
        assert res.status_code == 403
        mock_db_conn.execute.assert_not_called()

    async def test_foreign_shift_and_menu_forbidden(self, async_client, mock_db_conn):
        mock_db_conn.fetchrow.return_value = _staff_row("cashier", location_id=1)
        assert (await async_client.get("/api/pos/shifts/current?location_id=2")).status_code == 403
        assert (await async_client.get("/api/pos/menu?location_id=2")).status_code == 403

    async def test_admin_sees_all_locations(self, async_client, mock_db_conn):
        mock_db_conn.fetchrow.return_value = _staff_row("admin", location_id=1)
        mock_db_conn.fetch.return_value = []
        res = await async_client.get("/api/pos/orders?location_id=2")
        assert res.status_code == 200

    async def test_status_endpoint_cannot_cancel(self, async_client, mock_db_conn):
        mock_db_conn.fetchrow.return_value = _staff_row("waiter")
        res = await async_client.patch("/api/pos/orders/5/status?status_val=cancelled")
        assert res.status_code == 422


class TestPosCancelApproval:
    @staticmethod
    def _db(mock_db_conn, approver: dict):
        waiter = _staff_row("waiter", location_id=1)

        async def fake_fetchrow(sql, *args):
            if "FROM managers m" in sql and "m.pin_code" in sql:
                return approver
            if "FROM managers m" in sql:
                return waiter
            if "FOR UPDATE" in sql:
                return {
                    "id": 5,
                    "status": "in_progress",
                    "total_price": 300.0,
                    "table_number": 3,
                    "bonus_spent": 0,
                    "contact_phone": None,
                    "staff_name": "Іван",
                    "is_paid": False,
                    "location_name": "Urban Pizza",
                }
            return None

        mock_db_conn.fetchrow.side_effect = fake_fetchrow
        mock_db_conn.fetch.return_value = [{"location_id": 1}]

    async def test_cancel_requires_approver(self, async_client, mock_db_conn):
        mock_db_conn.fetchrow.return_value = _staff_row("waiter")
        res = await async_client.post("/api/pos/orders/5/cancel", json={"reason": "Помилка"})
        assert res.status_code == 422

    async def test_waiter_cannot_approve_cancel(self, async_client, mock_db_conn):
        approver = _staff_row("waiter", id=8, pin_code=hash_password("4321"))
        self._db(mock_db_conn, approver)
        with patch("src.db.redis.get_redis", return_value=FakeRedis()):
            res = await async_client.post(
                "/api/pos/orders/5/cancel",
                json={"reason": "Помилка", "approver_staff_id": 8, "approver_pin": "4321"},
            )
        assert res.status_code == 403
        assert not any("SET status = 'cancelled'" in c[0][0] for c in mock_db_conn.execute.call_args_list)

    async def test_wrong_manager_pin_rejected(self, async_client, mock_db_conn):
        approver = _staff_row("manager", id=8, pin_code=hash_password("4321"))
        self._db(mock_db_conn, approver)
        with patch("src.db.redis.get_redis", return_value=FakeRedis()):
            res = await async_client.post(
                "/api/pos/orders/5/cancel",
                json={"reason": "Помилка", "approver_staff_id": 8, "approver_pin": "0000"},
            )
        assert res.status_code == 401

    async def test_manager_approves_cancel(self, async_client, mock_db_conn):
        approver = _staff_row("manager", id=8, staff_name="Олена", pin_code=hash_password("4321"))
        self._db(mock_db_conn, approver)
        with patch("src.db.redis.get_redis", return_value=FakeRedis()):
            res = await async_client.post(
                "/api/pos/orders/5/cancel",
                json={"reason": "Гість пішов", "approver_staff_id": 8, "approver_pin": "4321"},
            )
        assert res.status_code == 200
        assert res.json()["reason"] == "Гість пішов (погодив: Олена)"


class TestPosTelegramNotifications:
    """POS-сповіщення в групу мають викликати send_telegram_message з правильними аргументами.

    Раніше виклики передавали token= замість bot_token=: стара Starlette ковтала TypeError
    у фоновій задачі, і повідомлення про скасування, дозамовлення та закриття зміни не надходили.
    """

    def test_all_pos_calls_match_signature(self):
        import ast
        import inspect
        from pathlib import Path

        from src.services.telegram_client import send_telegram_message

        allowed = set(inspect.signature(send_telegram_message).parameters)
        pos_dir = Path(__file__).resolve().parents[1] / "src" / "routers" / "pos"
        found = 0
        for path in pos_dir.rglob("*.py"):
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                # background_tasks.add_task(send_telegram_message, key=...)
                if (
                    isinstance(node, ast.Call)
                    and node.args
                    and isinstance(node.args[0], ast.Name)
                    and node.args[0].id == "send_telegram_message"
                ):
                    found += 1
                    bad = {kw.arg for kw in node.keywords} - allowed
                    assert not bad, f"{path.name}:{node.lineno} — невідомі аргументи {bad}"
        assert found >= 5

    async def test_cancel_sends_group_message(self, async_client, mock_db_conn):
        from unittest.mock import AsyncMock

        approver = _staff_row("manager", id=8, staff_name="Олена", pin_code=hash_password("4321"))
        TestPosCancelApproval._db(mock_db_conn, approver)
        sender = AsyncMock(return_value=True)
        with (
            patch("src.db.redis.get_redis", return_value=FakeRedis()),
            patch("src.routers.pos.orders.lifecycle.send_telegram_message", sender),
            patch("src.routers.pos.orders.lifecycle.get_settings") as gs,
        ):
            gs.return_value.bot_token = "123:abc"
            gs.return_value.manager_chat_id = -100
            res = await async_client.post(
                "/api/pos/orders/5/cancel",
                json={"reason": "Гість пішов", "approver_staff_id": 8, "approver_pin": "4321"},
            )
        assert res.status_code == 200
        sender.assert_awaited_once()
        kwargs = sender.await_args.kwargs
        assert kwargs["bot_token"] == "123:abc" and kwargs["chat_id"] == -100
        assert "Погодив" in kwargs["text"] and "Олена" in kwargs["text"]
