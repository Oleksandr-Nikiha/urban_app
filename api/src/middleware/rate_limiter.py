import logging

import redis.exceptions
from fastapi import HTTPException, Request, status

from src.config import get_settings
from src.db.redis import get_redis

logger = logging.getLogger(__name__)


def client_ip(request: Request) -> str:
    """IP клієнта з урахуванням проксі (caddy)."""
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        # Останній IP у списку додається найнадійнішим проксі (caddy)
        return forwarded.split(",")[-1].strip()
    if request.client and request.client.host:
        return request.client.host
    return "unknown"


async def within_quota(request: Request, bucket: str, limit: int, window_seconds: int) -> bool:
    """
    Окремий лічильник запитів на IP для ендпоінтів зі своїм лімітом
    (наприклад, звіти CSP), щоб вони не з'їдали загальну квоту користувача.
    Повертає False, коли ліміт вичерпано. Без Redis або при його збої — True.
    """
    if not get_settings().rate_limit_enabled:
        return True
    client = get_redis()
    if client is None:
        return True
    key = f"rl:{bucket}:{client_ip(request)}"
    try:
        count = await client.incr(key)
        if count == 1:
            await client.expire(key, window_seconds)
        return count <= limit
    except Exception as exc:
        logger.warning("Помилка Redis при перевірці квоти (%s): %s", key, exc)
        return True


async def rate_limiter(request: Request) -> None:
    """
    FastAPI Dependency для перевірки частоти запитів (Rate Limiting).
    Використовує Redis з вікном на основі client IP / X-Forwarded-For.
    Якщо Redis вимкнено або недоступний, пропускає запит (graceful fallback).
    """
    settings = get_settings()
    if not settings.rate_limit_enabled:
        return

    client = get_redis()
    if client is None:
        return

    ip = client_ip(request)
    key = f"rl:{ip}"

    try:
        current_count = await client.incr(key)
        if current_count == 1:
            await client.expire(key, settings.rate_limit_window_seconds)

        if current_count > settings.rate_limit_requests:
            ttl = await client.ttl(key)
            ttl = max(ttl, 1)
            logger.warning(
                "Rate limit перевищено для IP %s: %d запитів за вікно %ds (TTL: %ds)",
                ip,
                current_count,
                settings.rate_limit_window_seconds,
                ttl,
            )
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Забагато запитів. Будь ласка, зачекайте трохи перед повторною спробою.",
                headers={"Retry-After": str(ttl)},
            )
    except HTTPException:
        raise
    except redis.exceptions.RedisError as exc:
        logger.warning("Помилка Redis при перевірці rate limit (%s): %s", key, exc)
    except Exception as exc:
        logger.warning("Неочікувана помилка в rate limiter: %s", exc)
