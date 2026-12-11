import asyncio
import logging

import asyncpg

from src.config import get_settings

logger = logging.getLogger(__name__)

_pool: asyncpg.Pool | None = None


# Після перезавантаження сервера контейнери можуть стартувати раніше за мережу
# (Wi-Fi), а БД стоїть на хості: чекаємо на неї замість того, щоб падати.
DB_CONNECT_MAX_ATTEMPTS = 30
DB_CONNECT_MAX_DELAY = 10.0

# Помилки мережі та «БД ще стартує» — повторюємо; хибний пароль чи відсутня
# база (помилки конфігурації) — одразу падаємо.
_RETRYABLE_ERRORS = (
    OSError,
    asyncio.TimeoutError,
    asyncpg.CannotConnectNowError,
    asyncpg.ConnectionDoesNotExistError,
)


async def _create_pool_with_retry(**kwargs) -> asyncpg.Pool:
    for attempt in range(1, DB_CONNECT_MAX_ATTEMPTS + 1):
        try:
            return await asyncpg.create_pool(**kwargs)
        except _RETRYABLE_ERRORS as exc:
            if attempt == DB_CONNECT_MAX_ATTEMPTS:
                raise
            delay = min(2 ** (attempt - 1), DB_CONNECT_MAX_DELAY)
            logger.warning(
                "БД недоступна (%s: %s), спроба %d/%d, повтор через %.0f с",
                type(exc).__name__,
                exc,
                attempt,
                DB_CONNECT_MAX_ATTEMPTS,
                delay,
            )
            await asyncio.sleep(delay)
    raise RuntimeError("недосяжний код")  # pragma: no cover


async def connect_db() -> None:
    """Викликається при старті FastAPI (lifespan). Створює пул з'єднань один раз."""
    global _pool
    settings = get_settings()
    _pool = await _create_pool_with_retry(
        dsn=settings.database_url,
        min_size=2,
        max_size=20,
        timeout=10.0,
        command_timeout=15.0,
        max_inactive_connection_lifetime=300.0,
    )


async def disconnect_db() -> None:
    """Викликається при завершенні роботи застосунку."""
    global _pool
    if _pool is not None:
        await _pool.close()
        _pool = None


def get_pool() -> asyncpg.Pool:
    """
    Повертає активний пул. Використовується у dependency-функціях роутерів,
    напр.: `pool = Depends(get_pool)`.
    """
    if _pool is None:
        raise RuntimeError(
            "DB pool ще не ініціалізовано — переконайся, що connect_db() "
            "викликається у lifespan застосунку до першого запиту."
        )
    return _pool
