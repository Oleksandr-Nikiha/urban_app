from fastapi import APIRouter, Depends

from src.middleware.rate_limiter import rate_limiter

from .auth import router as auth_router
from .customers import router as customers_router
from .menu import router as menu_router
from .orders import router as orders_router
from .shifts import router as shifts_router

router = APIRouter(prefix="/api/pos", tags=["pos"], dependencies=[Depends(rate_limiter)])

router.include_router(auth_router)
router.include_router(customers_router)
router.include_router(menu_router)
router.include_router(orders_router)
router.include_router(shifts_router)
