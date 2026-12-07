-- 0028_structured_user_address.sql
-- Додавання структурованих полів адреси доставки в таблицю users
-- для єдиного формату профілю між Telegram Mini App, сайтами та ботом.

ALTER TABLE users
    ADD COLUMN IF NOT EXISTS city TEXT DEFAULT 'Київ',
    ADD COLUMN IF NOT EXISTS street TEXT,
    ADD COLUMN IF NOT EXISTS house TEXT,
    ADD COLUMN IF NOT EXISTS floor TEXT,
    ADD COLUMN IF NOT EXISTS apartment TEXT;
