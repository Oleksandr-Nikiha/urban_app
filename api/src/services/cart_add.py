"""Додавання страви з опціями до кошика."""

import asyncpg
from fastapi import HTTPException

from src.db.cart_repo import get_or_create_cart_id
from src.schemas.cart import CartItemIn, CartOut
from src.services.cart_fetch import fetch_cart
from src.services.cart_helpers import build_options_key


async def add_item_to_cart(
    conn: asyncpg.Connection,
    telegram_id: int,
    payload: CartItemIn,
) -> CartOut:
    """Додає страву з обраними опціями до кошика або збільшує кількість існуючої."""
    seen_opts = set()
    for opt in payload.options:
        pair = (opt.group_id, opt.variant_id)
        if pair in seen_opts:
            raise HTTPException(status_code=400, detail="Дублювання опцій у запиті")
        seen_opts.add(pair)

    variant = await conn.fetchrow(
        """
        SELECT p.id as product_id, p.is_available as p_avail, pv.is_available as pv_avail 
        FROM product_variants pv
        JOIN products p ON p.id = pv.product_id
        WHERE pv.id = $1
        """,
        payload.variant_id,
    )

    if not variant:
        raise HTTPException(status_code=404, detail="Варіант не знайдено")
    if not variant["p_avail"] or not variant["pv_avail"]:
        raise HTTPException(status_code=409, detail="Товар або варіант недоступний")

    product_id = variant["product_id"]

    groups = await conn.fetch(
        """
        SELECT group_id, min_select, max_select 
        FROM product_option_groups 
        WHERE product_id = $1
        """,
        product_id,
    )
    group_rules = {row["group_id"]: row for row in groups}

    requested_groups: dict[int, list] = {}
    for opt in payload.options:
        if opt.group_id not in group_rules:
            raise HTTPException(
                status_code=400,
                detail=f"Група {opt.group_id} не належить товару",
            )
        requested_groups.setdefault(opt.group_id, []).append(opt)

    for g_id, rule in group_rules.items():
        count = sum(o.qty for o in requested_groups.get(g_id, []))
        effective_min = rule["min_select"] * payload.qty
        effective_max = rule["max_select"] * payload.qty

        if count < effective_min or count > effective_max:
            raise HTTPException(
                status_code=400,
                detail=(
                    f"Група {g_id}: вибрано {count}, "
                    f"дозволено {rule['min_select']}-{rule['max_select']}"
                ),
            )

    if payload.options:
        allowed_opts = await conn.fetch(
            """
            SELECT group_id, variant_id 
            FROM option_group_items 
            WHERE group_id = ANY($1) AND is_available = true
            """,
            list(group_rules.keys()),
        )
        allowed_set = {(row["group_id"], row["variant_id"]) for row in allowed_opts}

        for opt in payload.options:
            if (opt.group_id, opt.variant_id) not in allowed_set:
                raise HTTPException(
                    status_code=400,
                    detail=f"Опція {opt.group_id}:{opt.variant_id} недоступна",
                )

    sorted_opts = sorted(payload.options, key=lambda x: (x.group_id, x.variant_id))
    options_key = build_options_key(payload.options, item_qty=payload.qty)

    cart_id = await get_or_create_cart_id(conn, telegram_id)

    existing_qty = await conn.fetchval(
        """
        SELECT qty FROM cart_items
        WHERE cart_id = $1 AND variant_id = $2 AND options_key = $3
        """,
        cart_id,
        payload.variant_id,
        options_key,
    )
    if existing_qty and (existing_qty + payload.qty) > 50:
        raise HTTPException(
            status_code=400,
            detail="Максимальна кількість однієї страви в кошику — 50 шт.",
        )

    upsert_query = """
        INSERT INTO cart_items (cart_id, variant_id, qty, options_key)
        VALUES ($1, $2, $3, $4)
        ON CONFLICT (cart_id, variant_id, options_key) DO UPDATE
        SET qty = cart_items.qty + EXCLUDED.qty
        RETURNING id, (xmax = 0) AS is_insert
    """
    row = await conn.fetchrow(
        upsert_query, cart_id, payload.variant_id, payload.qty, options_key
    )
    cart_item_id = row["id"]

    if row["is_insert"]:
        if sorted_opts:
            opts_data = [(cart_item_id, o.group_id, o.variant_id, o.qty) for o in sorted_opts]
            await conn.executemany(
                """
                INSERT INTO cart_item_options (cart_item_id, group_id, variant_id, qty)
                VALUES ($1, $2, $3, $4)
                """,
                opts_data,
            )
    else:
        if sorted_opts:
            await conn.executemany(
                """
                UPDATE cart_item_options
                SET qty = qty + $1
                WHERE cart_item_id = $2 AND group_id = $3 AND variant_id = $4
                """,
                [(o.qty, cart_item_id, o.group_id, o.variant_id) for o in sorted_opts],
            )

    return await fetch_cart(conn, telegram_id)
