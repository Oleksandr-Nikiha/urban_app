-- 0001_core_schema.sql
-- Базова схема: заклади, користувачі, персонал, каталог (категорії/товари/варіанти),
-- розмірні сітки, групи опцій, кошики, тригери та процедури обслуговування.
--
-- Файл зведений з історичних міграцій 0001, 0003, 0007, 0009, 0012, 0014-0019, 0021,
-- 0024, 0026-0028: кожна таблиця описана одразу в її фінальному вигляді.
-- Усе ідемпотентне (IF NOT EXISTS / OR REPLACE), тож повторний запуск безпечний.

-- ---------------------------------------------------------------------------
-- 1. Службові функції
-- ---------------------------------------------------------------------------

-- Універсальна тригер-функція для автоматичного оновлення updated_at
CREATE OR REPLACE FUNCTION trg_set_updated_at()
RETURNS TRIGGER AS $$
BEGIN
    NEW.updated_at = now();
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

-- Сигнал інвалідації Redis-кешу каталогу (LISTEN catalog_cache_invalidate у FastAPI)
CREATE OR REPLACE FUNCTION notify_catalog_changed()
RETURNS TRIGGER AS $$
BEGIN
    PERFORM pg_notify('catalog_cache_invalidate', '');
    RETURN NULL;
END;
$$ LANGUAGE plpgsql;

-- ---------------------------------------------------------------------------
-- 2. Заклади
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS locations (
    id                  SERIAL PRIMARY KEY,
    name                TEXT NOT NULL,
    address             TEXT NOT NULL,
    phones              TEXT[] NOT NULL DEFAULT '{}',
    is_delivery_enabled BOOLEAN NOT NULL DEFAULT true,
    delivery_start_time TIME NOT NULL DEFAULT '10:30',
    delivery_end_time   TIME NOT NULL DEFAULT '21:30',
    created_at          TIMESTAMPTZ NOT NULL DEFAULT now()
);

DROP TRIGGER IF EXISTS trg_notify_locations_changed ON locations;
CREATE TRIGGER trg_notify_locations_changed
AFTER UPDATE OF is_delivery_enabled, delivery_start_time, delivery_end_time, phones, address, name ON locations
FOR EACH STATEMENT EXECUTE FUNCTION notify_catalog_changed();

-- ---------------------------------------------------------------------------
-- 3. Користувачі (telegram_id необов'язковий: веб-клієнти входять за телефоном)
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS users (
    id                    SERIAL PRIMARY KEY,
    telegram_id           BIGINT UNIQUE,
    full_name             TEXT NOT NULL,
    first_name            TEXT,
    last_name             TEXT,
    phone                 TEXT NOT NULL,
    delivery_address      TEXT,
    additional_address    TEXT,
    city                  TEXT DEFAULT 'Київ',
    street                TEXT,
    house                 TEXT,
    floor                 TEXT,
    apartment             TEXT,
    is_phone_verified     BOOLEAN NOT NULL DEFAULT false,
    is_blocked            BOOLEAN NOT NULL DEFAULT false,
    admin_note            TEXT,
    password_hash         TEXT,
    phone_code            TEXT,
    phone_code_expires_at TIMESTAMPTZ,
    bonus_balance         INTEGER NOT NULL DEFAULT 50,  -- 1 бонус = 1 ₴, 50 вітальних
    created_at            TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at            TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_users_phone ON users(phone);
CREATE INDEX IF NOT EXISTS idx_users_is_phone_verified ON users(is_phone_verified);
CREATE INDEX IF NOT EXISTS idx_users_phone_nonempty ON users(phone) WHERE phone <> '';

DROP TRIGGER IF EXISTS trg_users_updated_at ON users;
CREATE TRIGGER trg_users_updated_at
BEFORE UPDATE ON users
FOR EACH ROW EXECUTE FUNCTION trg_set_updated_at();

-- ---------------------------------------------------------------------------
-- 4. Персонал (адмін-панель та POS) і сесії входу в адмін-панель
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS managers (
    id           SERIAL PRIMARY KEY,
    telegram_id  BIGINT UNIQUE REFERENCES users(telegram_id) ON DELETE CASCADE,
    role         TEXT NOT NULL DEFAULT 'manager'
                 CHECK (role IN ('admin', 'manager', 'waiter', 'cashier')),
    location_id  INTEGER NULL REFERENCES locations(id) ON DELETE SET NULL,
    is_active    BOOLEAN NOT NULL DEFAULT true,
    pin_code     VARCHAR(255),   -- хеш PIN-коду для швидкого входу на POS
    staff_name   VARCHAR(100),
    created_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at   TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_managers_active ON managers(telegram_id) WHERE is_active = true;
CREATE INDEX IF NOT EXISTS idx_managers_location_id ON managers(location_id);
CREATE INDEX IF NOT EXISTS idx_managers_active_pin
    ON managers(pin_code) WHERE is_active = true AND pin_code IS NOT NULL;

DROP TRIGGER IF EXISTS trg_managers_updated_at ON managers;
CREATE TRIGGER trg_managers_updated_at
BEFORE UPDATE ON managers
FOR EACH ROW EXECUTE FUNCTION trg_set_updated_at();

CREATE TABLE IF NOT EXISTS admin_auth_sessions (
    id          UUID PRIMARY KEY,
    code        VARCHAR(6) NOT NULL,
    telegram_id BIGINT,
    token       TEXT,
    status      VARCHAR(20) NOT NULL DEFAULT 'pending',
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    expires_at  TIMESTAMPTZ NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_admin_auth_sessions_code ON admin_auth_sessions(code);
CREATE INDEX IF NOT EXISTS idx_admin_auth_sessions_expires ON admin_auth_sessions(expires_at);

-- ---------------------------------------------------------------------------
-- 5. Розмірні сітки (Size Presets / Pricing Grids)
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS size_presets (
    id          SERIAL PRIMARY KEY,
    name        TEXT NOT NULL,                         -- "Піца Стандарт", "Круасани"
    location_id INTEGER NULL REFERENCES locations(id) ON DELETE SET NULL,
    sort_order  INTEGER NOT NULL DEFAULT 0,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_size_presets_location ON size_presets(location_id);

CREATE TABLE IF NOT EXISTS size_preset_items (
    id             SERIAL PRIMARY KEY,
    preset_id      INTEGER NOT NULL REFERENCES size_presets(id) ON DELETE CASCADE,
    label          TEXT NOT NULL,                      -- "S", "M", "XL", "3XL"
    diameter       TEXT,                               -- "25 см", "32 см"
    default_price  NUMERIC(10, 2) NOT NULL DEFAULT 0,
    default_weight TEXT,
    sort_order     INTEGER NOT NULL DEFAULT 0,
    created_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT uq_size_preset_items_preset_label UNIQUE (preset_id, label)
);

-- ---------------------------------------------------------------------------
-- 6. Каталог: категорії, товари, варіанти
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS categories (
    id           SERIAL PRIMARY KEY,
    location_id  INTEGER NOT NULL REFERENCES locations(id) ON DELETE CASCADE,
    parent_id    INTEGER NULL REFERENCES categories(id) ON DELETE CASCADE,
    name         TEXT NOT NULL,
    icon         TEXT,
    is_visible   BOOLEAN NOT NULL DEFAULT true,
    sort_order   INTEGER NOT NULL DEFAULT 0,
    created_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT chk_categories_parent_not_self CHECK (parent_id IS NULL OR parent_id <> id)
);

CREATE INDEX IF NOT EXISTS idx_categories_parent ON categories(parent_id);
CREATE INDEX IF NOT EXISTS idx_categories_listing ON categories(location_id, is_visible, sort_order);

CREATE TABLE IF NOT EXISTS products (
    id             SERIAL PRIMARY KEY,
    category_id    INTEGER NOT NULL REFERENCES categories(id) ON DELETE CASCADE,
    name           TEXT NOT NULL,
    description    TEXT,
    image_url      TEXT,
    sort_order     INTEGER NOT NULL DEFAULT 0,
    is_available   BOOLEAN NOT NULL DEFAULT true,
    size_preset_id INTEGER NULL REFERENCES size_presets(id) ON DELETE SET NULL,
    created_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at     TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_products_listing ON products(category_id, is_available, sort_order);
CREATE INDEX IF NOT EXISTS idx_products_size_preset ON products(size_preset_id);

CREATE TABLE IF NOT EXISTS product_variants (
    id             SERIAL PRIMARY KEY,
    product_id     INTEGER NOT NULL REFERENCES products(id) ON DELETE CASCADE,
    label          TEXT NOT NULL,             -- "S", "M", "XL", "порція", "1 шт."
    weight         TEXT,
    price          NUMERIC(10, 2) NOT NULL,
    sort_order     INTEGER NOT NULL DEFAULT 0,
    is_available   BOOLEAN NOT NULL DEFAULT true,
    preset_item_id INTEGER NULL REFERENCES size_preset_items(id) ON DELETE SET NULL
);

CREATE INDEX IF NOT EXISTS idx_variants_product_sort ON product_variants(product_id, is_available, sort_order);
CREATE INDEX IF NOT EXISTS idx_product_variants_preset_item ON product_variants(preset_item_id);

-- ---------------------------------------------------------------------------
-- 7. Групи опцій / модифікаторів (surrogate id для зручності Directus та ORM)
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS option_groups (
    id            SERIAL PRIMARY KEY,
    name          TEXT NOT NULL,
    sort_order    INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS option_group_items (
    id           SERIAL PRIMARY KEY,
    group_id     INTEGER NOT NULL REFERENCES option_groups(id) ON DELETE CASCADE,
    variant_id   INTEGER NOT NULL REFERENCES product_variants(id) ON DELETE RESTRICT,
    price_delta  NUMERIC(10, 2) NOT NULL DEFAULT 0,
    sort_order   INTEGER NOT NULL DEFAULT 0,
    is_available BOOLEAN NOT NULL DEFAULT true,
    CONSTRAINT uq_option_group_items_group_variant UNIQUE (group_id, variant_id)
);

CREATE INDEX IF NOT EXISTS idx_option_group_items_variant ON option_group_items(variant_id);

CREATE TABLE IF NOT EXISTS product_option_groups (
    id          SERIAL PRIMARY KEY,
    product_id  INTEGER NOT NULL REFERENCES products(id) ON DELETE CASCADE,
    group_id    INTEGER NOT NULL REFERENCES option_groups(id) ON DELETE RESTRICT,
    min_select  INTEGER NOT NULL DEFAULT 1,
    max_select  INTEGER NOT NULL DEFAULT 1,
    free_count  INTEGER NOT NULL DEFAULT 0,
    sort_order  INTEGER NOT NULL DEFAULT 0,
    CONSTRAINT uq_product_option_groups_product_group UNIQUE (product_id, group_id),
    CHECK (min_select >= 0 AND max_select >= min_select),
    CHECK (free_count >= 0 AND free_count <= max_select)
);

CREATE INDEX IF NOT EXISTS idx_product_option_groups_group ON product_option_groups(group_id);

-- ---------------------------------------------------------------------------
-- 8. Кошики (для Telegram-користувачів за telegram_id, для веб-клієнтів за user_id)
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS carts (
    id           SERIAL PRIMARY KEY,
    telegram_id  BIGINT UNIQUE REFERENCES users(telegram_id) ON DELETE CASCADE,
    user_id      INTEGER REFERENCES users(id) ON DELETE CASCADE,
    created_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at   TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE UNIQUE INDEX IF NOT EXISTS uq_carts_user_id ON carts(user_id) WHERE user_id IS NOT NULL;

CREATE TABLE IF NOT EXISTS cart_items (
    id           SERIAL PRIMARY KEY,
    cart_id      INTEGER NOT NULL REFERENCES carts(id) ON DELETE CASCADE,
    variant_id   INTEGER NOT NULL REFERENCES product_variants(id) ON DELETE CASCADE,
    qty          INTEGER NOT NULL CHECK (qty > 0),
    options_key  TEXT NOT NULL DEFAULT '',
    created_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (cart_id, variant_id, options_key)
);

CREATE INDEX IF NOT EXISTS idx_cart_items_variant ON cart_items(variant_id);
CREATE INDEX IF NOT EXISTS idx_cart_items_created_at ON cart_items(created_at);

CREATE TABLE IF NOT EXISTS cart_item_options (
    cart_item_id INTEGER NOT NULL REFERENCES cart_items(id) ON DELETE CASCADE,
    group_id     INTEGER NOT NULL,
    variant_id   INTEGER NOT NULL,
    qty          INTEGER NOT NULL DEFAULT 1 CHECK (qty > 0),
    PRIMARY KEY (cart_item_id, group_id, variant_id),
    FOREIGN KEY (group_id, variant_id)
        REFERENCES option_group_items(group_id, variant_id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_cart_item_options_group_variant ON cart_item_options(group_id, variant_id);

-- ---------------------------------------------------------------------------
-- 9. Тригери каталогу: updated_at, синхронізація цін сітки, інвалідація кешу
-- ---------------------------------------------------------------------------
DROP TRIGGER IF EXISTS trg_carts_updated_at ON carts;
CREATE TRIGGER trg_carts_updated_at
BEFORE UPDATE ON carts
FOR EACH ROW EXECUTE FUNCTION trg_set_updated_at();

DROP TRIGGER IF EXISTS trg_categories_updated_at ON categories;
CREATE TRIGGER trg_categories_updated_at
BEFORE UPDATE ON categories
FOR EACH ROW EXECUTE FUNCTION trg_set_updated_at();

DROP TRIGGER IF EXISTS trg_products_updated_at ON products;
CREATE TRIGGER trg_products_updated_at
BEFORE UPDATE ON products
FOR EACH ROW EXECUTE FUNCTION trg_set_updated_at();

DROP TRIGGER IF EXISTS trg_size_presets_updated_at ON size_presets;
CREATE TRIGGER trg_size_presets_updated_at
BEFORE UPDATE ON size_presets
FOR EACH ROW EXECUTE FUNCTION trg_set_updated_at();

-- Масова синхронізація цін варіантів за розмірною сіткою
CREATE OR REPLACE FUNCTION sync_preset_prices(p_preset_id INT)
RETURNS INT AS $$
DECLARE
    v_updated_count INT;
BEGIN
    UPDATE product_variants pv
    SET price = spi.default_price
    FROM size_preset_items spi
    WHERE pv.preset_item_id = spi.id
      AND spi.preset_id = p_preset_id;

    GET DIAGNOSTICS v_updated_count = ROW_COUNT;
    RETURN v_updated_count;
END;
$$ LANGUAGE plpgsql;

-- Зміна ціни в розмірній сітці автоматично оновлює всі прив'язані варіанти
CREATE OR REPLACE FUNCTION trg_sync_preset_item_price()
RETURNS TRIGGER AS $$
BEGIN
    IF NEW.default_price IS DISTINCT FROM OLD.default_price THEN
        UPDATE product_variants
        SET price = NEW.default_price
        WHERE preset_item_id = NEW.id;
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trg_size_preset_items_price_sync ON size_preset_items;
CREATE TRIGGER trg_size_preset_items_price_sync
AFTER UPDATE OF default_price ON size_preset_items
FOR EACH ROW
EXECUTE FUNCTION trg_sync_preset_item_price();

-- Будь-яка зміна каталогу скидає Redis-кеш через pg_notify
DROP TRIGGER IF EXISTS trg_notify_categories_changed ON categories;
CREATE TRIGGER trg_notify_categories_changed
AFTER INSERT OR UPDATE OR DELETE ON categories
FOR EACH STATEMENT EXECUTE FUNCTION notify_catalog_changed();

DROP TRIGGER IF EXISTS trg_notify_products_changed ON products;
CREATE TRIGGER trg_notify_products_changed
AFTER INSERT OR UPDATE OR DELETE ON products
FOR EACH STATEMENT EXECUTE FUNCTION notify_catalog_changed();

DROP TRIGGER IF EXISTS trg_notify_product_variants_changed ON product_variants;
CREATE TRIGGER trg_notify_product_variants_changed
AFTER INSERT OR UPDATE OR DELETE ON product_variants
FOR EACH STATEMENT EXECUTE FUNCTION notify_catalog_changed();

DROP TRIGGER IF EXISTS trg_notify_size_presets_changed ON size_presets;
CREATE TRIGGER trg_notify_size_presets_changed
AFTER INSERT OR UPDATE OR DELETE ON size_presets
FOR EACH STATEMENT EXECUTE FUNCTION notify_catalog_changed();

DROP TRIGGER IF EXISTS trg_notify_size_preset_items_changed ON size_preset_items;
CREATE TRIGGER trg_notify_size_preset_items_changed
AFTER INSERT OR UPDATE OR DELETE ON size_preset_items
FOR EACH STATEMENT EXECUTE FUNCTION notify_catalog_changed();

DROP TRIGGER IF EXISTS trg_notify_option_groups_changed ON option_groups;
CREATE TRIGGER trg_notify_option_groups_changed
AFTER INSERT OR UPDATE OR DELETE ON option_groups
FOR EACH STATEMENT EXECUTE FUNCTION notify_catalog_changed();

DROP TRIGGER IF EXISTS trg_notify_option_group_items_changed ON option_group_items;
CREATE TRIGGER trg_notify_option_group_items_changed
AFTER INSERT OR UPDATE OR DELETE ON option_group_items
FOR EACH STATEMENT EXECUTE FUNCTION notify_catalog_changed();

DROP TRIGGER IF EXISTS trg_notify_product_option_groups_changed ON product_option_groups;
CREATE TRIGGER trg_notify_product_option_groups_changed
AFTER INSERT OR UPDATE OR DELETE ON product_option_groups
FOR EACH STATEMENT EXECUTE FUNCTION notify_catalog_changed();

-- ---------------------------------------------------------------------------
-- 10. Початкова розмірна сітка «Піца Стандарт» (S / M / XL / 3XL)
-- ---------------------------------------------------------------------------
DO $$
DECLARE
    v_preset_id INT;
    v_pizza_loc_id INT;
BEGIN
    SELECT id INTO v_pizza_loc_id FROM locations WHERE name ILIKE '%Pizza%' LIMIT 1;
    IF v_pizza_loc_id IS NULL THEN
        SELECT id INTO v_pizza_loc_id FROM locations ORDER BY id ASC LIMIT 1;
    END IF;

    INSERT INTO size_presets (name, location_id, sort_order)
    SELECT 'Піца Стандарт', v_pizza_loc_id, 10
    WHERE NOT EXISTS (SELECT 1 FROM size_presets WHERE name = 'Піца Стандарт');

    SELECT id INTO v_preset_id FROM size_presets WHERE name = 'Піца Стандарт' LIMIT 1;

    IF v_preset_id IS NOT NULL THEN
        INSERT INTO size_preset_items (preset_id, label, diameter, default_price, default_weight, sort_order)
        VALUES
            (v_preset_id, 'S',   '25 см', 329.00, '500 г',  10),
            (v_preset_id, 'M',   '32 см', 429.00, '750 г',  20),
            (v_preset_id, 'XL',  '40 см', 589.00, '1400 г', 30),
            (v_preset_id, '3XL', '60 см', 689.00, '1950 г', 40)
        ON CONFLICT (preset_id, label) DO UPDATE SET
            diameter = EXCLUDED.diameter,
            default_price = EXCLUDED.default_price,
            default_weight = EXCLUDED.default_weight,
            sort_order = EXCLUDED.sort_order;
    END IF;
END $$;

-- ---------------------------------------------------------------------------
-- 11. Процедури регламентного обслуговування
-- ---------------------------------------------------------------------------
CREATE OR REPLACE PROCEDURE cleanup_maintenance(days_old INT DEFAULT 14)
LANGUAGE plpgsql
AS $$
BEGIN
    -- 1. Видалення застарілих позицій у кошиках
    DELETE FROM cart_items
    WHERE created_at < now() - (days_old || ' days')::INTERVAL;

    -- 2. Видалення пустих покинутих кошиків
    DELETE FROM carts
    WHERE updated_at < now() - (days_old || ' days')::INTERVAL
      AND id NOT IN (SELECT DISTINCT cart_id FROM cart_items);

    -- 3. Очищення протермінованих одноразових адмін-сесій авторизації
    DELETE FROM admin_auth_sessions
    WHERE expires_at < now() - INTERVAL '1 day';
END;
$$;

-- Сумісна обгортка для старої назви процедури (її викликає застосунок)
CREATE OR REPLACE PROCEDURE cleanup_abandoned_carts(days_old INT DEFAULT 14)
LANGUAGE plpgsql
AS $$
BEGIN
    CALL cleanup_maintenance(days_old);
END;
$$;

-- ---------------------------------------------------------------------------
-- 12. Права сервісного користувача (лише якщо така роль існує)
-- ---------------------------------------------------------------------------
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'svc_urban_bites') THEN
        GRANT USAGE, SELECT ON SEQUENCE product_option_groups_id_seq TO svc_urban_bites;
        GRANT USAGE, SELECT ON SEQUENCE option_group_items_id_seq TO svc_urban_bites;
        GRANT USAGE, SELECT ON SEQUENCE size_presets_id_seq TO svc_urban_bites;
        GRANT USAGE, SELECT ON SEQUENCE size_preset_items_id_seq TO svc_urban_bites;
        GRANT SELECT, INSERT, UPDATE, DELETE ON size_presets TO svc_urban_bites;
        GRANT SELECT, INSERT, UPDATE, DELETE ON size_preset_items TO svc_urban_bites;
    END IF;
END $$;
