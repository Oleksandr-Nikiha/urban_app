"""
Захист створення замовлень від спаму (аудит №9): ліміти успішних замовлень
на IP / номер / акаунт і капча Cloudflare Turnstile для анонімного чекауту.
"""

from datetime import UTC, datetime
from unittest.mock import AsyncMock, patch

import pytest
from fastapi import HTTPException

from src.auth.deps import get_optional_current_user
from src.config import get_settings
from src.main import app
from src.schemas.order import OrderOut
from src.services import order_guard


class FakeRedis:
    """Мінімальний Redis у пам'яті: лічильники та TTL."""

    def __init__(self) -> None:
        self.data: dict[str, int] = {}
        self.ttls: dict[str, int] = {}

    async def incr(self, key: str) -> int:
        self.data[key] = self.data.get(key, 0) + 1
        return self.data[key]

    async def decr(self, key: str) -> int:
        self.data[key] = self.data.get(key, 0) - 1
        return self.data[key]

    async def expire(self, key: str, seconds: int) -> bool:
        self.ttls[key] = seconds
        return True

    async def ttl(self, key: str) -> int:
        return self.ttls.get(key, -1)


def _order(order_id: int = 1, phone: str = "+380931234567") -> OrderOut:
    return OrderOut(
        id=order_id,
        status="pending",
        fulfillment_type="pickup",
        contact_name="Марія",
        contact_phone=phone,
        payment_method="cash",
        total_price=120.0,
        created_at=datetime.now(UTC),
        source="web_croissants",
    )


def _payload(phone: str = "0931234567", **extra) -> dict:
    return {
        "location_id": 2,
        "fulfillment_type": "pickup",
        "contact_name": "Марія",
        "contact_phone": phone,
        "payment_method": "cash",
        "source": "web_croissants",
        "items": [{"variant_id": 10, "qty": 1, "option_variant_ids": []}],
        **extra,
    }


MINI_APP_ORDER = {
    "location_id": 1,
    "fulfillment_type": "pickup",
    "payment_method": "cash",
    "contact_name": "Тест",
    "contact_phone": "0931234567",
}


@pytest.fixture
def fake_redis():
    redis = FakeRedis()
    with patch("src.services.order_guard.get_redis", return_value=redis):
        yield redis


@pytest.fixture
def create_web_order_mock():
    mock = AsyncMock(return_value=(_order(), None, {}))
    with (
        patch("src.routers.orders.OrderService.create_web_order", mock),
        patch("src.routers.orders.send_order_to_manager", AsyncMock()),
        patch("src.routers.orders.send_order_to_customer", AsyncMock()),
    ):
        yield mock


@pytest.fixture
def captcha_settings():
    """Увімкнена капча на час тесту."""
    settings = get_settings()
    old = (settings.turnstile_site_key, settings.turnstile_secret_key)
    settings.turnstile_site_key = "site-key-test"
    settings.turnstile_secret_key = "secret-key-test"
    yield settings
    settings.turnstile_site_key, settings.turnstile_secret_key = old


def _as_user(user: dict):
    app.dependency_overrides[get_optional_current_user] = lambda: user


# ── Ліміти анонімних замовлень ──────────────────────────────────────────────


async def test_anonymous_orders_limited_per_ip(async_client, fake_redis, create_web_order_mock):
    limit = get_settings().order_limit_per_ip
    for i in range(limit):
        # різні номери, щоб упертися саме в ліміт IP
        resp = await async_client.post("/api/orders/web", json=_payload(f"09312345{i:02d}"))
        assert resp.status_code == 201, resp.text

    resp = await async_client.post("/api/orders/web", json=_payload("0939999999"))
    assert resp.status_code == 429
    assert int(resp.headers["Retry-After"]) > 0
    assert "Забагато замовлень" in resp.json()["detail"]
    assert create_web_order_mock.await_count == limit


async def test_anonymous_orders_limited_per_phone_across_ips(
    async_client, fake_redis, create_web_order_mock
):
    limit = get_settings().order_limit_per_phone
    for i in range(limit):
        resp = await async_client.post(
            "/api/orders/web", json=_payload(), headers={"X-Forwarded-For": f"10.0.0.{i}"}
        )
        assert resp.status_code == 201, resp.text

    resp = await async_client.post(
        "/api/orders/web", json=_payload(), headers={"X-Forwarded-For": "10.0.0.200"}
    )
    assert resp.status_code == 429
    assert create_web_order_mock.await_count == limit
    # Відхилена спроба не з'їла квоту нового IP
    assert fake_redis.data["rl:order:ip:10.0.0.200"] == 0


async def test_failed_order_returns_quota(async_client, fake_redis, create_web_order_mock):
    create_web_order_mock.side_effect = HTTPException(status_code=400, detail="Заклад зачинено")
    for _ in range(get_settings().order_limit_per_phone + 2):
        resp = await async_client.post("/api/orders/web", json=_payload())
        assert resp.status_code == 400

    assert fake_redis.data["rl:order:phone:+380931234567"] == 0
    assert all(v == 0 for v in fake_redis.data.values())

    # Після виправлення помилки клієнт спокійно оформлює замовлення
    create_web_order_mock.side_effect = None
    resp = await async_client.post("/api/orders/web", json=_payload())
    assert resp.status_code == 201


async def test_quota_window_is_set_once(async_client, fake_redis, create_web_order_mock):
    await async_client.post("/api/orders/web", json=_payload())
    window = get_settings().order_limit_window_seconds
    assert fake_redis.ttls["rl:order:phone:+380931234567"] == window
    assert fake_redis.ttls["rl:order:ip:127.0.0.1"] == window


async def test_limits_skipped_without_redis(async_client, create_web_order_mock):
    with patch("src.services.order_guard.get_redis", return_value=None):
        for _ in range(get_settings().order_limit_per_phone + 2):
            resp = await async_client.post("/api/orders/web", json=_payload())
            assert resp.status_code == 201


# ── Клієнт, що увійшов, і персонал ──────────────────────────────────────────


async def test_authenticated_user_limited_per_account_not_phone(
    async_client, fake_redis, create_web_order_mock
):
    _as_user({"id": 77, "telegram_id": 555, "phone": "+380931234567", "is_phone_verified": True})
    settings = get_settings()
    for _ in range(settings.order_limit_per_user):
        resp = await async_client.post("/api/orders/web", json=_payload())
        assert resp.status_code == 201, resp.text

    assert "rl:order:phone:+380931234567" not in fake_redis.data
    assert fake_redis.data["rl:order:user:77"] == settings.order_limit_per_user

    resp = await async_client.post("/api/orders/web", json=_payload())
    assert resp.status_code == 429


async def test_staff_not_limited(async_client, fake_redis, create_web_order_mock):
    _as_user({"manager_id": 3, "id": 3, "telegram_id": 999, "role": "cashier"})
    for _ in range(get_settings().order_limit_per_user + 3):
        resp = await async_client.post("/api/orders/web", json=_payload())
        assert resp.status_code == 201
    assert fake_redis.data == {}


async def test_mini_app_orders_limited_per_account(async_client, fake_redis, test_user_data):
    settings = get_settings()
    create = AsyncMock(return_value=(_order(), {}, False))
    with (
        patch("src.routers.orders.OrderService.create_cart_order", create),
        patch("src.routers.orders.send_order_to_manager", AsyncMock()),
        patch("src.routers.orders.send_order_to_customer", AsyncMock()),
    ):
        for _ in range(settings.order_limit_per_user):
            resp = await async_client.post("/api/orders", json=MINI_APP_ORDER)
            assert resp.status_code == 201, resp.text
        resp = await async_client.post("/api/orders", json=MINI_APP_ORDER)
        assert resp.status_code == 429
    assert create.await_count == settings.order_limit_per_user


async def test_mini_app_duplicate_order_returns_quota(async_client, fake_redis, test_user_data):
    create = AsyncMock(return_value=(_order(), {}, True))
    with (
        patch("src.routers.orders.OrderService.create_cart_order", create),
        patch("src.routers.orders.send_order_to_manager", AsyncMock()),
    ):
        resp = await async_client.post("/api/orders", json=MINI_APP_ORDER)
    assert resp.status_code == 201, resp.text
    assert all(v == 0 for v in fake_redis.data.values())


# ── Капча Turnstile ─────────────────────────────────────────────────────────


async def test_captcha_config_disabled_by_default(async_client):
    resp = await async_client.get("/api/orders/web/captcha")
    assert resp.status_code == 200
    assert resp.json() == {"provider": "turnstile", "site_key": None, "action": "web_order"}


async def test_captcha_config_returns_site_key_when_enabled(async_client, captcha_settings):
    resp = await async_client.get("/api/orders/web/captcha")
    assert resp.json()["site_key"] == "site-key-test"


async def test_captcha_site_key_hidden_without_secret():
    settings = get_settings().model_copy(update={"turnstile_site_key": "pub", "turnstile_secret_key": ""})
    assert order_guard.captcha_site_key(settings) is None


async def test_anonymous_order_requires_captcha_token(
    async_client, fake_redis, create_web_order_mock, captcha_settings
):
    siteverify = AsyncMock()
    with patch("src.services.order_guard._siteverify", siteverify):
        resp = await async_client.post("/api/orders/web", json=_payload())
    assert resp.status_code == 400
    assert "не робот" in resp.json()["detail"]
    siteverify.assert_not_awaited()
    create_web_order_mock.assert_not_awaited()
    # Невдала капча квоту не з'їдає
    assert all(v == 0 for v in fake_redis.data.values())


async def test_anonymous_order_with_valid_captcha(
    async_client, fake_redis, create_web_order_mock, captcha_settings
):
    siteverify = AsyncMock(return_value={"success": True, "action": "web_order"})
    with patch("src.services.order_guard._siteverify", siteverify):
        resp = await async_client.post(
            "/api/orders/web",
            json=_payload(captcha_token="tok-123"),
            headers={"X-Forwarded-For": "203.0.113.7"},
        )
    assert resp.status_code == 201, resp.text
    sent = siteverify.await_args.args[0]
    assert sent == {"secret": "secret-key-test", "response": "tok-123", "remoteip": "203.0.113.7"}


@pytest.mark.parametrize(
    "result",
    [
        {"success": False, "error-codes": ["invalid-input-response"]},
        {"success": True, "action": "login"},
    ],
)
async def test_anonymous_order_rejected_by_captcha(
    async_client, fake_redis, create_web_order_mock, captcha_settings, result
):
    with patch("src.services.order_guard._siteverify", AsyncMock(return_value=result)):
        resp = await async_client.post("/api/orders/web", json=_payload(captcha_token="bad"))
    assert resp.status_code == 400
    create_web_order_mock.assert_not_awaited()


async def test_captcha_outage_does_not_block_orders(
    async_client, fake_redis, create_web_order_mock, captcha_settings
):
    with patch("src.services.order_guard._siteverify", AsyncMock(return_value=None)):
        resp = await async_client.post("/api/orders/web", json=_payload(captcha_token="tok"))
    assert resp.status_code == 201


async def test_authenticated_user_skips_captcha(
    async_client, fake_redis, create_web_order_mock, captcha_settings
):
    _as_user({"id": 77, "telegram_id": 555, "phone": "+380931234567"})
    siteverify = AsyncMock()
    with patch("src.services.order_guard._siteverify", siteverify):
        resp = await async_client.post("/api/orders/web", json=_payload())
    assert resp.status_code == 201
    siteverify.assert_not_awaited()


async def test_captcha_token_too_long_rejected(
    async_client, fake_redis, create_web_order_mock, captcha_settings
):
    resp = await async_client.post("/api/orders/web", json=_payload(captcha_token="x" * 3000))
    assert resp.status_code == 422


async def test_siteverify_handles_network_error():
    import httpx

    class Boom:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc):
            return None

        async def post(self, *args, **kwargs):
            raise httpx.ConnectError("down")

    with patch("src.services.order_guard.httpx.AsyncClient", return_value=Boom()):
        assert await order_guard._siteverify({"secret": "s", "response": "r"}) is None
