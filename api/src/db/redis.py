import logging
from urllib.parse import urlsplit

import redis.asyncio as aioredis

from src.config import get_settings

logger = logging.getLogger(__name__)

_redis: aioredis.Redis | None = None


def safe_redis_url(url: str) -> str:
    """URL Redis без логіна й пароля — лише його можна писати в журнал."""
    try:
        parts = urlsplit(url)
        host = parts.hostname or "?"
        netloc = f"{host}:{parts.port}" if parts.port else host
        return f"{parts.scheme}://{netloc}{parts.path}"
    except ValueError:
        return "redis://?"


async def connect_redis() -> aioredis.Redis | None:
    """
    Ініціалізує клієнт Redis при старті FastAPI (lifespan).
    Якщо Redis недоступний, логує попередження й не перериває запуск сервісу,
    дозволяючи кешу та rate limiter працювати у fallback-режимі.
    """
    global _redis
    settings = get_settings()

    try:
        client: aioredis.Redis = aioredis.from_url(
            settings.redis_url,
            encoding="utf-8",
            decode_responses=True,
            socket_connect_timeout=2.0,
            socket_timeout=2.0,
        )
        # Перевірка з'єднання
        await client.ping()
        _redis = client
        logger.info("Успішно підключено до Redis: %s", safe_redis_url(settings.redis_url))
        return _redis
    except Exception as exc:
        logger.warning(
            "Не вдалося підключитися до Redis (%s): %s. "
            "Кешування та Rate Limiting працюватимуть у режимі прямого пропуску (fallback).",
            safe_redis_url(settings.redis_url),
            exc,
        )
        _redis = None
        return None


async def disconnect_redis() -> None:
    """Викликається при завершенні роботи FastAPI для коректного закриття пулу Redis."""
    global _redis
    if _redis is not None:
        try:
            await _redis.aclose()
        except Exception as exc:
            logger.debug("Помилка при закритті Redis з'єднання: %s", exc)
        _redis = None
        logger.info("З'єднання з Redis закрито.")


def get_redis() -> aioredis.Redis | None:
    """Повертає глобальний клієнт Redis (або None, якщо недоступний)."""
    return _redis
