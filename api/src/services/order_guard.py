"""
Захист створення замовлень від спаму (аудит №9).

Ліміти:
- анонімне замовлення з сайту — окремо на IP і на номер телефону;
- замовлення клієнта, що увійшов, — на акаунт (спільно для сайту й Mini App);
- персонал не обмежується.

Рахуються лише успішні замовлення: квота резервується в Redis перед створенням
і повертається, якщо замовлення не вдалося (помилка валідації, закритий заклад,
дубль за ключем ідемпотентності). Без Redis або при його збої ліміти пропускаються,
як і в загальному rate limiter.

Капча: Cloudflare Turnstile для анонімних замовлень, якщо задано TURNSTILE_SECRET_KEY.
"""

import logging
import math
from collections.abc import AsyncIterator, Mapping
from contextlib import asynccontextmanager
from typing import Any

import httpx
from fastapi import HTTPException, Request, status

from src.config import Settings, get_settings
from src.db.redis import get_redis
from src.middleware.rate_limiter import client_ip

logger = logging.getLogger(__name__)

STAFF_ROLES = ("admin", "manager", "cashier", "waiter")

TURNSTILE_VERIFY_URL = "https://challenges.cloudflare.com/turnstile/v0/siteverify"
TURNSTILE_ACTION = "web_order"
MAX_CAPTCHA_TOKEN_LENGTH = 2048

CAPTCHA_REQUIRED_DETAIL = (
    "Підтвердіть, що ви не робот: пройдіть перевірку над кнопкою замовлення й спробуйте ще раз."
)


def is_staff_user(user: Mapping[str, Any] | None) -> bool:
    """Співробітник (адмінка чи POS), а не клієнт."""
    if not user:
        return False
    keys = user.keys()
    return user.get("role") in STAFF_ROLES or "manager_id" in keys


def _user_key(user: Mapping[str, Any]) -> str:
    user_id = user.get("id")
    return f"rl:order:user:{user_id}" if user_id else f"rl:order:tg:{user.get('telegram_id')}"


def web_order_limits(
    request: Request,
    user: Mapping[str, Any] | None,
    contact_phone: str,
    settings: Settings,
) -> list[tuple[str, int]]:
    """Ключі й ліміти для POST /api/orders/web."""
    if is_staff_user(user):
        return []
    if user:
        return [(_user_key(user), settings.order_limit_per_user)]
    return [
        (f"rl:order:ip:{client_ip(request)}", settings.order_limit_per_ip),
        (f"rl:order:phone:{contact_phone}", settings.order_limit_per_phone),
    ]


def user_order_limits(user: Mapping[str, Any], settings: Settings) -> list[tuple[str, int]]:
    """Ключі й ліміти для замовлення з Mini App (POST /api/orders)."""
    if is_staff_user(user):
        return []
    return [(_user_key(user), settings.order_limit_per_user)]


def _too_many_orders(retry_after: int) -> HTTPException:
    minutes = max(1, math.ceil(retry_after / 60))
    return HTTPException(
        status_code=status.HTTP_429_TOO_MANY_REQUESTS,
        detail=(
            "Забагато замовлень за короткий час. "
            f"Спробуйте ще раз приблизно через {minutes} хв або зателефонуйте закладу."
        ),
        headers={"Retry-After": str(retry_after)},
    )


class OrderQuota:
    """Зарезервована квота; release() повертає її (замовлення не відбулося)."""

    def __init__(self, client: Any = None, keys: list[str] | None = None) -> None:
        self._client = client
        self._keys = keys or []

    async def release(self) -> None:
        keys, self._keys = self._keys, []
        for key in keys:
            try:
                await self._client.decr(key)
            except Exception as exc:
                logger.warning("Не вдалося повернути квоту замовлень (%s): %s", key, exc)


async def reserve_order_quota(
    limits: list[tuple[str, int]], settings: Settings | None = None
) -> OrderQuota:
    """
    Резервує по одному замовленню за кожним ключем. Якщо хоч один ліміт вичерпано —
    повертає вже зарезервоване й кидає 429 з Retry-After.
    """
    settings = settings or get_settings()
    if not limits or not settings.rate_limit_enabled:
        return OrderQuota()
    client = get_redis()
    if client is None:
        return OrderQuota()

    window = settings.order_limit_window_seconds
    quota = OrderQuota(client, [])
    try:
        for key, limit in limits:
            count = await client.incr(key)
            quota._keys.append(key)
            if count == 1:
                await client.expire(key, window)
            if count > limit:
                ttl = await client.ttl(key)
                await quota.release()
                logger.warning("Ліміт замовлень вичерпано: %s (%d > %d)", key, count, limit)
                raise _too_many_orders(ttl if ttl and ttl > 0 else window)
    except HTTPException:
        raise
    except Exception as exc:
        logger.warning("Помилка Redis у лімітах замовлень, пропускаємо: %s", exc)
        await quota.release()
        return OrderQuota()
    return quota


@asynccontextmanager
async def order_quota(
    limits: list[tuple[str, int]], settings: Settings | None = None
) -> AsyncIterator[OrderQuota]:
    """Резервує квоту на час створення замовлення; при винятку повертає її."""
    quota = await reserve_order_quota(limits, settings)
    try:
        yield quota
    except BaseException:
        await quota.release()
        raise


def captcha_site_key(settings: Settings) -> str | None:
    """Ключ сайту для віджета — лише коли сервер справді перевіряє капчу."""
    if settings.turnstile_secret_key and settings.turnstile_site_key:
        return settings.turnstile_site_key
    return None


async def _siteverify(data: dict[str, str]) -> dict[str, Any] | None:
    """Запит до Turnstile. None — сервіс недоступний або відповів не JSON."""
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(5.0, connect=3.0)) as client:
            resp = await client.post(TURNSTILE_VERIFY_URL, data=data)
        if resp.status_code >= 500:
            logger.warning("Turnstile відповів %s", resp.status_code)
            return None
        body = resp.json()
        return body if isinstance(body, dict) else None
    except (httpx.HTTPError, ValueError) as exc:
        logger.warning("Turnstile недоступний: %s", exc)
        return None


async def verify_captcha(token: str | None, request: Request, settings: Settings) -> None:
    """
    Перевіряє токен Turnstile. Капча вимкнена, якщо не задано TURNSTILE_SECRET_KEY.
    Якщо Cloudflare недоступний, замовлення пропускається (ліміти лишаються в силі),
    щоб збій стороннього сервісу не зупиняв продажі.
    """
    secret = settings.turnstile_secret_key
    if not secret:
        return
    if not token or len(token) > MAX_CAPTCHA_TOKEN_LENGTH:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=CAPTCHA_REQUIRED_DETAIL)

    result = await _siteverify({"secret": secret, "response": token, "remoteip": client_ip(request)})
    if result is None:
        logger.warning("Капчу не перевірено (Turnstile недоступний), замовлення пропущено")
        return
    if not result.get("success"):
        logger.info("Turnstile відхилив токен: %s", result.get("error-codes"))
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=CAPTCHA_REQUIRED_DETAIL)
    action = result.get("action")
    if action and action != TURNSTILE_ACTION:
        logger.info("Turnstile: чужа дія токена %r", action)
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=CAPTCHA_REQUIRED_DETAIL)
