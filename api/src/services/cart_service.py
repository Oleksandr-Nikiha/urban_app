import asyncpg
from fastapi import HTTPException

from src.schemas.cart import CartItemIn, CartItemUpdateIn, CartOut
from src.services.cart_add import add_item_to_cart
from src.services.cart_fetch import fetch_cart
from src.services.cart_update import update_cart_item


class CartService:
    """Сервіс для управління кошиком користувача, валідації модифікаторів та розрахунку вартості."""

    @staticmethod
    async def fetch_cart(
        conn_or_pool: asyncpg.Connection | asyncpg.Pool,
        telegram_id: int,
    ) -> CartOut:
        """
        Витягує кошик разом із вибраними опціями.
        Підтримує як asyncpg.Connection, так і asyncpg.Pool для уникнення зайвих циклів acquire/release.
        """
        return await fetch_cart(conn_or_pool, telegram_id)

    @classmethod
    async def add_item_to_cart(
        cls,
        conn: asyncpg.Connection,
        telegram_id: int,
        payload: CartItemIn,
    ) -> CartOut:
        """Додає страву з обраними опціями до кошика або збільшує кількість існуючої."""
        return await add_item_to_cart(conn, telegram_id, payload)

    @classmethod
    async def update_cart_item(
        cls,
        conn: asyncpg.Connection,
        telegram_id: int,
        item_id: int,
        payload: CartItemUpdateIn,
    ) -> CartOut:
        """Оновлює товар у кошику (кількість, варіант або обрані опції)."""
        return await update_cart_item(conn, telegram_id, item_id, payload)

    @classmethod
    async def delete_cart_item(
        cls,
        conn: asyncpg.Connection,
        telegram_id: int,
        item_id: int,
    ) -> CartOut:
        """Видаляє товар з кошика."""
        delete_query = """
            DELETE FROM cart_items
            USING carts
            WHERE cart_items.cart_id = carts.id
              AND cart_items.id = $1
              AND carts.telegram_id = $2
        """
        result = await conn.execute(delete_query, item_id, telegram_id)

        if result == "DELETE 0":
            raise HTTPException(status_code=404, detail="Товар не знайдено в кошику")

        return await cls.fetch_cart(conn, telegram_id)

    @classmethod
    async def clear_cart(
        cls,
        conn: asyncpg.Connection,
        telegram_id: int,
    ) -> CartOut:
        """Повністю очищає кошик користувача."""
        clear_query = """
            DELETE FROM cart_items
            USING carts
            WHERE cart_items.cart_id = carts.id
              AND carts.telegram_id = $1
        """
        await conn.execute(clear_query, telegram_id)
        return await cls.fetch_cart(conn, telegram_id)


# Зворотна сумісність для тестів та інших модулів
_fetch_cart = CartService.fetch_cart
