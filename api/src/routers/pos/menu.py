import logging
from typing import Any

import asyncpg
from fastapi import APIRouter, Depends, HTTPException, Query

from src.auth.deps import get_current_staff
from src.db.connection import get_pool
from src.routers.pos.access import ensure_location_access, ensure_product_access
from src.schemas.pos import (
    PosMenuCategoryOut,
    PosProductAvailabilityIn,
)

logger = logging.getLogger(__name__)


router = APIRouter()


@router.get("/menu", response_model=list[PosMenuCategoryOut])
async def get_pos_menu(
    location_id: int = Query(..., description="ID закладу (1 - Pizza, 2 - Bakery)"),
    staff: asyncpg.Record = Depends(get_current_staff),
    pool: asyncpg.Pool = Depends(get_pool),
):
    """
    Повне меню для POS-терміналу: категорії, страви, варіанти та групи модифікаторів
    в одному швидкому запиті.
    """
    ensure_location_access(staff, location_id)
    async with pool.acquire() as conn:
        categories = await conn.fetch(
            """
            SELECT c.id, c.name, c.icon, c.parent_id, c.sort_order
            FROM categories c
            WHERE c.location_id = $1 AND c.is_visible = true
            ORDER BY c.sort_order ASC, c.id ASC
            """,
            location_id,
        )

        products = await conn.fetch(
            """
            SELECT p.id, p.category_id, p.name, p.description, p.image_url,
                   p.is_available, p.sort_order
            FROM products p
            JOIN categories c ON c.id = p.category_id
            WHERE c.location_id = $1 AND p.is_available = true
            ORDER BY p.sort_order ASC, p.id ASC
            """,
            location_id,
        )

        variants = await conn.fetch(
            """
            SELECT pv.id, pv.product_id, pv.label, pv.price::float AS price,
                   pv.weight, pv.is_available, pv.sort_order
            FROM product_variants pv
            JOIN products p ON p.id = pv.product_id
            JOIN categories c ON c.id = p.category_id
            WHERE c.location_id = $1 AND pv.is_available = true
            ORDER BY pv.sort_order ASC, pv.id ASC
            """,
            location_id,
        )

        option_rows = await conn.fetch(
            """
            SELECT pog.product_id, g.id AS group_id, g.name AS group_name,
                   pog.min_select, pog.max_select, pog.free_count,
                   ogi.id AS option_item_id, ogi.variant_id, ogi.price_delta::float AS price_delta,
                   op.name AS option_name
            FROM product_option_groups pog
            JOIN option_groups g ON g.id = pog.group_id
            JOIN option_group_items ogi ON ogi.group_id = g.id
            JOIN product_variants v ON v.id = ogi.variant_id
            JOIN products op ON op.id = v.product_id
            JOIN products p ON p.id = pog.product_id
            JOIN categories c ON c.id = p.category_id
            WHERE c.location_id = $1
              AND ogi.is_available = true
              AND v.is_available = true
              AND op.is_available = true
            ORDER BY pog.sort_order, ogi.sort_order
            """,
            location_id,
        )

    # Групуємо опції за продуктом
    options_by_product: dict[int, dict[int, Any]] = {}
    for r in option_rows:
        pid = r["product_id"]
        gid = r["group_id"]
        if pid not in options_by_product:
            options_by_product[pid] = {}
        if gid not in options_by_product[pid]:
            options_by_product[pid][gid] = {
                "group_id": gid,
                "name": r["group_name"],
                "min_select": r["min_select"],
                "max_select": r["max_select"],
                "free_count": r["free_count"],
                "items": [],
            }
        options_by_product[pid][gid]["items"].append(
            {
                "id": r["option_item_id"],
                "variant_id": r["variant_id"],
                "name": r["option_name"],
                "price": r["price_delta"],
            }
        )

    variants_by_product: dict[int, list[Any]] = {}
    for v in variants:
        variants_by_product.setdefault(v["product_id"], []).append(dict(v))

    products_by_category: dict[int, list[Any]] = {}
    for p in products:
        p_dict = dict(p)
        p_dict["variants"] = variants_by_product.get(p["id"], [])
        p_groups = options_by_product.get(p["id"], {})
        p_dict["option_groups"] = list(p_groups.values())
        products_by_category.setdefault(p["category_id"], []).append(p_dict)

    cat_list = []
    for c in categories:
        c_dict = dict(c)
        c_dict["products"] = products_by_category.get(c["id"], [])
        cat_list.append(c_dict)

    return cat_list


@router.patch("/products/{product_id}/availability")
async def toggle_pos_product_availability(
    product_id: int,
    payload: PosProductAvailabilityIn,
    staff: asyncpg.Record = Depends(get_current_staff),
    pool: asyncpg.Pool = Depends(get_pool),
):
    """Поставити страву в Стоп-лист або зняти зі стоп-листа (тільки персонал)."""
    await ensure_product_access(pool, staff, product_id)
    async with pool.acquire() as conn:
        res = await conn.execute(
            "UPDATE products SET is_available = $1, updated_at = now() WHERE id = $2",
            payload.is_available,
            product_id,
        )
        if res == "UPDATE 0":
            raise HTTPException(status_code=404, detail="Страву не знайдено")
        await conn.execute(
            "UPDATE product_variants SET is_available = $1 WHERE product_id = $2",
            payload.is_available,
            product_id,
        )
        await conn.execute("NOTIFY catalog_cache_invalidate")
        return {"id": product_id, "is_available": payload.is_available}


