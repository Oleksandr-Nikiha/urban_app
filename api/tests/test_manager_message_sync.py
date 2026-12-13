from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.services.order_notifier import OrderNotifier

SETTINGS = SimpleNamespace(
    bot_token="123:TEST",
    bot_username="test_bot",
    manager_chat_id=-100500,
    mini_app_url="https://example.com/urban-bites/app",
)


def _flat(kb):
    return [b for row in kb["inline_keyboard"] for b in row]


def _callbacks(kb):
    return [b["callback_data"] for b in _flat(kb) if "callback_data" in b]


def _fake_pool(row):
    """Пул asyncpg із одним підключенням, яке повертає заданий рядок."""
    conn = MagicMock()
    conn.fetchrow = AsyncMock(return_value=row)
    conn.execute = AsyncMock()
    cm = MagicMock()
    cm.__aenter__ = AsyncMock(return_value=conn)
    cm.__aexit__ = AsyncMock(return_value=False)
    pool = MagicMock()
    pool.acquire = MagicMock(return_value=cm)
    return pool, conn


class TestStatusKeyboard:
    def test_pending_has_confirm_and_reject(self):
        kb = OrderNotifier.build_status_keyboard(5, "pending_moderation", "pickup", SETTINGS)
        assert "order:status:5:confirmed" in _callbacks(kb)
        assert "order:status:5:rejected" in _callbacks(kb)

    def test_confirmed_offers_start_cooking_not_confirm(self):
        kb = OrderNotifier.build_status_keyboard(5, "confirmed", "pickup", SETTINGS)
        cbs = _callbacks(kb)
        assert "order:status:5:in_progress" in cbs
        assert "order:status:5:confirmed" not in cbs

    def test_cooking_delivery_vs_pickup(self):
        delivery = _callbacks(OrderNotifier.build_status_keyboard(5, "in_progress", "delivery", SETTINGS))
        pickup = _callbacks(OrderNotifier.build_status_keyboard(5, "in_progress", "pickup", SETTINGS))
        assert "order:status:5:on_the_way" in delivery
        assert "order:status:5:ready" in pickup

    @pytest.mark.parametrize("status", ["completed", "rejected", "cancelled"])
    def test_final_statuses_have_no_action_buttons(self, status):
        kb = OrderNotifier.build_status_keyboard(5, status, "pickup", SETTINGS)
        assert _callbacks(kb) == []
        assert any("url" in b for b in _flat(kb))


DATA = {
    "status": "confirmed",
    "location_name": "Заклад",
    "contact_name": "Тест",
    "contact_phone": "+380000000000",
    "fulfillment_type": "pickup",
    "delivery_address": None,
    "payment_method": "cash",
    "scheduled_time": None,
    "comment": None,
    "total_price": 350.0,
    "bonus_spent": 0,
    "items": [
        {"product_name": "Піца", "variant_label": "30 см", "qty": 1, "subtotal": 250.0, "options": []},
        {"product_name": "Кола", "variant_label": "0.5", "qty": 1, "subtotal": 100.0, "options": []},
    ],
    "admin_note": None,
    "telegram_id": None,
    "is_phone_verified": False,
}


class TestSyncManagerMessage:
    async def test_edits_text_and_keyboard_with_fresh_data(self):
        pool, _ = _fake_pool({"manager_chat_id": -100500, "manager_message_id": 77})
        with (
            patch("src.services.order_notifier.get_pool", return_value=pool),
            patch.object(
                OrderNotifier, "fetch_manager_order_data", new=AsyncMock(return_value=dict(DATA))
            ),
            patch(
                "src.services.order_notifier.edit_telegram_message",
                new=AsyncMock(return_value=True),
            ) as edit,
        ):
            ok = await OrderNotifier.sync_manager_message(5, "confirmed", SETTINGS)

        assert ok is True
        args, kwargs = edit.await_args
        assert args[:3] == ("123:TEST", -100500, 77)
        text = args[3]
        assert "350.00" in text  # актуальна сума
        assert "Кола" in text  # нова позиція
        assert "Підтверджено" in text  # рядок статусу
        assert "order:status:5:in_progress" in _callbacks(kwargs["reply_markup"])

    async def test_status_none_uses_status_from_db(self):
        pool, _ = _fake_pool({"manager_chat_id": -100500, "manager_message_id": 77})
        data = dict(DATA, status="in_progress")
        with (
            patch("src.services.order_notifier.get_pool", return_value=pool),
            patch.object(OrderNotifier, "fetch_manager_order_data", new=AsyncMock(return_value=data)),
            patch(
                "src.services.order_notifier.edit_telegram_message",
                new=AsyncMock(return_value=True),
            ) as edit,
        ):
            await OrderNotifier.sync_manager_message(5, None, SETTINGS)

        assert "Готується" in edit.await_args.args[3]
        assert "order:status:5:ready" in _callbacks(edit.await_args.kwargs["reply_markup"])

    async def test_falls_back_to_keyboard_only_when_text_edit_fails(self):
        pool, _ = _fake_pool({"manager_chat_id": -100500, "manager_message_id": 77})
        with (
            patch("src.services.order_notifier.get_pool", return_value=pool),
            patch.object(
                OrderNotifier, "fetch_manager_order_data", new=AsyncMock(return_value=dict(DATA))
            ),
            patch(
                "src.services.order_notifier.edit_telegram_message",
                new=AsyncMock(return_value=False),
            ),
            patch(
                "src.services.order_notifier.edit_telegram_reply_markup",
                new=AsyncMock(return_value=True),
            ) as edit_kb,
        ):
            ok = await OrderNotifier.sync_manager_message(5, "confirmed", SETTINGS)

        assert ok is True
        edit_kb.assert_awaited_once()

    async def test_skips_when_no_message_stored(self):
        pool, _ = _fake_pool({"manager_chat_id": None, "manager_message_id": None})
        with (
            patch("src.services.order_notifier.get_pool", return_value=pool),
            patch(
                "src.services.order_notifier.edit_telegram_message", new=AsyncMock()
            ) as edit,
        ):
            ok = await OrderNotifier.sync_manager_message(5, "confirmed", SETTINGS)

        assert ok is False
        edit.assert_not_awaited()

    async def test_skips_when_order_missing(self):
        pool, _ = _fake_pool(None)
        with (
            patch("src.services.order_notifier.get_pool", return_value=pool),
            patch(
                "src.services.order_notifier.edit_telegram_message", new=AsyncMock()
            ) as edit,
        ):
            assert await OrderNotifier.sync_manager_message(5, "confirmed", SETTINGS) is False
        edit.assert_not_awaited()


class TestFetchManagerOrderData:
    async def test_assembles_items_options_and_locations(self):
        conn = MagicMock()
        conn.fetchrow = AsyncMock(
            return_value={
                "id": 5, "status": "confirmed", "telegram_id": 1, "fulfillment_type": "pickup",
                "delivery_address": None, "contact_name": "Тест", "contact_phone": "+380",
                "payment_method": "cash", "scheduled_time": None, "comment": None,
                "total_price": 350, "bonus_spent": None, "admin_note": None,
                "is_phone_verified": True,
            }
        )
        conn.fetch = AsyncMock(
            side_effect=[
                [
                    {"id": 1, "product_name": "Піца", "variant_label": "30", "qty": 1,
                     "subtotal": 250, "loc_name": "A"},
                    {"id": 2, "product_name": "Кава", "variant_label": "S", "qty": 2,
                     "subtotal": 100, "loc_name": "B"},
                ],
                [{"order_item_id": 2, "option_name": "Сироп", "qty": 1}],
            ]
        )
        data = await OrderNotifier.fetch_manager_order_data(conn, 5)

        assert data["location_name"] == "A, B"
        assert data["total_price"] == 350.0
        assert data["bonus_spent"] == 0
        assert data["is_phone_verified"] is True
        assert data["items"][1]["options"] == [{"name": "Сироп", "qty": 1}]
        assert data["items"][0]["options"] == []

    async def test_returns_none_for_missing_order(self):
        conn = MagicMock()
        conn.fetchrow = AsyncMock(return_value=None)
        assert await OrderNotifier.fetch_manager_order_data(conn, 999) is None


class TestStoreMessageId:
    ORDER = {
        "items": [{"name": "Піца", "qty": 1, "price": 100.0, "options": []}],
        "total_price": 100.0,
        "contact_name": "Тест",
        "contact_phone": "+380000000000",
        "location_name": "Заклад",
        "fulfillment_type": "pickup",
        "payment_method": "cash",
    }

    async def test_saves_chat_and_message_id_after_send(self):
        pool, conn = _fake_pool(None)
        with (
            patch("src.services.order_notifier.get_pool", return_value=pool),
            patch(
                "src.services.order_notifier.send_telegram_message_id",
                new=AsyncMock(return_value=4242),
            ),
            patch.object(
                OrderNotifier,
                "build_manager_notification",
                return_value=("text", {"inline_keyboard": []}),
            ),
        ):
            ok = await OrderNotifier.send_manager_notification(9, self.ORDER, SETTINGS)

        assert ok is True
        sql, chat_id, message_id, order_id = conn.execute.await_args.args
        assert "manager_message_id" in sql
        assert (chat_id, message_id, order_id) == (-100500, 4242, 9)

    async def test_nothing_saved_when_send_fails(self):
        pool, conn = _fake_pool(None)
        with (
            patch("src.services.order_notifier.get_pool", return_value=pool),
            patch(
                "src.services.order_notifier.send_telegram_message_id",
                new=AsyncMock(return_value=None),
            ),
            patch.object(
                OrderNotifier,
                "build_manager_notification",
                return_value=("text", {"inline_keyboard": []}),
            ),
        ):
            ok = await OrderNotifier.send_manager_notification(9, self.ORDER, SETTINGS)

        assert ok is False
        conn.execute.assert_not_awaited()


class TestAutoNotifyClientOnEdit:
    """PUT /api/admin/orders/{id}: клієнт отримує повідомлення, лише якщо змінився склад/час/адреса."""

    ORDER_ROW = {
        "id": 42,
        "telegram_id": 555,
        "status": "confirmed",
        "fulfillment_type": "pickup",
        "delivery_address": None,
        "contact_name": "Тест",
        "contact_phone": "+380931234567",
        "payment_method": "cash",
        "scheduled_time": "18:00",
        "comment": None,
        "total_price": 150.0,
        "created_at": "2026-10-13 12:00",
        "user_is_blocked": False,
        "user_admin_note": None,
        "source": "telegram",
    }

    def _wire(self, mock_db_conn):
        from src.auth.admin_token import create_admin_token
        from src.config import get_settings

        staff = {"telegram_id": 999, "role": "admin", "location_id": None}

        async def fetchrow(sql, *args):
            if "FROM managers" in sql:
                return staff
            return dict(self.ORDER_ROW)

        async def fetch(sql, *args):
            if "SELECT id, location_id FROM order_groups" in sql:
                return [{"id": 1, "location_id": 1}]
            return []

        mock_db_conn.fetchrow.side_effect = fetchrow
        mock_db_conn.fetch.side_effect = fetch
        return {"Authorization": f"Bearer {create_admin_token(999, get_settings().bot_token)}"}

    async def test_notifies_client_when_time_changed(self, async_client, mock_db_conn):
        headers = self._wire(mock_db_conn)
        with (
            patch("src.routers.admin.orders.update.send_telegram_message", new=AsyncMock()) as send,
            patch.object(OrderNotifier, "sync_manager_message", new=AsyncMock()),
        ):
            res = await async_client.put(
                "/api/admin/orders/42", json={"scheduled_time": "19:30"}, headers=headers
            )

        assert res.status_code == 200, res.text
        send.assert_awaited_once()
        assert send.await_args.kwargs["chat_id"] == 555
        assert "Оновлення замовлення #42" in send.await_args.kwargs["text"]

    async def test_no_client_message_when_nothing_changed(self, async_client, mock_db_conn):
        headers = self._wire(mock_db_conn)
        with (
            patch("src.routers.admin.orders.update.send_telegram_message", new=AsyncMock()) as send,
            patch.object(OrderNotifier, "sync_manager_message", new=AsyncMock()),
        ):
            res = await async_client.put(
                "/api/admin/orders/42", json={"scheduled_time": "18:00"}, headers=headers
            )

        assert res.status_code == 200, res.text
        send.assert_not_awaited()

    async def test_notify_endpoint_sends_receipt_to_client(self, async_client, mock_db_conn):
        """POST /notify вручну шле клієнту актуальний чек (HTML) у Telegram."""
        headers = self._wire(mock_db_conn)
        with patch("src.routers.admin.orders.notify.send_telegram_message", new=AsyncMock()) as send:
            res = await async_client.post("/api/admin/orders/42/notify", headers=headers)

        assert res.status_code == 200, res.text
        assert res.json() == {"status": "ok", "message": "Сповіщення надіслано клієнту"}
        send.assert_awaited_once()
        kwargs = send.await_args.kwargs
        assert kwargs["chat_id"] == 555
        assert kwargs["parse_mode"] == "HTML"
        assert "Оновлення замовлення #42" in kwargs["text"]

    async def test_notify_endpoint_requires_configured_bot_token(self, async_client, mock_db_conn):
        headers = self._wire(mock_db_conn)
        with (
            patch("src.routers.admin.orders.notify.get_settings", return_value=SimpleNamespace(bot_token="")),
            patch("src.routers.admin.orders.notify.send_telegram_message", new=AsyncMock()) as send,
        ):
            res = await async_client.post("/api/admin/orders/42/notify", headers=headers)

        assert res.status_code == 500
        assert "BOT_TOKEN" in res.json()["detail"]
        send.assert_not_awaited()
