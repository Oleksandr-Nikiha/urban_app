-- 0002_orders.sql
-- Замовлення: касові зміни POS, замовлення (Telegram / веб / POS), групи по закладах,
-- позиції та опції, бонусні транзакції, тригери статусів.
--
-- Файл зведений з історичних міграцій 0002, 0005, 0007, 0008, 0010, 0011, 0013, 0015,
-- 0020-0026, 0029: кожна таблиця описана одразу в її фінальному вигляді.
-- Усе ідемпотентне (IF NOT EXISTS / OR REPLACE), тож повторний запуск безпечний.

-- ---------------------------------------------------------------------------
-- 1. Касові зміни POS (X/Z-звіти) і службові операції з готівкою
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS pos_shifts (
    id                    SERIAL PRIMARY KEY,
    location_id           INTEGER NOT NULL REFERENCES locations(id) ON DELETE CASCADE,
    opened_by_id          INTEGER REFERENCES managers(id) ON DELETE SET NULL,
    opened_by_name        TEXT NOT NULL,
    closed_by_id          INTEGER REFERENCES managers(id) ON DELETE SET NULL,
    closed_by_name        TEXT,
    opened_at             TIMESTAMPTZ NOT NULL DEFAULT now(),
    closed_at             TIMESTAMPTZ,
    status                TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'closed')),
    opening_cash          NUMERIC(10, 2) NOT NULL DEFAULT 0.00,
    closing_cash_actual   NUMERIC(10, 2),
    closing_cash_expected NUMERIC(10, 2),
    cash_inflow           NUMERIC(10, 2) NOT NULL DEFAULT 0.00,
    cash_outflow          NUMERIC(10, 2) NOT NULL DEFAULT 0.00,
    total_orders_count    INTEGER NOT NULL DEFAULT 0,
    total_revenue         NUMERIC(10, 2) NOT NULL DEFAULT 0.00,
    cash_revenue          NUMERIC(10, 2) NOT NULL DEFAULT 0.00,
    card_revenue          NUMERIC(10, 2) NOT NULL DEFAULT 0.00,
    bonus_spent_total     NUMERIC(10, 2) NOT NULL DEFAULT 0.00,
    notes                 TEXT,
    created_at            TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at            TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_pos_shifts_location_status ON pos_shifts(location_id, status);
CREATE INDEX IF NOT EXISTS idx_pos_shifts_opened_by ON pos_shifts(opened_by_id);
CREATE INDEX IF NOT EXISTS idx_pos_shifts_closed_by ON pos_shifts(closed_by_id);

CREATE TABLE IF NOT EXISTS pos_cash_operations (
    id             SERIAL PRIMARY KEY,
    shift_id       INTEGER NOT NULL REFERENCES pos_shifts(id) ON DELETE CASCADE,
    location_id    INTEGER NOT NULL REFERENCES locations(id) ON DELETE CASCADE,
    staff_name     TEXT NOT NULL,
    operation_type TEXT NOT NULL CHECK (operation_type IN ('cash_in', 'cash_out')),
    amount         NUMERIC(10, 2) NOT NULL CHECK (amount > 0),
    reason         TEXT NOT NULL,
    created_at     TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_pos_cash_ops_shift ON pos_cash_operations(shift_id);
CREATE INDEX IF NOT EXISTS idx_pos_cash_ops_location_id ON pos_cash_operations(location_id);

-- ---------------------------------------------------------------------------
-- 2. Замовлення
--    telegram_id необов'язковий (веб-замовлення), при видаленні користувача
--    замовлення лишаються для звітності (ON DELETE SET NULL).
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS orders (
    id                 SERIAL PRIMARY KEY,
    telegram_id        BIGINT REFERENCES users(telegram_id) ON DELETE SET NULL,
    source             VARCHAR(32) NOT NULL DEFAULT 'telegram',
    status             TEXT NOT NULL DEFAULT 'pending_moderation',
    fulfillment_type   TEXT NOT NULL,
    delivery_address   TEXT,
    table_number       VARCHAR(32),          -- POS: номер столика
    staff_name         VARCHAR(100),         -- POS: офіціант / касир
    contact_name       TEXT NOT NULL,
    contact_phone      TEXT NOT NULL,
    payment_method     TEXT NOT NULL,
    is_paid            BOOLEAN NOT NULL DEFAULT false,
    scheduled_time     TEXT,
    comment            TEXT,
    total_price        NUMERIC(10, 2) NOT NULL CHECK (total_price >= 0),
    discount_percent   INTEGER DEFAULT 0,
    bonus_spent        INTEGER NOT NULL DEFAULT 0,
    bonus_earned       INTEGER NOT NULL DEFAULT 0,
    bonus_processed    BOOLEAN NOT NULL DEFAULT FALSE,
    shift_id           INTEGER REFERENCES pos_shifts(id) ON DELETE SET NULL,
    cancel_reason      TEXT,
    manager_chat_id    BIGINT,               -- чат групи менеджерів зі сповіщенням
    manager_message_id BIGINT,               -- message_id сповіщення (для оновлення кнопок)
    created_at         TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at         TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT orders_status_check CHECK (
        status = ANY (ARRAY[
            'pending_moderation'::text,
            'confirmed'::text,
            'in_progress'::text,
            'cooking'::text,
            'ready'::text,
            'ready_for_pickup'::text,
            'on_the_way'::text,
            'delivering'::text,
            'completed'::text,
            'rejected'::text,
            'cancelled'::text
        ])
    ),
    CONSTRAINT orders_fulfillment_type_check
        CHECK (fulfillment_type IN ('delivery', 'pickup', 'dine_in')),
    CONSTRAINT orders_payment_method_check
        CHECK (payment_method IN ('cash', 'card', 'qr', 'pending'))
);

CREATE INDEX IF NOT EXISTS idx_orders_status_id_desc ON orders(status, id DESC);
CREATE INDEX IF NOT EXISTS idx_orders_telegram_id_id_desc ON orders(telegram_id, id DESC);
CREATE INDEX IF NOT EXISTS idx_orders_created_at_status ON orders(created_at, status);
CREATE INDEX IF NOT EXISTS idx_orders_contact_phone_id ON orders(contact_phone, id DESC);
CREATE INDEX IF NOT EXISTS idx_orders_source ON orders(source);
CREATE INDEX IF NOT EXISTS idx_orders_shift_id ON orders(shift_id);
CREATE INDEX IF NOT EXISTS idx_orders_confirmed_scheduled
    ON orders(scheduled_time)
    WHERE status = 'confirmed' AND scheduled_time IS NOT NULL;

DROP TRIGGER IF EXISTS trg_orders_updated_at ON orders;
CREATE TRIGGER trg_orders_updated_at
BEFORE UPDATE ON orders
FOR EACH ROW EXECUTE FUNCTION trg_set_updated_at();

-- ---------------------------------------------------------------------------
-- 3. Групи замовлення по закладах, позиції та їхні опції (знімок назв і цін)
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS order_groups (
    id             SERIAL PRIMARY KEY,
    order_id       INTEGER NOT NULL REFERENCES orders(id) ON DELETE CASCADE,
    location_id    INTEGER NOT NULL REFERENCES locations(id) ON DELETE RESTRICT,
    status         TEXT NOT NULL DEFAULT 'pending' CHECK (
        status IN ('pending', 'accepted', 'cooking', 'ready', 'cancelled')
    ),
    subtotal       NUMERIC(10, 2) NOT NULL CHECK (subtotal >= 0),
    created_at     TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_order_groups_order ON order_groups(order_id);
CREATE INDEX IF NOT EXISTS idx_order_groups_loc_order_desc ON order_groups(location_id, order_id DESC);

CREATE TABLE IF NOT EXISTS order_items (
    id             SERIAL PRIMARY KEY,
    order_group_id INTEGER NOT NULL REFERENCES order_groups(id) ON DELETE CASCADE,
    variant_id     INTEGER NULL REFERENCES product_variants(id) ON DELETE SET NULL,
    product_name   TEXT NOT NULL,
    variant_label  TEXT NOT NULL,
    unit_price     NUMERIC(10, 2) NOT NULL CHECK (unit_price >= 0),
    qty            INTEGER NOT NULL CHECK (qty > 0),
    subtotal       NUMERIC(10, 2) NOT NULL CHECK (subtotal >= 0),
    is_served      BOOLEAN NOT NULL DEFAULT false   -- POS: страву винесено
);

CREATE INDEX IF NOT EXISTS idx_order_items_group ON order_items(order_group_id);
CREATE INDEX IF NOT EXISTS idx_order_items_variant_id ON order_items(variant_id);

CREATE TABLE IF NOT EXISTS order_item_options (
    id                SERIAL PRIMARY KEY,
    order_item_id     INTEGER NOT NULL REFERENCES order_items(id) ON DELETE CASCADE,
    option_group_name TEXT NOT NULL,
    option_name       TEXT NOT NULL,
    price_delta       NUMERIC(10, 2) NOT NULL DEFAULT 0 CHECK (price_delta >= 0),
    qty               INTEGER NOT NULL DEFAULT 1 CHECK (qty > 0)
);

CREATE INDEX IF NOT EXISTS idx_order_item_options_item ON order_item_options(order_item_id);

-- ---------------------------------------------------------------------------
-- 4. Автоматична синхронізація статусу замовлення -> статусу груп
-- ---------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION trg_sync_order_status_to_groups()
RETURNS TRIGGER AS $$
BEGIN
    IF NEW.status IS DISTINCT FROM OLD.status THEN
        UPDATE order_groups
        SET status = CASE NEW.status
            WHEN 'confirmed' THEN 'accepted'
            WHEN 'cooking' THEN 'cooking'
            WHEN 'in_progress' THEN 'cooking'
            WHEN 'ready' THEN 'ready'
            WHEN 'ready_for_pickup' THEN 'ready'
            WHEN 'on_the_way' THEN 'ready'
            WHEN 'delivering' THEN 'ready'
            WHEN 'completed' THEN 'ready'
            WHEN 'rejected' THEN 'cancelled'
            WHEN 'cancelled' THEN 'cancelled'
            ELSE 'pending'
        END
        WHERE order_id = NEW.id;
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trg_orders_status_sync ON orders;
CREATE TRIGGER trg_orders_status_sync
AFTER UPDATE OF status ON orders
FOR EACH ROW
EXECUTE FUNCTION trg_sync_order_status_to_groups();

-- ---------------------------------------------------------------------------
-- 5. Бонусні транзакції програми лояльності URBAN CLUB (1 бонус = 1 ₴)
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS bonus_transactions (
    id               SERIAL PRIMARY KEY,
    user_id          INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    order_id         INTEGER REFERENCES orders(id) ON DELETE SET NULL,
    amount           INTEGER NOT NULL,       -- додатне — нарахування, від'ємне — списання
    balance_after    INTEGER NOT NULL,
    transaction_type VARCHAR(50) NOT NULL,   -- welcome, order_accrual, order_redemption, order_refund, admin_adjustment
    description      TEXT,
    created_at       TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_bonus_tx_user_id ON bonus_transactions(user_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_bonus_tx_order_id ON bonus_transactions(order_id);

-- ---------------------------------------------------------------------------
-- 6. Права сервісного користувача (лише якщо така роль існує)
-- ---------------------------------------------------------------------------
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'svc_urban_bites') THEN
        GRANT ALL ON pos_shifts TO svc_urban_bites;
        GRANT ALL ON pos_cash_operations TO svc_urban_bites;
        GRANT USAGE, SELECT ON SEQUENCE pos_shifts_id_seq TO svc_urban_bites;
        GRANT USAGE, SELECT ON SEQUENCE pos_cash_operations_id_seq TO svc_urban_bites;
    END IF;
END $$;
