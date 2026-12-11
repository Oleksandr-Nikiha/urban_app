"""
Очікування БД при старті (API і бот): після перезавантаження сервера контейнери
можуть стартувати раніше за мережу, тому підключення до БД повторюється, а не
валить застосунок («Network is unreachable» → 502 з контейнером у стані Up).
"""

import importlib.util
from pathlib import Path
from unittest.mock import AsyncMock

import asyncpg
import pytest

from src.db import connection as api_connection

BOT_CONNECTION = Path(__file__).resolve().parents[2] / "bot" / "src" / "db" / "connection.py"


def _load_bot_connection():
    spec = importlib.util.spec_from_file_location("bot_db_connection", BOT_CONNECTION)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture(params=["api", "bot"])
def connection(request, monkeypatch):
    module = api_connection if request.param == "api" else _load_bot_connection()
    sleep = AsyncMock()
    monkeypatch.setattr(module.asyncio, "sleep", sleep)
    module.sleep_mock = sleep
    yield module
    module._pool = None


@pytest.mark.asyncio
async def test_retries_until_network_is_up(connection, monkeypatch):
    pool = object()
    create_pool = AsyncMock(
        side_effect=[OSError(101, "Network is unreachable"), ConnectionRefusedError(), pool]
    )
    monkeypatch.setattr(connection.asyncpg, "create_pool", create_pool)

    result = await connection._create_pool_with_retry(dsn="postgresql://x")

    assert result is pool
    assert create_pool.await_count == 3
    # Пауза зростає: 1 с, 2 с
    assert [c.args[0] for c in connection.sleep_mock.await_args_list] == [1, 2]


@pytest.mark.asyncio
async def test_retries_while_database_is_starting(connection, monkeypatch):
    pool = object()
    create_pool = AsyncMock(side_effect=[asyncpg.CannotConnectNowError("starting up"), pool])
    monkeypatch.setattr(connection.asyncpg, "create_pool", create_pool)

    assert await connection._create_pool_with_retry(dsn="postgresql://x") is pool


@pytest.mark.asyncio
async def test_delay_is_capped(connection, monkeypatch):
    attempts = connection.DB_CONNECT_MAX_ATTEMPTS
    create_pool = AsyncMock(side_effect=[OSError("down")] * (attempts - 1) + [object()])
    monkeypatch.setattr(connection.asyncpg, "create_pool", create_pool)

    await connection._create_pool_with_retry(dsn="postgresql://x")

    delays = [c.args[0] for c in connection.sleep_mock.await_args_list]
    assert max(delays) == connection.DB_CONNECT_MAX_DELAY
    assert len(delays) == attempts - 1


@pytest.mark.asyncio
async def test_gives_up_after_max_attempts(connection, monkeypatch):
    create_pool = AsyncMock(side_effect=OSError("down"))
    monkeypatch.setattr(connection.asyncpg, "create_pool", create_pool)

    with pytest.raises(OSError):
        await connection._create_pool_with_retry(dsn="postgresql://x")

    assert create_pool.await_count == connection.DB_CONNECT_MAX_ATTEMPTS


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "error",
    [
        asyncpg.InvalidPasswordError("bad password"),
        asyncpg.InvalidAuthorizationSpecificationError("no pg_hba entry"),
        asyncpg.InvalidCatalogNameError("database does not exist"),
    ],
)
async def test_config_errors_fail_fast(connection, monkeypatch, error):
    create_pool = AsyncMock(side_effect=error)
    monkeypatch.setattr(connection.asyncpg, "create_pool", create_pool)

    with pytest.raises(type(error)):
        await connection._create_pool_with_retry(dsn="postgresql://x")

    assert create_pool.await_count == 1
    connection.sleep_mock.assert_not_awaited()
