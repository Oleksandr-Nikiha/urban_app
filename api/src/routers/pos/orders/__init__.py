"""POS-замовлення: пакет із трьох модулів (створення, позиції, життєвий цикл) під одним роутером."""

from fastapi import APIRouter

from .create import router as create_router
from .items import router as items_router
from .lifecycle import router as lifecycle_router

router = APIRouter()
router.include_router(create_router)
router.include_router(lifecycle_router)
router.include_router(items_router)
