"""
Регресії, знайдені перевіркою типів (mypy) у CI:
- POS-замовлення з оплатою «pending» (так шле web-pos) падало на cash_amount, якого немає в схемі;
- скасування POS-чека викликало неіснуючий BonusService.refund_order_bonuses, виняток ковтав
  except, тож списані бонуси не поверталися;
- зміна лише опцій позиції кошика (без qty) падала з TypeError у build_options_key;
- запасні 50 бонусів для користувача без балансу суперечили правилу «бонуси лише з сервера».
"""

from typing import get_args
from unittest.mock import AsyncMock, patch

from src.auth.password import hash_password
from src.routers.pos.orders.create import POS_PAYMENT_LABELS
from src.schemas.pos import PosOrderCreateIn
from src.services.user_helpers import _user_to_out
from tests.test_security_hardening import FakeRedis, TestPosCancelApproval, _staff_row


def test_every_pos_payment_method_has_a_label():
    methods = set(get_args(PosOrderCreateIn.model_fields["payment_method"].annotation))
    assert methods == {"cash", "card", "pending"}
    assert methods <= set(POS_PAYMENT_LABELS)


class TestPosCancelRefundsBonuses:
    @staticmethod
    def _db(mock_db_conn, bonus_spent: int):
        approver = _staff_row("manager", id=8, staff_name="Олена", pin_code=hash_password("4321"))
        TestPosCancelApproval._db(mock_db_conn, approver)
        original = mock_db_conn.fetchrow.side_effect

        async def with_bonus(sql, *args):
            row = await original(sql, *args)
            if "FOR UPDATE" in sql and row:
                row = {**row, "bonus_spent": bonus_spent}
            return row

        mock_db_conn.fetchrow.side_effect = with_bonus

    async def _cancel(self, async_client, refund):
        with (
            patch("src.db.redis.get_redis", return_value=FakeRedis()),
            patch(
                "src.routers.pos.orders.lifecycle.BonusService.refund_order_bonuses_if_cancelled", refund
            ),
        ):
            return await async_client.post(
                "/api/pos/orders/5/cancel",
                json={"reason": "Гість пішов", "approver_staff_id": 8, "approver_pin": "4321"},
            )

    async def test_spent_bonuses_are_refunded(self, async_client, mock_db_conn):
        self._db(mock_db_conn, bonus_spent=50)
        refund = AsyncMock()
        res = await self._cancel(async_client, refund)
        assert res.status_code == 200
        refund.assert_awaited_once()
        assert refund.await_args.args[1] == 5

    async def test_nothing_to_refund_without_spent_bonuses(self, async_client, mock_db_conn):
        self._db(mock_db_conn, bonus_spent=0)
        refund = AsyncMock()
        res = await self._cancel(async_client, refund)
        assert res.status_code == 200
        refund.assert_not_awaited()


class TestCartOptionsOnlyUpdate:
    async def test_changing_only_options_does_not_crash(self, async_client, mock_db_conn):
        """PATCH без qty, але з опціями: ключ опцій рахується від поточної кількості позиції."""

        async def fake_fetchrow(sql, *args):
            if "FROM cart_items ci" in sql:
                return {"id": 10, "cart_id": 5, "qty": 2, "variant_id": 1, "product_id": 1}
            if "FROM product_variants pv" in sql:
                return {"product_id": 1, "p_avail": True, "pv_avail": True}
            return None  # інших позицій з таким ключем немає

        async def fake_fetch(sql, *args):
            if "FROM product_option_groups" in sql:
                return [{"group_id": 1, "min_select": 0, "max_select": 4}]
            if "SELECT group_id, variant_id" in sql and "qty" not in sql:
                return [{"group_id": 1, "variant_id": 5}]
            return []

        mock_db_conn.fetchrow.side_effect = fake_fetchrow
        mock_db_conn.fetch.side_effect = fake_fetch

        res = await async_client.patch(
            "/api/cart/items/10", json={"options": [{"group_id": 1, "variant_id": 5, "qty": 2}]}
        )
        assert res.status_code == 200, res.text


class TestNoFallbackWelcomeBonus:
    def test_missing_balance_is_zero_not_fifty(self):
        profile = _user_to_out({"id": 1, "telegram_id": 1, "bonus_balance": None})
        assert profile.bonus_balance == 0
