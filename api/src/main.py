import asyncio
import logging
import mimetypes
import os
from contextlib import asynccontextmanager, suppress
from pathlib import Path

import asyncpg
from fastapi import Depends, FastAPI, HTTPException, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.openapi.docs import get_redoc_html, get_swagger_ui_html
from fastapi.responses import JSONResponse
from starlette.staticfiles import StaticFiles

from src.config import get_settings
from src.db.connection import connect_db, disconnect_db, get_pool
from src.db.redis import connect_redis, disconnect_redis
from src.routers import (
    admin,
    admin_auth,
    cart,
    catalog,
    csp_report,
    delivery_addresses,
    locations,
    orders,
    pos,
    users,
    web_auth,
)
from src.services.cache import invalidate_catalog_cache
from src.services.error_notifier import notify_server_error

mimetypes.add_type("image/webp", ".webp")

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


async def _periodic_cleanup_task() -> None:
    """Періодично викликає процедуру cleanup_abandoned_carts у БД кожні 24 години."""
    while True:
        try:
            pool = get_pool()
            async with pool.acquire() as conn:
                await conn.execute("CALL cleanup_abandoned_carts(14)")
            logger.info("Процедура cleanup_abandoned_carts(14) успішно виконана.")
        except asyncio.CancelledError:
            break
        except Exception as exc:
            logger.warning("Помилка виконання cleanup_abandoned_carts: %s", exc)
        await asyncio.sleep(86400)


async def _catalog_notification_listener_task() -> None:
    """
    Слухає PostgreSQL NOTIFY канал 'catalog_cache_invalidate' і миттєво
    інвалідує кеш Redis при будь-яких змінах у каталозі БД.
    """
    settings = get_settings()
    while True:
        conn = None
        try:
            conn = await asyncpg.connect(settings.database_url)

            async def _on_notification(connection, pid, channel, payload):
                logger.info(
                    "⚡ Отримано pg_notify(%s): автоматичне скидання Redis-кешу...",
                    channel,
                )
                try:
                    await invalidate_catalog_cache()
                except Exception as err:
                    logger.warning("Помилка інвалідації кешу за сигналом pg_notify: %s", err)

            await conn.add_listener("catalog_cache_invalidate", _on_notification)
            logger.info("✅ Успішно підписано на канал pg_notify 'catalog_cache_invalidate'")

            while True:
                await asyncio.sleep(60)
                await conn.execute("SELECT 1")
        except asyncio.CancelledError:
            break
        except Exception as exc:
            logger.warning(
                "Помилка слухача pg_notify 'catalog_cache_invalidate': %s. "
                "Перепідключення через 5с...",
                exc,
            )
            await asyncio.sleep(5)
        finally:
            if conn and not conn.is_closed():
                with suppress(Exception):
                    await conn.close()


@asynccontextmanager
async def lifespan(app: FastAPI):
    if not get_settings().secret_key:
        logger.warning(
            "SECRET_KEY не задано: токени сесій підписуються BOT_TOKEN. "
            "Додайте SECRET_KEY у .env (openssl rand -hex 32)."
        )
    await connect_db()
    await connect_redis()
    cleanup_task = asyncio.create_task(_periodic_cleanup_task())
    cache_listener_task = asyncio.create_task(_catalog_notification_listener_task())
    yield
    cleanup_task.cancel()
    cache_listener_task.cancel()
    with suppress(asyncio.CancelledError):
        await asyncio.gather(cleanup_task, cache_listener_task, return_exceptions=True)
    from src.services.telegram_client import close_telegram_client

    await close_telegram_client()
    await disconnect_redis()
    await disconnect_db()


_settings = get_settings()

app = FastAPI(
    title=f"{_settings.brand_name} API",
    docs_url=None,
    redoc_url=None,
    openapi_url="/api/openapi.json" if _settings.api_debug else None,
    servers=[
        {"url": "/urban-bites", "description": "Reverse Proxy (/urban-bites)"},
        {"url": "", "description": "Direct / Local"},
    ],
    lifespan=lifespan,
)


@app.get("/api/docs", include_in_schema=False)
@app.get("/docs", include_in_schema=False)
async def swagger_ui_html(settings=Depends(get_settings)):
    if not settings.api_debug:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not Found")
    return get_swagger_ui_html(
        openapi_url="/api/openapi.json",
        title=f"{app.title} - Swagger UI",
        swagger_favicon_url="https://fastapi.tiangolo.com/img/favicon.png",
    )


@app.get("/api/redoc", include_in_schema=False)
@app.get("/redoc", include_in_schema=False)
async def redoc_html(settings=Depends(get_settings)):
    if not settings.api_debug:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not Found")
    return get_redoc_html(
        openapi_url="/api/openapi.json",
        title=f"{app.title} - ReDoc",
        redoc_favicon_url="https://fastapi.tiangolo.com/img/favicon.png",
    )


@app.get("/openapi.json", include_in_schema=False)
async def openapi_direct(settings=Depends(get_settings)):
    if not settings.api_debug:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not Found")
    return JSONResponse(app.openapi())


# Mini App віддається з іншого origin, ніж API (у dev — Vite на :5173,
# у проді — домен за caddy), тож CORS обов'язковий. Заголовок
# X-Telegram-Init-Data кастомний, тому allow_headers мусить його покривати.
_settings = get_settings()
app.add_middleware(
    CORSMiddleware,
    allow_origins=_settings.cors_origin_list(),
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def auto_invalidate_catalog_cache_middleware(request: Request, call_next):
    """
    Автоматично очищає кеш каталогу при успішних змінах меню в адмінці
    (створення/редагування/видалення категорій, страв, модифікаторів чи локацій).
    """
    response = await call_next(request)
    if request.method in ("POST", "PUT", "PATCH", "DELETE") and response.status_code < 400:
        path = request.url.path
        if any(
            path.startswith(prefix)
            for prefix in (
                "/api/admin/categories",
                "/api/admin/products",
                "/api/admin/variants",
                "/api/admin/option-groups",
                "/api/admin/locations",
            )
        ):
            try:
                asyncio.create_task(invalidate_catalog_cache())
            except Exception as exc:
                logger.warning("Помилка автоматичної інвалідації кешу: %s", exc)
    return response


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception):
    """Глобальний обробник непередбачуваних критичних збоїв: логування та алерт у Telegram."""
    logger.exception("🚨 Необроблена помилка сервера при запиті %s %s: %s", request.method, request.url.path, exc)
    try:
        asyncio.create_task(notify_server_error(request, exc))
    except Exception as notify_err:
        logger.warning("Не вдалося створити таску сповіщення про помилку: %s", notify_err)
    return JSONResponse(
        status_code=500,
        content={"detail": "Внутрішня помилка сервера. Адміністраторів сповіщено."},
    )


app.include_router(catalog.router)
app.include_router(users.router)
app.include_router(web_auth.router)
app.include_router(cart.router)
app.include_router(orders.router)
app.include_router(pos.router)
app.include_router(locations.router)
app.include_router(delivery_addresses.router)
app.include_router(admin.router)
app.include_router(admin_auth.router)
app.include_router(csp_report.router)


class CachedStaticFiles(StaticFiles):
    """Роздача файлів із Cache-Control заголовком для браузерів та Telegram WebView."""

    async def get_response(self, path: str, scope):
        response = await super().get_response(path, scope)
        if response.status_code == 200:
            response.headers["Cache-Control"] = "public, max-age=2592000, immutable"
            response.headers["X-Content-Type-Options"] = "nosniff"
            response.headers["Content-Security-Policy"] = "default-src 'none'; sandbox"
        return response



# Роздача збережених фотографій страв
_uploads_dir = os.environ.get("UPLOADS_DIR", "/app/uploads")
if not os.path.isdir(_uploads_dir):
    _uploads_dir = str(Path(__file__).resolve().parent.parent.parent / "uploads")
os.makedirs(_uploads_dir, exist_ok=True)
app.mount("/api/uploads", CachedStaticFiles(directory=_uploads_dir), name="uploads")


@app.get("/api/health")
async def health():
    """Простий healthcheck — не звертається до БД, лише підтверджує, що процес живий."""
    return {"status": "ok"}


@app.get("/api/health/ready")
async def health_ready():
    """Детальна перевірка готовності бекенду, підключення до PostgreSQL та Redis."""
    from fastapi.responses import JSONResponse

    from src.db.redis import get_redis

    db_ok = False
    redis_ok = False
    try:
        pool = get_pool()
        async with pool.acquire() as conn:
            await conn.execute("SELECT 1")
        db_ok = True
    except Exception as exc:
        logger.warning("Health check DB error: %s", exc)

    try:
        r = get_redis()
        if r is not None:
            await r.ping()
            redis_ok = True
    except Exception as exc:
        logger.warning("Health check Redis error: %s", exc)

    is_healthy = db_ok and (redis_ok or not _settings.catalog_cache_enabled)
    status_code = 200 if is_healthy else 503
    return JSONResponse(
        status_code=status_code,
        content={
            "status": "ready" if is_healthy else "degraded",
            "database": "connected" if db_ok else "disconnected",
            "redis": "connected" if redis_ok else "disconnected",
        },
    )
