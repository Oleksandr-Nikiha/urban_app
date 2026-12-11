#!/usr/bin/env python3
"""
Демо-дані для локального стенда (docker-compose.demo.yml): каталог, персонал із відомими PIN,
клієнти та два тижні замовлень, щоб аналітика, список замовлень і POS не були порожніми.

Працює лише з базою, в імені якої є «demo»: персонал отримує публічно відомі PIN-коди, тож
запускати це проти справжньої бази не можна. Повторний запуск безпечний: каталог і замовлення
додаються тільки в порожню базу, персонал оновлюється до демо-стану.

    python scripts/seed_demo.py        # DATABASE_URL бере із середовища
"""

import asyncio
import os
import random
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

import asyncpg

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "api"))

from src.auth.password import hash_password  # noqa: E402

PIZZA_LOCATION = 1
BAKERY_LOCATION = 2

# (telegram_id, ім'я, телефон, роль, заклад, PIN). Телефони й PIN вигадані, діють лише в демо.
STAFF = [
    (900000001, "Олександр Демо", "+380500000001", "admin", None, "7391"),
    (900000002, "Ірина Менеджер", "+380500000002", "manager", PIZZA_LOCATION, "2468"),
    (900000003, "Оксана Офіціант", "+380500000003", "waiter", PIZZA_LOCATION, "4821"),
    (900000004, "Денис Касир", "+380500000004", "cashier", PIZZA_LOCATION, "1357"),
    (900000005, "Тарас Кур'єр", "+380500000005", "courier", PIZZA_LOCATION, None),
]

# (ім'я, телефон, чи є Telegram-акаунт)
CUSTOMERS = [
    ("Андрій Коваленко", "+380500001001", True),
    ("Марія Шевченко", "+380500001002", True),
    ("Богдан Мельник", "+380500001003", True),
    ("Софія Бондаренко", "+380500001004", True),
    ("Максим Ткаченко", "+380500001005", True),
    ("Анна Кравченко", "+380500001006", True),
    ("Дмитро Олійник", "+380500001007", True),
    ("Катерина Мороз", "+380500001008", False),
    ("Ігор Лисенко", "+380500001009", False),
    ("Юлія Савчук", "+380500001010", False),
    ("Олег Романюк", "+380500001011", False),
    ("Наталія Гаврилюк", "+380500001012", False),
]

STREETS = ["Київська", "Шкільна", "Набережна", "Сурикова", "Мазепи", "Кургузова", "Симоненка", "Лесі Українки"]
HOUR_WEIGHTS = {10: 2, 11: 3, 12: 5, 13: 6, 14: 4, 15: 3, 16: 3, 17: 4, 18: 6, 19: 7, 20: 5, 21: 2}


def _guard(db_name: str) -> None:
    if "demo" not in db_name.lower():
        sys.exit(
            f"Відмова: база «{db_name}» не схожа на демо (в імені немає «demo»). "
            "Демо-персонал має публічні PIN-коди, їх не можна сідати у справжню базу."
        )


async def _seed_catalog(conn: asyncpg.Connection) -> bool:
    if await conn.fetchval("SELECT count(*) FROM products"):
        return False
    sql = (ROOT / "db" / "seed" / "seed_catalog.sql").read_text(encoding="utf-8")
    await conn.execute(sql)
    return True


async def _seed_staff(conn: asyncpg.Connection) -> None:
    for tg_id, name, phone, role, location_id, pin in STAFF:
        await conn.execute(
            """
            INSERT INTO users (telegram_id, full_name, first_name, phone, is_phone_verified, bonus_balance)
            VALUES ($1, $2, $3, $4, true, 0)
            ON CONFLICT (telegram_id) DO NOTHING
            """,
            tg_id,
            name,
            name.split()[0],
            phone,
        )
        await conn.execute(
            """
            INSERT INTO managers (telegram_id, role, location_id, is_active, pin_code, staff_name)
            VALUES ($1, $2, $3, true, $4, $5)
            ON CONFLICT (telegram_id) DO UPDATE
              SET role = EXCLUDED.role, location_id = EXCLUDED.location_id, is_active = true,
                  pin_code = EXCLUDED.pin_code, staff_name = EXCLUDED.staff_name
            """,
            tg_id,
            role,
            location_id,
            hash_password(pin) if pin else None,
            name.split()[0],
        )


async def _load_catalog(conn: asyncpg.Connection, rng: random.Random) -> dict[int, tuple[list, list]]:
    """Видимі в меню позиції по закладах: (список, ваги). Ваги спадають, тож є явні «хіти»."""
    rows = await conn.fetch(
        """
        SELECT pv.id AS variant_id, p.name AS product_name, pv.label, pv.price::float AS price, c.location_id
        FROM product_variants pv
        JOIN products p ON p.id = pv.product_id
        JOIN categories c ON c.id = p.category_id
        WHERE c.is_visible AND p.is_available AND pv.is_available AND pv.price > 0
        ORDER BY pv.id
        """
    )
    by_location: dict[int, list] = {}
    for row in rows:
        by_location.setdefault(row["location_id"], []).append(dict(row))
    result = {}
    for location_id, items in by_location.items():
        rng.shuffle(items)
        result[location_id] = (items, [1 / (rank + 1) ** 0.8 for rank in range(len(items))])
    return result


def _history(rng: random.Random, now: datetime) -> list[dict]:
    """Замовлення за 14 днів: у п'ятницю-неділю більше, пік вдень і ввечері."""
    orders: list[dict] = []
    for days_ago in range(14, 0, -1):
        day = now - timedelta(days=days_ago)
        count = rng.randint(4, 8) + (3 if day.weekday() in (4, 5, 6) else 0)
        for _ in range(count):
            hour = rng.choices(list(HOUR_WEIGHTS), list(HOUR_WEIGHTS.values()))[0]
            created = day.replace(hour=hour, minute=rng.randint(0, 59), second=rng.randint(0, 59), microsecond=0)
            kind = rng.choices(["delivery", "pickup", "dine_in"], [45, 35, 20])[0]
            roll = rng.random()
            orders.append(
                {
                    "created_at": created,
                    "fulfillment_type": kind,
                    "source": "pos" if kind == "dine_in" else rng.choices(["telegram", "web"], [55, 45])[0],
                    "location_id": rng.choices([PIZZA_LOCATION, BAKERY_LOCATION], [75, 25])[0],
                    "status": "completed" if roll < 0.88 else "cancelled" if roll < 0.94 else "rejected",
                }
            )
    return orders


def _live(rng: random.Random, now: datetime) -> list[dict]:
    """Кілька «живих» замовлень сьогодні: є що ловити в адмінці та на POS."""
    spec = [
        (95, "completed", "pos", "dine_in", PIZZA_LOCATION),
        (52, "ready", "telegram", "pickup", PIZZA_LOCATION),
        (34, "cooking", "web", "delivery", PIZZA_LOCATION),
        (21, "in_progress", "pos", "dine_in", PIZZA_LOCATION),
        (13, "confirmed", "telegram", "delivery", BAKERY_LOCATION),
        (6, "in_progress", "pos", "dine_in", PIZZA_LOCATION),
        (2, "pending_moderation", "web", "delivery", PIZZA_LOCATION),
    ]
    return [
        {
            "created_at": now - timedelta(minutes=minutes),
            "fulfillment_type": kind,
            "source": source,
            "location_id": location_id,
            "status": status,
        }
        for minutes, status, source, kind, location_id in spec
    ]


GROUP_STATUS = {
    "pending_moderation": "pending",
    "confirmed": "accepted",
    "in_progress": "accepted",
    "cooking": "cooking",
    "ready": "ready",
    "completed": "ready",
    "cancelled": "cancelled",
    "rejected": "cancelled",
}


async def _seed_orders(conn: asyncpg.Connection, rng: random.Random) -> int:
    if await conn.fetchval("SELECT count(*) FROM orders"):
        return 0

    now = datetime.now(UTC)
    catalog = await _load_catalog(conn, rng)
    if not catalog:
        return 0

    # Клієнти: з Telegram-акаунтом (є бонуси й історія) і веб-гості
    customers = []
    for index, (name, phone, has_telegram) in enumerate(CUSTOMERS):
        tg_id = 910000001 + index if has_telegram else None
        joined = now - timedelta(days=rng.randint(15, 40))
        user_id = await conn.fetchval(
            """
            INSERT INTO users (telegram_id, full_name, first_name, phone, is_phone_verified, bonus_balance, created_at)
            VALUES ($1, $2, $3, $4, $5, 0, $6) RETURNING id
            """,
            tg_id,
            name,
            name.split()[0],
            phone,
            has_telegram,
            joined,
        )
        customers.append({"id": user_id, "tg": tg_id, "name": name, "phone": phone, "balance": 0, "joined": joined})
        if has_telegram:
            await conn.execute(
                """
                INSERT INTO bonus_transactions (user_id, amount, balance_after, transaction_type, description, created_at)
                VALUES ($1, 50, 50, 'welcome', 'Вітальні бонуси', $2)
                """,
                user_id,
                joined,
            )
            customers[-1]["balance"] = 50

    specs = sorted(_history(rng, now) + _live(rng, now), key=lambda spec: spec["created_at"])
    waiter = "Оксана"
    inserted = 0
    for spec in specs:
        items_pool, weights = catalog.get(spec["location_id"], (None, None))
        if not items_pool:
            continue
        picked: dict[int, dict] = {}
        for _ in range(rng.choices([1, 2, 3, 4], [3, 4, 2, 1])[0]):
            item = rng.choices(items_pool, weights)[0]
            picked.setdefault(item["variant_id"], {**item, "qty": rng.choices([1, 2, 3], [7, 2, 1])[0]})
        subtotal = sum(i["price"] * i["qty"] for i in picked.values())

        is_pos = spec["source"] == "pos"
        customer = None if is_pos else rng.choice(customers)
        if spec["source"] == "telegram" and customer["tg"] is None:
            customer = rng.choice([c for c in customers if c["tg"] is not None])
        if spec["source"] == "web" and rng.random() < 0.5:
            customer = {**customer, "tg": None}  # веб-замовлення без входу

        table = str(rng.randint(1, 12)) if spec["fulfillment_type"] == "dine_in" else None
        done = spec["status"] == "completed"
        open_table = is_pos and spec["status"] == "in_progress"
        address = (
            f"м. Вишгород, вул. {rng.choice(STREETS)}, {rng.randint(1, 60)}, кв. {rng.randint(1, 120)}"
            if spec["fulfillment_type"] == "delivery"
            else None
        )
        earned = int(subtotal * 0.05) if done and customer and customer["tg"] else 0
        cancel_reason = {"cancelled": "Клієнт передумав", "rejected": "Немає інгредієнтів"}.get(spec["status"])

        order_id = await conn.fetchval(
            """
            INSERT INTO orders (
                telegram_id, source, status, fulfillment_type, delivery_address, table_number, staff_name,
                contact_name, contact_phone, payment_method, is_paid, total_price, bonus_earned,
                bonus_processed, cancel_reason, created_at, updated_at
            )
            VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11, $12, $13, $14, $15, $16, $16)
            RETURNING id
            """,
            customer["tg"] if customer else None,
            spec["source"],
            spec["status"],
            spec["fulfillment_type"],
            address,
            table,
            waiter if is_pos else None,
            f"Стіл {table}" if is_pos else customer["name"],
            "POS" if is_pos else customer["phone"],
            "pending" if open_table else rng.choice(["cash", "card"]),
            done,
            round(subtotal, 2),
            earned,
            done,
            cancel_reason,
            spec["created_at"],
        )
        group_id = await conn.fetchval(
            """
            INSERT INTO order_groups (order_id, location_id, status, subtotal, created_at)
            VALUES ($1, $2, $3, $4, $5) RETURNING id
            """,
            order_id,
            spec["location_id"],
            GROUP_STATUS[spec["status"]],
            round(subtotal, 2),
            spec["created_at"],
        )
        await conn.executemany(
            """
            INSERT INTO order_items (order_group_id, variant_id, product_name, variant_label, unit_price, qty, subtotal)
            VALUES ($1, $2, $3, $4, $5, $6, $7)
            """,
            [
                (group_id, i["variant_id"], i["product_name"], i["label"], i["price"], i["qty"], round(i["price"] * i["qty"], 2))
                for i in picked.values()
            ],
        )

        if earned and customer:
            tracked = next(c for c in customers if c["id"] == customer["id"])
            tracked["balance"] += earned
            await conn.execute(
                """
                INSERT INTO bonus_transactions
                    (user_id, order_id, amount, balance_after, transaction_type, description, created_at)
                VALUES ($1, $2, $3, $4, 'order_accrual', $5, $6)
                """,
                tracked["id"],
                order_id,
                earned,
                tracked["balance"],
                f"Нарахування за замовлення #{order_id}",
                spec["created_at"] + timedelta(minutes=45),
            )
        inserted += 1

    for customer in customers:
        await conn.execute("UPDATE users SET bonus_balance = $1 WHERE id = $2", customer["balance"], customer["id"])
    return inserted


async def main() -> None:
    dsn = os.environ.get("DATABASE_URL")
    if not dsn:
        sys.exit("Задайте DATABASE_URL")
    conn = await asyncpg.connect(dsn)
    try:
        _guard(await conn.fetchval("SELECT current_database()"))
        rng = random.Random(2026)
        async with conn.transaction():
            catalog_added = await _seed_catalog(conn)
            await _seed_staff(conn)
            orders_added = await _seed_orders(conn, rng)
        print(
            f"Демо-дані: каталог {'додано' if catalog_added else 'вже був'}, "
            f"персонал оновлено ({len(STAFF)}), замовлень додано {orders_added}"
        )
    finally:
        await conn.close()


if __name__ == "__main__":
    asyncio.run(main())
