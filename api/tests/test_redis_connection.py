"""
Підключення до Redis (аудит №11): пароль у REDIS_URL не має потрапляти в журнал,
а збій автентифікації не повинен зупиняти запуск (fallback без кешу й лімітів).
"""

import logging
from unittest.mock import AsyncMock, patch

import pytest

from src.config import get_settings
from src.db import redis as redis_module
from src.db.redis import connect_redis, safe_redis_url

SECRET = "s3cr3t-hex-password"
URL = f"redis://urban:{SECRET}@redis:6379/0"


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        (URL, "redis://redis:6379/0"),
        ("redis://redis:6379/0", "redis://redis:6379/0"),
        (f"redis://:{SECRET}@localhost/1", "redis://localhost/1"),
        (f"rediss://urban:{SECRET}@cache.example.com:6380/2", "rediss://cache.example.com:6380/2"),
        ("redis://[::1", "redis://?"),
    ],
)
def test_safe_redis_url_strips_credentials(url, expected):
    safe = safe_redis_url(url)
    assert safe == expected
    assert SECRET not in safe


@pytest.fixture
def redis_url_with_password():
    settings = get_settings()
    old = settings.redis_url
    settings.redis_url = URL
    yield
    settings.redis_url = old
    redis_module._redis = None


async def test_connect_logs_without_password(redis_url_with_password, caplog):
    client = AsyncMock()
    client.ping = AsyncMock(return_value=True)
    with patch("src.db.redis.aioredis.from_url", return_value=client), caplog.at_level(logging.INFO):
        assert await connect_redis() is client
    assert "redis://redis:6379/0" in caplog.text
    assert SECRET not in caplog.text


async def test_failed_connect_falls_back_and_logs_without_password(redis_url_with_password, caplog):
    client = AsyncMock()
    client.ping = AsyncMock(side_effect=ConnectionError("WRONGPASS invalid username-password pair"))
    with patch("src.db.redis.aioredis.from_url", return_value=client), caplog.at_level(logging.WARNING):
        assert await connect_redis() is None
    assert redis_module.get_redis() is None
    assert "WRONGPASS" in caplog.text
    assert SECRET not in caplog.text
