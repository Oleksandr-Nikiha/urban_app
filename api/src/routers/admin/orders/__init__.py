"""Замовлення в адмін-панелі (/api/admin/orders): читання, зміна статусу, редагування, сповіщення клієнта.

Порядок підключення збігається з порядком маршрутів у старому єдиному модулі, тож OpenAPI не змінюється.
"""

from fastapi import APIRouter

from .notify import router as notify_router
from .queries import router as queries_router
from .status import router as status_router
from .update import router as update_router

router = APIRouter()

router.include_router(queries_router)
router.include_router(status_router)
router.include_router(update_router)
router.include_router(notify_router)
