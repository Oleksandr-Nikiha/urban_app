"""
Аудит №5: номер телефону — доказ лише після підтвердження через бота.

- Вхід через Telegram на сайті не позначає номер підтвердженим.
- Замовлення за номером бачить лише той, хто підтвердив номер (історія та деталі).
- Вітальні бонуси нараховує бот один раз — після підтвердження номера.
"""

import importlib.util
import time
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import AsyncMock, patch

import pytest

from src.auth.deps import get_optional_current_user
from src.config import get_settings
from src.main import app
from src.schemas.auth import TelegramWidgetAuthIn
from src.schemas.order import OrderOut
from src.services.user_helpers import _sync_user_bonuses
from src.services.web_auth_service import WebAuthService

PHONE = "+380671112233"
MIGRATION = (
    Path(__file__).resolve().parents[2]
    / "db"
    / "migrations"
    / "0032_welcome_bonus_after_phone_verification.sql"
)


def _widget_payload(bot_token: str, user_id: int = 4242) -> TelegramWidgetAuthIn:
    import hashlib
    import hmac

    data = {"id": user_id, "first_name": "Олена", "auth_date": int(time.time())}
    check = "\n".join(f"{k}={v}" for k, v in sorted(data.items()))
    secret = hashlib.sha256(bot_token.encode()).digest()
    data["hash"] = hmac.new(secret, check.encode(), hashlib.sha256).hexdigest()
    return TelegramWidgetAuthIn(**data)


def _user_row(**extra) -> dict:
    row = {
        "id": 31,
        "telegram_id": 4242,
        "full_name": "Олена",
        "first_name": "Олена",
        "last_name": None,
        "phone": "",
        "delivery_address": None,
        "additional_address": None,
        "is_phone_verified": False,
        "bonus_balance": 0,
        "token_version": 0,
    }
    return row | extra


class TestTelegramWidgetDoesNotVerifyPhone:
    async def test_existing_user_keeps_unverified_phone(self):
        bot_token = get_settings().bot_token
        conn = AsyncMock()
        conn.fetchrow.side_effect = [_user_row(phone=PHONE), _user_row(phone=PHONE)]
        out = await WebAuthService.auth_telegram_widget(conn, _widget_payload(bot_token), bot_token)
        update_sql = conn.execute.call_args.args[0]
        assert "is_phone_verified" not in update_sql
        assert out.is_phone_verified is False
        assert out.auth_token  # вхід через Telegram сам по собі працює

    async def test_new_user_starts_unverified_without_bonuses(self):
        bot_token = get_settings().bot_token
        conn = AsyncMock()
        conn.fetchrow.side_effect = [None, _user_row()]
        out = await WebAuthService.auth_telegram_widget(conn, _widget_payload(bot_token), bot_token)
        insert_sql = conn.fetchrow.call_args_list[1].args[0]
        assert "'', false, 0)" in insert_sql
        assert out.is_phone_verified is False
        assert out.bonus_balance == 0


class TestOrdersByPhoneRequireVerification:
    @pytest.fixture
    def as_user(self):
        def _set(**extra):
            app.dependency_overrides[get_optional_current_user] = lambda: _user_row(**extra)

        yield _set
        app.dependency_overrides.pop(get_optional_current_user, None)

    @pytest.mark.parametrize(
        ("verified", "expected_phone"),
        [(False, None), (True, PHONE)],
    )
    async def test_history_uses_phone_only_when_verified(
        self, async_client, as_user, verified, expected_phone
    ):
        as_user(phone=PHONE, is_phone_verified=verified)
        with patch(
            "src.services.order_service.OrderService.fetch_web_orders_history",
            new=AsyncMock(return_value=[]),
        ) as fetch:
            res = await async_client.get(f"/api/orders/web/history?phone={PHONE}")
        assert res.status_code == 200
        assert fetch.call_args.kwargs["phone"] == expected_phone
        assert fetch.call_args.kwargs["telegram_id"] == 4242

    async def test_history_rejects_foreign_phone(self, async_client, as_user):
        as_user(phone=PHONE, is_phone_verified=True)
        res = await async_client.get("/api/orders/web/history?phone=%2B380509998877")
        assert res.status_code == 403

    @pytest.mark.parametrize(("verified", "status_code"), [(False, 403), (True, 200)])
    async def test_order_details_by_phone_require_verification(
        self, async_client, as_user, verified, status_code
    ):
        as_user(phone=PHONE, is_phone_verified=verified)
        order = OrderOut(
            id=900,
            telegram_id=None,
            status="confirmed",
            fulfillment_type="delivery",
            delivery_address="м. Київ, вул. Хрещатик, 1",
            contact_name="Олена",
            contact_phone=PHONE,
            payment_method="card",
            total_price=300.0,
            created_at=datetime.now(UTC),
            groups=[],
        )
        with patch(
            "src.services.order_service.OrderService.fetch_order_by_id",
            new=AsyncMock(return_value=order),
        ):
            res = await async_client.get("/api/orders/web/900")
        assert res.status_code == status_code

    async def test_order_details_by_own_telegram_id_need_no_phone(self, async_client, as_user):
        as_user(phone="", is_phone_verified=False)
        order = OrderOut(
            id=901,
            telegram_id=4242,
            status="confirmed",
            fulfillment_type="pickup",
            contact_name="Олена",
            contact_phone=PHONE,
            payment_method="cash",
            total_price=120.0,
            created_at=datetime.now(UTC),
            groups=[],
        )
        with patch(
            "src.services.order_service.OrderService.fetch_order_by_id",
            new=AsyncMock(return_value=order),
        ):
            res = await async_client.get("/api/orders/web/901")
        assert res.status_code == 200


class TestWelcomeBonusDefaults:
    async def test_missing_balance_defaults_to_zero(self):
        conn = AsyncMock()
        out = await _sync_user_bonuses(conn, {"id": 5, "bonus_balance": None})
        assert out["bonus_balance"] == 0
        assert conn.execute.call_args.args[1] == 0

    def test_migration_moves_welcome_bonus_to_verification(self):
        sql = MIGRATION.read_text()
        assert "ALTER COLUMN bonus_balance SET DEFAULT 0" in sql
        assert "CREATE UNIQUE INDEX IF NOT EXISTS uq_bonus_tx_welcome_per_user" in sql
        assert "WHERE transaction_type = 'welcome'" in sql


# --- Бот: підтвердження номера через «Поділитися контактом» ---------------------------


def _load_bot_connection():
    """bot/src/db/connection.py під окремим іменем (пакет src у тестах — це API)."""
    path = Path(__file__).resolve().parents[2] / "bot" / "src" / "db" / "connection.py"
    spec = importlib.util.spec_from_file_location("bot_db_connection_under_test", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class _Tx:
    async def __aenter__(self):
        return None

    async def __aexit__(self, *exc):
        return None


class _Acquire:
    def __init__(self, conn):
        self.conn = conn

    async def __aenter__(self):
        return self.conn

    async def __aexit__(self, *exc):
        return None


def _bot_conn(fetchval_results):
    conn = AsyncMock()
    conn.transaction = lambda: _Tx()
    conn.fetchval.side_effect = fetchval_results
    pool = AsyncMock()
    pool.acquire = lambda: _Acquire(conn)
    return conn, pool


class _Settings:
    loyalty_name = "URBAN CLUB"


class TestBotPhoneVerification:
    @pytest.fixture
    def bot_db(self):
        return _load_bot_connection()

    async def test_existing_account_verified_and_welcome_granted_once(self, bot_db):
        # SELECT id за telegram_id → 31; INSERT welcome → 50
        conn, pool = _bot_conn([31, 50])
        with (
            patch.object(bot_db, "get_pool", return_value=pool),
            patch.object(bot_db, "get_settings", return_value=_Settings()),
        ):
            granted = await bot_db.set_user_phone_verified(4242, PHONE, "Олена Петренко")
        assert granted == bot_db.WELCOME_BONUS == 50
        sqls = [c.args[0] for c in conn.execute.call_args_list]
        assert any("SET phone = $1, is_phone_verified = true" in q for q in sqls)
        # інші записи з цим номером втрачають підтвердження
        assert any("is_phone_verified = false" in q and "id <> $2" in q for q in sqls)
        # баланс збільшується лише після успішної вставки вітальної транзакції
        assert any("bonus_balance = bonus_balance + $1" in q for q in sqls)
        welcome_sql = conn.fetchval.call_args_list[1].args[0]
        assert "'welcome'" in welcome_sql and "ON CONFLICT DO NOTHING" in welcome_sql

    async def test_repeat_verification_gives_no_second_bonus(self, bot_db):
        # SELECT id → 31; INSERT welcome конфліктує з унікальним індексом → None
        conn, pool = _bot_conn([31, None])
        with (
            patch.object(bot_db, "get_pool", return_value=pool),
            patch.object(bot_db, "get_settings", return_value=_Settings()),
        ):
            granted = await bot_db.set_user_phone_verified(4242, PHONE, "Олена")
        assert granted == 0
        sqls = [c.args[0] for c in conn.execute.call_args_list]
        assert not any("bonus_balance = bonus_balance + $1" in q for q in sqls)

    async def test_guest_record_with_same_phone_is_claimed(self, bot_db):
        # Telegram-акаунта немає → прив'язуємо гостьовий запис 77 → welcome 50
        conn, pool = _bot_conn([None, 77, 50])
        with (
            patch.object(bot_db, "get_pool", return_value=pool),
            patch.object(bot_db, "get_settings", return_value=_Settings()),
        ):
            granted = await bot_db.set_user_phone_verified(4242, PHONE, "Олена")
        assert granted == 50
        claim_sql = conn.fetchval.call_args_list[1].args[0]
        assert "SET telegram_id = $1, is_phone_verified = true" in claim_sql
        assert "telegram_id IS NULL" in claim_sql
        assert conn.fetchval.call_args_list[2].args[1] == 77

    async def test_new_account_created_with_zero_balance(self, bot_db):
        # Ні Telegram-акаунта, ні гостьового запису → INSERT 88 → welcome 50
        conn, pool = _bot_conn([None, None, 88, 50])
        with (
            patch.object(bot_db, "get_pool", return_value=pool),
            patch.object(bot_db, "get_settings", return_value=_Settings()),
        ):
            granted = await bot_db.set_user_phone_verified(4242, PHONE, "Олена Петренко")
        assert granted == 50
        insert_sql = conn.fetchval.call_args_list[2].args[0]
        assert "VALUES ($1, $2, $3, $4, $5, true, 0)" in insert_sql
        assert conn.fetchval.call_args_list[2].args[3:5] == ("Олена", "Петренко")
